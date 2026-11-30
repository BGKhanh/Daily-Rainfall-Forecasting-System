"""Standalone FastAPI v2.0 server backed by local SQLite or Turso Embedded Replica (DDL v4.1)."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import List, Literal, Optional

from fastapi import APIRouter, FastAPI, HTTPException, Path as ApiPath, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.v2.schemas import (
    ForecastV2Response,
    HealthV2Response,
    HourlyObservationsV2Response,
    LocationSearchResponse,
    MapSnapshotResponse,
    ObservationsV2Response,
)
from src.v2.store import V2WeatherStore


def _parse_unit_ids(unit_ids: str) -> list[int]:
    """Parse and validate 1 to 3 comma-separated integer unit IDs."""
    try:
        parsed_ids = [int(x.strip()) for x in unit_ids.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(status_code=422, detail="Danh sách unit_ids phải là số nguyên.")
    if not (1 <= len(parsed_ids) <= 3):
        raise HTTPException(status_code=422, detail="Chỉ cho phép truy vấn đồng thời 1 đến 3 địa điểm.")
    return parsed_ids


DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
]


def resolve_cors_allow_origins(raw_origins: Optional[str] = None) -> List[str]:
    """Resolve CORS allowed origins from CORS_ALLOW_ORIGINS / CORS_ALLOWED_ORIGINS, stripping trailing '/'."""
    raw = raw_origins if raw_origins is not None else (
        os.environ.get("CORS_ALLOW_ORIGINS", "").strip()
        or os.environ.get("CORS_ALLOWED_ORIGINS", "").strip()
    )
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    cleaned = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return cleaned or list(DEFAULT_CORS_ORIGINS)


def create_v2_app(
    db_path: Optional[Path] = None,
    *,
    store_mode: Optional[str] = None,
) -> FastAPI:
    """Build isolated Open-Meteo v2.0 FastAPI app (no ML/v1.0 dependencies)."""
    store = V2WeatherStore(db_path=db_path, store_mode=store_mode)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        app_instance.state.v2_store = store
        store.start()
        try:
            yield
        finally:
            store.close()

    is_prod = os.environ.get("APP_ENV", "").strip().lower() == "production"
    enable_docs = os.environ.get("ENABLE_API_DOCS", "").strip().lower() == "true"
    show_docs = (not is_prod) or enable_docs

    v2_app = FastAPI(
        title="Vietnam Weather & Air Quality Portal v2.0 API",
        version="2.0.0",
        lifespan=lifespan,
        docs_url="/docs" if show_docs else None,
        redoc_url="/redoc" if show_docs else None,
        openapi_url="/openapi.json" if show_docs else None,
    )
    v2_app.add_middleware(
        CORSMiddleware,
        allow_origins=resolve_cors_allow_origins(),
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    router = APIRouter(prefix="/api/v2")

    @router.get("/health", response_model=HealthV2Response)
    def health() -> HealthV2Response:
        return store.get_health()

    @router.get("/locations/search", response_model=LocationSearchResponse)
    def search_locations(
        q: str = Query(default="", max_length=120),
        mode: Literal["post_merger", "pre_merger"] = Query(default="post_merger"),
        limit: int = Query(default=20, ge=1, le=50),
    ) -> LocationSearchResponse:
        return store.search_locations(query=q, mode=mode, limit=limit)

    @router.get("/map/snapshot", response_model=MapSnapshotResponse)
    def map_snapshot(
        metric: Literal[
            "pop_prob",
            "precipitation_sum",
            "temperature_2m_max",
            "us_aqi_max",
            "wind_speed_10m_max",
        ] = Query(default="pop_prob"),
        model: Literal["ecmwf_ifs", "gfs_seamless"] = Query(default="ecmwf_ifs"),
        province_id: Optional[int] = Query(default=None, ge=1),
        date_offset: int = Query(default=0, ge=0, le=6),
    ) -> MapSnapshotResponse:
        return store.get_map_snapshot(
            metric=metric,
            model=model,
            province_id=province_id,
            date_offset=date_offset,
        )

    @router.get("/forecast/{unit_id}", response_model=ForecastV2Response)
    def forecast_by_unit(
        unit_id: int = ApiPath(..., ge=1),
        model: Literal["ecmwf_ifs", "gfs_seamless"] = Query(default="ecmwf_ifs"),
    ) -> ForecastV2Response:
        try:
            return store.get_forecast(unit_id=unit_id, model=model)
        except KeyError:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy đơn vị hành chính unit_id={unit_id}.")

    @router.get("/observations", response_model=ObservationsV2Response)
    def observations(
        unit_ids: str = Query(..., max_length=60, description="Danh sách 1–3 unit_id cách nhau bởi dấu phẩy."),
        start_date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
        end_date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
        metrics: str = Query(default="rain,temp,humidity,wind,aq,uv", max_length=120),
    ) -> ObservationsV2Response:
        parsed_ids = _parse_unit_ids(unit_ids)
        allowed_metrics = {"rain", "temp", "humidity", "wind", "aq", "uv"}
        raw_metrics = [m.strip() for m in metrics.split(",") if m.strip()]
        invalid_metrics = [m for m in raw_metrics if m not in allowed_metrics]
        if invalid_metrics:
            raise HTTPException(status_code=422, detail=f"Chỉ số không hợp lệ: {', '.join(invalid_metrics)}.")
        metric_list = raw_metrics or ["rain", "temp", "humidity", "wind", "aq", "uv"]
        try:
            return store.get_observations(
                unit_ids=parsed_ids,
                start_date=start_date,
                end_date=end_date,
                metrics=metric_list,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @router.get("/observations/hourly", response_model=HourlyObservationsV2Response)
    def observations_hourly(
        unit_ids: str = Query(..., max_length=60, description="Danh sách 1–3 unit_id cách nhau bởi dấu phẩy."),
    ) -> HourlyObservationsV2Response:
        parsed_ids = _parse_unit_ids(unit_ids)
        try:
            return store.get_observations_hourly(unit_ids=parsed_ids)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    v2_app.include_router(router)

    @v2_app.exception_handler(FileNotFoundError)
    async def missing_db_handler(_request: Request, _exc: FileNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "Cơ sở dữ liệu v2.0 cục bộ chưa sẵn sàng."})

    @v2_app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": "Lỗi hệ thống nội bộ v2.0."})

    return v2_app


app = create_v2_app()

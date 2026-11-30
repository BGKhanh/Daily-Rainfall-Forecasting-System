"""Comprehensive Tier 1 tests for Open-Meteo v2.0 FastAPI endpoints and DDL v4 store."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.v2.app import create_v2_app  # noqa: E402
from src.v2.db_schema import connect_v2_db, init_ddl_v4, normalize_vi_search  # noqa: E402


@pytest.fixture()
def v2_fixture_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "test_vn_v2.db"
    conn = connect_v2_db(db_path, read_only=False)
    try:
        init_ddl_v4(conn)
        units = [
            (1, "79", "Thành phố Hồ Chí Minh", normalize_vi_search("Thành phố Hồ Chí Minh"), "province", None, 10.7769, 106.7009, 12.0, "land", 1),
            (2, "01", "Thành phố Hà Nội", normalize_vi_search("Thành phố Hà Nội"), "province", None, 21.0285, 105.8542, 19.0, "land", 1),
            (3, "31", "Thành phố Hải Phòng", normalize_vi_search("Thành phố Hải Phòng"), "province", None, 20.8651, 106.6838, 8.0, "land", 1),
            (35, "HOANG_SA", "Quần đảo Hoàng Sa", normalize_vi_search("Quần đảo Hoàng Sa"), "island", None, 16.5333, 111.6, 0.0, "sea", 1),
            (36, "TRUONG_SA", "Quần đảo Trường Sa", normalize_vi_search("Quần đảo Trường Sa"), "island", None, 8.6439, 111.9197, 4.0, "sea", 1),
            (37, "26734", "Phường Sài Gòn", normalize_vi_search("Phường Sài Gòn Thành phố Hồ Chí Minh"), "ward", 1, 10.775, 106.701, 12.0, "land", 1),
        ]
        conn.executemany(
            "INSERT INTO admin_units VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            units,
        )
        aliases = [
            (1, "Bình Dương", normalize_vi_search("Bình Dương"), "province", 1, "Tỉnh trước sáp nhập 2025 → TP. Hồ Chí Minh"),
            (2, "Hải Dương", normalize_vi_search("Hải Dương"), "province", 3, "Tỉnh trước sáp nhập 2025 → TP. Hải Phòng"),
            (3, "Quận 1, TP. Hồ Chí Minh", normalize_vi_search("Quận 1"), "district", 1, "Quận 1 (cũ) → TP. Hồ Chí Minh"),
        ]
        conn.executemany("INSERT INTO location_aliases VALUES (?,?,?,?,?,?)", aliases)

        cells = [
            (1, "era5_seamless", 10.8, 106.7, "land"),
            (2, "ecmwf_ifs", 10.79, 106.71, "land"),
            (3, "gfs_seamless", 10.72, 106.76, "land"),
            (4, "ecmwf_ifs025", 10.75, 106.75, "land"),
            (5, "cams_global", 10.8, 106.8, "land"),
        ]
        conn.executemany("INSERT INTO model_grid_cells VALUES (?,?,?,?,?)", cells)
        ugm = []
        for uid in (1, 2, 3, 35, 36, 37):
            ugm.extend([(uid, "era5_seamless", 1), (uid, "ecmwf_ifs", 2), (uid, "gfs_seamless", 3), (uid, "ecmwf_ifs025", 4), (uid, "cams_global", 5)])
        conn.executemany("INSERT INTO unit_grid_map VALUES (?,?,?)", ugm)

        today_vn = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        # Seed history 10..8 days ago, plus forecasts from -2..+6 days
        from datetime import timedelta

        hist_rows = []
        for back in range(12, 7, -1):
            d_i = int((today_vn - timedelta(days=back)).strftime("%Y%m%d"))
            hist_rows.append((1, d_i, 61, 8.5, 8.5, 4.0, 32.0, 25.0, 36.0, 78.0, 14.0, 25.0, 135))
        conn.executemany("INSERT INTO weather_daily_history VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", hist_rows)

        fc_rows = []
        ens_rows = []
        aq_rows = []
        for off in range(-7, 7):
            d_i = int((today_vn + timedelta(days=off)).strftime("%Y%m%d"))
            for m_id in ("ecmwf_ifs", "gfs_seamless"):
                fc_rows.append((m_id, 2 if m_id == "ecmwf_ifs" else 3, d_i, 3, 12.0 if off >= 0 else 2.0, 12.0 if off >= 0 else 2.0, 3.0, 33.5, 25.5, 37.5, 72.0, 16.0, 28.0, 135))
            ens_rows.append((4, d_i, 0.72, 6.4, 18.2, 26.0))
            aq_rows.append((5, d_i, 68, 19.4, 29.0, 31.2, 8.4, "archive" if off < 0 else "forecast"))

        conn.executemany("INSERT INTO forecasts_daily_latest VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", fc_rows)
        conn.executemany("INSERT INTO ensemble_daily_latest VALUES (?,?,?,?,?,?)", ens_rows)
        conn.executemany("INSERT INTO air_quality_daily VALUES (?,?,?,?,?,?,?,?)", aq_rows)

        today_int = int(today_vn.strftime("%Y%m%d"))
        wx_hr_rows = [
            (2, hr, today_int, 61 if hr >= 14 else 2, 1.5 if hr >= 14 else 0.0, 1.5 if hr >= 14 else 0.0, 70 if hr >= 14 else 15, 25.0 + (hr % 12) * 0.6, 75.0, 11.5)
            for hr in range(24)
        ]
        aq_hr_rows = [(5, hr, today_int, 62 + (hr % 5), 18.2, 6.0 if 10 <= hr <= 14 else 0.5) for hr in range(24)]
        conn.executemany("INSERT INTO weather_hourly_today VALUES (?,?,?,?,?,?,?,?,?,?)", wx_hr_rows)
        conn.executemany("INSERT INTO air_quality_hourly_today VALUES (?,?,?,?,?,?)", aq_hr_rows)
        conn.commit()
    finally:
        conn.close()
    return db_path


def test_v2_api_endpoints_end_to_end(v2_fixture_db: Path) -> None:
    app = create_v2_app(db_path=v2_fixture_db)
    with TestClient(app) as client:
        # 1. Health & no raw file path leakage
        rh = client.get("/api/v2/health")
        assert rh.status_code == 200
        hj = rh.json()
        assert hj["status"] == "healthy"
        assert hj["integrity_check"] == "ok"
        assert hj["admin_units_count"] == 6
        assert "test_vn_v2.db" not in json.dumps(hj)

        # 2. Accent-insensitive search (pre_merger & post_merger)
        for q in ("binh duong", "quan 1", "hai duong"):
            r = client.get("/api/v2/locations/search", params={"q": q, "mode": "pre_merger"})
            assert r.status_code == 200 and r.json()["total"] >= 1
            assert r.json()["results"][0]["mapping_note"]

        for q in ("ho chi minh", "hoang sa", "truong sa", "sai gon"):
            r = client.get("/api/v2/locations/search", params={"q": q, "mode": "post_merger"})
            assert r.status_code == 200 and r.json()["total"] >= 1

        # 3. Map snapshot (5 metrics, date_offset=0..6, hover fields, wards when province_id passed)
        for metric in ("pop_prob", "precipitation_sum", "temperature_2m_max", "us_aqi_max", "wind_speed_10m_max"):
            rm = client.get(
                "/api/v2/map/snapshot",
                params={"metric": metric, "model": "ecmwf_ifs", "province_id": 1, "date_offset": 3},
            )
            assert rm.status_code == 200
            mj = rm.json()
            assert mj["date_offset"] == 3
            assert len(mj["available_dates"]) == 7
            assert len(mj["provinces"]) == 5
            assert mj["provinces"][0]["wind_direction_10m_dominant"] == 135
            assert mj["provinces"][0]["temperature_2m_max"] == 33.5
            assert len(mj["wards"]) == 1 and mj["wards"][0]["unit_id"] == 37

        # 4. Forecast endpoint (Yesterday + 24h today_hourly + 7d + AQI + Wind cardinal)
        for uid_check in (1, 37):
            rf = client.get(f"/api/v2/forecast/{uid_check}", params={"model": "ecmwf_ifs"})
            assert rf.status_code == 200
            fj = rf.json()
            assert fj["yesterday"] is not None
            assert len(fj["today_hourly"]) == 24
            assert fj["today_hourly"][0]["hour_of_day"] == 0 and fj["today_hourly"][0]["hour_label"] == "00:00"
            assert fj["today_hourly"][23]["hour_of_day"] == 23 and fj["today_hourly"][23]["hour_label"] == "23:00"
            assert fj["today_hourly"][15]["us_aqi"] is not None
            assert len(fj["daily_7d"]) == 7
            if uid_check == 1:
                assert fj["daily_7d"][0]["weekday_vi"] == "Hôm nay"
                assert fj["air_quality_today"]["aqi_category_vi"] == "Trung bình"
                assert fj["today_highlights"]["wind_direction_cardinal_vi"] == "Đông Nam"

        # 5. Observations (daily & 24h hourly) 1..3 units keyed by unit_id (including shared cell_id) & reject > 3
        today_vn = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        from datetime import timedelta

        s_d = (today_vn - timedelta(days=10)).strftime("%Y-%m-%d")
        e_d = today_vn.strftime("%Y-%m-%d")
        ro = client.get("/api/v2/observations", params={"unit_ids": "1,37,2", "start_date": s_d, "end_date": e_d})
        assert ro.status_code == 200
        oj = ro.json()
        assert len(oj["series"]) == 3
        assert [s["location"]["unit_id"] for s in oj["series"]] == [1, 37, 2]
        assert oj["series"][0]["summary"]["avg_aqi"] == 68.0
        assert oj["series"][0]["summary"]["max_wind_kmh"] == 16.0
        stages = {row["data_stage"] for row in oj["series"][0]["rows"] if row["data_stage"]}
        assert stages == {"archive", "nwp_estimate"}

        rh_obs = client.get("/api/v2/observations/hourly", params={"unit_ids": "1,37,2"})
        assert rh_obs.status_code == 200
        ho = rh_obs.json()
        assert len(ho["series"]) == 3
        assert [s["location"]["unit_id"] for s in ho["series"]] == [1, 37, 2]
        for s in ho["series"]:
            assert len(s["rows"]) == 24
            assert [r["hour_label"] for r in s["rows"]] == [f"{h:02d}:00" for h in range(24)]
            assert s["summary"]["hours_count"] == 24
            assert s["summary"]["avg_aqi"] is not None
            assert s["summary"]["max_aqi"] is not None

        assert client.get("/api/v2/observations", params={"unit_ids": "1,2,3,35", "start_date": s_d, "end_date": e_d}).status_code == 422
        assert client.get("/api/v2/observations/hourly", params={"unit_ids": "1,2,3,35"}).status_code == 422
        assert client.get("/api/v2/observations/hourly", params={"unit_ids": "1,abc"}).status_code == 422
        assert client.get("/api/v2/observations/hourly", params={"unit_ids": "999999"}).status_code == 404


def test_v2_has_zero_ml_or_v1_serving_imports() -> None:
    import ast

    forbidden_prefixes = (
        "mlflow",
        "xgboost",
        "lightgbm",
        "torch",
        "pytorch_lightning",
        "onnxruntime",
        "src.api",
        "src.inference",
        "src.data",
        "src.featurengineering",
        "src.models",
    )
    for py_file in (REPO_ROOT / "src" / "v2").glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module]
            else:
                continue
            for mod in mods:
                assert not any(
                    mod == bad or mod.startswith(f"{bad}.") for bad in forbidden_prefixes
                ), f"Forbidden v1/ML import {mod!r} in {py_file.name}"


def test_real_v2_local_db_smoke_if_built() -> None:
    real_db = REPO_ROOT / "data" / "v2_local" / "vn_rainfall_v2.db"
    if not real_db.exists():
        pytest.skip("data/v2_local/vn_rainfall_v2.db not built yet")
    app = create_v2_app(db_path=real_db)
    with TestClient(app) as client:
        rh = client.get("/api/v2/health")
        assert rh.status_code == 200
        assert rh.json()["admin_units_count"] == 745
        for code_q in ("hoang sa", "truong sa", "ho chi minh", "phuong sai gon"):
            res = client.get("/api/v2/locations/search", params={"q": code_q}).json()
            assert res["total"] >= 1
            uid = res["results"][0]["unit_id"]
            fc = client.get(f"/api/v2/forecast/{uid}", params={"model": "ecmwf_ifs"})
            assert fc.status_code == 200
            fcj = fc.json()
            assert len(fcj["today_hourly"]) == 24
            assert [h["hour_of_day"] for h in fcj["today_hourly"]] == list(range(24))

        rm_wind = client.get(
            "/api/v2/map/snapshot",
            params={"metric": "wind_speed_10m_max", "model": "ecmwf_ifs", "date_offset": 3},
        )
        assert rm_wind.status_code == 200
        mwj = rm_wind.json()
        assert mwj["date_offset"] == 3
        assert len(mwj["available_dates"]) == 7
        assert mwj["provinces"][0]["wind_direction_10m_dominant"] is not None

        # Verify only 6 central municipalities start with "Thành phố " & Binh Duong pre_merger notes use "Tỉnh"
        tp_provs = [p for p in mwj["provinces"] if p["name_vi"].startswith("Thành phố ")]
        assert {p["code"] for p in tp_provs} == {"01", "31", "46", "48", "79", "92"}
        bd = client.get("/api/v2/locations/search", params={"q": "Bình Dương", "mode": "pre_merger", "limit": 50}).json()
        for item in bd["results"]:
            note = item.get("mapping_note") or ""
            assert "Thành phố Bắc Ninh" not in note
            assert "Thành phố Quảng Ninh" not in note

        # Verify 3-location comparison preserving shared cell_id (TP.HCM + Phường Sài Gòn + Hà Nội)
        hcmc_uid = client.get("/api/v2/locations/search", params={"q": "ho chi minh"}).json()["results"][0]["unit_id"]
        sg_uid = client.get("/api/v2/locations/search", params={"q": "phuong sai gon"}).json()["results"][0]["unit_id"]
        hn_uid = client.get("/api/v2/locations/search", params={"q": "ha noi"}).json()["results"][0]["unit_id"]
        ids_csv = f"{hcmc_uid},{sg_uid},{hn_uid}"

        r_daily3 = client.get(
            "/api/v2/observations",
            params={"unit_ids": ids_csv, "start_date": "2026-11-01", "end_date": "2026-11-18"},
        )
        assert r_daily3.status_code == 200
        d3 = r_daily3.json()
        assert [s["location"]["unit_id"] for s in d3["series"]] == [hcmc_uid, sg_uid, hn_uid]
        assert d3["series"][0]["summary"]["avg_aqi"] is not None

        r_hourly3 = client.get("/api/v2/observations/hourly", params={"unit_ids": ids_csv})
        assert r_hourly3.status_code == 200
        h3 = r_hourly3.json()
        assert [s["location"]["unit_id"] for s in h3["series"]] == [hcmc_uid, sg_uid, hn_uid]
        for s in h3["series"]:
            assert len(s["rows"]) == 24
            assert s["summary"]["avg_aqi"] is not None

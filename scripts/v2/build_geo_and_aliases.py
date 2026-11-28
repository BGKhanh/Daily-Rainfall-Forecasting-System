"""WP-1: Build compressed v2 TopoJSON maps, 745 admin_units manifest, legacy location_aliases, and 5-model unit_grid_map."""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
PYDEPS_DIR = REPO_ROOT / "scratch" / "open_meteo_inspect" / "_pydeps"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if PYDEPS_DIR.exists() and str(PYDEPS_DIR) not in sys.path:
    sys.path.insert(0, str(PYDEPS_DIR))

from shapely import STRtree, box  # noqa: E402
from shapely.geometry import mapping, shape  # noqa: E402
from shapely.ops import unary_union  # noqa: E402
from shapely.validation import make_valid  # noqa: E402
import topojson as tp  # noqa: E402

from src.config.constants import Config  # noqa: E402
from src.v2.db_schema import normalize_vi_search  # noqa: E402

LOCAL_OM = "http://127.0.0.1:8080"
ADM3_DIR = REPO_ROOT / "scratch" / "open_meteo_inspect" / "raw_adm3"
UNITS_JSON = ADM3_DIR / "full_json_generated_data_vn_units.json"
WARDS_ZIP = ADM3_DIR / "vn_provinces_wards_geojson.zip"
VN63_GEOJSON = REPO_ROOT / "frontend" / "public" / "map" / "vietnam_63_provinces.geojson"
NE_COUNTRIES = REPO_ROOT / "scratch" / "v2_build" / "natural_earth" / "ne_10m_admin_0_countries.geojson"
GADM_VNM3_ZIP = REPO_ROOT / "scratch" / "v2_build" / "gadm41_VNM_3.json.zip"

OUT_MAP_DIR = REPO_ROOT / "frontend" / "public" / "map_v2"
OUT_V2_BUILD = REPO_ROOT / "scratch" / "v2_build"

HOANG_SA_COORDS = (16.5333, 111.6000)
TRUONG_SA_COORDS = (8.6439, 111.9197)
CENTRAL_CITY_CODES = {"01", "31", "46", "48", "79", "92"}


def normalize_province_name_vi(code: str, raw_name: str) -> str:
    """Ensure only the 6 central-government municipalities carry the 'Thành phố ' prefix."""
    cleaned = str(raw_name).strip()
    if str(code).zfill(2) not in CENTRAL_CITY_CODES and cleaned.startswith("Thành phố "):
        return "Tỉnh " + cleaned[len("Thành phố ") :]
    return cleaned

NEIGHBOR_VI_NAMES = {
    "CHN": "Trung Quốc",
    "LAO": "Lào",
    "KHM": "Campuchia",
    "THA": "Thái Lan",
    "MMR": "Myanmar",
    "PHL": "Philippines",
    "MYS": "Malaysia",
    "TWN": "Đài Loan",
    "IDN": "Indonesia",
    "BRN": "Brunei",
}


def _extract_geom(geojson_obj: Dict[str, Any]):
    gtype = geojson_obj.get("type")
    if gtype == "FeatureCollection":
        geoms = []
        for feat in geojson_obj.get("features", []):
            g = feat.get("geometry")
            if g:
                sg = shape(g)
                if not sg.is_valid:
                    sg = make_valid(sg)
                geoms.append(sg)
        if not geoms:
            return None
        u = unary_union(geoms) if len(geoms) > 1 else geoms[0]
        return u if u.is_valid else make_valid(u)
    if gtype == "Feature":
        sg = shape(geojson_obj["geometry"])
        return sg if sg.is_valid else make_valid(sg)
    sg = shape(geojson_obj)
    return sg if sg.is_valid else make_valid(sg)


def _split_gadm_name(raw: str) -> str:
    """Insert missing spaces in GADM CamelCase Vietnamese names (e.g. 'AnPhú' -> 'An Phú', 'Quận1' -> 'Quận 1')."""
    s = (raw or "").strip()
    if not s or s == "NA":
        return ""
    out: List[str] = []
    for ch in s:
        if out:
            prev = out[-1]
            if (prev.isalpha() and prev.islower() and (ch.isupper() or ch.isdigit())) or (
                prev.isdigit() and ch.isalpha()
            ):
                out.append(" ")
        out.append(ch)
    cleaned = "".join(out).replace("-", " - ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _chunks(seq: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def _write_topojson(
    features: List[Dict[str, Any]],
    out_path: Path,
    object_name: str,
    simplify_tol: float,
    quantize: float = 1e4,
) -> int:
    fc = {"type": "FeatureCollection", "features": features}
    topo = tp.Topology(
        fc,
        topology=True,
        toposimplify=simplify_tol,
        prequantize=quantize,
        prevent_oversimplify=True,
        object_name=object_name,
    )
    txt = json.dumps(topo.to_dict(), ensure_ascii=False, separators=(",", ":"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(txt, encoding="utf-8")
    return out_path.stat().st_size


def _query_elevations(session: requests.Session, units: List[Dict[str, Any]]) -> None:
    for batch in _chunks(units, 90):
        r = session.get(
            f"{LOCAL_OM}/v1/elevation",
            params={
                "latitude": ",".join(f"{u['lat']:.6f}" for u in batch),
                "longitude": ",".join(f"{u['lon']:.6f}" for u in batch),
            },
            timeout=60,
        )
        r.raise_for_status()
        elevs = r.json().get("elevation", [])
        for u, ev in zip(batch, elevs):
            u["elevation_m"] = float(ev) if ev is not None else None


def _probe_model_grids(session: requests.Session, units: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Probe model_grid_cells & unit_grid_map for all 745 admin_units on 2026-11-15."""
    grid_cells: List[Dict[str, Any]] = []
    cell_key_to_id: Dict[Tuple[str, float, float, str], int] = {}
    unit_grid_map: List[Dict[str, Any]] = []
    counts_by_model: Dict[str, int] = {}

    def _register_cell(unit_id: int, model_id: str, glat: float, glon: float, cell_sel: str) -> None:
        glat_r = round(float(glat), 5)
        glon_r = round(float(glon), 5)
        key = (model_id, glat_r, glon_r, cell_sel)
        if key not in cell_key_to_id:
            cid = len(grid_cells) + 1
            cell_key_to_id[key] = cid
            grid_cells.append(
                {
                    "cell_id": cid,
                    "model_id": model_id,
                    "grid_lat": glat_r,
                    "grid_lon": glon_r,
                    "cell_selection": cell_sel,
                }
            )
        else:
            cid = cell_key_to_id[key]
        unit_grid_map.append({"unit_id": unit_id, "model_id": model_id, "cell_id": cid})

    # 1..4: ERA5_SEAMLESS, ECMWF_IFS, GFS_SEAMLESS, ECMWF_IFS025 via local Open-Meteo
    api_models = [
        ("era5_seamless", "/v1/archive", {"start_date": "2026-11-15", "end_date": "2026-11-15", "daily": "precipitation_sum"}),
        ("ecmwf_ifs", "/v1/forecast", {"forecast_days": 1, "daily": "precipitation_sum"}),
        ("gfs_seamless", "/v1/forecast", {"forecast_days": 1, "daily": "precipitation_sum"}),
        ("ecmwf_ifs025", "/v1/ensemble", {"forecast_days": 1, "daily": "precipitation_sum"}),
    ]
    land_units = [u for u in units if u["cell_selection"] == "land"]
    sea_units = [u for u in units if u["cell_selection"] == "sea"]

    for model_id, ep, extra_params in api_models:
        for cs, grp in (("land", land_units), ("sea", sea_units)):
            for batch in _chunks(grp, 50):
                params = {
                    "latitude": ",".join(f"{u['lat']:.6f}" for u in batch),
                    "longitude": ",".join(f"{u['lon']:.6f}" for u in batch),
                    "models": model_id,
                    "cell_selection": cs,
                    "timezone": "Asia/Ho_Chi_Minh",
                    **extra_params,
                }
                r = session.get(f"{LOCAL_OM}{ep}", params=params, timeout=120)
                r.raise_for_status()
                payload = r.json()
                items = payload if isinstance(payload, list) else [payload]
                for u, it in zip(batch, items):
                    _register_cell(u["unit_id"], model_id, it["latitude"], it["longitude"], cs)
        counts_by_model[model_id] = sum(1 for c in grid_cells if c["model_id"] == model_id)
        print(f"GRID PROBE {model_id}: {len(units)} -> {counts_by_model[model_id]} unique cells", flush=True)

    # 5: CAMS_GLOBAL physical 0.4 deg grid deduplication (verified in Inspection WP-2/WP-3)
    # Use centroid 0.4-degree bin center so all units in the same 0.4 deg cell share exact cell_id & API coord
    for u in units:
        c_lat = round(round(u["lat"] / 0.4) * 0.4, 2)
        c_lon = round(round(u["lon"] / 0.4) * 0.4, 2)
        _register_cell(u["unit_id"], "cams_global", c_lat, c_lon, u["cell_selection"])
    counts_by_model["cams_global"] = sum(1 for c in grid_cells if c["model_id"] == "cams_global")
    print(f"GRID PROBE cams_global (0.4 deg physical): {len(units)} -> {counts_by_model['cams_global']} unique cells", flush=True)

    return {
        "counts_by_model": counts_by_model,
        "model_grid_cells": grid_cells,
        "unit_grid_map": unit_grid_map,
    }


def _build_aliases(
    provinces_data: List[Dict[str, Any]],
    wards_data: List[Dict[str, Any]],
    prov_geoms: Dict[int, Any],
    ward_geoms: Dict[int, Any],
) -> List[Dict[str, Any]]:
    """Build complete pre-merger 2025 -> post-merger location_aliases from official & spatial GADM boundaries."""
    aliases: List[Dict[str, Any]] = []
    seen_alias = set()

    def _add_alias(legacy_name_vi: str, legacy_level: str, target_unit_id: int, note: str) -> None:
        norm = normalize_vi_search(legacy_name_vi)
        if not norm:
            return
        dedup_key = (norm, legacy_level, target_unit_id)
        if dedup_key in seen_alias:
            return
        seen_alias.add(dedup_key)
        aliases.append(
            {
                "alias_id": len(aliases) + 1,
                "legacy_name_vi": legacy_name_vi,
                "legacy_name_norm": norm,
                "legacy_level": legacy_level,
                "target_unit_id": target_unit_id,
                "mapping_note": note,
            }
        )

    prov_by_uid = {p["unit_id"]: p for p in provinces_data}
    ward_by_uid = {w["unit_id"]: w for w in wards_data}

    prov_ids = sorted(prov_geoms.keys())
    prov_tree = STRtree([prov_geoms[uid] for uid in prov_ids])
    ward_ids = sorted(ward_geoms.keys())
    ward_tree = STRtree([ward_geoms[uid] for uid in ward_ids])

    def _match_province_by_geom(geom: Any) -> int:
        cands = prov_tree.query(geom)
        best_uid = None
        best_area = -1.0
        for idx in cands:
            uid = prov_ids[int(idx)]
            area = prov_geoms[uid].intersection(geom).area
            if area > best_area:
                best_area = area
                best_uid = uid
        if best_uid is not None and best_area > 0:
            return best_uid
        pt = geom.representative_point()
        nearest_idx = int(prov_tree.nearest(pt))
        return prov_ids[nearest_idx]

    # 1. All 63 pre-merger provinces + islands from vietnam_63_provinces.geojson & Config.province_coordinates
    vn63 = json.loads(VN63_GEOJSON.read_text(encoding="utf-8"))
    island_uid_by_loc = {"HOANG_SA": 35, "TRUONG_SA": 36}
    # Canonical Vietnamese pre-merger names mapped by normalized ascii name
    skip_cfg = {"Huế", "Quần đảo Hoàng Sa", "Quần đảo Trường Sa"}
    cfg_by_norm = {
        normalize_vi_search(k.replace("TP. ", "")): (k, lat, lon)
        for k, (lat, lon) in Config.province_coordinates.items()
        if k not in skip_cfg
    }
    cfg_by_norm["thua thien hue"] = ("Thừa Thiên Huế", *Config.province_coordinates["Thừa Thiên Huế"])
    cfg_by_norm["tp ho chi minh"] = ("TP. Hồ Chí Minh", *Config.province_coordinates["TP. Hồ Chí Minh"])

    for feat in vn63["features"]:
        props = feat["properties"]
        loc_id = props.get("location_id", "")
        disp = props.get("display_name", "")
        if loc_id in island_uid_by_loc:
            target_uid = island_uid_by_loc[loc_id]
            vi_name = "Quần đảo Hoàng Sa" if loc_id == "HOANG_SA" else "Quần đảo Trường Sa"
            short_name = "Hoàng Sa" if loc_id == "HOANG_SA" else "Trường Sa"
            _add_alias(vi_name, "province", target_uid, f"Đơn vị biển đảo — giữ nguyên {vi_name}")
            _add_alias(short_name, "province", target_uid, f"Đơn vị biển đảo — giữ nguyên {vi_name}")
            continue

        geom = _extract_geom(feat)
        target_uid = _match_province_by_geom(geom)
        target_prov = prov_by_uid[target_uid]
        norm_disp = normalize_vi_search(disp)
        matched_cfg = cfg_by_norm.get(norm_disp)
        if matched_cfg is None:
            # Fallback via point-in-polygon using centroid from vn63
            vi_name = disp
        else:
            vi_name = matched_cfg[0]

        same_name = normalize_vi_search(vi_name.replace("TP. ", "")) in normalize_vi_search(target_prov["name_vi"])
        note = (
            f"Giữ nguyên địa giới tỉnh/TP sau sáp nhập 2025 ({target_prov['name_vi']})"
            if same_name
            else f"Tỉnh/TP trước sáp nhập 2025 ({vi_name}) → sáp nhập vào {target_prov['name_vi']}"
        )
        _add_alias(vi_name, "province", target_uid, note)
        if vi_name.startswith("TP. "):
            _add_alias(vi_name.replace("TP. ", ""), "province", target_uid, note)
        if vi_name == "Thừa Thiên Huế":
            _add_alias("Huế", "province", target_uid, f"Tên cũ {vi_name} → nay là {target_prov['name_vi']}")

    # 2. All pre-merger GADM v4.1 Districts (level=2) and Wards/Communes (level=3)
    with zipfile.ZipFile(GADM_VNM3_ZIP) as zf:
        gadm_fc = json.loads(zf.read(zf.namelist()[0]).decode("utf-8"))

    district_groups: Dict[Tuple[str, str], List[Any]] = {}
    for feat in gadm_fc["features"]:
        props = feat["properties"]
        old_p = _split_gadm_name(props.get("NAME_1", ""))
        old_d = _split_gadm_name(props.get("NAME_2", ""))
        old_w = _split_gadm_name(props.get("NAME_3", ""))
        old_type = _split_gadm_name(props.get("TYPE_3", ""))
        if not old_w or not old_p:
            continue

        geom = _extract_geom(feat)
        if geom is None or geom.is_empty or geom.area <= 0:
            continue

        district_groups.setdefault((old_p, old_d), []).append(geom)

        parent_p_uid = _match_province_by_geom(geom)
        parent_p_name = prov_by_uid[parent_p_uid]["name_vi"]

        # Check overlap with 709 post-merger urban wards
        matched_wards: List[Tuple[int, float]] = []
        for idx in ward_tree.query(geom):
            w_uid = ward_ids[int(idx)]
            w_geom = ward_geoms[w_uid]
            inter_area = geom.intersection(w_geom).area
            if inter_area <= 0:
                continue
            old_ratio = inter_area / geom.area
            new_ratio = inter_area / max(w_geom.area, 1e-12)
            if old_ratio >= 0.15 or new_ratio >= 0.20:
                matched_wards.append((w_uid, inter_area))

        matched_wards.sort(key=lambda item: -item[1])
        legacy_w_full = f"{old_type} {old_w}, {old_d}, {old_p}".strip() if old_type else f"{old_w}, {old_d}, {old_p}"

        if matched_wards:
            multi = len(matched_wards) > 1
            for w_uid, _ in matched_wards[:4]:
                w_row = ward_by_uid[w_uid]
                p_row = prov_by_uid[w_row["parent_province_id"]]
                note = (
                    f"{legacy_w_full} (cũ) tách/điều chỉnh về {w_row['name_vi']} ({p_row['name_vi']})"
                    if multi
                    else f"{legacy_w_full} (cũ) → {w_row['name_vi']} ({p_row['name_vi']})"
                )
                _add_alias(legacy_w_full, "ward", w_uid, note)
                _add_alias(f"{old_w}, {old_p}", "ward", w_uid, note)
        else:
            note = f"Thuộc khu vực xã ngoài phạm vi 709 phường đô thị ({legacy_w_full}) — hiển thị theo tỉnh chủ quản {parent_p_name}"
            _add_alias(legacy_w_full, "ward", parent_p_uid, note)

    # Register all pre-merger districts cleanly -> parent new province (plus representative central urban ward note)
    for (old_p, old_d), geoms in sorted(district_groups.items()):
        if not old_d:
            continue
        d_geom = unary_union(geoms)
        target_p_uid = _match_province_by_geom(d_geom)
        target_p_name = prov_by_uid[target_p_uid]["name_vi"]
        d_label = f"{old_d}, {old_p}"
        note = f"Đơn vị cấp huyện trước sáp nhập 2025 ({d_label}) — hiển thị theo {target_p_name}"
        _add_alias(old_d, "district", target_p_uid, note)
        _add_alias(d_label, "district", target_p_uid, note)

    return aliases


def main() -> None:
    OUT_MAP_DIR.mkdir(parents=True, exist_ok=True)
    OUT_V2_BUILD.mkdir(parents=True, exist_ok=True)

    units_json = json.loads(UNITS_JSON.read_text(encoding="utf-8"))
    admin_units: List[Dict[str, Any]] = []
    prov_geoms: Dict[int, Any] = {}
    ward_geoms: Dict[int, Any] = {}

    prov_features_topo: List[Dict[str, Any]] = []
    ward_features_topo: List[Dict[str, Any]] = []
    prov_uid_by_code: Dict[str, int] = {}

    with zipfile.ZipFile(WARDS_ZIP) as zf:
        namelist = zf.namelist()
        prov_file_by_code: Dict[str, str] = {}
        ward_file_by_code: Dict[str, str] = {}
        for name in namelist:
            if not name.endswith(".geojson"):
                continue
            fname = Path(name).stem
            if "/wards/" in name:
                ward_file_by_code[fname.split("_", 1)[0].zfill(5)] = name
            else:
                prov_file_by_code[fname.split("_", 1)[0].zfill(2)] = name

        # 1..34: Merged 34 provinces sorted by Code
        for prov in sorted(units_json, key=lambda x: str(x["Code"]).zfill(2)):
            code = str(prov["Code"]).zfill(2)
            uid = len(admin_units) + 1
            prov_uid_by_code[code] = uid
            obj = json.loads(zf.read(prov_file_by_code[code]).decode("utf-8"))
            geom = _extract_geom(obj)
            pt = geom.representative_point()
            prov_geoms[uid] = geom
            name_vi = normalize_province_name_vi(code, str(prov["FullName"]))
            admin_units.append(
                {
                    "unit_id": uid,
                    "code": code,
                    "name_vi": name_vi,
                    "name_search_norm": normalize_vi_search(name_vi),
                    "unit_type": "province",
                    "parent_province_id": None,
                    "lat": round(float(pt.y), 6),
                    "lon": round(float(pt.x), 6),
                    "elevation_m": None,
                    "cell_selection": "land",
                    "is_active": 1,
                }
            )
            prov_features_topo.append(
                {
                    "type": "Feature",
                    "properties": {
                        "unit_id": uid,
                        "code": code,
                        "name_vi": name_vi,
                        "unit_type": "province",
                        "is_island": 0,
                    },
                    "geometry": mapping(geom),
                }
            )

        # 35..36: Hoang Sa & Truong Sa from vietnam_63_provinces.geojson
        vn63 = json.loads(VN63_GEOJSON.read_text(encoding="utf-8"))
        island_specs = [
            ("HOANG_SA", "Quần đảo Hoàng Sa", HOANG_SA_COORDS[0], HOANG_SA_COORDS[1]),
            ("TRUONG_SA", "Quần đảo Trường Sa", TRUONG_SA_COORDS[0], TRUONG_SA_COORDS[1]),
        ]
        for code, name_vi, ilat, ilon in island_specs:
            uid = len(admin_units) + 1
            feat = next(f for f in vn63["features"] if f["properties"].get("location_id") == code)
            geom = _extract_geom(feat)
            admin_units.append(
                {
                    "unit_id": uid,
                    "code": code,
                    "name_vi": name_vi,
                    "name_search_norm": normalize_vi_search(name_vi),
                    "unit_type": "island",
                    "parent_province_id": None,
                    "lat": ilat,
                    "lon": ilon,
                    "elevation_m": None,
                    "cell_selection": "sea",
                    "is_active": 1,
                }
            )
            prov_features_topo.append(
                {
                    "type": "Feature",
                    "properties": {
                        "unit_id": uid,
                        "code": code,
                        "name_vi": name_vi,
                        "unit_type": "island",
                        "is_island": 1,
                    },
                    "geometry": mapping(geom),
                }
            )

        # 37..745: 709 Urban Wards ('Phường')
        urban_wards = []
        for prov in units_json:
            p_code = str(prov["Code"]).zfill(2)
            for w in prov.get("Wards", []):
                if "phường" in str(w.get("AdministrativeUnitShortName", "")).lower():
                    urban_wards.append((p_code, normalize_province_name_vi(p_code, str(prov["FullName"])), w))

        urban_wards.sort(key=lambda item: (item[0], str(item[2]["Code"]).zfill(5)))
        assert len(urban_wards) == 709, f"Expected 709 urban wards, found {len(urban_wards)}"

        for p_code, p_name_vi, w in urban_wards:
            w_code = str(w["Code"]).zfill(5)
            uid = len(admin_units) + 1
            p_uid = prov_uid_by_code[p_code]
            obj = json.loads(zf.read(ward_file_by_code[w_code]).decode("utf-8"))
            geom = _extract_geom(obj)
            pt = geom.representative_point()
            ward_geoms[uid] = geom
            name_vi = str(w["FullName"])
            admin_units.append(
                {
                    "unit_id": uid,
                    "code": w_code,
                    "name_vi": name_vi,
                    "name_search_norm": normalize_vi_search(f"{name_vi} {p_name_vi}"),
                    "unit_type": "ward",
                    "parent_province_id": p_uid,
                    "lat": round(float(pt.y), 6),
                    "lon": round(float(pt.x), 6),
                    "elevation_m": None,
                    "cell_selection": "land",
                    "is_active": 1,
                }
            )
            ward_features_topo.append(
                {
                    "type": "Feature",
                    "properties": {
                        "unit_id": uid,
                        "code": w_code,
                        "name_vi": name_vi,
                        "parent_province_id": p_uid,
                        "province_name_vi": p_name_vi,
                    },
                    "geometry": mapping(geom),
                }
            )

    assert len(admin_units) == 745, f"Expected 745 units, got {len(admin_units)}"

    # Natural Earth neighbors clipped cleanly to [99..120, 6..26]
    clip_box = box(99.0, 6.0, 120.0, 26.0)
    ne_raw = json.loads(NE_COUNTRIES.read_text(encoding="utf-8"))
    neighbor_features: List[Dict[str, Any]] = []
    for feat in ne_raw["features"]:
        adm3 = feat["properties"].get("ADM0_A3") or feat["properties"].get("ISO_A3") or ""
        if adm3 in ("VNM", "PGA", "SCR"):
            continue
        sg = shape(feat["geometry"])
        if not sg.is_valid:
            sg = make_valid(sg)
        if not sg.intersects(clip_box):
            continue
        clipped = sg.intersection(clip_box)
        if clipped.is_empty:
            continue
        neighbor_features.append(
            {
                "type": "Feature",
                "properties": {
                    "country_code": adm3,
                    "name_en": feat["properties"].get("NAME", adm3),
                    "name_vi": NEIGHBOR_VI_NAMES.get(adm3, feat["properties"].get("NAME", adm3)),
                    "is_focus_neighbor": 1 if adm3 in ("KHM", "LAO", "CHN") else 0,
                },
                "geometry": mapping(clipped),
            }
        )

    # Export 3 compressed TopoJSON maps
    prov_bytes = _write_topojson(
        prov_features_topo,
        OUT_MAP_DIR / "vn_provinces_34_and_islands.topojson",
        object_name="provinces",
        simplify_tol=0.004,
        quantize=1e4,
    )
    ward_bytes = _write_topojson(
        ward_features_topo,
        OUT_MAP_DIR / "vn_urban_wards_709.topojson",
        object_name="wards",
        simplify_tol=0.0012,
        quantize=1e4,
    )
    ne_bytes = _write_topojson(
        neighbor_features,
        OUT_MAP_DIR / "sea_neighbors_context.topojson",
        object_name="neighbors",
        simplify_tol=0.01,
        quantize=1e4,
    )
    print(
        f"TOPOJSON SIZES: provinces={prov_bytes/1024:.1f}KB, wards={ward_bytes/1024:.1f}KB, neighbors={ne_bytes/1024:.1f}KB",
        flush=True,
    )

    session = requests.Session()
    _query_elevations(session, admin_units)
    grid_info = _probe_model_grids(session, admin_units)

    provs_only = [u for u in admin_units if u["unit_type"] in ("province", "island")]
    wards_only = [u for u in admin_units if u["unit_type"] == "ward"]
    location_aliases = _build_aliases(provs_only, wards_only, prov_geoms, ward_geoms)
    print(
        f"ALIASES GENERATED: total={len(location_aliases)} ("
        f"province={sum(1 for a in location_aliases if a['legacy_level']=='province')}, "
        f"district={sum(1 for a in location_aliases if a['legacy_level']=='district')}, "
        f"ward={sum(1 for a in location_aliases if a['legacy_level']=='ward')})",
        flush=True,
    )

    # Build lightweight static search index for fast frontend/test verification
    search_index = {
        "units_count": len(admin_units),
        "aliases_count": len(location_aliases),
        "admin_units": [
            {
                "unit_id": u["unit_id"],
                "code": u["code"],
                "name_vi": u["name_vi"],
                "name_search_norm": u["name_search_norm"],
                "unit_type": u["unit_type"],
                "parent_province_id": u["parent_province_id"],
                "lat": u["lat"],
                "lon": u["lon"],
                "is_island": 1 if u["unit_type"] == "island" else 0,
            }
            for u in admin_units
        ],
    }
    (OUT_MAP_DIR / "locations_search_index.json").write_text(
        json.dumps(search_index, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )

    manifest = {
        "admin_units": admin_units,
        "location_aliases": location_aliases,
        "model_grid_cells": grid_info["model_grid_cells"],
        "unit_grid_map": grid_info["unit_grid_map"],
        "grid_counts_by_model": grid_info["counts_by_model"],
        "topojson_sizes_bytes": {
            "vn_provinces_34_and_islands.topojson": prov_bytes,
            "vn_urban_wards_709.topojson": ward_bytes,
            "sea_neighbors_context.topojson": ne_bytes,
            "locations_search_index.json": (OUT_MAP_DIR / "locations_search_index.json").stat().st_size,
        },
    }
    (OUT_V2_BUILD / "geo_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("WP-1 BUILD COMPLETED cleanly!", flush=True)


if __name__ == "__main__":
    main()

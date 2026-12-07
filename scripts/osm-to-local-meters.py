#!/usr/bin/env python3
"""
通用 OSM Overpass JSON -> 局部米制坐标转换与楼高覆盖率审计脚本

功能：
1. 将 WGS84 (lat, lon) 按局部切平面转换为米制坐标：
   - 默认 Three.js 右手坐标系：X 向东、Y 向上、Z 向南（传 --z-north 可切为 Blender 常见 X 向东、Y 向北、Z 向上）
2. 解析建筑 height / min_height / building:levels（兼容 m / ft 单位），缺失时按用途给出明确标记的估算高度
3. 输出可直接供白模/网页读取的精简 JSON，并在终端打印实有高度 vs 估算高度覆盖率统计，便于填入验收与来源表

用法：
  python scripts/osm-to-local-meters.py --input raw/overpass.json --output data/city-local.json --origin-lat 22.517 --origin-lon 113.943
"""

import argparse
import json
import math
import re
from pathlib import Path

EARTH_R = 6378137.0

LEVEL_HEIGHT_BY_USE = {
    "commercial": 4.2,
    "office": 4.2,
    "retail": 4.5,
    "industrial": 5.0,
    "public": 4.5,
    "civic": 4.5,
    "school": 3.8,
    "hospital": 4.0,
    "residential": 3.0,
    "apartments": 3.0,
    "house": 3.2,
}

DEFAULT_HEIGHT_BY_USE = {
    "commercial": 24.0,
    "office": 28.0,
    "retail": 12.0,
    "industrial": 10.0,
    "public": 16.0,
    "civic": 18.0,
    "residential": 18.0,
    "apartments": 24.0,
    "house": 7.0,
}


def parse_meters(raw):
    if raw is None:
        return None
    s = str(raw).strip().lower().replace(",", ".")
    m = re.match(r"^([+-]?\d+(?:\.\d+)?)\s*(m|meter|meters|ft|feet|')?$", s)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2) or "m"
    if unit in ("ft", "feet", "'"):
        val *= 0.3048
    return round(val, 2) if val > 0 else None


def parse_levels(raw):
    if raw is None:
        return None
    m = re.match(r"^\s*(\d+(?:\.\d+)?)", str(raw))
    if not m:
        return None
    v = float(m.group(1))
    return v if v > 0 else None


def resolve_height(tags):
    btype = str(tags.get("building", "yes")).strip().lower()
    h = parse_meters(tags.get("height"))
    if h is not None:
        return h, "real_height"
    lv = parse_levels(tags.get("building:levels"))
    if lv is not None:
        floor_h = LEVEL_HEIGHT_BY_USE.get(btype, 3.3)
        return round(lv * floor_h, 2), "from_levels"
    return DEFAULT_HEIGHT_BY_USE.get(btype, 15.0), "estimated_default"


def main():
    ap = argparse.ArgumentParser(description="Convert OSM Overpass JSON to local metric JSON with height audit.")
    ap.add_argument("--input", required=True, help="Overpass JSON file path")
    ap.add_argument("--output", required=True, help="Output local metric JSON path")
    ap.add_argument("--origin-lat", type=float, default=None, help="Origin latitude (WGS84); defaults to data center")
    ap.add_argument("--origin-lon", type=float, default=None, help="Origin longitude (WGS84); defaults to data center")
    ap.add_argument("--z-north", action="store_true", help="Output (x=East, y=North) for Blender instead of Three.js (x=East, z=South)")
    args = ap.parse_args()

    raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
    elements = raw.get("elements", [])

    nodes = {}
    for el in elements:
        if el.get("type") == "node" and "lat" in el and "lon" in el:
            nodes[el["id"]] = (float(el["lat"]), float(el["lon"]))

    if not nodes:
        raise SystemExit("输入 Overpass JSON 中未找到任何 node 坐标，请确认查询包含 out body; >; out skel qt;")

    if args.origin_lat is None or args.origin_lon is None:
        lats = [p[0] for p in nodes.values()]
        lons = [p[1] for p in nodes.values()]
        lat0 = 0.5 * (min(lats) + max(lats))
        lon0 = 0.5 * (min(lons) + max(lons))
    else:
        lat0, lon0 = args.origin_lat, args.origin_lon

    cos_lat0 = math.cos(math.radians(lat0))

    def to_local(lat, lon):
        east = math.radians(lon - lon0) * EARTH_R * cos_lat0
        north = math.radians(lat - lat0) * EARTH_R
        second = north if args.z_north else -north
        return [round(east, 2), round(second, 2)]

    buildings, roads, water = [], [], []
    h_stats = {"real_height": 0, "from_levels": 0, "estimated_default": 0}
    xs, ys = [], []

    for el in elements:
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        nds = el.get("nodes") or []
        pts = [to_local(*nodes[nid]) for nid in nds if nid in nodes]
        if len(pts) < 2:
            continue
        for p in pts:
            xs.append(p[0])
            ys.append(p[1])

        if "building" in tags or "building:part" in tags:
            if len(pts) < 3:
                continue
            h, src = resolve_height(tags)
            h_stats[src] += 1
            min_h = parse_meters(tags.get("min_height")) or 0.0
            buildings.append({
                "id": f"way/{el['id']}",
                "name": tags.get("name", ""),
                "kind": tags.get("building", tags.get("building:part", "yes")),
                "height": h,
                "minHeight": min_h,
                "heightSource": src,
                "ring": pts,
            })
        elif "highway" in tags:
            roads.append({
                "id": f"way/{el['id']}",
                "name": tags.get("name", ""),
                "highway": tags["highway"],
                "bridge": tags.get("bridge") in ("yes", "viaduct"),
                "tunnel": tags.get("tunnel") in ("yes", "building_passage"),
                "layer": int(tags["layer"]) if str(tags.get("layer", "")).lstrip("-").isdigit() else 0,
                "points": pts,
            })
        elif tags.get("natural") == "water" or "waterway" in tags or "water" in tags:
            water.append({
                "id": f"way/{el['id']}",
                "name": tags.get("name", ""),
                "kind": tags.get("water", tags.get("waterway", "water")),
                "points": pts,
            })

    out_obj = {
        "coordSystem": "blender_xy_east_north" if args.z_north else "threejs_xz_east_south",
        "originWgs84": {"lat": round(lat0, 6), "lon": round(lon0, 6)},
        "boundsMeters": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)] if xs else [0, 0, 0, 0],
        "stats": {
            "buildings": len(buildings),
            "roads": len(roads),
            "water": len(water),
            "heightSources": h_stats,
        },
        "buildings": buildings,
        "roads": roads,
        "water": water,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_obj, ensure_ascii=False), encoding="utf-8")

    b_tot = max(1, len(buildings))
    print(f"[osm-to-local-meters] OK -> {out_path}")
    print(f"  Origin WGS84 : ({lat0:.6f}, {lon0:.6f}) | Coord: {out_obj['coordSystem']}")
    print(f"  Bounds (m)   : {out_obj['boundsMeters']}")
    print(f"  Buildings    : {len(buildings)} (real={h_stats['real_height']} [{h_stats['real_height']*100/b_tot:.1f}%], "
          f"levels={h_stats['from_levels']} [{h_stats['from_levels']*100/b_tot:.1f}%], "
          f"default={h_stats['estimated_default']} [{h_stats['estimated_default']*100/b_tot:.1f}%])")
    print(f"  Roads / Water: {len(roads)} / {len(water)}")


if __name__ == "__main__":
    main()

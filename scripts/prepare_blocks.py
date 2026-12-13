"""Convert preassembled building polygons to ENU whitebox records. Python 3.10+, Shapely >=2.1, GEOS >=3.10."""
import argparse
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
import shapely
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient


def number(value, metres=False):
    if value in (None, ""):
        return None
    raw = str(value).strip().lower()
    if metres:
        raw = re.sub(r"\s*(m|米)$", "", raw)
    n = float(raw)
    if not math.isfinite(n):
        raise ValueError("nonfinite value")
    return n


def positive(value, name):
    if value is None or value <= 0:
        raise ValueError("missing or invalid " + name)
    return value


def transform(origin):
    if origin is None:
        return lambda x, y: (x, y)
    lon, lat = origin
    if not (-180 <= lon <= 180 and -90 < lat < 90):
        raise ValueError("invalid WGS84 origin, expected longitude then latitude")
    a, e2, phi = 6378137., .00669437999014, math.radians(lat)
    w = math.sqrt(1-e2*math.sin(phi)**2)
    east = math.pi/180*a*math.cos(phi)/w
    north = math.pi/180*a*(1-e2)/w**3

    def project(x, y):
        if not (-180 <= x <= 180 and -90 <= y <= 90):
            raise ValueError("invalid lon/lat")
        return (x-lon)*east, (y-lat)*north

    return project


def heights(tags, rule):
    floor = number(rule.get("floor_m"))
    base = number(tags.get("ground_m"), True)
    bottom = number(tags.get("min_height"), True)
    if bottom is None:
        level = number(tags.get("building:min_level")) or 0
        bottom = level*positive(floor, "floor_m") if level else 0
    top = number(tags.get("height"), True)
    levels = number(tags.get("building:levels"))
    if top is not None:
        source = tags.get("height_source") or "height"
    elif levels is not None:
        top = levels*positive(floor, "floor_m")
        source = "levels"
    else:
        top = positive(number(rule.get("fallback_m")), "fallback_m")
        source = "estimate"
    if bottom < 0 or top <= bottom or not isinstance(source, str):
        raise ValueError("need 0 <= bottom < top and a source label")
    return dict(z=bottom, h=top, height_source=source, levels=levels, ground_m=base or 0.,
                ground_source=(tags.get("ground_source") or "input") if base is not None else "flat_test")


def footprint(raw, project):
    def points(ring):
        if not ring or ring[0][:2] != ring[-1][:2]:
            raise ValueError("unclosed ring")
        return [project(number(p[0]), number(p[1])) for p in ring]
    poly = Polygon(points(raw[0]), [points(r) for r in raw[1:]])
    if not poly.is_valid or poly.area < .01:
        raise ValueError(shapely.is_valid_reason(poly) + " or negligible area")
    poly = orient(shapely.remove_repeated_points(poly), sign=1.)
    pts, rings, tris = [], [], []
    for ring in (poly.exterior, *poly.interiors):
        start = len(pts)
        pts.extend(list(ring.coords)[:-1])
        rings.append(list(range(start, len(pts))))
    lookup = {pt:i for i,pt in enumerate(pts)}
    if len(lookup) != len(pts):
        raise ValueError("touching vertices, repair topology first")
    area = 0.
    for tri in shapely.constrained_delaunay_triangles(poly).geoms:
        area += tri.area
        tris.append([lookup[pt] for pt in list(orient(tri, sign=1.).exterior.coords)[:3]])
    if not math.isclose(area, poly.area, rel_tol=1e-7, abs_tol=1e-6):
        raise ValueError("courtyard or triangulation area mismatch")
    return dict(p=pts, r=rings, t=tris), poly


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--origin", type=float, nargs=2, metavar=("LON", "LAT"))
    group.add_argument("--local-m", action="store_true", help="input x east, y north in local metres")
    p.add_argument("--rules", type=Path, help="JSON by use type, with optional '*' default")
    args = p.parse_args()
    src = args.input.read_bytes()
    data = json.loads(src)
    if data.get("type") != "FeatureCollection":
        p.error("expected building-only FeatureCollection")
    project = transform(args.origin)
    rules = json.loads(args.rules.read_bytes()) if args.rules else {}
    results, seen, shapes = [], set(), {}
    radius = 0.
    for i, feat in enumerate(data["features"]):
        props = feat.get("properties") or {}
        raw_id = feat.get("id")
        if raw_id is None or not str(raw_id).strip():
            raw_id = props.get("source_id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, (int, float, str)):
            p.error(f"feature {i}: missing or invalid source ID")
        sid = str(raw_id).strip()
        if not sid or sid in seen:
            p.error(f"feature {i}: missing or duplicate ID {sid!r}; use a MultiPolygon or stable part IDs")
        seen.add(sid)
        try:
            g = feat["geometry"]
            if g["type"] not in ("Polygon", "MultiPolygon"):
                raise ValueError("only preassembled Polygon and MultiPolygon are supported")
            groups = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            if not groups:
                raise ValueError("empty shape")
            kind = props.get("building") or props.get("use") or "unknown"
            rule = dict(rules.get("*", {}), **rules.get(kind, {}))
            z = heights(props, rule)
            for j, group in enumerate(groups):
                geo, poly = footprint(group, project)
                radius = max(radius, max(math.hypot(*q) for q in geo["p"]))
                key = (poly.bounds, z["ground_m"]+z["z"], z["ground_m"]+z["h"])
                bucket = shapes.setdefault(key, [])
                for old_id, prior in bucket:
                    if prior.equals(poly):
                        raise ValueError(f"coincident solid with {old_id}; resolve duplicate source geometry")
                bucket.append((sid, poly))
                results.append(dict(id=sid, part=j, name=props.get("name") or "", type=kind, **z, **geo))
        except (KeyError, IndexError, ValueError, TypeError, shapely.errors.GEOSException) as err:
            p.error(f"feature {i}, {sid}: {err}")
    if not results:
        p.error("no buildings")
    if args.origin and radius > 25000:
        p.error("outside local linearization guard, use a surveyed metric projection with --local-m")
    meta = dict(axes="east,north,up metres", WGS84_origin=args.origin, source_sha256=hashlib.sha256(src).hexdigest(),
                rules=rules, objects=len(seen), parts=len(results), radius_m=round(radius,2),
                height=dict(Counter(r["height_source"] for r in results)),
                ground=dict(Counter(r["ground_source"] for r in results)))
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(dict(meta=meta, buildings=results), f, ensure_ascii=False, allow_nan=False)
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()

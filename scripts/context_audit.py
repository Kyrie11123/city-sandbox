"""Generate a human review list before extrusion. Read-only GeoJSON, no automatic correction.
Use the same building FeatureCollection as prepare_blocks.py, plus optional zone polygons in
the same coordinates. Supply only zones whose intersecting buildings deserve inspection.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from shapely.geometry import shape
from shapely.strtree import STRtree

SPECIAL = re.compile(r"(?:^|[ _-])(tent|canopy|pavilion|roof|greenhouse|grandstand|ruins|shelter|kiosk|bridge|carport|historic|shrine|temple|church|chapel|pagoda|castle|monument|heritage|memorial|gazebo|hangar|stadium|bunker|tunnel_entrance)(?:$|[ _-])|篷|帐|亭|遗址|故居|老宅|公馆|祠|纪念馆|文保|牌坊|宅院|城墙|古建|历史建筑|故宅|庙|教堂|水榭|戏台|廊桥|寺院|古塔|住宅$", re.I)
INFERRED = re.compile(r"raster|dsm|dem|lidar|pixel|cnbh|estimate|inferred|typology|ml_|predicted|插值|像元|推断|估|遥感|层数", re.I)

def parse_file(path):
    raw=path.read_bytes()
    fc=json.loads(raw.decode("utf-8-sig"))
    if fc.get("type")!="FeatureCollection" or not fc.get("features"):
        raise ValueError(f"{path.name}: expected a non-empty FeatureCollection")
    items=[]
    ids=set()
    for num,f in enumerate(fc["features"],1):
        props=f.get("properties") or {}
        key=props.get("source_id")
        if key is None:
            key=f.get("id")
        if key is None or not str(key).strip() or str(key) in ids:
            raise ValueError(f"{path.name}: missing or repeated id at feature {num}")
        ids.add(str(key))
        pg=shape(f["geometry"])
        if pg.geom_type not in ("Polygon","MultiPolygon") or not pg.is_valid or pg.is_empty or pg.area<=0:
            raise ValueError(f"{path.name}: repair geometry before review: {key}")
        items.append((str(key),props,pg))
    return items,hashlib.sha256(raw).hexdigest(),fc.get("crs")

def number(v):
    try:
        n=float(str(v).removesuffix("m").strip())
        if math.isfinite(n):return n
    except (TypeError,ValueError):
        pass
    return None

def check(a):
    blocks,sha,crs=parse_file(a.blocks)
    zones,zsha,zcrs=parse_file(a.zones) if a.zones else ([],None,None)
    if crs and zcrs and crs!=zcrs:
        raise ValueError("Align coordinates before using these layers together")
    index=STRtree([z[2] for z in zones]) if zones else None
    rx=re.compile(a.special,re.I) if a.special else None
    flags=[]
    for key,p,pg in blocks:
        tags=" ".join(str(p.get(k) or "") for k in
             ("building","building:part","kind","amenity","leisure","roof:shape","name","name:en","name:zh")).strip()
        src=str(p.get("height_source") or p.get("heightSource") or "")
        h=number(p.get("height",p.get("height_m")))
        floor=number(p.get("building:levels",p.get("levels")))
        reasons=[]
        if SPECIAL.search(tags) or rx and rx.search(tags) or any(str(p.get(k,"")).lower() not in ("","no","none","0","false") for k in ("heritage","historic")):
            reasons.append("special_use_or_heritage")
        hits=[]
        if index is not None:
            for j in sorted(index.query(pg,predicate="intersects")):
                ident,attrs,zone=zones[j]
                share=pg.intersection(zone).area/pg.area
                if share>0 and share>=a.overlap:
                    hits.append(dict(id=ident,zone=attrs.get("name",attrs.get("landuse","")),fraction=round(share,5)))
        if hits:reasons.append("inside_review_zone")
        if floor and floor>0 and h and h>0:
            base=number(p.get("min_height")) or 0
            if base==0 and not a.floor_min <= h/floor <= a.floor_max:
                reasons.append("check_height_per_storey")
        if reasons:
            flags.append(dict(id=key,name=p.get("name",""),kind=p.get("building",p.get("kind","")),
                height_m=h,height_source=src,levels=floor,uncertain_source=bool(not src or INFERRED.search(src)),
                reasons=reasons,zones=hits,decision="",reference="",change=""))
    flags.sort(key=lambda x:(not x["uncertain_source"],-len(x["reasons"]),x["id"]))
    return dict(blocks_sha256=sha,zones_sha256=zsha,total=len(blocks),selected=len(flags),
        scope="Only candidates for review. Names and intersected zones are hints, not proof. Fractions are planar. No input geometry or height was changed.",
        overlap_min=a.overlap,floor_range=[a.floor_min,a.floor_max],review=flags)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("blocks",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--zones",type=Path)
    p.add_argument("--special",help="Additional regular expression for local building names or tags")
    p.add_argument("--overlap",type=float,default=.5)
    p.add_argument("--floor-min",type=float,default=2.)
    p.add_argument("--floor-max",type=float,default=6.)
    a=p.parse_args()
    if not 0<=a.overlap<=1 or not 0<a.floor_min<a.floor_max:
        p.error("invalid overlap or storey interval")
    d=check(a)
    a.out.parent.mkdir(exist_ok=True,parents=True)
    with a.out.open("x",encoding="utf-8") as out:
        json.dump(d,out,indent=2,ensure_ascii=False)
    print("CONTEXT_REVIEW",d["selected"],"of",d["total"],"see",a.out)
if __name__=="__main__":main()

"""Create a NEW Blender metric whitebox from prepared JSON. Run in a clean background instance."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path
import math
import bpy
import bmesh


def build(rec, seq, group):
    pts = rec["p"]
    n = len(pts)
    low, high = rec["z"], rec["h"]
    if not high > low:
        raise ValueError("top <= bottom")
    center = tuple(sum(p[k] for p in pts)/n for k in (0, 1))
    verts = [(x-center[0],y-center[1],z) for z in (low,high) for x,y in pts]
    if not all(math.isfinite(q) for v in verts for q in v):
        raise ValueError("nonfinite vertex")
    faces = []
    for tri in rec["t"]:
        faces.extend([list(tri)[::-1], [i+n for i in tri]])
    for ring in rec["r"]:
        for i,j in zip(ring,ring[1:]+ring[:1]):
            faces.append((i,j,j+n,i+n))
    name = f"{seq:06d} {rec['id']} {rec.get('name','')}"
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    if mesh.validate(verbose=False):
        raise ValueError("Blender changed invalid topology")
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        if not all(e.is_manifold for e in bm.edges) or not all(v.is_manifold for v in bm.verts):
            raise ValueError("nonmanifold shell")
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        if bm.calc_volume(signed=True) <= 0:
            raise ValueError("invalid solid volume")
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    group.objects.link(obj)
    obj.location = (*center, rec.get("ground_m", 0.))
    for k, val in dict(source_id=str(rec["id"]), record=seq, part=rec.get("part",seq),
                       height_source=rec["height_source"], ground_source=rec.get("ground_source","flat_test"),
                       top_m=high, bottom_m=low, use=rec["type"], courtyards=len(rec["r"])-1).items():
        obj[k] = val
    return obj


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("records", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--reserve", type=Path, help="JSON array of IDs already covered by separate assets")
    a = p.parse_args(argv)
    if not bpy.app.background or bpy.data.filepath or a.output.exists() or a.output.suffix.lower() != ".blend":
        p.error("use factory startup, background, no input blend and a new .blend destination")
    data = json.loads(a.records.read_bytes())
    rows = data["buildings"]
    if not rows:
        p.error("no buildings")
    ids = json.loads(a.reserve.read_bytes()) if a.reserve else []
    if not isinstance(ids,list) or any(not isinstance(i,str) for i in ids):
        p.error("reserve must be an array of ID strings")
    ids = set(ids)
    missing = ids.difference(str(b["id"]) for b in rows)
    if missing:
        p.error("reserve contains unknown IDs: "+str(sorted(missing)[:10]))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    prefs = bpy.context.preferences.filepaths
    if hasattr(prefs, "file_preview_type"):
        prefs.file_preview_type = "NONE"
    scene = bpy.context.scene
    scene.name = "01 · 米制建筑白模"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    scene["axis"] = "X east / Y north / Z up"
    scene["source_meta"] = json.dumps(data.get("meta",{}), ensure_ascii=False)
    layer = bpy.data.collections.new("建筑白模")
    scene.collection.children.link(layer)
    counts = Counter()
    for seq, rec in enumerate(rows):
        if str(rec["id"]) in ids:
            continue
        try:
            obj = build(rec, seq, layer)
        except Exception as exc:
            raise ValueError(f"row {seq} {rec['id']}: {exc}") from exc
        counts[obj["height_source"]] += 1
    if not counts:
        p.error("no ordinary buildings left")
    scene["reserved_source_ids"] = json.dumps(sorted(ids))
    dest = str(a.output.resolve())
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=dest, check_existing=True, compress=True):
        raise RuntimeError("save failed")
    print("WHITEBOX", len(layer.objects), dict(counts))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--")+1:])

"""Check evaluated Blender meshes in world and object space. No scene edits are saved.
Example: blender -b city.blend --python-exit-code 1 -P motion_audit.py -- --out motion.json --frames 4 8 13 19 --match 'Walker' --expect deform
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scene")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--match", default=".", help="Regular expression applied to mesh object names")
    p.add_argument("--frames", type=int, nargs="+", required=True)
    p.add_argument("--samples", type=int, default=96, help="Max vertices per object")
    p.add_argument("--limit", type=int, default=48, help="Evenly distributed name sample. Zero includes every match.")
    p.add_argument("--tolerance", type=float, default=1e-4, help="Numeric tolerance in scene units")
    p.add_argument("--min-travel", type=float, default=0.5, help="Minimum horizontal excursion from first sample in metres for --expect travel")
    p.add_argument("--expect", choices=("any", "move", "deform", "travel"), default="any",
                   help="Optional review assertion per selected object. 'move' expects a changing world matrix, 'deform' changed local points.")
    a = p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    a.frames = sorted(set(a.frames))
    if len(a.frames) < 2 or a.samples < 1 or a.limit < 0 or a.tolerance <= 0 or a.min_travel <= 0:
        p.error("Supply >=2 distinct frames, a positive vertex count and tolerance, and a nonnegative limit.")
    return a

def spread(n, limit):
    if not limit or limit >= n:
        return range(n)
    if limit == 1:
        return [0]
    return [round(i*(n-1)/(limit-1)) for i in range(limit)]

def projection(s, cam, ob):
    # Full render before crop, no occlusion test. Report camera crossings as unknown.
    if cam is None or cam.data.type not in {"PERSP", "ORTHO"} or s.render.use_border:
        return None
    pts = [world_to_camera_view(s, cam, ob.matrix_world @ Vector(p)) for p in ob.bound_box]
    if not pts or any(p.z <= cam.data.clip_start for p in pts):
        return None
    if min(p.z for p in pts) > cam.data.clip_end:
        return 0, 0
    size = []
    for i, n in enumerate((s.render.resolution_x, s.render.resolution_y)):
        extent = min(1., max(p[i] for p in pts)) - max(0., min(p[i] for p in pts))
        size.append(round(max(0., extent) * n * s.render.resolution_percentage / 100, 2))
    return tuple(size) if min(size) > 0 else (0, 0)

def main():
    a = options()
    win = bpy.context.window
    old = bpy.context.scene
    s = bpy.data.scenes[a.scene] if a.scene else old
    if s != old:
        if not win:
            raise ValueError("Cannot activate that scene in this Blender context")
        win.scene = s
    frame, sub = s.frame_current, s.frame_subframe
    try:
        if min(a.frames) < s.frame_start or max(a.frames) > s.frame_end:
            raise ValueError("Requested frames are outside the active scene range.")
        rx = re.compile(a.match, re.I)
        pool = sorted((o for o in s.objects if o.type == "MESH" and rx.search(o.name)), key=lambda o:o.name)
        if not pool:
            raise ValueError("No mesh matches the pattern. Check collection instances and object names.")
        objects = [pool[j] for j in spread(len(pool), a.limit)]
        initial = {}
        rows = {o.name:dict(name=o.name, world_shift=0., horizontal_m=0., basis_delta=0., local_delta=0.,
                            count_changed=False, max_bbox_height_px=None, bbox_at_frame=None, bbox_width_px=None,
                            hidden_samples=0, unknown_projection=0) for o in objects}
        for f in a.frames:
            s.frame_set(f)
            deps = bpy.context.evaluated_depsgraph_get()
            cam = s.camera.evaluated_get(deps) if s.camera else None
            for obj in objects:
                o = obj.evaluated_get(deps)
                row = rows[obj.name]
                if o.hide_render:
                    row["hidden_samples"] += 1
                else:
                    size = projection(s, cam, o)
                    if size is None:
                        row["unknown_projection"] += 1
                    elif row["max_bbox_height_px"] is None or size[1] > row["max_bbox_height_px"]:
                        row["max_bbox_height_px"],row["bbox_width_px"],row["bbox_at_frame"] = size[1],size[0],f
                verts = o.data.vertices
                n = len(verts)
                points = [verts[j].co.copy() for j in spread(n, a.samples)]
                mat = o.matrix_world.copy()
                if obj.name not in initial:
                    initial[obj.name] = mat,n,points
                    row["initial_vertices"] = n
                    continue
                m,k,v = initial[obj.name]
                row["world_shift"] = max(row["world_shift"], (mat.translation - m.translation).length)
                row["horizontal_m"] = max(row["horizontal_m"], (mat.translation - m.translation).xy.length * s.unit_settings.scale_length)
                row["basis_delta"] = max(row["basis_delta"], *(abs(m[i][j]-mat[i][j]) for i in range(3) for j in range(3)))
                if k != n:
                    row["count_changed"] = True
                elif n:
                    row["local_delta"] = max(row["local_delta"], max((x-y).length for x,y in zip(v,points)))
        issues = []
        for r in rows.values():
            changed = max(r["world_shift"],r["basis_delta"]) > a.tolerance
            deform = r["local_delta"] > a.tolerance
            r["state"] = ("vertex_count_changed" if r["count_changed"] else "no_vertices" if not r["initial_vertices"] else
                          "transform_and_shape" if deform and changed else "shape_only" if deform else
                          "transform_only" if changed else "unchanged")
            if (r["hidden_samples"] == len(a.frames) or not r["initial_vertices"] or
                a.expect == "move" and not changed or
                a.expect == "travel" and r["horizontal_m"] < a.min_travel or
                a.expect == "deform" and (not deform or r["count_changed"])):
                issues.append(r["name"])
            for k in ("world_shift","basis_delta","local_delta","horizontal_m"):
                r[k]=round(r[k],7)
        result = dict(scene=s.name, version=bpy.app.version_string, frames=a.frames, pattern=a.match,
                      fps=s.render.fps/s.render.fps_base, matched=len(pool), checked=len(objects),
                      max_vertices_per_mesh=a.samples, tolerance=a.tolerance, expectation=a.expect, min_travel_m=a.min_travel,
                      states=dict(Counter(r["state"] for r in rows.values())), review=issues, objects=list(rows.values()),
                      scope="Evaluated mesh samples in active view layer. Pixel estimates are clipped bounding boxes without occlusion. Transform includes scale. No shader, instance, realism, contact or visibility verdict. Vertex order changes can mimic deformation.")
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print("MOTION",a.out.name,len(pool),len(objects),result["states"],"REVIEW",len(issues),flush=True)
        if issues and a.expect != "any":
            raise RuntimeError("Requested motion evidence missing; inspect the report and rendered sequence.")
    finally:
        s.frame_set(frame,subframe=sub)
        if win and win.scene != old:
            win.scene = old
main()


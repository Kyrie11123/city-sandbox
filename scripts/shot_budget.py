"""Survey per-building screen occupancy along Blender perspective shots, without rendering or saving."""
import argparse
import json
import sys
import itertools
from pathlib import Path
import bpy
import numpy as np


def corners(row):
    xy = np.asarray(row["p"], float)
    base = row.get("ground_m", 0)
    return list(itertools.product([xy[:,0].min(),xy[:,0].max()],
                                  [xy[:,1].min(),xy[:,1].max()],
                                  [base+row["z"],base+row["h"]],[1.]))


def project(cams, points, w, h, dep, aspect):
    cam = cams.evaluated_get(dep)
    if cam.data.type != "PERSP":
        raise ValueError("expected a perspective camera")
    proj = cam.calc_matrix_camera(dep,x=w,y=h,scale_x=aspect[0],scale_y=aspect[1])
    clip = points @ np.asarray(proj @ cam.matrix_world.normalized().inverted()).T
    a = clip[...,3:4]
    visible = ~(((clip[...,:3] < -a).all(axis=1) | (clip[...,:3] > a).all(axis=1)).any(axis=1))
    spans = np.clip(clip[...,:2]/np.maximum(a, 1.e-7), -1.,1.)
    px = np.ptp(spans,axis=1)*[w*.5,h*.5]
    score = np.max(px,axis=1)
    # Near-plane crossings must be inspected even if a corner projection looks small.
    score[(a[...,0] < cam.data.clip_start).any(axis=1)] = max(w,h)
    return np.where(visible,score,0)


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("records",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--scene", required=True)
    p.add_argument("--range", type=int, nargs=2, metavar=("FIRST","LAST"))
    p.add_argument("--starts", type=int, nargs="+", help="first frame of each shot in the requested range")
    p.add_argument("--step", type=int, default=1, help="for scouting only; >1 can miss close passes")
    args = p.parse_args(argv)
    scene = bpy.data.scenes[args.scene]
    if not scene.camera or scene.render.use_border or args.output.exists():
        p.error("need a camera, no render border and a new report path")
    first, last = args.range or (scene.frame_start,scene.frame_end)
    starts = args.starts or [first]
    if (not scene.frame_start <= first <= last <= scene.frame_end or
            not first == starts[0] or starts != sorted(set(starts)) or starts[-1]>last or args.step<1):
        p.error("invalid range, shot starts or sampling step")
    data = json.loads(args.records.read_bytes())
    rows = data["buildings"]
    xyz = np.asarray([corners(r) for r in rows], dtype=np.float64)
    result = dict(scene=scene.name, method="projected AABB, no occlusion test", step=args.step, shots=[])
    with bpy.context.temp_override(scene=scene,view_layer=scene.view_layers[0]):
        for lo,after in zip(starts,starts[1:]+[last+1]):
            peak = np.zeros(len(rows))
            frame = np.full(len(rows),-1,dtype=int)
            for i in sorted(set(range(lo,after,args.step)) | {after-1}):
                scene.frame_set(i)
                dep = bpy.context.evaluated_depsgraph_get()
                r = scene.render
                scale = r.resolution_percentage/100
                wh = [round(n*scale) for n in (r.resolution_x,r.resolution_y)]
                px = project(scene.camera,xyz,*wh,dep,[r.pixel_aspect_x,r.pixel_aspect_y])
                frame[px>peak]=i
                peak = np.maximum(peak,px)
            ranked = [dict(record=int(j),id=rows[j]["id"],peak_px=round(float(peak[j]),2),
                           frame=int(frame[j])) for j in np.argsort(-peak, kind="stable") if peak[j] > 0]
            result["shots"].append(dict(start=lo,end=after-1,ranked=ranked))
            print("BUDGET",lo,after-1,len(ranked))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--")+1:])

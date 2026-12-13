"""Run in Blender background with auto-execution disabled. No edits or saves."""
import argparse
import json
import sys
from pathlib import Path
from collections import Counter

import bpy


def dependency(item):
    if getattr(item, "packed_file", None) or getattr(item, "packed_files", None):
        return "packed"
    raw = getattr(item, "filepath", "")
    if not raw:
        return "unset"
    path = Path(bpy.path.abspath(raw, library=getattr(item, "library", None)))
    return "external" if path.exists() else "missing"


def inspect_scene(scene):
    r = scene.render
    editor = scene.sequence_editor
    rows = []
    if editor:
        strips = getattr(editor, "strips_all", None)
        if strips is None:
            strips = getattr(editor, "sequences_all", ())
        for s in strips:
            if s.type in {"MOVIE", "SOUND"}:
                item = s if s.type == "MOVIE" else s.sound
                rows.append(dict(name=s.name, kind=s.type, frames=int(s.duration if hasattr(s, "duration") else s.frame_final_duration),
                                 status=dependency(item)))
    meshes = [o for o in scene.objects if o.type == "MESH"]
    return {
        "name": scene.name,
        "render_engine": r.engine,
        "frame_range": [scene.frame_start, scene.frame_end],
        "fps": r.fps / r.fps_base,
        "pixels": [round(n * r.resolution_percentage / 100) for n in (r.resolution_x, r.resolution_y)],
        "camera": scene.camera.name if scene.camera else None,
        "markers": sorted((m.frame, m.name) for m in scene.timeline_markers),
        "sequencer_enabled": bool(r.use_sequencer and rows),
        "media": rows,
        "mesh_objects": len(meshes),
        "hidden_mesh_objects": sum(o.hide_render for o in meshes),
        "whitebox_heights": dict(Counter(o.get("height_source") for o in meshes if "height_source" in o)),
        "whitebox_source_ids": len({o["source_id"] for o in meshes if "source_id" in o}),
        "whitebox_holes": sum(o.get("courtyards", 0) for o in meshes),
    }


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, help="New UTF-8 JSON report. Defaults to stdout.")
    args = p.parse_args(argv)
    if not bpy.data.filepath:
        p.error("Open a .blend before running the script")
    info = dict(
        file=Path(bpy.data.filepath).name, blender=bpy.app.version_string,
        scenes=[inspect_scene(scene) for scene in bpy.data.scenes],
        datablock_faces=sum(len(m.polygons) for m in bpy.data.meshes),
        images=[dict(name=i.name, status=dependency(i)) for i in bpy.data.images
                if (i.source in {"FILE", "MOVIE"} and i.filepath) or i.packed_file],
        libraries=[dict(name=i.name, status=dependency(i)) for i in bpy.data.libraries],
        coverage="Stored meshes before modifiers, not evaluated instances. Checks file images, libraries, movie and sound strips only.",
    )
    refs = info["images"] + info["libraries"] + [r for s in info["scenes"] for r in s["media"]]
    info["missing"] = [r["name"] for r in refs if r["status"] in {"missing", "unset"}]
    text = json.dumps(info, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        with args.out.open("x", encoding="utf-8") as out:
            out.write(text + "\n")
    else:
        print(text)
    print("SCENE_CHECK", info["file"], len(info["scenes"]), info["datablock_faces"], "missing", len(info["missing"]))
    if info["missing"]:
        raise ValueError("Resolve missing dependencies in the report")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])

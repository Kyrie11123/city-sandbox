"""Read-only PNG sequence audit. Requires Python 3.9+ and Pillow.

python frame_audit.py frames --start 1 --end 900 --width 2560 --height 1440
Optional: --version RUN_ID --manifest trusted.json
Trusted JSON: {"version":"RUN_ID","sha256":{"0001.png":"<64 hex digits>",...}}
Use an independently retained run ID and file hashes from the trusted renderer.
Bind the ID to scene, assets, cameras and render settings before rendering.
PNG validity alone does not establish origin. This tool never creates hashes
for a new manifest. Exit 0 = requested checks passed, 1 = gaps, 2 = input error.
"""
import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from PIL import Image


def ranges(numbers):
    out = []
    for n in sorted(numbers):
        if out and out[-1][1] + 1 == n:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    for name in ("start", "end", "width", "height"):
        p.add_argument("--" + name, type=int, required=True)
    p.add_argument("--digits", type=int, default=4, help="minimum zero-padded frame digits")
    p.add_argument("--prefix", default="", help="filename prefix, e.g. shot_")
    p.add_argument("--manifest", type=Path)
    p.add_argument("--version", help="expected run ID from the job, not from the inspected folder")
    a = p.parse_args()
    if not a.folder.is_dir() or not (0 <= a.start <= a.end) or min(a.width, a.height) <= 0:
        p.error("expected an existing directory, inclusive nonnegative range and positive dimensions")
    if not (1 <= a.digits <= 16) or re.search(r"[\\/:\x00]", a.prefix):
        p.error("expected 1..16 digits and a filename prefix without path components")
    if (a.manifest is None) != (a.version is None) or (a.version is not None and not a.version.strip()):
        p.error("--manifest and nonempty --version must be supplied together")
    expected = {}
    if a.manifest:
        try:
            doc = json.loads(a.manifest.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
            if doc["version"] != a.version:
                p.error("wrong manifest version, stop and check job provenance before reuse")
            expected = doc["sha256"]
            if not isinstance(expected, dict) or not all(isinstance(h, str) and
                    re.fullmatch(r"[0-9a-fA-F]{64}", h) for h in expected.values()):
                raise ValueError("expected a filename to SHA-256 object")
        except (KeyError, TypeError, ValueError, OSError) as exc:
            p.error(f"invalid manifest: {exc}")

    groups = {k: [] for k in ("missing", "bad_png", "wrong_size", "hash_mismatch", "unlisted")}
    verified = 0
    for n in range(a.start, a.end + 1):
        name = f"{a.prefix}{n:0{a.digits}d}.png"
        try:
            data = (a.folder / name).read_bytes()
            if not data.endswith(bytes.fromhex("0000000049454e44ae426082")):
                raise ValueError("incomplete PNG")
            with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
                im.verify()
            with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
                if im.size != (a.width, a.height):
                    groups["wrong_size"].append(n)
                    continue
                if getattr(im, "n_frames", 1) != 1:
                    raise ValueError("animated PNG")
                im.load()
        except FileNotFoundError:
            groups["missing"].append(n)
            continue
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            groups["bad_png"].append(n)
            continue
        if a.manifest:
            if name not in expected:
                groups["unlisted"].append(n)
            elif hashlib.sha256(data).hexdigest() != expected[name].lower():
                groups["hash_mismatch"].append(n)
            else:
                verified += 1
    retry = groups["missing"] + groups["bad_png"] + groups["wrong_size"] + groups["hash_mismatch"]
    total = a.end - a.start + 1
    print(json.dumps(dict(mode="trusted_manifest" if a.manifest else "structure_only",
        version=a.version, start=a.start, end=a.end, width=a.width, height=a.height, total=total,
        verified=verified, all_hashes_verified=verified == total, retry_ranges=ranges(retry),
        **{k: ranges(ns) for k, ns in groups.items()}), indent=2))
    return int(bool(retry or groups["unlisted"]))


if __name__ == "__main__":
    raise SystemExit(main())

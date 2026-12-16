"""Render frames from the built .blend.

    blender -b out/snow_run.blend --python scripts/render.py -- [options]

Options:
    --frames 1,300,600     specific frames (default: the whole range, skipping existing files)
    --range 1-1020         a frame range (resumable: frames already on disk are skipped)
    --scale 50             resolution percentage (default 100 = 1920x1080)
    --samples 64           max samples (adaptive)
    --out DIR              output folder (default out/frames)
"""
import os
import sys
import time

import bpy

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = {}
i = 0
while i < len(args):
    opt[args[i].lstrip("-")] = args[i + 1]
    i += 2

sc = bpy.context.scene
root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
out = os.path.abspath(opt.get("out", os.path.join(root, "out", "frames")))
os.makedirs(out, exist_ok=True)
sc.render.resolution_percentage = int(opt.get("scale", 100))
if "samples" in opt:
    sc.cycles.samples = int(opt["samples"])
if "threshold" in opt:
    sc.cycles.adaptive_threshold = float(opt["threshold"])
sc.cycles.device = "CPU"
sc.render.threads_mode = "AUTO"

if "frames" in opt:
    frames = [int(f) for f in opt["frames"].split(",")]
elif "range" in opt:
    a, b = opt["range"].split("-")
    frames = list(range(int(a), int(b) + 1))
else:
    frames = list(range(sc.frame_start, sc.frame_end + 1))

t_all = time.time()
done = 0
for f in frames:
    path = os.path.join(out, f"f_{f:04d}.png")
    if os.path.exists(path) and "frames" not in opt:
        continue
    t = time.time()
    sc.frame_set(f)
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    done += 1
    el = time.time() - t
    print(f"[render] frame {f} {el:.1f}s  ({done}/{len(frames)}, total {time.time() - t_all:.0f}s)", flush=True)

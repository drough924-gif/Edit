"""Render frames from the built .blend.

    blender -b out/snow_run.blend --python scripts/render.py -- [options]

Options:
    --frames 1,300,600     specific frames (default: the whole range, skipping existing files)
    --range 1-1020         a frame range (resumable: frames already on disk are skipped)
    --scale 50             resolution percentage (default 100 = 1920x1080)
    --samples 64           max samples (adaptive)
    --out DIR              output folder (default out/frames)
"""
import json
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
todo = [f for f in frames if "frames" in opt or not os.path.exists(os.path.join(out, f"f_{f:04d}.png"))]
status_path = os.path.join(out, "status.json")


def status(last=None, state="rendering"):
    el = time.time() - t_all
    per = el / done if done else None
    with open(status_path + ".tmp", "w") as fh:
        json.dump(dict(state=state, done=done, todo=len(todo), last_frame=last,
                       sec_per_frame=round(per, 1) if per else None,
                       eta_min=round(per * (len(todo) - done) / 60, 1) if per else None,
                       updated=time.strftime("%Y-%m-%d %H:%M:%S")), fh)
    os.replace(status_path + ".tmp", status_path)


status()
for f in frames:
    path = os.path.join(out, f"f_{f:04d}.png")
    if os.path.exists(path) and "frames" not in opt:
        continue
    t = time.time()
    sc.frame_set(f)
    tmp = os.path.join(out, f"_tmp_{f:04d}.png")
    sc.render.filepath = tmp
    bpy.ops.render.render(write_still=True)
    os.replace(tmp, path)
    done += 1
    el = time.time() - t
    print(f"[render] frame {f} {el:.1f}s  ({done}/{len(todo)}, total {time.time() - t_all:.0f}s)", flush=True)
    status(f)
status(state="finished")

"""Render frames from the built .blend.

    blender -b out/biome_run.blend --python scripts/render.py -- [options]

Options:
    --frames 1,300,600     specific frames (default: the whole range, skipping existing files)
    --range 1-1020         a frame range (resumable: frames already on disk are skipped)
    --step 2               with --range: every 2nd frame (odd frames first = a complete 30 fps cut)
    --limit 90             stop after rendering this many frames (keeps one job under a time budget)
    --scale 50             resolution percentage (default 100 = 1920x1080)
    --res 1280x720         an exact frame size (then --scale applies on top of it)
    --samples 64           max samples (adaptive)
    --out DIR              output folder (default out/frames)
    --gpu auto             render on the graphics card: auto, OPTIX, CUDA, HIP, METAL or ONEAPI
                           (falls back to the CPU when none is found)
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
if "res" in opt:                         # an exact size, e.g. 1280x720
    sc.render.resolution_x, sc.render.resolution_y = (int(v) for v in opt["res"].lower().split("x"))
if "samples" in opt:
    sc.cycles.samples = int(opt["samples"])
if "threshold" in opt:
    sc.cycles.adaptive_threshold = float(opt["threshold"])
sc.cycles.device = "CPU"
if "gpu" in opt:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    want = opt["gpu"].upper()
    order = ["OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"] if want == "AUTO" else [want]
    for kind in order:
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        devs = [d for d in prefs.devices if d.type == kind]
        if devs:
            for d in prefs.devices:
                d.use = d.type == kind
            sc.cycles.device = "GPU"
            print(f"[render] GPU ({kind}):", ", ".join(d.name for d in devs), flush=True)
            break
    else:
        print("[render] no usable GPU found: rendering on the CPU", flush=True)
sc.render.threads_mode = "AUTO"

if "frames" in opt:
    frames = [int(f) for f in opt["frames"].split(",")]
elif "range" in opt:
    a, b = opt["range"].split("-")
    frames = list(range(int(a), int(b) + 1, int(opt.get("step", 1))))
else:
    frames = list(range(sc.frame_start, sc.frame_end + 1))

t_all = time.time()
done = 0
limit = int(opt.get("limit", 10 ** 9))
for f in frames:
    path = os.path.join(out, f"f_{f:04d}.png")
    if os.path.exists(path) and "frames" not in opt:
        continue
    if done >= limit:
        break
    t = time.time()
    sc.frame_set(f)
    tmp = path[:-4] + ".part.png"           # write under a temporary name, so a killed job never
    sc.render.filepath = tmp                 # leaves a half-written frame that looks finished
    bpy.ops.render.render(write_still=True)
    os.replace(tmp, path)
    done += 1
    el = time.time() - t
    print(f"[render] frame {f} {el:.1f}s  ({done}/{len(frames)}, total {time.time() - t_all:.0f}s)", flush=True)

"""Render the thumbnail, a preview, or the hero mask from the built .blend.

    blender -b out/thumb.blend --python scripts/render.py -- --out out/preview.png --scale 25 --samples 32
    blender -b out/thumb.blend --python scripts/render.py -- --out out/final.png             # full 4K
    blender -b out/thumb.blend --python scripts/render.py -- --out out/hero_mask.png --mask  # alpha = hero

Options: --scale %  --samples N  --threshold x  --border x0,y0,x1,y1 (0..1, render a crop)
"""
import os
import sys
import time

import bpy

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt, i = {}, 0
while i < len(args):
    k = args[i].lstrip("-")
    if i + 1 < len(args) and not args[i + 1].startswith("--"):
        opt[k] = args[i + 1]
        i += 2
    else:
        opt[k] = True
        i += 1

sc = bpy.context.scene
root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
out = os.path.abspath(opt.get("out", os.path.join(root, "out", "render.png")))
os.makedirs(os.path.dirname(out), exist_ok=True)
sc.render.resolution_percentage = int(opt.get("scale", 100))
if "samples" in opt:
    sc.cycles.samples = int(opt["samples"])
if "threshold" in opt:
    sc.cycles.adaptive_threshold = float(opt["threshold"])
if "border" in opt:
    x0, y0, x1, y1 = (float(v) for v in opt["border"].split(","))
    sc.render.use_border = True
    sc.render.use_crop_to_border = True
    sc.render.border_min_x, sc.render.border_min_y = x0, 1 - y1
    sc.render.border_max_x, sc.render.border_max_y = x1, 1 - y0
sc.cycles.device = "CPU"
sc.render.threads_mode = "AUTO"

if opt.get("mask"):
    # only the hero, on a transparent film: its alpha is the mask the post step uses
    for ob in sc.objects:
        if ob.type in ("MESH", "CURVE") and ob.name != "Hero":
            ob.hide_render = True
    sc.render.film_transparent = True
    sc.cycles.samples = int(opt.get("samples", 16))
    sc.cycles.use_denoising = False
    sc.cycles.use_adaptive_sampling = False
    sc.render.use_compositing = False
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"
    sc.camera.data.dof.use_dof = sc.camera.data.dof.use_dof  # same depth of field as the beauty pass

t = time.time()
sc.render.filepath = out
bpy.ops.render.render(write_still=True)
r = sc.render
print(f"[render] {out}  {r.resolution_x * r.resolution_percentage // 100}x"
      f"{r.resolution_y * r.resolution_percentage // 100}  {sc.cycles.samples} spp  {time.time() - t:.1f}s",
      flush=True)

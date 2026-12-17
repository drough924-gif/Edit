"""Measure the built scene and key two things from what it actually looks like:

1. Fog colour: the real sky colour just above the horizon at every moment, so distant
   mountains fade into the sky instead of into a guessed colour.
2. Exposure (eye adaptation): small probe renders measure the centre-weighted log-average
   brightness, and exposure is keyed so day, sunset, dusk and night each land on a chosen
   brightness - a little darker as night falls, but never murky.

    blender -b out/biome_run.blend --python scripts/calibrate.py

Saves the .blend in place and writes out/calibration.json.
"""
import json
import math
import os
import sys
import time

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, ".."))
TMP = os.path.join(ROOT, "out", "calib")
os.makedirs(TMP, exist_ok=True)
sc = bpy.context.scene
cam = sc.camera
t0 = time.time()

# target brightness (log-average, linear) for each part of the day
# night is meant to look like night: darker and bluer, lit by the moon, never pumped back to day
# (the forests sit a little darker than the open land, so the canopy still reads as shade)
KEY_T = [0.0, 4.0, 7.0, 9.5, 12.5, 15.5, 18.5, 21.5, 24.0, 26.5, 29.0, 31.5, 34.0, 37.0, 40.0, 43.0,
         46.0, 48.8, 50.8, 53.0, 55.5, 60.0]
KEY_V = [0.26, 0.29, 0.30, 0.24, 0.22, 0.24, 0.14, 0.12, 0.22, 0.23, 0.24, 0.25, 0.30, 0.31, 0.29, 0.27,
         0.20, 0.17, 0.115, 0.08, 0.063, 0.058]
# under a canopy the haze is shaded too: the fog (sampled from the open sky) is dimmed there,
# or the distance turns milky white once the exposure lifts the shade
FOG_SCALE = [(0.0, 1.0), (8.0, 1.0), (9.5, 0.8), (12.5, 0.72), (15.5, 0.82), (17.5, 0.6), (19.0, 0.5),
             (21.5, 0.6), (23.0, 0.85), (27.0, 0.9), (29.0, 0.82), (31.5, 0.85), (33.0, 1.0), (44.0, 1.0),
             (45.5, 0.8), (47.3, 0.9), (49.0, 1.0), (60.0, 1.0)]
EV_MAX = 8.0        # the blue hour after sunset needs ~7.5 stops: it is lit by the sky alone
STEP = 0.5
# --reuse: take the probes from out/calibration.json and only re-key (no renders)
# --reuse --window 46,60: probe again only between those times, reuse the rest
REUSE = "--reuse" in sys.argv
WINDOW = None
if "--window" in sys.argv:
    WINDOW = tuple(float(v) for v in sys.argv[sys.argv.index("--window") + 1].split(","))
times = np.arange(0.0, T.DURATION + 1e-6, STEP)
frames = [int(round(t * T.FPS)) + 1 for t in times]

saved = dict(res=(sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage),
             samples=sc.cycles.samples, mblur=sc.render.use_motion_blur, dof=cam.data.dof.use_dof,
             comp=sc.render.use_compositing, denoise=sc.cycles.use_denoising,
             fmt=(sc.render.image_settings.file_format, sc.render.image_settings.color_depth,
                  sc.render.image_settings.color_mode),
             rot=tuple(cam.rotation_euler), path=sc.render.filepath, adaptive=sc.cycles.use_adaptive_sampling)
sc.render.use_motion_blur = False
cam.data.dof.use_dof = False
sc.render.use_compositing = False
sc.cycles.use_denoising = False
sc.cycles.use_adaptive_sampling = False
sc.render.image_settings.file_format = "OPEN_EXR"
sc.render.image_settings.color_depth = "32"
sc.render.image_settings.color_mode = "RGB"


def render_linear(name):
    path = os.path.join(TMP, name + ".exr")
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    px = np.array(img.pixels[:], np.float32).reshape(h, w, 4)[..., :3]
    bpy.data.images.remove(img)
    return px


if REUSE:
    with open(os.path.join(ROOT, "out", "calibration.json")) as fh:
        _old = json.load(fh)
    assert [round(r["t"], 3) for r in _old] == [round(float(t), 3) for t in times], "probe times changed: run without --reuse"
    print("[calib] reusing the probes in out/calibration.json", flush=True)

# ---------------------------------------------------------------- 1) horizon sky colour
def probe_this(t):
    return not REUSE or (WINDOW is not None and WINDOW[0] <= t <= WINDOW[1])


meshes = [o for o in sc.objects if o.type == "MESH" and not o.hide_render]
for o in meshes:
    o.hide_render = True
from bpy_extras import anim_utils  # noqa: E402
_ad = cam.animation_data
rot_curves = [fc for fc in anim_utils.action_get_channelbag_for_slot(_ad.action, _ad.action_slot).fcurves
              if fc.data_path == "rotation_euler"] if _ad and _ad.action else []
for fc in rot_curves:                                          # the camera is keyed: hold it level here
    fc.mute = True
cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)          # level, so rows map to elevation
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 160, 90, 100
sc.cycles.samples = 4
fog = [r["fog"] for r in _old] if REUSE else [None] * len(times)
for i, (t, f) in enumerate(zip(times, frames)):
    if not probe_this(t):
        continue
    sc.frame_set(f)
    half_v = math.atan(10.125 / cam.data.lens)                 # the lens is keyed (the end zooms in)
    px = render_linear("sky")
    h = px.shape[0]
    el = np.degrees(np.arctan(((np.arange(h) + 0.5) - h / 2) / (h / 2) * math.tan(half_v)))
    rows = (el > 1.0) & (el < 5.0)                             # image rows run bottom-up
    fog[i] = px[rows].reshape(-1, 3).mean(0)
fog = np.array(fog)
for o in meshes:
    o.hide_render = False
for fc in rot_curves:
    fc.mute = False
cam.rotation_euler = saved["rot"]
print(f"[calib] sky sampled in {time.time() - t0:.0f}s", flush=True)

fog_group = bpy.data.node_groups["AerialFog"]
all_t = np.arange(T.FRAMES + 1) / T.FPS
fog_frames = np.stack([np.interp(all_t, times, fog[:, k]) for k in range(3)], -1) * 0.92 \
    * np.interp(all_t, *zip(*FOG_SCALE))[:, None]


def rekey(idb, path, index, vals):
    ad = idb.animation_data
    from bpy_extras import anim_utils
    cb = anim_utils.action_ensure_channelbag_for_slot(ad.action, ad.action_slot)
    fc = cb.fcurves.find(path, index=index)
    if fc is None:
        fc = cb.fcurves.new(path, index=index)
    else:
        fc.keyframe_points.clear()
    n = len(vals)
    co = np.empty(2 * n)
    co[0::2] = np.arange(1, n + 1)
    co[1::2] = vals
    fc.keyframe_points.add(n)
    fc.keyframe_points.foreach_set("co", co)
    fc.keyframe_points.foreach_set("interpolation", np.ones(n, dtype=np.int32))
    fc.update()


for k in range(3):
    rekey(fog_group, 'nodes["FogColor"].outputs[0].default_value', k, fog_frames[:, k])

# ---------------------------------------------------------------- 2) exposure probes
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 192, 108, 100
sc.cycles.samples = 12
yy, xx = np.mgrid[0:108, 0:192]
wgt = np.exp(-(((xx + 0.5) / 192 - 0.45) ** 2 + ((yy + 0.5) / 108 - 0.5) ** 2) / (2 * 0.3 ** 2))
lum_avg = [r["lum"] for r in _old] if REUSE else [None] * len(times)
for i, (t, f) in enumerate(zip(times, frames)):
    if not probe_this(t):
        continue
    sc.frame_set(f)
    px = render_linear("probe")
    lum = np.clip(px @ np.array([0.2126, 0.7152, 0.0722]), 1e-4, 6.0)
    lum_avg[i] = float(np.exp((np.log(lum) * wgt).sum() / wgt.sum()))
lum_avg = np.array(lum_avg)
print(f"[calib] probes done in {time.time() - t0:.0f}s", flush=True)

target = np.interp(times, KEY_T, KEY_V)
ev = np.log2(target / lum_avg)
# a trunk passing the lens is one dark probe: a running median keeps it from pumping the exposure
ev = np.array([np.median(ev[max(0, i - 1):i + 2]) for i in range(len(ev))])
# smooth like a real eye: gaussian over ~0.6 s, then clamp the rate of change
sig = 0.6 / STEP
k = np.exp(-0.5 * (np.arange(-6, 7) / sig) ** 2)
k /= k.sum()
pad = np.pad(ev, 6, mode="edge")
ev_s = np.convolve(pad, k, mode="valid")
ev_s = np.minimum(ev_s, EV_MAX)
ev_frames = np.interp(all_t, times, ev_s)
rekey(sc, "view_settings.exposure", 0, ev_frames)

# fill light: energy = wanted on-screen irradiance * 4 pi d^2 / 2^exposure, so it stays a gentle
# lift by day and in the dark grove (where the exposure is high) and a clear key at night
fill = bpy.data.objects.get("SnowBounce")
if fill is not None:
    TR = T.Track()
    d2 = np.array([sum((a - b) ** 2 for a, b in zip(T.fill_pos(t, TR), T.chest(t, TR))) for t in all_t])
    screen = np.interp(all_t, *zip(*T.FILL_SCREEN))
    fill_energy = screen * 4 * math.pi * d2 / 2 ** ev_frames
    rekey(fill.data, "energy", 0, fill_energy)
    print("[calib] fill energy (W) at t=0,10,30,45,50,55,60:",
          [round(float(fill_energy[int(t * T.FPS)]), 1) for t in (0, 10, 30, 45, 50, 55, 60)], flush=True)

# things the eye should see at a set brightness whatever the exposure: keyed as display value
# times 2^-EV (the bloom threshold too, so only what looks brighter than white blooms)
def sstep(a, b, x):
    u = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


gain_down = 2.0 ** -ev_frames
moon_mat = bpy.data.materials.get("MoonSpriteMat")
if moon_mat is not None:
    rekey(moon_mat.node_tree, 'nodes["Power"].outputs[0].default_value', 0,
          15.0 * sstep(47.5, 51.5, all_t) * gain_down)
wt = sc.world.node_tree
rekey(wt, 'nodes["Stars"].outputs[0].default_value', 0, 2.2 * sstep(51.0, 55.5, all_t) * gain_down)
rekey(wt, 'nodes["Aurora"].outputs[0].default_value', 0, 0.36 * sstep(52.5, 57.0, all_t) * gain_down)
comp = sc.compositing_node_group
glare = comp.nodes.get("Glare") if comp is not None else None
if glare is not None and "Threshold" in glare.inputs:
    if comp.animation_data is None:
        comp.animation_data_create()
    if comp.animation_data.action is None:
        comp.animation_data.action = bpy.data.actions.new("Grade_act")
    if comp.animation_data.action_slot is None:
        comp.animation_data.action_slot = comp.animation_data.action.slots.new(id_type=comp.id_type, name=comp.name)
    k_thr = list(glare.inputs).index(glare.inputs["Threshold"])
    rekey(comp, f'nodes["Glare"].inputs[{k_thr}].default_value', 0, 2.5 * gain_down)
print("[calib] moon, stars, aurora and bloom keyed to the exposure", flush=True)

# restore render settings
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = saved["res"]
sc.cycles.samples = saved["samples"]
sc.render.use_motion_blur = saved["mblur"]
cam.data.dof.use_dof = saved["dof"]
sc.render.use_compositing = saved["comp"]
sc.cycles.use_denoising = saved["denoise"]
sc.cycles.use_adaptive_sampling = saved["adaptive"]
(sc.render.image_settings.file_format, sc.render.image_settings.color_depth,
 sc.render.image_settings.color_mode) = saved["fmt"]
sc.render.filepath = saved["path"]
sc.frame_set(1)
bpy.ops.wm.save_mainfile(compress=True)

report = [dict(t=float(t), lum=float(l), ev=float(e), fog=[round(float(c), 7) for c in fc])
          for t, l, e, fc in zip(times, lum_avg, ev_s, fog)]
with open(os.path.join(ROOT, "out", "calibration.json"), "w") as fh:
    json.dump(report, fh, indent=1)
for r in report[::2]:
    print(f"[calib] t={r['t']:5.2f}  lum={r['lum']:.4f}  ev={r['ev']:+.2f}  fog={r['fog']}")
print(f"[calib] done in {time.time() - t0:.0f}s", flush=True)

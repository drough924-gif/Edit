"""Final grade of the 4K render: thumbnail punch without leaving the rendered look.

    blender -b --factory-startup --python scripts/grade.py -- \
        --in out/render_4k.png --mask out/hero_mask.png --out out/thumbnail_4k.png

Runs in Blender's Python because Blender reads the 16-bit PNG at full depth (Pillow would cut it
to 8 bits before the grade, which bands the sky). All steps work on display-referred values:
  1. vibrance, plus extra saturation for the diamond army's cyan
  2. a mid-tone lift and a gentle S-curve on luminance
  3. the hero: a little lift and local contrast inside his (feathered) mask
  4. vignette, kept off the hero
  5. unsharp mask, then a triangular dither before the 8-bit write
"""
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = {}
i = 0
while i < len(argv):
    opt[argv[i].lstrip("-")] = argv[i + 1]
    i += 2
SRC, MASK, OUT = opt["in"], opt.get("mask"), opt["out"]

P = dict(
    vib=0.25, sat=1.08, cyan_boost=0.40, lift=0.88, curve=0.22,
    hero_lift=1.05, hero_clarity=0.30, vignette=0.22, sharpen=0.45,
)
for k in list(P):
    if k in opt:
        P[k] = float(opt[k])


def load(path):
    im = bpy.data.images.load(os.path.abspath(path), check_existing=False)
    im.colorspace_settings.name = "Non-Color"          # raw file values, no transform
    w, h = im.size
    ch = im.channels
    a = np.empty(w * h * ch, np.float32)
    im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    return a.reshape(h, w, ch)[::-1].copy()             # top row first


def box(a, r, axis):
    """Box blur of radius r along one axis (edges clamped), via cumulative sums."""
    if r < 1:
        return a
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
    n = a.shape[axis]
    hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
    lo = np.take(c, np.arange(0, n), axis=axis)
    return ((hi - lo) / (2 * r + 1)).astype(np.float32)


def blur(a, r):
    """Approximate Gaussian (three box passes per axis), r ~ sigma."""
    rb = max(1, int(round(r * 0.9)))
    for _ in range(3):
        a = box(box(a, rb, 0), rb, 1)
    return a


def luma(c):
    return c[..., 0] * 0.2126 + c[..., 1] * 0.7152 + c[..., 2] * 0.0722


img = load(SRC)[..., :3]
H, W = img.shape[:2]
s = W / 3840.0                                           # pixel radii below are for 4K
if MASK and os.path.exists(MASK):
    m = load(MASK)[..., 3]
    m = np.clip(blur(m, 3 * s), 0, 1)
else:
    m = np.zeros((H, W), np.float32)
mh = m[..., None]

# 1. vibrance (more for muted colours) + a push on the cyan army
Y = luma(img)[..., None]
chroma = img - Y
satv = (img.max(-1) - img.min(-1))[..., None]
a_ = img[..., 0] - 0.5 * (img[..., 1] + img[..., 2])
b_ = 0.8660254 * (img[..., 1] - img[..., 2])
hue = np.degrees(np.arctan2(b_, a_)) % 360.0
cyan = np.exp(-((hue - 190.0) / 28.0) ** 2)[..., None]
k = P["sat"] + P["vib"] * (1.0 - np.clip(satv * 1.6, 0, 1))
k = k * (1.0 + P["cyan_boost"] * cyan)
img = np.clip(Y + chroma * k, 0, None)

# 2. mid-tone lift, then an S-curve, both on luminance (hue-preserving)
Y = luma(img)
Ys = np.clip(Y, 0, 1) ** P["lift"]
Yc = (1 - P["curve"]) * Ys + P["curve"] * Ys * Ys * (3 - 2 * Ys)
img = img * (Yc / np.maximum(Y, 1e-5))[..., None]

# 3. the hero: lift + local contrast inside the mask
base = blur(img, 14 * s)
hero = img * P["hero_lift"] + P["hero_clarity"] * (img - base)
img = img + (hero - img) * mh

# 4. vignette (elliptical, soft), mostly kept off the hero
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
d = ((xx / W - 0.5) / 0.5) ** 2 + ((yy / H - 0.47) / 0.5) ** 2
t = np.clip((d - 0.35) / (1.45 - 0.35), 0, 1)
v = 1.0 - P["vignette"] * t * t * (3 - 2 * t)
v = v + (1 - v) * 0.6 * m
img = img * v[..., None]

# 5. sharpen (unsharp mask on luminance) and write with a triangular dither
Y = luma(img)
detail = Y - luma(blur(img, 1.3 * s))
img = img + (P["sharpen"] * detail)[..., None]
img = np.clip(img, 0, 1)
rng = np.random.default_rng(1)
dither = (rng.random(img.shape, np.float32) - rng.random(img.shape, np.float32)) / 255.0
img = np.clip(np.round((img + dither) * 255) / 255, 0, 1)

out = bpy.data.images.new("graded", W, H, alpha=False)
rgba = np.concatenate([img[::-1], np.ones((H, W, 1), np.float32)], -1)
out.pixels.foreach_set(rgba.ravel())
out.filepath_raw = os.path.abspath(OUT)
out.file_format = "PNG"
out.save()
print(f"[grade] {OUT}  {W}x{H}  " + " ".join(f"{k}={v}" for k, v in P.items()), flush=True)

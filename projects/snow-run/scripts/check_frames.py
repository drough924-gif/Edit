"""Check a rendered frame folder before encoding.

    python3 scripts/check_frames.py [out/frames] [--fps 60]

- every frame of the range exists and opens
- no black or broken frames
- brightness continuity: frame-to-frame jumps are flagged (the animation has no cuts, so a
  jump means a broken frame or a light that pops)
Writes <dir>/check.json and a brightness plot (<dir>/brightness.png). Exit code 1 on a problem.
"""
import json
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as T  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
d = os.path.abspath(args[0] if args else os.path.join(HERE, "..", "out", "frames"))
frames = list(range(1, T.FRAMES + 1))
missing, broken, stats = [], [], {}
for f in frames:
    p = os.path.join(d, f"f_{f:04d}.png")
    if not os.path.exists(p):
        missing.append(f)
        continue
    try:
        im = Image.open(p)
        im.load()
        a = np.asarray(im.convert("RGB").resize((192, 108), Image.BILINEAR), np.float32) / 255.0
    except Exception as e:  # truncated file from an interrupted render
        broken.append((f, str(e)))
        continue
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    stats[f] = dict(mean=float(lum.mean()), p99=float(np.percentile(lum, 99)), std=float(lum.std()))

problems = []
if missing:
    problems.append(f"{len(missing)} missing frames, first {missing[:10]}")
if broken:
    problems.append(f"{len(broken)} broken frames: {broken[:5]}")
black = [f for f, s in stats.items() if s["mean"] < 0.01 or s["std"] < 0.002]
if black:
    problems.append(f"{len(black)} black/flat frames: {black[:10]}")
fs = sorted(stats)
jumps = []
for a, b in zip(fs, fs[1:]):
    if b != a + 1:
        continue
    m0, m1 = stats[a]["mean"], stats[b]["mean"]
    if abs(m1 - m0) > 0.04 + 0.12 * max(m0, m1):
        jumps.append((b, round(m0, 4), round(m1, 4)))
if jumps:
    problems.append(f"{len(jumps)} brightness jumps: {jumps[:10]}")

with open(os.path.join(d, "check.json"), "w") as fh:
    json.dump(dict(dir=d, frames=len(frames), ok=len(stats), missing=missing, broken=broken,
                   black=black, jumps=jumps, stats=stats), fh)

# brightness over time, to eyeball the day-to-night curve
try:
    W, H = 1020, 300
    img = np.full((H, W, 3), 255, np.uint8)
    for f, s in stats.items():
        x = int((f - 1) / max(1, T.FRAMES - 1) * (W - 1))
        y = int((1 - min(1.0, s["mean"] / 0.6)) * (H - 1))
        img[y:min(H, y + 2), x] = (30, 60, 200)
    for f, *_ in jumps:
        x = int((f - 1) / max(1, T.FRAMES - 1) * (W - 1))
        img[:, x] = (220, 40, 40)
    Image.fromarray(img).save(os.path.join(d, "brightness.png"))
except Exception:
    pass

print(f"[check] {len(stats)}/{len(frames)} frames read in {d}")
if problems:
    for p in problems:
        print("[check] PROBLEM:", p)
    sys.exit(1)
print("[check] all frames present, none black, brightness continuous")

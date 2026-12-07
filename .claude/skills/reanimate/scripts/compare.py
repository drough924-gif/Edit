#!/usr/bin/env python3
"""compare.py: measure how close a render is to the reference, frame by frame.

Both videos are sampled at the same times, cropped (or stretched or padded) to
one common size, and compared with:
  MAD   mean absolute difference of RGB values, 0 (same) to 255
  SSIM  structural similarity on greyscale, 1.0 (same) down to about 0

Time alignment: render time t is compared with reference time
  ref_start + t * speed
Give --ref-start to skip into the reference. Give --ref-end instead of --speed
to stretch the reference range over the whole render.

Writes into OUTDIR:
  report.json        settings, per-frame scores, means, worst frames
  curve.png          MAD and SSIM over time
  sheet.jpg          evenly spaced rows: reference | render | difference heatmap
  worst/             the worst frames, each as reference | render | heatmap

Needs ffmpeg and ffprobe on PATH, plus numpy and Pillow.

Examples:
  python3 compare.py ref.mp4 renders/v1.mp4 work/cmp_v1
  python3 compare.py ref.mp4 renders/v1.mp4 work/cmp_v1 --ref-start 1.2 --ref-end 5.2 --fit crop
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", path],
                         check=True, capture_output=True).stdout
    j = json.loads(out)
    return int(j["streams"][0]["width"]), int(j["streams"][0]["height"]), float(j["format"].get("duration") or 0)


def fit_filter(w, h, W, H, mode, crop):
    """ffmpeg filter that turns a w x h frame into exactly W x H."""
    f = []
    if crop:
        cx, cy, cw, ch = crop
        f.append(f"crop={cw}:{ch}:{cx}:{cy}")
        w, h = cw, ch
    if mode == "stretch":
        f.append(f"scale={W}:{H}:flags=area")
    elif mode == "pad":
        f.append(f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=area")
        f.append(f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black")
    else:  # crop: fill the target, cut the overflow from the centre
        f.append(f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=area")
        f.append(f"crop={W}:{H}")
    f.append("setsar=1")
    return ",".join(f)


def read_frames(path, start, length, speed, fps, vf, W, H):
    """Sample `length` seconds of output time starting at `start` in the source."""
    chain = f"setpts=(PTS-STARTPTS)/{speed},fps={fps},{vf}"
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.4f}", "-t", f"{length * speed:.4f}", "-i", path,
           "-vf", chain, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    n = len(raw) // (W * H * 3)
    return np.frombuffer(raw[: n * W * H * 3], np.uint8).reshape(n, H, W, 3)


def gaussian_kernel(sigma=1.5, radius=5):
    x = np.arange(-radius, radius + 1, dtype=np.float64)
    k = np.exp(-(x ** 2) / (2 * sigma ** 2))
    return k / k.sum()


def blur(img, k):
    """Separable 'valid' convolution with a 1-D kernel."""
    r = len(k) // 2
    h, w = img.shape
    tmp = np.zeros((h, w - 2 * r))
    for i, v in enumerate(k):
        tmp += v * img[:, i: i + w - 2 * r]
    out = np.zeros((h - 2 * r, w - 2 * r))
    for i, v in enumerate(k):
        out += v * tmp[i: i + h - 2 * r, :]
    return out


def ssim(a, b, k):
    """Mean SSIM of two greyscale float images in 0-255 (Wang et al. 2004 constants)."""
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mu_a, mu_b = blur(a, k), blur(b, k)
    saa = blur(a * a, k) - mu_a ** 2
    sbb = blur(b * b, k) - mu_b ** 2
    sab = blur(a * b, k) - mu_a * mu_b
    m = ((2 * mu_a * mu_b + c1) * (2 * sab + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (saa + sbb + c2))
    return float(m.mean())


def grey(rgb):
    return rgb.astype(np.float64) @ np.array([0.299, 0.587, 0.114])


def heatmap(a, b):
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).mean(axis=2)
    v = np.clip(d / 64.0, 0, 1)  # 64+ levels of difference = full red
    out = np.zeros(a.shape, np.uint8)
    out[..., 0] = (v * 255).astype(np.uint8)
    out[..., 1] = (np.clip(v * 2 - 1, 0, 1) * 255).astype(np.uint8)
    out[..., 2] = (grey(a) * 0.25).astype(np.uint8)
    return out


def font(size):
    for f in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def triptych(ref, ren, label):
    h, w = ref.shape[:2]
    im = Image.new("RGB", (w * 3 + 16, h + 28), (10, 10, 10))
    for j, arr in enumerate((ref, ren, heatmap(ref, ren))):
        im.paste(Image.fromarray(arr), (j * (w + 8), 28))
    d = ImageDraw.Draw(im)
    d.text((4, 5), f"reference | render | difference    {label}", fill=(230, 230, 230), font=font(16))
    return im


def curve(rows, path, width=1400, height=380):
    img = Image.new("RGB", (width, height), (18, 18, 20))
    d = ImageDraw.Draw(img)
    f = font(15)
    pl, pr, pt, pb = 56, 56, 26, 34
    pw, ph = width - pl - pr, height - pt - pb
    t_end = rows[-1]["t"] if rows[-1]["t"] > 0 else 1
    X = lambda t: pl + pw * t / t_end
    mad_top = max(8.0, max(r["mad"] for r in rows) * 1.1)
    for g in range(5):
        y = pt + ph * g / 4
        d.line([pl, y, pl + pw, y], fill=(40, 40, 45))
        d.text((6, y - 8), f"{mad_top * (1 - g / 4):.0f}", fill=(255, 150, 120), font=f)
        d.text((pl + pw + 6, y - 8), f"{1 - g / 4:.2f}", fill=(130, 200, 255), font=f)
    step = 0.5 if t_end <= 6 else (1 if t_end <= 20 else 5)
    t = 0.0
    while t <= t_end + 1e-6:
        d.text((X(t) - 10, pt + ph + 8), f"{t:g}s", fill=(160, 160, 160), font=f)
        t += step
    d.line([(X(r["t"]), pt + ph * (1 - r["mad"] / mad_top)) for r in rows], fill=(255, 150, 120), width=2)
    d.line([(X(r["t"]), pt + ph * (1 - max(r["ssim"], 0))) for r in rows], fill=(130, 200, 255), width=2)
    d.text((pl, 4), "MAD (orange, left axis, lower is better)   SSIM (blue, right axis, higher is better)",
           fill=(210, 210, 210), font=f)
    img.save(path)


def parse_crop(s):
    if not s:
        return None
    x, y, w, h = (int(v) for v in s.split(":"))
    return x, y, w, h


def main():
    ap = argparse.ArgumentParser(description="Compare a render against its reference: per-frame MAD + SSIM, sheets, heatmaps, report.json.")
    ap.add_argument("reference", help="the original video")
    ap.add_argument("render", help="your rebuild")
    ap.add_argument("outdir", help="folder for the outputs (created)")
    ap.add_argument("--ref-start", type=float, default=0.0, help="reference time that lines up with render 0 s (default 0)")
    ap.add_argument("--ref-end", type=float, default=None, help="reference time that lines up with the render's last frame; sets --speed")
    ap.add_argument("--speed", type=float, default=1.0, help="reference seconds per render second (default 1)")
    ap.add_argument("--render-start", type=float, default=0.0, help="skip this much of the render (default 0)")
    ap.add_argument("--duration", type=float, default=None, help="seconds of render to compare (default: all of it)")
    ap.add_argument("--fps", type=float, default=10, help="samples per second (default 10)")
    ap.add_argument("--size", default=None, help="common size WxH (default: render aspect, 360 px wide)")
    ap.add_argument("--fit", choices=["crop", "stretch", "pad"], default="crop",
                    help="how to bring both to the common size (default crop = fill and centre-crop)")
    ap.add_argument("--crop-ref", default=None, help="crop the reference first, x:y:w:h in its pixels")
    ap.add_argument("--crop-render", default=None, help="crop the render first, x:y:w:h in its pixels")
    ap.add_argument("--sheet-rows", type=int, default=8, help="rows on sheet.jpg (default 8)")
    ap.add_argument("--worst", type=int, default=5, help="how many worst frames to save (default 5)")
    ap.add_argument("--worst-gap", type=float, default=0.4, help="minimum seconds between listed worst frames (default 0.4)")
    a = ap.parse_args()

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} not found on PATH")
    for p in (a.reference, a.render):
        if not os.path.isfile(p):
            sys.exit(f"file not found: {p}")
    os.makedirs(os.path.join(a.outdir, "worst"), exist_ok=True)

    rw, rh, rdur = probe(a.reference)
    nw, nh, ndur = probe(a.render)
    crop_ref, crop_ren = parse_crop(a.crop_ref), parse_crop(a.crop_render)
    length = a.duration or max(ndur - a.render_start, 0.01)
    speed = a.speed
    if a.ref_end is not None:
        speed = (a.ref_end - a.ref_start) / length
    if a.size:
        W, H = (int(v) for v in a.size.lower().split("x"))
    else:
        bw, bh = (crop_ren[2], crop_ren[3]) if crop_ren else (nw, nh)
        W = 360
        H = int(round(W * bh / bw / 2)) * 2
    W, H = W // 2 * 2, H // 2 * 2

    ref = read_frames(a.reference, a.ref_start, length, speed, a.fps, fit_filter(rw, rh, W, H, a.fit, crop_ref), W, H)
    ren = read_frames(a.render, a.render_start, length, 1.0, a.fps, fit_filter(nw, nh, W, H, a.fit, crop_ren), W, H)
    n = min(len(ref), len(ren))
    if n == 0:
        sys.exit(f"no overlapping frames (reference gave {len(ref)}, render gave {len(ren)}); check --ref-start and durations")

    k = gaussian_kernel()
    rows = []
    for i in range(n):
        mad = float(np.abs(ref[i].astype(np.int16) - ren[i].astype(np.int16)).mean())
        rows.append({"i": i, "t": round(i / a.fps, 3), "ref_t": round(a.ref_start + i / a.fps * speed, 3),
                     "mad": round(mad, 3), "ssim": round(ssim(grey(ref[i]), grey(ren[i]), k), 4)})

    # worst frames, at least --worst-gap seconds apart so they show different problems
    worst = []
    for r in sorted(rows, key=lambda r: (r["ssim"], -r["mad"])):
        if all(abs(r["t"] - w["t"]) >= a.worst_gap for w in worst):
            worst.append(r)
        if len(worst) == a.worst:
            break
    for r in worst:
        triptych(ref[r["i"]], ren[r["i"]], f"render {r['t']:.2f}s  ref {r['ref_t']:.2f}s  MAD {r['mad']:.1f}  SSIM {r['ssim']:.3f}") \
            .save(os.path.join(a.outdir, "worst", f"t{r['t']:07.3f}.jpg"), quality=88)

    picks = sorted(set(int(round(j * (n - 1) / max(a.sheet_rows - 1, 1))) for j in range(min(a.sheet_rows, n))))
    tiles = [triptych(ref[i], ren[i], f"render {rows[i]['t']:.2f}s  ref {rows[i]['ref_t']:.2f}s  "
                                      f"MAD {rows[i]['mad']:.1f}  SSIM {rows[i]['ssim']:.3f}") for i in picks]
    sheet = Image.new("RGB", (tiles[0].width, sum(t.height for t in tiles)), (0, 0, 0))
    y = 0
    for t in tiles:
        sheet.paste(t, (0, y))
        y += t.height
    sheet.save(os.path.join(a.outdir, "sheet.jpg"), quality=85)
    curve(rows, os.path.join(a.outdir, "curve.png"))

    mads, ssims = np.array([r["mad"] for r in rows]), np.array([r["ssim"] for r in rows])
    summary = {"frames": n, "mean_mad": round(float(mads.mean()), 3), "max_mad": round(float(mads.max()), 3),
               "mean_ssim": round(float(ssims.mean()), 4), "min_ssim": round(float(ssims.min()), 4),
               "worst": [{"t": r["t"], "ref_t": r["ref_t"], "mad": r["mad"], "ssim": r["ssim"]} for r in worst]}
    report = {"reference": os.path.abspath(a.reference), "render": os.path.abspath(a.render),
              "settings": {"ref_start": a.ref_start, "speed": round(speed, 5), "render_start": a.render_start,
                           "duration": round(length, 3), "fps": a.fps, "size": [W, H], "fit": a.fit,
                           "crop_ref": crop_ref, "crop_render": crop_ren},
              "summary": summary, "frames": rows}
    json.dump(report, open(os.path.join(a.outdir, "report.json"), "w"), indent=1)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

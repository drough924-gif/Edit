#!/usr/bin/env python3
"""probe.py: take a motion graphic apart so it can be rebuilt.

Reads one video (mp4, mov, webm, gif...) and writes into OUTDIR:

  meta.json        width, height, fps, duration, frame count, codec
  motion.json      per-frame motion energy, scene cuts, motion segments
  motion.png       motion-energy timeline with cuts and segments marked
  heatmap.png      where on screen things move (all frames summed)
  sheet.jpg        contact sheet of evenly spaced frames with timestamps
  palette.png      dominant colours (also listed in analysis.md)
  frames/          full-size JPG dumps at --dump-fps, named by time
  analysis.md      a template to fill in: layers, elements, timing, easing

Needs ffmpeg and ffprobe on PATH, plus numpy and Pillow.

Example:
  python3 probe.py ref/source.mp4 work/probe --dump-fps 4
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True).stdout


def ffprobe(path):
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
               "stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,codec_name,pix_fmt:format=duration",
               "-of", "json", path])
    info = json.loads(out)
    st = info["streams"][0]
    num, den = (st.get("avg_frame_rate") or st["r_frame_rate"]).split("/")
    fps = float(num) / float(den) if float(den) else 0.0
    if not fps or fps > 240:
        num, den = st["r_frame_rate"].split("/")
        fps = float(num) / float(den)
    return {
        "path": os.path.abspath(path),
        "width": int(st["width"]), "height": int(st["height"]),
        "fps": round(fps, 3),
        "duration": float(info.get("format", {}).get("duration") or 0),
        "codec": st.get("codec_name"), "pix_fmt": st.get("pix_fmt"),
        "nb_frames": int(st["nb_frames"]) if str(st.get("nb_frames", "")).isdigit() else None,
    }


def decode_small(path, width):
    """Yield RGB uint8 frames scaled to `width` (height keeps the aspect, even)."""
    meta = ffprobe(path)
    h = int(round(meta["height"] * width / meta["width"] / 2)) * 2
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={width}:{h}:flags=area",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size = width * h * 3
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        yield np.frombuffer(buf, np.uint8).reshape(h, width, 3)
    p.wait()


def font(size):
    for f in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def find_cuts(energy, fps, factor, floor):
    """A cut is a frame whose change is far above its neighbours."""
    cuts = []
    n = len(energy)
    for i in range(1, n):
        lo, hi = max(1, i - int(fps)), min(n, i + int(fps) + 1)
        local = np.median(np.r_[energy[lo:i], energy[i + 1:hi]]) if hi - lo > 2 else 0
        if energy[i] > floor and energy[i] > factor * max(local, 0.5):
            if not cuts or i - cuts[-1] > fps * 0.25:
                cuts.append(i)
    return cuts


def find_segments(energy, fps, still, min_len):
    """Runs of frames where something is moving (energy above `still`)."""
    moving = energy > still
    segs, start = [], None
    gap = max(1, int(fps * 0.15))  # close tiny gaps so a smooth move is one segment
    quiet = 0
    for i, m in enumerate(moving):
        if m:
            if start is None:
                start = i
            quiet = 0
        elif start is not None:
            quiet += 1
            if quiet > gap:
                end = i - quiet
                if (end - start + 1) / fps >= min_len:
                    segs.append((start, end))
                start, quiet = None, 0
    if start is not None:
        segs.append((start, len(energy) - 1))
    return segs


def draw_timeline(energy, fps, cuts, segs, path, width=1600, height=360):
    img = Image.new("RGB", (width, height), (18, 18, 20))
    d = ImageDraw.Draw(img)
    f = font(16)
    n = len(energy)
    dur = n / fps
    pad_l, pad_r, pad_t, pad_b = 50, 20, 20, 40
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    top = max(float(np.percentile(energy, 99.5)), 1.0)
    X = lambda i: pad_l + pw * i / max(n - 1, 1)
    Y = lambda v: pad_t + ph * (1 - min(v / top, 1.0))
    for a, b in segs:
        d.rectangle([X(a), pad_t, X(b), pad_t + ph], fill=(32, 52, 44))
    step = 1 if dur <= 20 else (2 if dur <= 60 else 5)
    t = 0
    while t <= dur + 1e-6:
        x = X(t * fps)
        d.line([x, pad_t, x, pad_t + ph], fill=(45, 45, 50))
        d.text((x - 8, pad_t + ph + 8), f"{t:g}s", fill=(170, 170, 170), font=f)
        t += step
    pts = [(X(i), Y(v)) for i, v in enumerate(energy)]
    d.line(pts, fill=(120, 220, 170), width=2)
    for c in cuts:
        d.line([X(c), pad_t, X(c), pad_t + ph], fill=(255, 80, 80), width=2)
    d.text((pad_l, 2), "motion energy (green), moving segments (shaded), cuts (red)", fill=(200, 200, 200), font=f)
    img.save(path)


def palette(frames, k):
    stack = np.concatenate([f.reshape(-1, 3) for f in frames])[:: 7]
    side = int(np.ceil(np.sqrt(len(stack))))
    pad = np.zeros((side * side, 3), np.uint8)
    pad[: len(stack)] = stack
    q = Image.fromarray(pad.reshape(side, side, 3)).quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[: k * 3]
    counts = sorted(q.getcolors(), reverse=True)
    out = []
    total = sum(c for c, _ in counts)
    for c, idx in counts:
        r, g, b = pal[idx * 3: idx * 3 + 3]
        out.append({"hex": f"#{r:02X}{g:02X}{b:02X}", "share": round(c / total, 3)})
    return out


def main():
    ap = argparse.ArgumentParser(description="Probe a motion graphic: metadata, cuts, motion timeline, contact sheet, frame dumps.")
    ap.add_argument("video", help="input video or GIF")
    ap.add_argument("outdir", help="folder for the outputs (created)")
    ap.add_argument("--dump-fps", type=float, default=4, help="full-size frame dumps per second (default 4, 0 = none)")
    ap.add_argument("--sheet", type=int, default=24, help="frames on the contact sheet (default 24)")
    ap.add_argument("--cols", type=int, default=6, help="contact sheet columns (default 6)")
    ap.add_argument("--analysis-width", type=int, default=240, help="width used for motion analysis (default 240)")
    ap.add_argument("--cut-factor", type=float, default=4.0, help="cut = change this many times above local median (default 4)")
    ap.add_argument("--still", type=float, default=0.6, help="energy below this counts as still (default 0.6, 0-255 scale)")
    ap.add_argument("--min-seg", type=float, default=0.2, help="shortest motion segment to report, seconds (default 0.2)")
    ap.add_argument("--colors", type=int, default=8, help="palette size (default 8)")
    a = ap.parse_args()

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} not found on PATH")
    if not os.path.isfile(a.video):
        sys.exit(f"file not found: {a.video}")
    os.makedirs(a.outdir, exist_ok=True)
    meta = ffprobe(a.video)
    fps = meta["fps"]

    # One pass over small frames: motion energy, heatmap, block diff maps, a few kept thumbnails.
    est = int(round(meta["duration"] * fps)) or (meta["nb_frames"] or 1)
    stride = max(1, est // (a.sheet * 4))
    energy, prev, heat, dmaps, kept = [], None, None, [], {}
    for i, fr in enumerate(decode_small(a.video, a.analysis_width)):
        g = fr.astype(np.float32).mean(axis=2)
        if prev is None:
            energy.append(0.0)
            heat = np.zeros_like(g)
            dmaps.append(None)
        else:
            diff = np.abs(g - prev)
            energy.append(float(diff.mean()))
            heat += diff
            hh, ww = (diff.shape[0] // 4) * 4, (diff.shape[1] // 4) * 4
            dmaps.append(diff[:hh, :ww].reshape(hh // 4, 4, ww // 4, 4).mean((1, 3)).astype(np.float16))
        prev = g
        if i % stride == 0:
            kept[i] = fr
        last = (i, fr)
    n = len(energy)
    if n == 0:
        sys.exit("no frames decoded")
    kept[last[0]] = last[1]
    if not meta["duration"]:
        meta["duration"] = n / fps
    meta["decoded_frames"] = n
    energy = np.array(energy)
    json.dump(meta, open(os.path.join(a.outdir, "meta.json"), "w"), indent=2)

    floor = max(8.0, float(np.percentile(energy, 90)))
    cuts = find_cuts(energy, fps, a.cut_factor, floor)
    # cuts are not motion: blank them out before finding segments
    e2 = energy.copy()
    for c in cuts:
        e2[c] = 0
    segs = find_segments(e2, fps, a.still, a.min_seg)

    # where each segment moves: bounding box of strong change, in source pixels
    scale = meta["width"] / a.analysis_width * 4
    cutset = set(cuts)
    seg_info = []
    for s, e in segs:
        acc = None
        for i in range(max(s, 1), e + 1):
            if i in cutset or dmaps[i] is None:
                continue
            acc = dmaps[i].astype(np.float32) if acc is None else acc + dmaps[i]
        box = None
        if acc is not None and acc.max() > 0:
            ys, xs = np.nonzero(acc > acc.max() * 0.25)
            box = [int(xs.min() * scale), int(ys.min() * scale), int((xs.max() + 1) * scale), int((ys.max() + 1) * scale)]
        seg_info.append({"start": round(s / fps, 3), "end": round((e + 1) / fps, 3),
                         "duration": round((e - s + 1) / fps, 3),
                         "peak_energy": round(float(energy[s:e + 1].max()), 2),
                         "mean_energy": round(float(energy[s:e + 1].mean()), 2),
                         "bbox_xyxy": box})
    motion = {"fps": fps, "energy_scale": "mean abs grey change per frame, 0-255",
              "cuts": [{"frame": c, "time": round(c / fps, 3)} for c in cuts],
              "segments": seg_info,
              "energy": [round(float(v), 3) for v in energy]}
    json.dump(motion, open(os.path.join(a.outdir, "motion.json"), "w"), indent=1)
    draw_timeline(energy, fps, cuts, segs, os.path.join(a.outdir, "motion.png"))

    # heatmap of where things move
    h = heat / max(float(heat.max()), 1e-6)
    h = (np.sqrt(h) * 255).astype(np.uint8)
    mid = min(kept, key=lambda k: abs(k - n // 2))
    base = (kept[mid].astype(np.float32) * 0.35).astype(np.uint8)
    hm = np.stack([h, (h * 0.55).astype(np.uint8), np.zeros_like(h)], 2)
    Image.fromarray(np.maximum(base, hm)).resize((meta["width"] // 2 or 1, meta["height"] // 2 or 1)).save(
        os.path.join(a.outdir, "heatmap.png"))

    # contact sheet (nearest kept frame to each evenly spaced time)
    keys = sorted(kept)
    k = min(a.sheet, len(keys))
    want = [i * (n - 1) / max(k - 1, 1) for i in range(k)]
    idx = [min(keys, key=lambda q: abs(q - w)) for w in want]
    th, tw = kept[keys[0]].shape[:2]
    cols = min(a.cols, k)
    rows = int(np.ceil(k / cols))
    sheet = Image.new("RGB", (cols * (tw + 8) + 8, rows * (th + 30) + 8), (12, 12, 12))
    d = ImageDraw.Draw(sheet)
    f = font(16)
    for j, i in enumerate(idx):
        x, y = 8 + (j % cols) * (tw + 8), 8 + (j // cols) * (th + 30)
        sheet.paste(Image.fromarray(kept[i]), (x, y + 22))
        d.text((x, y + 2), f"{i / fps:.2f}s  f{i}", fill=(230, 230, 230), font=f)
    sheet.save(os.path.join(a.outdir, "sheet.jpg"), quality=88)

    # palette
    pal = palette([kept[i] for i in idx], a.colors)
    sw = Image.new("RGB", (80 * len(pal), 110), (0, 0, 0))
    d = ImageDraw.Draw(sw)
    for j, p in enumerate(pal):
        d.rectangle([j * 80, 0, j * 80 + 79, 80], fill=p["hex"])
        d.text((j * 80 + 4, 86), p["hex"], fill=(220, 220, 220), font=font(14))
    sw.save(os.path.join(a.outdir, "palette.png"))

    # full-size frame dumps, named by timestamp
    dumped = 0
    if a.dump_fps > 0:
        fd = os.path.join(a.outdir, "frames")
        os.makedirs(fd, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.video, "-vf", f"fps={a.dump_fps}",
                        "-q:v", "3", os.path.join(fd, "tmp_%05d.jpg")], check=True)
        for name in sorted(os.listdir(fd)):
            if name.startswith("tmp_"):
                t = (int(name[4:9]) - 1) / a.dump_fps
                os.replace(os.path.join(fd, name), os.path.join(fd, f"t{t:07.3f}.jpg"))
                dumped += 1

    write_analysis(a, meta, motion, pal, dumped)
    print(json.dumps({"outdir": os.path.abspath(a.outdir), "size": f"{meta['width']}x{meta['height']}",
                      "fps": fps, "duration": round(meta["duration"], 3), "frames": n,
                      "cuts": len(cuts), "motion_segments": len(seg_info), "frame_dumps": dumped}, indent=2))


def write_analysis(a, meta, motion, pal, dumped):
    cuts = ", ".join(f"{c['time']:.2f}s" for c in motion["cuts"]) or "none found"
    seg_rows = "\n".join(
        f"| {s['start']:.2f} | {s['end']:.2f} | {s['duration']:.2f} | {s['peak_energy']} | {s['bbox_xyxy']} | |"
        for s in motion["segments"]) or "| | | | | | |"
    pal_txt = ", ".join(f"{p['hex']} ({p['share'] * 100:.0f}%)" for p in pal)
    md = f"""# Analysis: {os.path.basename(meta['path'])}

Source: {meta['width']}x{meta['height']}, {meta['fps']} fps, {meta['duration']:.2f} s, {meta['decoded_frames']} frames.
Probe files: sheet.jpg, motion.png, heatmap.png, palette.png, frames/ ({dumped} dumps).

## Measured
- Scene cuts: {cuts}
- Dominant colours: {pal_txt}

### Motion segments (from motion.json)
| start s | end s | dur s | peak | where (x0,y0,x1,y1 px) | what moves (fill in) |
|---|---|---|---|---|---|
{seg_rows}

## Fill in by looking at the frames

### Section to rebuild
- Time range in the source: ? s to ? s (pick one shot or loop, not the whole video)
- Target size and length: ? x ?, ? s, ? fps

### Layers (back to front)
| # | layer | what it is | static or moving | notes |
|---|---|---|---|---|
| 1 | background | | | |
| 2 | | | | |

### Elements
| element | looks like (shape, size, colour, texture) | enters at | leaves at | how it enters | how it leaves |
|---|---|---|---|---|---|
| | | | | | |

### Camera
| from s | to s | move (push, pull, pan, tilt, roll, glide) | start framing | end framing | easing guess |
|---|---|---|---|---|---|
| | | | | | |

### Type
| text | font guess (free alternative) | size | colour | how it appears |
|---|---|---|---|---|
| | | | | |

### Look
- Lighting (spotlight, vignette, glow):
- Grain, blur, depth of field:
- Shadows:

## Spec table (the build plan; every tween in the composition comes from a row here)
| element | property | start s | duration s | from | to | easing |
|---|---|---|---|---|---|---|
| | | | | | | |
"""
    open(os.path.join(a.outdir, "analysis.md"), "w").write(md)


if __name__ == "__main__":
    main()

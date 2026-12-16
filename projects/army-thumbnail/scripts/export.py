"""Deliverables from the graded 4K master (system Python with Pillow):

    python3 scripts/export.py [out/thumbnail_4k.png]

  out/thumbnail_4k.jpg          3840x2160, quality 95, 4:4:4 (for archives / other platforms)
  out/thumbnail_1280x720.jpg    YouTube's recommended size, must stay under YouTube's 2 MB limit
  out/review_small.png          the 1280x720 version at feed and sidebar sizes, for a readability check
"""
import os
import sys

from PIL import Image, ImageFilter

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "out", "thumbnail_4k.png")
OUT = os.path.dirname(os.path.abspath(SRC))

master = Image.open(SRC).convert("RGB")
assert master.size == (3840, 2160), master.size

p4k = os.path.join(OUT, "thumbnail_4k.jpg")
master.save(p4k, quality=95, subsampling=0, optimize=True)

yt = master.resize((1280, 720), Image.LANCZOS)
yt = yt.filter(ImageFilter.UnsharpMask(radius=0.8, percent=35, threshold=1))   # restore crispness lost in the 3x reduction
p720 = os.path.join(OUT, "thumbnail_1280x720.jpg")
for q in (95, 92, 90, 85):
    yt.save(p720, quality=q, subsampling=0, optimize=True)
    if os.path.getsize(p720) < 2 * 1024 * 1024:
        break
size = os.path.getsize(p720)
assert size < 2 * 1024 * 1024, size

# readability check: as seen in the home feed (~360 px), the sidebar (~168 px) and a tiny 120 px
sizes = (360, 168, 120)
pad = 12
sheet = Image.new("RGB", (sum(sizes) + pad * (len(sizes) + 1), 203 + 2 * pad), (24, 24, 24))
x = pad
for w in sizes:
    h = round(w * 9 / 16)
    sheet.paste(yt.resize((w, h), Image.LANCZOS), (x, pad))
    x += w + pad
sheet.save(os.path.join(OUT, "review_small.png"))

print(f"[export] {p4k} ({os.path.getsize(p4k) / 1e6:.1f} MB)  {p720} ({size / 1e6:.2f} MB, q={q})")

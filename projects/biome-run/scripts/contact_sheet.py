"""Tile rendered test frames into one labelled image: python3 scripts/contact_sheet.py DIR OUT.jpg [cols]"""
import glob, sys
from PIL import Image, ImageDraw
src, out = sys.argv[1], sys.argv[2]
cols = int(sys.argv[3]) if len(sys.argv) > 3 else 3
fs = sorted(glob.glob(f"{src}/f_*.png"))
W, H = 640, 360
rows = (len(fs) + cols - 1) // cols
sheet = Image.new("RGB", (W * cols, H * rows))
for i, f in enumerate(fs):
    im = Image.open(f).convert("RGB").resize((W, H), Image.LANCZOS)
    n = int(f[-8:-4])
    ImageDraw.Draw(im).text((8, 8), f"t={(n - 1) / 60:.1f}s", fill=(255, 40, 40))
    sheet.paste(im, ((i % cols) * W, (i // cols) * H))
sheet.save(out, quality=88)

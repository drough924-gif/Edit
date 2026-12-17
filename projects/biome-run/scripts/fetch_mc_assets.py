"""Download the official Minecraft client from Mojang and extract the textures
this film uses into assets/mc/.

The textures belong to Mojang, so they are not committed to the repo
(assets/mc/ is in .gitignore). Run this once in any fresh checkout:

    python3 scripts/fetch_mc_assets.py            # latest release
    python3 scripts/fetch_mc_assets.py 1.21.4     # a specific version

What it extracts:
  assets/mc/<name>.png           every texture in textures/block/ (animated strips
                                 such as water or fire are cut to their first frame)
  assets/mc/colormap/<name>.png  grass.png and foliage.png: the biome tint maps
  assets/mc/sun.png, full_moon.png, clouds.png
"""
import hashlib, io, json, os, sys, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets", "mc")
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
TEX = "assets/minecraft/textures/"
EXTRA = {  # jar path under textures/ -> where it goes under assets/mc/
    "environment/celestial/sun.png": "sun.png",
    "environment/celestial/moon/full_moon.png": "full_moon.png",
    "environment/clouds.png": "clouds.png",
    "colormap/grass.png": "colormap/grass.png",
    "colormap/foliage.png": "colormap/foliage.png",
}


def get(url):
    with urllib.request.urlopen(url, timeout=180) as r:
        return r.read()


def main():
    from PIL import Image
    manifest = json.loads(get(MANIFEST))
    version = sys.argv[1] if len(sys.argv) > 1 else manifest["latest"]["release"]
    entry = next(v for v in manifest["versions"] if v["id"] == version)
    client = json.loads(get(entry["url"]))["downloads"]["client"]
    print(f"Minecraft {version}: downloading client ({client['size'] / 1e6:.0f} MB)")
    jar = get(client["url"])
    if hashlib.sha1(jar).hexdigest() != client["sha1"]:
        sys.exit("checksum mismatch, aborting")
    os.makedirs(os.path.join(OUT, "colormap"), exist_ok=True)
    n = 0
    with zipfile.ZipFile(io.BytesIO(jar)) as z:
        names = set(z.namelist())
        jobs = [(p, os.path.basename(p)) for p in sorted(names)
                if p.startswith(TEX + "block/") and p.endswith(".png")]
        jobs += [(TEX + k, v) for k, v in EXTRA.items()]
        for src, dst in jobs:
            im = Image.open(io.BytesIO(z.read(src))).convert("RGBA")
            w, h = im.size
            if src + ".mcmeta" in names and h > w and h % w == 0:
                im = im.crop((0, 0, w, w))          # animated strip: keep frame 0
            im.save(os.path.join(OUT, dst))
            n += 1
    with open(os.path.join(OUT, "VERSION"), "w") as f:
        f.write(version + "\n")
    print(f"extracted {n} textures to {os.path.abspath(OUT)}")


if __name__ == "__main__":
    main()

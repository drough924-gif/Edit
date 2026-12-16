"""Download the official Minecraft client from Mojang and extract the textures
this scene uses into assets/mc/.

The textures belong to Mojang, so they are not committed to the repo
(assets/mc/ is in .gitignore). Run this once in any fresh checkout:

    python3 scripts/fetch_mc_assets.py            # latest release
    python3 scripts/fetch_mc_assets.py 1.21.4     # a specific version
"""
import hashlib, io, json, os, sys, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets", "mc")
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
WANT = [
    "block/snow.png", "block/grass_block_snow.png", "block/dirt.png", "block/stone.png",
    "block/packed_ice.png", "block/blue_ice.png", "block/ice.png", "block/powder_snow.png",
    "block/spruce_log.png", "block/spruce_log_top.png", "block/spruce_leaves.png",
    "block/gravel.png", "block/calcite.png", "block/coarse_dirt.png",
    "environment/celestial/sun.png", "environment/celestial/moon/full_moon.png",
    "environment/clouds.png",
]


def get(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def main():
    manifest = json.loads(get(MANIFEST))
    version = sys.argv[1] if len(sys.argv) > 1 else manifest["latest"]["release"]
    entry = next(v for v in manifest["versions"] if v["id"] == version)
    client = json.loads(get(entry["url"]))["downloads"]["client"]
    print(f"Minecraft {version}: downloading client ({client['size'] / 1e6:.0f} MB)")
    jar = get(client["url"])
    if hashlib.sha1(jar).hexdigest() != client["sha1"]:
        sys.exit("checksum mismatch, aborting")
    os.makedirs(OUT, exist_ok=True)
    seen = set()
    with zipfile.ZipFile(io.BytesIO(jar)) as z:
        for rel in WANT:
            data = z.read("assets/minecraft/textures/" + rel)
            name = os.path.basename(rel)
            if name in seen:
                sys.exit(f"two textures would both be saved as {name}")
            seen.add(name)
            with open(os.path.join(OUT, name), "wb") as f:
                f.write(data)
    try:  # normalise palette / grey+tRNS PNGs to plain RGBA so every renderer reads alpha the same
        from PIL import Image
        for rel in WANT:
            p = os.path.join(OUT, os.path.basename(rel))
            Image.open(p).convert("RGBA").save(p)
    except ImportError:
        print("Pillow not installed: textures kept in their original PNG modes")
    with open(os.path.join(OUT, "VERSION"), "w") as f:
        f.write(version + "\n")
    print(f"extracted {len(WANT)} textures to {os.path.abspath(OUT)}")


if __name__ == "__main__":
    main()

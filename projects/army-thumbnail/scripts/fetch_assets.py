"""Fetch everything the thumbnail scene needs that is not in the repo.

1. The official Minecraft client from Mojang (sha1 checked); the textures the
   scene uses are extracted to assets/mc/textures/ keeping their game paths.
   They belong to Mojang, so they are never committed (see .gitignore).
2. The sky: "The Sky Is On Fire" HDRI by Poly Haven (CC0, polyhaven.com).

    python3 scripts/fetch_assets.py                     # latest release, 16k sky
    python3 scripts/fetch_assets.py --jar client.jar    # reuse a downloaded client jar
    python3 scripts/fetch_assets.py --sky 4k            # small sky for quick tests
"""
import argparse, hashlib, io, json, os, sys, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
MC = os.path.join(ROOT, "assets", "mc")
SKY = os.path.join(ROOT, "assets", "sky")
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
SKY_ID = "the_sky_is_on_fire"

ARMOR = ["diamond", "netherite", "iron", "gold", "leather", "leather_overlay", "chainmail"]
WANT = (
    [f"entity/player/wide/{n}.png" for n in
     ("steve", "alex", "ari", "efe", "kai", "makena", "noor", "sunny", "zuri")]
    + [f"entity/equipment/humanoid/{a}.png" for a in ARMOR]
    + [f"entity/equipment/humanoid_leggings/{a}.png" for a in ARMOR]
    + ["misc/enchanted_glint_armor.png", "misc/enchanted_glint_item.png"]
    + [f"item/{s}_sword.png" for s in ("diamond", "netherite", "iron", "golden")]
    + ["entity/banner/banner_base.png"]
    + [f"entity/banner/{p}.png" for p in
       ("base", "border", "skull", "flower", "rhombus", "stripe_bottom", "stripe_top",
        "triangles_bottom", "gradient", "circle", "curly_border", "cross", "straight_cross")]
    + ["entity/shield/shield_base.png", "entity/shield/shield_base_nopattern.png"]
    + [f"entity/shield/{p}.png" for p in ("base", "border", "skull", "flower", "rhombus", "cross")]
    + [f"block/{b}.png" for b in (
        "stone_bricks", "mossy_stone_bricks", "cracked_stone_bricks", "chiseled_stone_bricks",
        "stone", "cobblestone", "mossy_cobblestone", "andesite", "polished_andesite",
        "smooth_stone", "smooth_stone_slab_side", "sand", "sandstone", "sandstone_top",
        "sandstone_bottom", "gravel", "grass_block_top", "grass_block_side",
        "grass_block_side_overlay", "dirt", "dirt_path_top", "dirt_path_side", "coarse_dirt",
        "deepslate_tiles", "deepslate_bricks", "polished_deepslate", "dark_oak_planks",
        "dark_oak_log", "dark_oak_log_top", "spruce_planks", "spruce_log", "spruce_log_top",
        "spruce_leaves", "oak_log", "oak_log_top", "oak_leaves", "calcite", "tuff", "snow",
        "lantern", "glowstone", "shroomlight", "purple_wool", "cyan_wool", "black_wool",
        "gold_block", "polished_blackstone_bricks", "short_grass", "tall_grass_bottom",
        "tall_grass_top", "fern", "poppy", "dandelion", "cornflower", "oxeye_daisy")]
)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "army-thumbnail-build"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.read()


def fetch_textures(version, jar_path):
    if jar_path:
        jar = open(jar_path, "rb").read()
        print(f"using local client jar {jar_path}")
    else:
        manifest = json.loads(get(MANIFEST))
        version = version or manifest["latest"]["release"]
        entry = next(v for v in manifest["versions"] if v["id"] == version)
        client = json.loads(get(entry["url"]))["downloads"]["client"]
        print(f"Minecraft {version}: downloading client ({client['size'] / 1e6:.0f} MB)")
        jar = get(client["url"])
        if hashlib.sha1(jar).hexdigest() != client["sha1"]:
            sys.exit("checksum mismatch, aborting")
    from PIL import Image
    n = 0
    with zipfile.ZipFile(io.BytesIO(jar)) as z:
        names = set(z.namelist())
        if not version:  # read the version from the jar itself
            try:
                version = json.loads(z.read("version.json"))["id"]
            except Exception:
                version = "unknown"
        for rel in WANT:
            src = "assets/minecraft/textures/" + rel
            if src not in names:
                print(f"  missing in this version: {rel}")
                continue
            dst = os.path.join(MC, "textures", rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            # normalise palette / grey+tRNS PNGs to plain RGBA so every renderer reads alpha the same
            Image.open(io.BytesIO(z.read(src))).convert("RGBA").save(dst)
            n += 1
    with open(os.path.join(MC, "VERSION"), "w") as f:
        f.write(f"{version}\n")
    print(f"extracted {n} textures (Minecraft {version}) to {MC}")


def fetch_sky(res):
    os.makedirs(SKY, exist_ok=True)
    dst = os.path.join(SKY, f"{SKY_ID}_{res}.exr")
    if os.path.exists(dst):
        print(f"sky already here: {dst}")
        return
    files = json.loads(get(f"https://api.polyhaven.com/files/{SKY_ID}"))
    e = files["hdri"][res]["exr"]
    print(f"downloading {SKY_ID} {res} ({e['size'] / 1e6:.0f} MB, CC0 by Poly Haven)")
    data = get(e["url"])
    if hashlib.md5(data).hexdigest() != e["md5"]:
        sys.exit("sky checksum mismatch, aborting")
    with open(dst + ".part", "wb") as f:
        f.write(data)
    os.replace(dst + ".part", dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("version", nargs="?", help="Minecraft version (default: latest release)")
    ap.add_argument("--jar", help="use this client jar instead of downloading it")
    ap.add_argument("--sky", default="16k", help="sky resolution: 4k, 8k or 16k (default)")
    ap.add_argument("--no-sky", action="store_true")
    a = ap.parse_args()
    fetch_textures(a.version, a.jar)
    if not a.no_sky:
        fetch_sky(a.sky)


if __name__ == "__main__":
    main()

"""Download the field recordings used for the wind beds and the ice slide into assets/ambience/.

Only sounds whose Freesound page shows the CC0 licence are used: each page is checked
before its preview is downloaded, and the check is written to assets/ambience/sources.json
(make_audio.py copies it into CREDITS.txt). The files are Freesound's HQ previews.
They are not committed (assets/ambience/ is in .gitignore): run this once per checkout.

    python3 scripts/fetch_ambience.py
"""
import json, os, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets", "ambience")
CC0 = "creativecommons.org/publicdomain/zero/1.0"
SOUNDS = [
    dict(id=329037, user="a23spyro", preview="329037_5461008", key="open_wind",
         title="Winter Wind Mash-Up fast 2", role="wind over the open snow"),
    dict(id=717552, user="TRP", preview="717552_97550", key="tree_wind",
         title="220328 Wind in trees, med gusts, winter, dry leaves, branches only, EM272st, Toronto",
         role="wind in the spruce grove"),
    dict(id=488508, user="03Thib", preview="488508_9195864", key="boot_slide",
         title="slide.wav (human sliding on ice with boots)", role="his boots hitting the frozen pond"),
    dict(id=420392, user="Magdaadga", preview="420392_8376753", key="long_slides",
         title="Sliding on a frozen asphalt road.wav", role="the long glide across the pond"),
]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "snow-run-build/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except Exception as e:  # network hiccup: back off and retry
            if attempt == 3:
                raise
            print(f"  retry {url}: {e}")
            time.sleep(2 ** (attempt + 1))


def main():
    os.makedirs(OUT, exist_ok=True)
    sources = []
    for s in SOUNDS:
        page = f"https://freesound.org/people/{s['user']}/sounds/{s['id']}/"
        html = get(page).decode("utf-8", "replace")
        if CC0 not in html:
            raise SystemExit(f"{page} no longer shows CC0: pick another recording")
        path = os.path.join(OUT, s["key"] + ".mp3")
        if not os.path.exists(path):
            url = f"https://cdn.freesound.org/previews/{s['id'] // 1000}/{s['preview']}-hq.mp3"
            data = get(url)
            with open(path, "wb") as fh:
                fh.write(data)
            print(f"{s['key']}: {len(data) / 1e6:.1f} MB from {url}")
        sources.append(dict(s, page=page, license="CC0 1.0 (public domain dedication)",
                            checked=time.strftime("%Y-%m-%d"), file=os.path.basename(path)))
    with open(os.path.join(OUT, "sources.json"), "w") as fh:
        json.dump(sources, fh, indent=1)
    print(f"{len(sources)} CC0 recordings ready in {os.path.normpath(OUT)}")


if __name__ == "__main__":
    main()

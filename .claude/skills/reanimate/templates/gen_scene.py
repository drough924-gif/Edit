#!/usr/bin/env python3
"""gen_scene.py: write a HyperFrames "camera over a board" scene.

A spotlit pin board sits on a 3D plane. A virtual camera pushes in, glides and
pulls out over it while items appear: a paper card with typed lines, polaroids,
a sticky note, pins, red strings that draw between pins and a red circle that
draws around one photo.

Run it from the project folder (the folder with index.html):
  python3 gen_scene.py                 # 1080x1920, 4 s
  python3 gen_scene.py --duration 6 --width 1920 --height 1080

It writes:
  index.html                 root composition that hosts the scene
  compositions/scene.html    the scene (styles, markup, GSAP timeline)
  assets/*.svg               placeholder textures and photos (generated, no real images)

Edit the CONFIG block below to match your reference: board items, camera
keyframes, colours and timing. Every timing value is in seconds.

Fonts: nothing is bundled. Drop free fonts into assets/fonts/ (for example
SpecialElite-Regular.ttf and PermanentMarker-Regular.ttf from Google Fonts) and
they get an @font-face rule automatically. Without them the scene falls back to
generic monospace and cursive families.
"""
import argparse
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- CONFIG
CONFIG = {
    "board": {"w": 1400, "h": 1000, "frame": 26, "cork": "#8A6A48", "frame_color": "#3B2A1C"},
    "room": {"bg": "#060504", "spot": "rgba(255,226,180,0.34)"},
    "colors": {"paper": "#EFE8D8", "ink": "#2A2622", "sticky": "#E9D27A", "pin": "#C9302C",
               "string": "#B3201C", "marker": "#D21F1F"},
    # Camera keyframes. cx, cy = point on the board at screen centre (board pixels),
    # s = zoom, rx = tilt back (deg), rz = roll (deg). Each key eases from the previous one.
    "camera": [
        {"t": 0.0, "cx": 700, "cy": 520, "s": 0.66, "rx": 30, "rz": -7},
        {"t": 1.1, "cx": 400, "cy": 420, "s": 1.45, "rx": 22, "rz": -3, "ease": "power2.inOut"},
        {"t": 2.7, "cx": 1010, "cy": 640, "s": 1.55, "rx": 20, "rz": 2, "ease": "sine.inOut"},
        {"t": 4.0, "cx": 700, "cy": 520, "s": 0.82, "rx": 27, "rz": -5, "ease": "power2.inOut"},
    ],
    "paper": {"x": 110, "y": 110, "w": 520, "h": 680, "rot": -2.0, "title": "CASE FILE 07",
              "lines": ["Subject: PLACEHOLDER", "Last seen: 21:40, PIER 4", "Witness: NONE",
                        "Status: OPEN", "Notes: check the photos"],
              "type_start": 0.35, "type_per_line": 0.32},
    "polaroids": [
        {"id": "photo-a", "x": 790, "y": 120, "w": 300, "h": 360, "rot": 4, "label": "SUSPECT A",
         "tint": ["#5B6B7A", "#2E3742"], "enter": None},
        {"id": "photo-b", "x": 900, "y": 540, "w": 290, "h": 350, "rot": -5, "label": "SUSPECT B",
         "tint": ["#7A5B52", "#3C2A26"], "enter": 1.25},
    ],
    "sticky": {"x": 500, "y": 760, "w": 230, "h": 200, "rot": 7, "text": "WHO?", "enter": 1.7},
    # pins in board pixels; strings join pins by index
    "pins": [[370, 128], [940, 136], [1045, 556], [615, 772], [160, 760]],
    "strings": [[0, 1, 1.45], [1, 2, 1.75], [0, 3, 2.05], [3, 2, 2.35], [4, 3, 2.6]],  # from, to, start s
    "string_dur": 0.45,
    "circle": {"target": "photo-b", "start": 3.0, "dur": 0.55},
    "fonts": {  # family -> file inside assets/fonts/ ; generic fallback is used when the file is missing
        "type": ["Special Elite", "SpecialElite-Regular.ttf", "monospace"],
        "marker": ["Permanent Marker", "PermanentMarker-Regular.ttf", "cursive"],
    },
}
# ---------------------------------------------------------------- end CONFIG


def svg_cork(c):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400" viewBox="0 0 400 400">
<filter id="n" x="0" y="0" width="100%" height="100%">
  <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="3" seed="7" stitchTiles="stitch"/>
  <feColorMatrix values="0 0 0 0 0.25  0 0 0 0 0.16  0 0 0 0 0.08  0 0 0 0.55 0"/>
</filter>
<filter id="s" x="0" y="0" width="100%" height="100%">
  <feTurbulence type="fractalNoise" baseFrequency="0.05" numOctaves="2" seed="3" stitchTiles="stitch"/>
  <feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0.35 0"/>
</filter>
<rect width="400" height="400" fill="{c}"/>
<rect width="400" height="400" filter="url(#s)"/>
<rect width="400" height="400" filter="url(#n)"/>
</svg>"""


def svg_paper(c):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300" viewBox="0 0 300 300">
<filter id="g" x="0" y="0" width="100%" height="100%">
  <feTurbulence type="fractalNoise" baseFrequency="0.7" numOctaves="2" seed="11" stitchTiles="stitch"/>
  <feColorMatrix values="0 0 0 0 0.4  0 0 0 0 0.33  0 0 0 0 0.22  0 0 0 0.12 0"/>
</filter>
<rect width="300" height="300" fill="{c}"/>
<rect width="300" height="300" filter="url(#g)"/>
</svg>"""


def svg_photo(top, bottom, label):
    """A placeholder photo: gradient, soft light and a plain silhouette. Not a real person."""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400" viewBox="0 0 400 400">
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>
  <radialGradient id="l" cx="0.35" cy="0.3" r="0.7"><stop offset="0" stop-color="#fff" stop-opacity="0.35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>
</defs>
<rect width="400" height="400" fill="url(#bg)"/>
<rect width="400" height="400" fill="url(#l)"/>
<circle cx="200" cy="165" r="70" fill="#1A1C20" opacity="0.85"/>
<path d="M60 400 C 70 290, 140 250, 200 250 C 260 250, 330 290, 340 400 Z" fill="#1A1C20" opacity="0.85"/>
<text x="200" y="385" text-anchor="middle" font-family="monospace" font-size="22" fill="#ffffff" opacity="0.5">{label}</text>
</svg>"""


def font_css(project):
    css, fam = [], {}
    for key, (family, file, generic) in CONFIG["fonts"].items():
        if os.path.exists(os.path.join(project, "assets", "fonts", file)):
            css.append(f'@font-face {{ font-family: "{family}"; src: url("assets/fonts/{file}"); font-display: block; }}')
            fam[key] = f'"{family}", {generic}'
        else:
            fam[key] = generic
    return "\n".join(css), fam


def ellipse_path(x, y, w, h):
    """A hand-drawn style loop around a box: slightly more than one turn, a bit uneven."""
    cx, cy, rx, ry = x + w / 2, y + h / 2, w * 0.62, h * 0.58
    return (f"M {cx - rx * 0.2:.0f} {cy - ry:.0f} "
            f"C {cx + rx * 0.9:.0f} {cy - ry * 1.08:.0f}, {cx + rx * 1.08:.0f} {cy + ry * 0.8:.0f}, {cx + rx * 0.05:.0f} {cy + ry:.0f} "
            f"C {cx - rx * 1.0:.0f} {cy + ry * 1.05:.0f}, {cx - rx * 1.1:.0f} {cy - ry * 0.75:.0f}, {cx - rx * 0.05:.0f} {cy - ry * 0.98:.0f} "
            f"C {cx + rx * 0.5:.0f} {cy - ry * 1.02:.0f}, {cx + rx * 0.75:.0f} {cy - ry * 0.85:.0f}, {cx + rx * 0.85:.0f} {cy - ry * 0.6:.0f}")


def string_path(a, b):
    """A string between two pins with a little sag."""
    (x1, y1), (x2, y2) = a, b
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2 + max(18, abs(x2 - x1) * 0.06)
    return f"M {x1} {y1} Q {mx:.0f} {my:.0f} {x2} {y2}"


def build(W, H, D, project):
    C, B, col = CONFIG, CONFIG["board"], CONFIG["colors"]
    font_rules, fam = font_css(project)
    P = C["paper"]

    paper_lines = "\n".join(
        f'        <div class="ln" id="ln{i}">{t}</div>' for i, t in enumerate(P["lines"]))
    polas = "\n".join(
        f'      <div class="pola" id="{p["id"]}" style="left:{p["x"]}px;top:{p["y"]}px;width:{p["w"]}px;height:{p["h"]}px;'
        + ("" if p["enter"] is not None else f'transform:rotate({p["rot"]}deg);') + '">'
        f'<div class="ph" style="background-image:url(assets/{p["id"]}.svg)"></div><div class="cap">{p["label"]}</div></div>'
        for p in C["polaroids"])
    S = C["sticky"]
    pins = "\n".join(f'      <div class="pin" style="left:{x - 11}px;top:{y - 11}px"></div>' for x, y in C["pins"])
    strings = "\n".join(
        f'        <path class="str" id="str{i}" pathLength="1" d="{string_path(C["pins"][a], C["pins"][b])}"/>'
        for i, (a, b, _) in enumerate(C["strings"]))
    tgt = next(p for p in C["polaroids"] if p["id"] == C["circle"]["target"])
    circle = f'        <path class="mark" id="mark" pathLength="1" d="{ellipse_path(tgt["x"], tgt["y"], tgt["w"], tgt["h"])}"/>'

    cam0 = C["camera"][0]
    js_cam = json.dumps(C["camera"])
    js_str = json.dumps(C["strings"])
    js_pola = json.dumps([p for p in C["polaroids"] if p["enter"] is not None])

    scene = f"""<template>
  <style>
{font_rules}
#scene-root {{ position: absolute; inset: 0; overflow: hidden; background: {C["room"]["bg"]}; }}
#room {{ position: absolute; inset: 0; background: radial-gradient(ellipse 70% 45% at 50% 42%, #2a1f16 0%, #120d09 55%, {C["room"]["bg"]} 100%); }}
#view {{ position: absolute; inset: 0; perspective: {int(max(W, H) * 1.1)}px; perspective-origin: 50% 40%; }}
#cam {{ position: absolute; left: 0; top: 0; width: {B["w"]}px; height: {B["h"]}px; transform-origin: 0 0; transform-style: preserve-3d; }}
#corkboard {{ position: absolute; left: 0; top: 0; width: {B["w"]}px; height: {B["h"]}px; border-radius: 6px;
  background-color: {B["cork"]}; background-image: url(assets/cork.svg); background-size: 400px 400px;
  box-shadow: 0 0 0 {B["frame"]}px {B["frame_color"]}, 0 0 0 {B["frame"] + 3}px #1a120b, 0 60px 120px rgba(0,0,0,.75); }}
#pool {{ position: absolute; inset: -{B["frame"]}px; pointer-events: none;
  background: radial-gradient(ellipse 55% 60% at 50% 45%, rgba(255,230,190,.16) 0%, rgba(0,0,0,0) 55%, rgba(0,0,0,.55) 100%); }}
.paper {{ position: absolute; background-color: {col["paper"]}; background-image: url(assets/paper.svg); background-size: 300px 300px;
  box-shadow: 0 10px 24px rgba(0,0,0,.45); padding: 46px 44px; color: {col["ink"]}; font-family: {fam["type"]}; }}
.paper h1 {{ font-size: 46px; letter-spacing: .06em; font-weight: 400; border-bottom: 3px solid {col["ink"]}; padding-bottom: 14px; margin-bottom: 30px; }}
.ln {{ font-size: 29px; line-height: 1.85; white-space: nowrap; }}
.pola {{ position: absolute; background: #F4F1EA; padding: 16px 16px 0; box-shadow: 0 12px 26px rgba(0,0,0,.5); }}
.pola .ph {{ width: 100%; height: 74%; background-size: cover; background-position: center; }}
.pola .cap {{ font-family: {fam["marker"]}; font-size: 30px; color: #222; text-align: center; padding-top: 14px; }}
.sticky {{ position: absolute; background: {col["sticky"]}; box-shadow: 0 10px 18px rgba(0,0,0,.4); display: flex; align-items: center; justify-content: center;
  font-family: {fam["marker"]}; font-size: 64px; color: #2b2210; transform-origin: 50% 0; }}
.pin {{ position: absolute; width: 22px; height: 22px; border-radius: 50%; background: radial-gradient(circle at 35% 30%, #ff8a80 0%, {col["pin"]} 45%, #5a0f0c 100%);
  box-shadow: 3px 5px 6px rgba(0,0,0,.55); }}
#strings, #marks {{ position: absolute; left: 0; top: 0; overflow: visible; }}
.str {{ fill: none; stroke: {col["string"]}; stroke-width: 4; stroke-linecap: round; stroke-dasharray: 1 1.2; stroke-dashoffset: 1.1; }}
.mark {{ fill: none; stroke: {col["marker"]}; stroke-width: 9; stroke-linecap: round; stroke-linejoin: round; stroke-dasharray: 1 1.2; stroke-dashoffset: 1.1; opacity: .92; }}
#spot {{ position: absolute; inset: 0; pointer-events: none;
  background: radial-gradient(ellipse 60% 38% at 50% 40%, {C["room"]["spot"]} 0%, rgba(0,0,0,0) 60%),
              radial-gradient(ellipse 90% 70% at 50% 45%, rgba(0,0,0,0) 40%, rgba(0,0,0,.8) 100%); mix-blend-mode: normal; }}
  </style>
  <div id="scene-root" data-composition-id="scene" data-width="{W}" data-height="{H}" data-layout-allow-overflow>
    <div id="room"></div>
    <div id="view">
      <div id="cam">
        <div id="corkboard"></div>
        <div class="paper" id="casefile" style="left:{P["x"]}px;top:{P["y"]}px;width:{P["w"]}px;height:{P["h"]}px;transform:rotate({P["rot"]}deg)">
          <h1>{P["title"]}</h1>
{paper_lines}
        </div>
{polas}
        <div class="sticky" id="note" style="left:{S["x"]}px;top:{S["y"]}px;width:{S["w"]}px;height:{S["h"]}px">{S["text"]}</div>
        <svg id="strings" width="{B["w"]}" height="{B["h"]}" viewBox="0 0 {B["w"]} {B["h"]}">
{strings}
        </svg>
        <svg id="marks" width="{B["w"]}" height="{B["h"]}" viewBox="0 0 {B["w"]} {B["h"]}">
{circle}
        </svg>
{pins}
        <div id="pool"></div>
      </div>
    </div>
    <div id="spot"></div>
  </div>
  <script>
    (function () {{
      const W = {W}, H = {H}, DUR = {D};
      const KEYS = {js_cam};
      const STRINGS = {js_str};
      const DROPS = {js_pola};
      const camEl = document.querySelector("#cam");
      const cam = Object.assign({{}}, KEYS[0]);
      // camera = translate to screen centre, tilt, roll, zoom, then move the look-at point to the origin
      const applyCam = () => {{
        camEl.style.transform = `translate(${{W / 2}}px, ${{H / 2}}px) rotateX(${{cam.rx}}deg) rotateZ(${{cam.rz}}deg) scale(${{cam.s}}) translate(${{-cam.cx}}px, ${{-cam.cy}}px)`;
      }};
      applyCam();

      const tl = gsap.timeline({{ paused: true, onUpdate: applyCam }});
      for (let i = 1; i < KEYS.length; i++) {{
        const k = KEYS[i], p = KEYS[i - 1];
        tl.to(cam, {{ cx: k.cx, cy: k.cy, s: k.s, rx: k.rx, rz: k.rz, duration: k.t - p.t, ease: k.ease || "power2.inOut", onUpdate: applyCam }}, p.t);
      }}

      // typed lines: reveal left to right in character steps
      document.querySelectorAll("#casefile .ln").forEach((el, i) => {{
        const n = Math.max(el.textContent.length, 1);
        tl.fromTo(el, {{ clipPath: "inset(0 100% 0 0)" }}, {{ clipPath: "inset(0 0% 0 0)", duration: {P["type_per_line"]}, ease: `steps(${{n}})` }},
          {P["type_start"]} + i * {P["type_per_line"]});
      }});

      // polaroids that drop in: fromTo with the FULL transform (rotation + scale), never a partial tween
      DROPS.forEach((p) => {{
        tl.fromTo("#" + p.id, {{ opacity: 0, y: -60, rotation: p.rot - 10, scale: 1.18 }},
          {{ opacity: 1, y: 0, rotation: p.rot, scale: 1, duration: 0.45, ease: "back.out(1.6)" }}, p.enter);
      }});

      // sticky note slaps on: rotation and scaleY in one tween
      tl.fromTo("#note", {{ opacity: 0, rotation: {S["rot"]} - 12, scaleY: 0.2 }},
        {{ opacity: 1, rotation: {S["rot"]}, scaleY: 1, duration: 0.35, ease: "power3.out" }}, {S["enter"]});

      // strings draw between pins
      STRINGS.forEach((s, i) => {{
        tl.fromTo("#str" + i, {{ strokeDashoffset: 1.1 }}, {{ strokeDashoffset: 0, duration: {C["string_dur"]}, ease: "power1.inOut" }}, s[2]);
      }});

      // red marker circle draws around the target photo
      tl.fromTo("#mark", {{ strokeDashoffset: 1.1 }}, {{ strokeDashoffset: 0, duration: {C["circle"]["dur"]}, ease: "power2.out" }}, {C["circle"]["start"]});

      tl.set({{}}, {{}}, DUR - 0.001);  // pin the timeline length to the composition length
      window.__timelines = window.__timelines || {{}};
      window.__timelines["scene"] = tl;
    }})();
  </script>
</template>
"""

    index = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={W}, height={H}" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: {W}px; height: {H}px; overflow: hidden; background: #000; }}
      #root {{ position: relative; width: 100%; height: 100%; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{D}" data-width="{W}" data-height="{H}">
      <!-- host id "scene" matches the composition id; nothing inside the scene may reuse it -->
      <div id="scene" data-composition-id="scene" data-composition-src="compositions/scene.html"
           data-start="0" data-duration="{D}" data-track-index="1" data-width="{W}" data-height="{H}"></div>
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      window.__timelines["main"] = gsap.timeline({{ paused: true }});
    </script>
  </body>
</html>
"""
    return index, scene


def main():
    ap = argparse.ArgumentParser(description="Write a HyperFrames camera-over-a-board scene (index.html, compositions/scene.html, assets/*.svg).")
    ap.add_argument("--project", default=HERE, help="project folder to write into (default: this script's folder)")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    ap.add_argument("--duration", type=float, default=4.0, help="seconds (camera keys are scaled to fit)")
    a = ap.parse_args()

    last = CONFIG["camera"][-1]["t"]
    if a.duration != last:  # stretch every timing to the new length
        k = a.duration / last
        for key in CONFIG["camera"]:
            key["t"] = round(key["t"] * k, 3)
        for s in CONFIG["strings"]:
            s[2] = round(s[2] * k, 3)
        for p in CONFIG["polaroids"]:
            if p["enter"] is not None:
                p["enter"] = round(p["enter"] * k, 3)
        CONFIG["sticky"]["enter"] = round(CONFIG["sticky"]["enter"] * k, 3)
        CONFIG["circle"]["start"] = round(CONFIG["circle"]["start"] * k, 3)
        CONFIG["paper"]["type_start"] = round(CONFIG["paper"]["type_start"] * k, 3)

    os.makedirs(os.path.join(a.project, "compositions"), exist_ok=True)
    os.makedirs(os.path.join(a.project, "assets", "fonts"), exist_ok=True)
    col = CONFIG["colors"]
    files = {
        "assets/cork.svg": svg_cork(CONFIG["board"]["cork"]),
        "assets/paper.svg": svg_paper(col["paper"]),
    }
    for p in CONFIG["polaroids"]:
        files[f"assets/{p['id']}.svg"] = svg_photo(p["tint"][0], p["tint"][1], p["label"])
    index, scene = build(a.width, a.height, a.duration, a.project)
    files["index.html"] = index
    files["compositions/scene.html"] = scene
    for rel, text in files.items():
        with open(os.path.join(a.project, rel), "w") as f:
            f.write(text)
        print("wrote", rel)


if __name__ == "__main__":
    main()

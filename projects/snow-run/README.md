# snow-run

An 18-second Blender animation. A blocky player with your skin walks out of a snowy plain
and speeds up to a sprint. The run goes past an igloo, through a field of ice spikes, over
snowy slopes and into a spruce grove at sunset. At the end of the grove the forest opens
onto a frozen valley. He skids to a stop, the music cuts out, night falls with an aurora
and a rising moon, and he turns to the camera, breathing out in the cold.

Everything is built by code: the voxel world, the player rig, the camera, the light and the
soundtrack. Minecraft block textures are fetched from Mojang at build time and are never
committed.

## Pipeline

| step | command | output |
|---|---|---|
| build the scene and calibrate exposure and fog | `bash scripts/build_all.sh` | `out/snow_run.blend` |
| make the source sounds (once) | `bash scripts/make_sfx.sh` | `assets/sfx/*.wav` |
| mix the soundtrack | `python3 scripts/make_audio.py` | `out/soundtrack.wav` |
| quick motion preview | `blender -b out/snow_run.blend --python scripts/render.py -- --range 1-1080 --step 2 --scale 33 --samples 8 --out out/preview` | `out/preview/` |
| final frames, odd frames first | `bash scripts/render_final.sh` (runs `render.py --range 1-1080 --step 2 --samples 20`, then `--range 2-1080`) | `out/frames/`, `out/final.log` |
| encode | `bash scripts/encode.sh preview \| 30 \| 60 \| 4k` | `out/*.mp4` |

`render.py` can be resumed: frames already on disk are skipped, and each frame is
written under a temporary name first, so a stopped job never leaves half a frame.
`--limit N` stops after N frames, which keeps one job inside a time budget.

## How it fits together

- **`timeline.py` is the single source of truth.** It holds the speed ramp, the gait and
  every footfall, the sun and moon paths, the camera path, the biome borders and where the
  close-up spike and trunks stand. The scene (inside Blender) and the soundtrack (system
  Python) both import it, so each footstep, pass-by whoosh and breath lands on its frame.
- **Camera.** It tracks him from the side, a little below eye level. It lags behind as he
  accelerates and runs on a little when he brakes, with a slight handheld wobble that
  settles once he stops. At the end it pushes in from 7.6 m to 4.3 m while he turns, and
  focus follows his face.
- **Light.** A physical sky (multiple scattering) moves through day, sunset and dusk to
  night, with an aurora and stars added in the world shader. Aerial fog takes its colour
  from the horizon. `calibrate.py` keys the exposure through the shot, so the night stays
  dark but readable instead of being pushed back up to daylight brightness.
- **Frames** are 16-bit PNGs, so the night-sky gradients keep their smoothness until the
  final encode.
- **Sound.** All source sounds come from [earshot](https://github.com/Leonxlnx/earshot) 1.0.0
  (`make_sfx.sh` regenerates them exactly). `make_audio.py` places them from the timeline:
  - every footfall, with snow crunch and powder layers
  - a scrape on each braking step
  - wind in the open and in the trees, plus a rush of air that grows with speed
  - a whoosh as each close object passes the lens
  - panting after the stop and the two cold breaths
  - a score that steps with his feet, stops dead on the brake and opens into a Dmaj9 at night

  The mix is mastered to about -14.5 LUFS, with a look-ahead limiter at -1.5 dBFS.
  earshot's critique against professional reference films rates it launch-grade (20 of 22
  metrics in range).

## Render budget

The machine this was made on has 4 CPU cores and no GPU. In Cycles at 1920×1080 with
20 adaptive samples and OIDN denoising, a frame takes about 65 s. 32 samples took about
95 s, and the 20-sample result could not be told apart from it. So:

- **1080p at 60 fps**, 1080 frames: about 20 hours. The odd frames are rendered first, so
  a complete 30 fps cut exists after about 10 hours.
- **4K** is an upscale of the 1080p render and is labelled as such. Native 4K is about 4×
  the pixels and would take weeks here.
- **240 fps** is not rendered: phones display at most 120 Hz and YouTube plays at most
  60 fps.

## Files

- `scripts/build_scene.py`: the world, the player, the materials, the camera rig, the
  lights and the particles (snowfall, breath)
- `scripts/calibrate.py`: fog colour from the horizon, exposure keys
- `scripts/timeline.py`: timing (see above)
- `scripts/render.py`: frame rendering
- `scripts/render_final.sh`: the final render, odd frames first
- `scripts/contact_sheet.py`: contact sheets for review
- `scripts/make_sfx.sh`: generates the source sounds
- `scripts/make_audio.py`: the soundtrack mix
- `scripts/encode.sh`: the MP4 encodes
- `assets/skin.png`: the player skin

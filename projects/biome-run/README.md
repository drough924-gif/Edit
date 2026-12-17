# biome-run

A 60-second Blender animation. A blocky player with your skin runs through every overworld
biome in one unbroken tracking shot, from sunrise to night.

| time | biome |
|---|---|
| 0.0 s | **beach** at sunrise, the sun coming up over the sea; he walks, then starts to run |
| 4.7 s | **plains** with sunflowers, and a plank bridge over a river (6.5 s) |
| 8.1 s | **flower forest** |
| 11.3 s | **cherry grove**, petals falling |
| 14.5 s | **birch forest** |
| 17.4 s | **dark forest** with huge mushrooms |
| 20.5 s | **pale garden** with hanging moss |
| 22.6 s | **swamp** with lily pads |
| 25.1 s | **mangrove swamp**, mud underfoot |
| 27.6 s | **jungle** under the giant trees |
| 30.6 s | **bamboo jungle** |
| 32.6 s | **savanna** with acacias |
| 35.6 s | **desert** with a pyramid |
| 38.6 s | **badlands**, striped terracotta mesas |
| 41.8 s | **mushroom fields** by the sea |
| 44.6 s | **taiga** as the sun sets |
| 47.6 s | **meadow** below the peaks at dusk |
| 50.8 s | **snowy plains** with ice spikes and an igloo in the blue hour |

He brakes on the snow at 52.6 s and stops at 54.6 s by a frozen lake. Night falls, the
stars and an aurora come out over the moon, the music stops dead and comes back as he turns
to the camera and breathes out in the cold.

Everything is built by code: the voxel world (`world.py`, plain numpy), the player rig, the
camera, the light and the soundtrack. The block textures come from the Minecraft 26.4 client
jar, which `fetch_mc_assets.py` downloads from Mojang at build time. They are never
committed.

## Render it on your gaming PC

You need [Blender 5.3](https://www.blender.org/download/) (or newer), Python 3 with
`numpy` and `pillow`, `ffmpeg`, and for the sound [earshot](https://github.com/Leonxlnx/earshot)
1.0.0 (its page says how to install it).

```bash
bash scripts/build_all.sh                 # textures, world, scene, exposure (about 6 min)
bash scripts/make_sfx.sh                  # the source sounds (once, about 8 min)
python3 scripts/make_audio.py             # the soundtrack -> out/soundtrack.wav
GPU=auto SAMPLES=64 bash scripts/render_final.sh   # the frames, on the graphics card
bash scripts/encode.sh 60                 # -> out/biome_run_1080p60.mp4
bash scripts/encode.sh 4k                 # -> out/biome_run_2160p60_upscaled.mp4
```

`GPU=auto` picks OptiX or CUDA (NVIDIA), HIP (AMD), Metal (Apple) or oneAPI (Intel) and
falls back to the CPU if none is found. A current NVIDIA card with OptiX should take a few
seconds per 1080p frame, so the full 60 fps film (3600 frames) is a matter of hours. The
job can be stopped and started again: finished frames are skipped. The odd frames come
first, so after half the time `bash scripts/encode.sh 30` already gives a complete 30 fps
film.

For a native 4K render, add `--scale 200` to the `render.py` call in `render_final.sh`.

## Pipeline

| step | command | output |
|---|---|---|
| world, scene, exposure and fog | `bash scripts/build_all.sh` (`--reuse` re-keys from the saved probes in seconds) | `out/biome_run.blend`, `out/map.png` |
| source sounds (once) | `bash scripts/make_sfx.sh` | `assets/sfx/*.wav` |
| soundtrack | `python3 scripts/make_audio.py [--stems] [--report]` | `out/soundtrack.wav` |
| motion preview, 15 fps | `blender -b out/biome_run.blend --python scripts/render.py -- --range 1-3600 --step 4 --scale 20 --samples 4 --out out/preview` | `out/preview/` |
| final frames, odd frames first | `bash scripts/render_final.sh` | `out/frames/`, `out/final.log` |
| encode | `bash scripts/encode.sh preview \| sofar DIR \| full DIR \| 30 \| 60 \| 4k` | `out/*.mp4` |

`render.py` can be resumed: frames already on disk are skipped, and each frame is written
under a temporary name first, so a stopped job never leaves half a frame. `--limit N` stops
after N frames.

## How it fits together

- **`timeline.py` is the single source of truth.** It holds the speed ramp, the gait and
  every footfall, the biome cue times, the sun and moon paths, the camera path and where
  the things that pass the lens stand. The world, the scene (inside Blender) and the
  soundtrack (system Python) all import it, so every border, footstep and whoosh lands on
  its frame.
- **World.** `world.py` lays the biomes along the run as bands that cross the path at their
  cue times, with smooth height blending and noise-dithered borders, and builds only what
  the camera can see. Trees, huge mushrooms, mangrove roots, ice spikes, the igloo and the
  pyramid are voxel structures; plants are crossed quads. Grass, leaves and water are tinted
  per biome like the game does. `python3 scripts/world.py out/map.png` draws the map.
- **Camera.** It tracks him from the side, a little below eye level, rises in the cherry
  grove and the badlands, drops low under the jungle giants and looks up at the peaks in
  the meadow. It lags behind as he accelerates and runs on a little when he brakes, with a
  slight handheld wobble. A tree, a bamboo stalk, a cactus, a spruce and an ice spike pass
  right in front of the lens as wipes. At the end it pushes in while he turns, and focus
  follows his face.
- **Light.** A physical sky moves from sunrise over the sea through noon to sunset, the blue
  hour and night with stars, an aurora and the moon. Aerial fog takes its colour from the
  horizon, shaded under the canopies. `calibrate.py` probes the brightness every half second
  and keys the exposure, so forests read as shade, the blue hour stays visible and the night
  stays dark but readable. The moon, the stars, the aurora, the bloom threshold and the fill
  light on the player are keyed to what the viewer sees, whatever the exposure.
- **Frames** are 16-bit PNGs, so the sky gradients keep their smoothness until the encode.
- **Sound.** All source sounds come from earshot 1.0.0 (`make_sfx.sh` regenerates them
  exactly). `make_audio.py` places them from the timeline:
  - a step on every footfall, on the ground under him (sand, grass, the plank bridge, mud,
    snow), with leaves and twigs in the woods, and a scrape on each braking step
  - a bed of sound per biome, cross-faded at its border: waves, birds, the river under the
    bridge, frogs, the jungle, wind in the bamboo, hot desert wind and blown sand, crickets
    at dusk, mountain wind in the snow
  - a bird flying off, bees, crows, frogs, parrots, owls at dusk, ice cracking and a far
    wolf once he has stopped
  - a rush of air as each wipe passes the lens, and the rush of his speed
  - panting after the stop and the two cold breaths
  - a score that runs with his feet: one chord and one instrument per biome (felt piano,
    harp, koto, pizzicato, marimba, kalimba, handpan, nylon guitar, music box, celesta),
    over pads and an upright bass. It stops dead when he brakes and opens into a D 6/9 under
    the aurora.

  The mix is music-led, mastered to -14.5 LUFS with a look-ahead limiter at -2 dBFS.

## Render budget on this machine

The machine this was made on has 4 CPU cores and no GPU. In Cycles at 1920×1080 with 16
samples and OIDN denoising, a frame takes about 62 s (960×540: about 16 s). The full film at
1080p and 30 fps would be about 31 hours here, at 60 fps about 62 hours, so this is the film
to render on a graphics card (see above). Fewer bounces, no motion blur or adaptive
thresholds saved at most 15%.

## Files

- `scripts/world.py`: terrain, biomes, trees and structures, plants, the path surface
- `scripts/build_scene.py`: materials, the player, the camera rig, lights, sky, particles
  (snowfall, cherry petals, kicked-up sand, dirt, mud and snow, breath), render settings
- `scripts/calibrate.py`: fog colour from the horizon, exposure keys, display-referred keys
- `scripts/timeline.py`: timing (see above)
- `scripts/render.py`: frame rendering, CPU or GPU
- `scripts/render_final.sh`: the final render, odd frames first
- `scripts/encode.sh`: MP4s
- `scripts/contact_sheet.py`: contact sheets for review
- `scripts/fetch_mc_assets.py`: the block textures from the Minecraft client jar
- `scripts/make_sfx.sh`: generates the source sounds
- `scripts/make_audio.py`: the soundtrack mix

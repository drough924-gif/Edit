# Army thumbnail (SMP style)

A YouTube thumbnail in the style of an SMP "war finale": the customer's skin stands on a rock spire at
the head of a sand road. The road runs between two huge armies to a castle in front of a burning
sunset. On the left is the diamond army with light-blue banners. On the right is the enchanted purple
army with skull banners. Everything is a real 3D scene, rendered with Blender Cycles from the game's own
textures. It is not a painting and not AI generated.

## Deliverables

The finished images are committed in `deliverables/`. A fresh build writes them to `out/`, which is
not in git, together with these files:

| File | Use |
| --- | --- |
| `thumbnail_1280x720.jpg` | Upload this one to YouTube: 16:9, under the 2 MB limit |
| `thumbnail_4k.png` | Master, 3840x2160, lossless |
| `thumbnail_4k.jpg` | 3840x2160 JPEG (quality 95) for other platforms |
| `render_4k.png`, `hero_mask.png` | Ungraded 16-bit render and the hero's mask, kept for re-grading |

## Rebuild

```sh
python3 scripts/fetch_assets.py --sky 16k     # game textures (from the official client jar) + sky
python3 scripts/fetch_assets.py --sky 4k      # the 4k sky is used for the haze colour and previews
scripts/render_final.sh                       # build, then render the beauty pass and hero mask (~40 min, 4 CPU cores)
blender -b --factory-startup --python scripts/grade.py -- \
    --in out/render_4k.png --mask out/hero_mask.png --out out/thumbnail_4k.png
python3 scripts/export.py                     # JPEGs + out/review_small.png (feed and sidebar sizes)
```

`variants/armies-everywhere.patch` is an unfinished variant, set aside at the customer's request.
In it the armies cover all the level ground, out to the frame edges and around the castle, and they
face each other across the road. Apply it with `git apply` to continue.

Layout tests run in seconds with `lite=1 sky=4k`: fewer soldiers, and no mountains or trees.

```sh
blender -b --factory-startup --python scripts/build_scene.py -- out/lite.blend lite=1 sky=4k
blender -b out/lite.blend --python scripts/render.py -- --out out/prev/test.png --scale 25 --samples 24
```

Every setting is a `key=value` override listed in `CFG` at the top of `scripts/build_scene.py`. The
main ones are:

- camera: `cam_x`, `cam_y`, `cam_heading`, `cam_pitch`, `lens`
- hero pose: `hero_yaw`, `head_yaw`, `hand_*`
- sky: `glow_az`, `sky_squash`, `sky_sat`
- haze: `haze_*`
- mountains: `mtn`, `snow`, `pass_w`

## Choices

- **The hero faces the viewer (3/4 front view).** The reference shows its hero from behind, but this
  skin's identity is on the front: face, white tie and the red rose on the jacket. A back view like the
  reference's is possible as a variant.
- **Readable at feed size.** The hero is large in the left third. The road leads the eye to the
  castle, which stands as a dark silhouette in the brightest part of the sky. The bottom-right corner
  stays quiet, because YouTube puts the video length there.
- **The sky has been edited.** The upper sky is squashed toward the horizon (`sky_squash`), so the
  fiery cloud streaks that sit 20-40° up in the photo come down into the frame. The haze takes its
  colour from a blurred copy of the sky, so distant hills fade into the sunset without streaks.
- **No text in the image.** None was supplied, and the reference has none.

## Credits

- Minecraft textures © Mojang Studios. They are read from the official client jar at build time and
  are not stored in this repository.
- Sky: "The Sky Is On Fire" by Greg Zaal, [Poly Haven](https://polyhaven.com/a/the_sky_is_on_fire), CC0.
- Hero skin supplied by the customer (`assets/skin.png`).

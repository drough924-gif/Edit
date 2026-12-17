#!/bin/bash
# The final render: 3600 frames (60 s at 60 fps), denoised.
# Odd frames first: once they are done, they are a complete 30 fps cut (scripts/encode.sh 30).
# Then the even frames fill in the 60 fps version (scripts/encode.sh 60).
# Safe to stop and run again: finished frames are skipped. Progress goes to out/final.log.
#
#   scripts/render_final.sh                         1920x1080, 24 samples, CPU, into out/frames
#   GPU=auto SAMPLES=64 scripts/render_final.sh     on a graphics card (OPTIX, CUDA, HIP, METAL, ONEAPI)
#   SCALE=50 OUT=out/frames540 scripts/render_final.sh    960x540 (about 4x faster)
#   RES=1280x720 OUT=out/frames720 SAMPLES=12 scripts/render_final.sh   720p
#   ONLY_ODD=1 scripts/render_final.sh              stop after the 30 fps cut
cd "$(dirname "$0")/.."
SAMPLES=${SAMPLES:-24}
SCALE=${SCALE:-100}
OUT=${OUT:-out/frames}
gpu=(); [ -n "$GPU" ] && gpu=(--gpu "$GPU")
res=(); [ -n "$RES" ] && res=(--res "$RES")
for first in 1 2; do
  [ "$first" = 2 ] && [ -n "$ONLY_ODD" ] && break
  blender -b out/biome_run.blend --python scripts/render.py -- \
    --range "$first-3600" --step 2 --samples "$SAMPLES" --scale "$SCALE" --out "$OUT" "${gpu[@]}" "${res[@]}" 2>&1 \
    | grep --line-buffered "\[render\]\|Error\|error" >> out/final.log
done
echo "[final] all frames done $(date -u +%FT%TZ)" >> out/final.log

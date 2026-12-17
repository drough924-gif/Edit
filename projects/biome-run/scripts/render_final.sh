#!/bin/bash
# The final render: 1920x1080 at 60 fps, 20 adaptive samples (denoised).
# Odd frames first: once they are done, they are a complete 30 fps cut (scripts/encode.sh 30).
# Then the even frames fill in the 60 fps version (scripts/encode.sh 60).
# Safe to stop and run again: finished frames are skipped. Progress goes to out/final.log.
cd "$(dirname "$0")/.."
SAMPLES=${SAMPLES:-20}
for first in 1 2; do
  blender -b out/biome_run.blend --python scripts/render.py -- \
    --range "$first-1080" --step 2 --samples "$SAMPLES" --out out/frames 2>&1 | grep --line-buffered "\[render\]\|Error\|error" >> out/final.log
done
echo "[final] all frames done $(date -u +%FT%TZ)" >> out/final.log

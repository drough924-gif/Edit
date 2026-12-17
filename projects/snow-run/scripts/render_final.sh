#!/bin/bash
# Final render, resumable: renders the whole animation in chunks (a fresh Blender per chunk keeps
# memory flat), skipping frames already on disk, then checks every frame and encodes the MP4.
#   scripts/render_final.sh [chunk=60]
set -e
cd "$(dirname "$0")/.."
CHUNK=${1:-60}
FRAMES=$(python3 -c "import sys; sys.path.insert(0, 'scripts'); import timeline as T; print(T.FRAMES)")
mkdir -p out/frames
for ((a = 1; a <= FRAMES; a += CHUNK)); do
  b=$((a + CHUNK - 1)); [ $b -gt "$FRAMES" ] && b=$FRAMES
  blender -b out/snow_run.blend --python scripts/render.py -- --range "$a-$b" --out out/frames 2>&1 \
    | grep -E "\[render\]|Error|Traceback" || true
done
scripts/encode.sh out/frames out/snow_run.mp4

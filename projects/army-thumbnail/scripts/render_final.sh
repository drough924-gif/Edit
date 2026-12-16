#!/usr/bin/env bash
# Final 4K pass: build with the 16k sky, render the beauty pass and the hero mask.
#   scripts/render_final.sh [key=value ...]      (settings are passed on to build_scene.py)
# Progress goes to out/final.log; the last line reads DONE when both images are written.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out
LOG=out/final.log
: > "$LOG"
echo "[final] build $(date +%T)" >> "$LOG"
blender -b --factory-startup --python scripts/build_scene.py -- out/thumb.blend sky=16k "$@" >> "$LOG" 2>&1
echo "[final] beauty $(date +%T)" >> "$LOG"
blender -b out/thumb.blend --python scripts/render.py -- --out out/render_4k.png >> "$LOG" 2>&1
echo "[final] mask $(date +%T)" >> "$LOG"
blender -b out/thumb.blend --python scripts/render.py -- --out out/hero_mask.png --mask >> "$LOG" 2>&1
echo "[final] DONE $(date +%T)" >> "$LOG"

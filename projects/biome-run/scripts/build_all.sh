#!/bin/bash
# Full pipeline up to rendering: textures -> world + scene -> calibration.
set -e
cd "$(dirname "$0")/.."
[ -f assets/mc/colormap/grass.png ] || python3 scripts/fetch_mc_assets.py
mkdir -p out
blender -b --factory-startup --python scripts/build_scene.py -- out/biome_run.blend 2>&1 | grep -E "\[build|\[world|Error|Traceback"
blender -b out/biome_run.blend --python scripts/calibrate.py 2>&1 | grep -E "\[calib\]|Error|Traceback"

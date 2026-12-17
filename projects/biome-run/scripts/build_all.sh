#!/bin/bash
# Full pipeline up to rendering: textures -> world + scene -> calibration.
#   scripts/build_all.sh            probe renders and all (about 6 minutes on 4 cores)
#   scripts/build_all.sh --reuse    re-key from the probes in out/calibration.json (seconds)
set -e
cd "$(dirname "$0")/.."
[ -f assets/mc/colormap/grass.png ] || python3 scripts/fetch_mc_assets.py
mkdir -p out
blender -b --factory-startup --python scripts/build_scene.py -- out/biome_run.blend 2>&1 | grep -E "\[build|\[world|Error|Traceback"
blender -b out/biome_run.blend --python scripts/calibrate.py -- "$@" 2>&1 | grep -E "\[calib\]|Error|Traceback"

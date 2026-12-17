#!/bin/bash
# Full pipeline up to rendering: textures -> scene -> calibration.
set -e
cd "$(dirname "$0")/.."
[ -f assets/mc/template_campfire.json ] || python3 scripts/fetch_mc_assets.py
blender -b --factory-startup --python scripts/build_scene.py -- out/snow_run.blend 2>&1 | grep -E "\[build|Error|Traceback"
blender -b out/snow_run.blend --python scripts/calibrate.py 2>&1 | grep -E "\[calib\]|Error|Traceback"

#!/bin/bash
# Make the source sounds for the soundtrack with earshot 1.0.0 (https://github.com/Leonxlnx/earshot).
# Same version, same command: the same files, bit for bit (checked).
# Every sound is computed by earshot at request time and is free to use. The files land in
# assets/sfx/ (not committed: run this once in a fresh checkout, then scripts/make_audio.py).
set -e
cd "$(dirname "$0")/../assets"
mkdir -p sfx && cd sfx

mk() { earshot make "$@" | head -1; }

# feet, wind, breath
mk "a crunchy footstep in snow"            --sound step/snow   --n 8 -o step_snow.wav
mk "a footstep in fresh snow"              --sound step/powder --n 6 -o step_powder.wav
mk "wind blowing over open land, loop"     --sound wind/open         -o wind_open.wav
mk "wind in the trees, loop"               --sound wind/trees        -o wind_trees.wav
mk "someone panting after running"         --sound breath/pant       -o breath_pant.wav
mk "something flying past fast"            --sound pass/air    --n 3 -o pass_air.wav

# music: two pads per key (a neutral Dsus2 and Bbadd9 while he runs, a Dmaj9 for the night),
# felt piano, celesta and harp notes
mk "a breathy airy pad"   --sound pad/air   --pitch D3  --dur 8 -o pad_air_D3.wav
mk "a breathy airy pad"   --sound pad/air   --pitch Bb2 -o pad_air_Bb2.wav
mk "a glassy pad"         --sound pad/glass --pitch D3  --dur 6 -o pad_glass_D3.wav
for p in D3 A3 D4 E4 F4 Fs4 A4 C5 D5; do mk "a soft felt piano note" --sound note/felt_piano --pitch "${p/s/#}" -o "piano_$p.wav"; done
for p in D5 E5 Fs5 A5 B5 D6;          do mk "a celesta note"         --sound note/celesta     --pitch "${p/s/#}" -o "celesta_$p.wav"; done
for p in D3 A3 D4 Fs4 A4;             do mk "a harp note"            --sound note/harp        --pitch "${p/s/#}" -o "harp_$p.wav"; done

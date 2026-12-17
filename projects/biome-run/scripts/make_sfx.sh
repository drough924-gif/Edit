#!/bin/bash
# Make the source sounds for the soundtrack with earshot 1.0.0 (https://github.com/Leonxlnx/earshot).
# Same version, same command: the same files, bit for bit.
# Every sound is computed by earshot at request time and is free to use. The files land in
# assets/sfx/ (not committed: run this once in a fresh checkout, then scripts/make_audio.py).
# Takes about 8 minutes on 4 cores.
set -e
cd "$(dirname "$0")/../assets"
mkdir -p sfx && cd sfx

mk() { [ -f "$(echo "$@" | sed -E 's/.*-o ([^ ]+)\.wav.*/\1/')${NTAKE}.wav" ] && return 0; earshot make "$@" | head -1; }
mkn() { local n=$1; shift; NTAKE=_1 mk "$@" --n "$n"; }

# ---------------------------------------------------------------- feet, one set per ground
mkn 8 "a crunchy footstep in snow"          --sound step/snow       -o step_snow.wav
mkn 6 "a footstep in fresh snow"            --sound step/powder     -o step_powder.wav
mkn 8 "a soft crunchy footstep in grass"    --sound step/grass      -o step_grass.wav
mkn 6 "a footstep on a grass lawn"          --sound step/lawn       -o step_lawn.wav
mkn 6 "a footstep on a wooden floor"        --sound step/wood       -o step_wood.wav
mkn 4 "a footstep on an old wooden floor"   --sound step/floorboard -o step_floorboard.wav
mkn 6 "a footstep in thick wet mud"         --sound step/mud        -o step_mud.wav
mkn 4 "a footstep splashing in shallow water" --sound step/puddle   -o step_puddle.wav
mkn 6 "a crunchy footstep on gravel"        --sound step/gravel     -o step_gravel.wav
mkn 4 "a footstep in dry fallen leaves"     --sound step/leaves     -o step_leaves.wav
mkn 4 "a footstep on dry twigs"             --sound step/twigs      -o step_twigs.wav

# ---------------------------------------------------------------- places (seamless loops)
mk "small waves breaking on a sandy beach, loop" --sound waves/sand    -o waves_sand.wav
mk "waves washing over rocks, loop"          --sound waves/rocks       -o waves_rocks.wav
mk "wind blowing over open land, loop"       --sound wind/open         -o wind_open.wav
mk "wind in the trees, loop"                 --sound wind/trees        -o wind_trees.wav
mk "high wind on a mountain, loop"           --sound wind/mountain     -o wind_mountain.wav
mk "a river flowing fast, loop"              --sound stream/river      -o stream_river.wav
mk "a small stream running over stones, loop" --sound stream/brook     -o stream_brook.wav
mk "a thin trickle of water, loop"           --sound stream/trickle    -o stream_trickle.wav
mk "birds singing in a forest, loop"         --sound forest/morning    -o forest_morning.wav
mk "the jungle, insects and frogs, loop"     --sound jungle/night      -o jungle_night.wav
mk "crickets chirping at night, loop"        --sound night/crickets    -o night_crickets.wav

# ---------------------------------------------------------------- creatures and things
mkn 4 "a frog croaking"                      --sound frog/croak        -o frog.wav
mkn 3 "a parrot squawking"                   --sound parrot/squawk     -o parrot.wav
mkn 3 "a crow cawing"                        --sound crow/caw          -o crow.wav
mkn 2 "an owl hooting at night"              --sound owl/hoot          -o owl.wav
mk "a wolf howling far away"                 --sound wolf/howl         -o wolf.wav
mkn 2 "a bee buzzing close by"               --sound bee/buzz          -o bee.wav
mkn 2 "a fly buzzing around"                 --sound fly/buzz          -o fly.wav
mkn 3 "a bird flapping its wings as it flies off" --sound wings/flap   -o wings.wav
mkn 2 "a block of ice cracking"              --sound ice/crack         -o ice_crack.wav
mkn 3 "something flying past fast"           --sound pass/air          -o pass_air.wav
mkn 2 "an object flying past"                --sound whoosh/pass       -o whoosh_pass.wav
mk "someone panting after running"           --sound breath/pant       -o breath_pant.wav

# ---------------------------------------------------------------- the score
# pads: warm, strings and glass are major triads on their root, air is a sus2
pad() { mk "a pad" --sound "pad/$1" --pitch "$2" --dur "$3" -o "pad_$1_$2.wav"; }
pad air D3 9;   pad air A2 7;    pad air E3 6
pad warm D3 7;  pad warm G2 7;   pad warm Bb2 7;  pad warm F2 7;  pad warm C3 7;  pad warm A2 7
pad strings D3 8; pad strings G2 8; pad strings A2 7
pad glass D3 10; pad glass Bb2 6; pad glass E3 7

note() { local inst=$1; shift; for p in "$@"; do mk "a $inst note" --sound "note/$inst" --pitch "${p/s/#}" -o "${inst}_$p.wav"; done; }
note felt_piano   D3 F3 Fs3 A3 Bb3 B3 Cs4 D4 E4 F4 Fs4 G4 A4 B4 Cs5 D5 E5 Fs5 A5
note harp         G2 D3 G3 A3 B3 Cs4 D4 E4 Fs4 A4
note koto         B3 D4 E4 Fs4 A4 B4
note celesta      A4 Cs5 D5 E5 Fs5 A5 B5 D6
note upright_bass Bb1 B1 C2 D2 E2 F2 Fs2 G2 A2
note glass_pluck  G4 Bb4 D5 F5
note pizzicato    D3 F3 A3 C4 E4 G4
note marimba      D4 Fs4 A4 C5 E5
note kalimba      E4 G4 B4 D5 G5
note handpan      D3 A3 D4 Eb4 Fs4 G4 A4
note nylon_guitar G3 A3 Cs4 D4 E4 F4 A4
note music_box    E5 Fs5 Gs5 B5 D6

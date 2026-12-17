#!/bin/bash
# Encode the checked frames + soundtrack into the YouTube master, then measure the result.
#   scripts/encode.sh [frames_dir] [out.mp4]
set -e
cd "$(dirname "$0")/.."
FR=${1:-out/frames}
MP4=${2:-out/snow_run.mp4}
python3 scripts/check_frames.py "$FR"
[ -f out/audio/soundtrack.wav ] || python3 scripts/make_audio.py
FPS=$(python3 -c "import sys; sys.path.insert(0, 'scripts'); import timeline as T; print(T.FPS)")
# 16-bit PNG -> a light lens vignette, a short fade to black at the very end -> 8-bit 4:2:0 BT.709
ffmpeg -v error -y -framerate "$FPS" -i "$FR/f_%04d.png" -i out/audio/soundtrack.wav \
  -vf "vignette=angle=0.32:eval=init,fade=t=out:st=$(python3 -c "import sys; sys.path.insert(0, 'scripts'); import timeline as T; print(T.DURATION - 0.45)"):d=0.45,scale=in_range=full:out_range=limited:out_color_matrix=bt709:flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p" \
  -c:v libx264 -preset slow -crf 14 -tune film -profile:v high -level 4.2 \
  -x264-params "keyint=$((FPS * 2)):min-keyint=$FPS:bframes=2" \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv \
  -c:a aac -b:a 320k -ar 48000 -movflags +faststart -shortest "$MP4"
echo "[encode] $MP4"
ffprobe -v error -show_entries format=duration,bit_rate:stream=codec_name,width,height,r_frame_rate -of compact "$MP4"
ffmpeg -nostats -i "$MP4" -map 0:a -af ebur128=peak=true -f null - 2>&1 | grep -A12 "Summary:" | grep -E "I:|LRA:|Peak:"

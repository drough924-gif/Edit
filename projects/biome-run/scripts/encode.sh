#!/bin/bash
# Encode the rendered frames and out/soundtrack.wav into MP4s.
#
#   scripts/encode.sh preview   out/preview/ (odd frames, small)        -> out/snow_run_preview.mp4
#   scripts/encode.sh 30        out/frames/ odd frames, 1920x1080 30 fps -> out/snow_run_1080p30.mp4
#   scripts/encode.sh 60        out/frames/ every frame, 1920x1080 60 fps -> out/snow_run_1080p60.mp4
#   scripts/encode.sh 4k        the 60 fps frames upscaled to 3840x2160  -> out/snow_run_2160p60_upscaled.mp4
#
# The frames are rendered at 60 fps; the odd ones alone are a complete 30 fps cut.
# 1080p uses H.264 (plays everywhere). The 4K file is an upscale of the 1080p render (lanczos and a
# light sharpen), in 10-bit HEVC: smoother night-sky gradients, and YouTube streams 4K uploads at a
# higher bitrate, so even the 1080p detail survives better there.
set -e
cd "$(dirname "$0")/.."
DUR=18.0
FADE_IN=0.4
FADE_OUT=0.7
AUDIO=out/soundtrack.wav
[ -f "$AUDIO" ] || python3 scripts/make_audio.py

fades="fade=t=in:st=0:d=$FADE_IN,fade=t=out:st=$(python3 -c "print($DUR - $FADE_OUT)"):d=$FADE_OUT"
yuv="scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int"
tags="-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv"
aac="-c:a aac -b:a 320k -ar 48000"

count() { ls $1 2>/dev/null | wc -l; }

case "$1" in
  preview)
    n=$(count "out/preview/f_*.png"); [ "$n" -eq 540 ] || { echo "out/preview has $n of 540 frames"; exit 1; }
    ffmpeg -y -hide_banner -loglevel warning -framerate 30 -pattern_type glob -i 'out/preview/f_*.png' -i "$AUDIO" \
      -vf "$fades,scale=trunc(iw/2)*2:trunc(ih/2)*2,$yuv,format=yuv420p" \
      -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p $tags $aac -shortest -movflags +faststart \
      out/snow_run_preview.mp4
    echo out/snow_run_preview.mp4 ;;
  30)
    n=$(count "out/frames/f_???[13579].png"); [ "$n" -eq 540 ] || { echo "out/frames has $n of 540 odd frames"; exit 1; }
    ffmpeg -y -hide_banner -loglevel warning -framerate 30 -pattern_type glob -i 'out/frames/f_???[13579].png' -i "$AUDIO" \
      -vf "$fades,$yuv,format=yuv420p" \
      -c:v libx264 -preset veryslow -crf 14 -tune film -x264-params aq-mode=3 -profile:v high -level 4.1 \
      -pix_fmt yuv420p $tags $aac -shortest -movflags +faststart out/snow_run_1080p30.mp4
    echo out/snow_run_1080p30.mp4 ;;
  60)
    n=$(count "out/frames/f_????.png"); [ "$n" -eq 1080 ] || { echo "out/frames has $n of 1080 frames"; exit 1; }
    ffmpeg -y -hide_banner -loglevel warning -framerate 60 -pattern_type glob -i 'out/frames/f_????.png' -i "$AUDIO" \
      -vf "$fades,$yuv,format=yuv420p" \
      -c:v libx264 -preset veryslow -crf 14 -tune film -x264-params aq-mode=3 -profile:v high -level 4.2 \
      -pix_fmt yuv420p $tags $aac -shortest -movflags +faststart out/snow_run_1080p60.mp4
    echo out/snow_run_1080p60.mp4 ;;
  4k)
    n=$(count "out/frames/f_????.png"); [ "$n" -eq 1080 ] || { echo "out/frames has $n of 1080 frames"; exit 1; }
    ffmpeg -y -hide_banner -loglevel warning -framerate 60 -pattern_type glob -i 'out/frames/f_????.png' -i "$AUDIO" \
      -vf "$fades,scale=3840:2160:flags=lanczos+accurate_rnd+full_chroma_int,unsharp=5:5:0.35:5:5:0,$yuv,format=yuv420p10le" \
      -c:v libx265 -preset slow -crf 17 -x265-params "aq-mode=3:log-level=error" -tag:v hvc1 \
      -pix_fmt yuv420p10le $tags $aac -shortest -movflags +faststart out/snow_run_2160p60_upscaled.mp4
    echo out/snow_run_2160p60_upscaled.mp4 ;;
  *)
    sed -n 2,8p "$0"; exit 1 ;;
esac

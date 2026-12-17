#!/bin/bash
# Encode rendered frames and out/soundtrack.wav into MP4s.
#
#   scripts/encode.sh preview        out/preview/ (every 4th frame, small)  -> out/biome_run_preview.mp4 (15 fps)
#   scripts/encode.sh sofar DIR      the odd frames in DIR from the start up to the first gap, 30 fps,
#                                    with the matching stretch of the soundtrack
#   scripts/encode.sh full DIR       all 1800 odd frames in DIR, 30 fps. Frames smaller than 1920x1080
#                                    are scaled up and the name says from what (biome_run_1080p30_from720p.mp4);
#                                    add "native" to keep their size (biome_run_720p30.mp4)
#   scripts/encode.sh 30             out/frames/ odd frames, 1920x1080 30 fps -> out/biome_run_1080p30.mp4
#   scripts/encode.sh 60             out/frames/ every frame, 1920x1080 60 fps -> out/biome_run_1080p60.mp4
#   scripts/encode.sh 4k             the 60 fps frames upscaled to 3840x2160 -> out/biome_run_2160p60_upscaled.mp4
#
# The film is rendered at 60 fps (3600 frames); the odd ones alone are a complete 30 fps cut.
# 1080p uses H.264 (plays everywhere). The 4K file is an upscale of the 1080p render (lanczos and a
# light sharpen), in 10-bit HEVC: smoother night-sky gradients, and YouTube streams 4K uploads at a
# higher bitrate, so even the 1080p detail survives better there.
set -e
cd "$(dirname "$0")/.."
DUR=60.0
FADE_IN=0.4
FADE_OUT=0.85
AUDIO=out/soundtrack.wav
[ -f "$AUDIO" ] || python3 scripts/make_audio.py

fades() { echo "fade=t=in:st=0:d=$FADE_IN,fade=t=out:st=$(python3 -c "print($1 - $FADE_OUT)"):d=$FADE_OUT"; }
yuv="scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int"
tags="-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv"
aac="-c:a aac -b:a 320k -ar 48000"
x264_hq="-c:v libx264 -preset veryslow -crf 14 -tune film -x264-params aq-mode=3 -profile:v high"
up1080="scale=1920:1080:flags=lanczos+accurate_rnd+full_chroma_int,unsharp=5:5:0.4:5:5:0"

count() { ls $1 2>/dev/null | wc -l; }

case "$1" in
  preview)
    n=$(count "out/preview/f_*.png"); [ "$n" -eq 900 ] || { echo "out/preview has $n of 900 frames"; exit 1; }
    ffmpeg -y -hide_banner -loglevel warning -framerate 15 -pattern_type glob -i 'out/preview/f_*.png' -i "$AUDIO" \
      -vf "$(fades $DUR),scale=768:432:flags=lanczos,$yuv,format=yuv420p" \
      -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p $tags $aac -shortest -movflags +faststart \
      out/biome_run_preview.mp4
    echo out/biome_run_preview.mp4 ;;
  sofar|full)
    # the odd frames of DIR as a 30 fps film: "sofar" takes them from the start up to the first gap,
    # "full" wants all 1800. Smaller frames are scaled to 1920x1080 (the name says from what), unless
    # "native" is given as the third word.
    dir=${2:?give the frame folder}
    list=$(mktemp)
    f=1; n=0
    while [ -f "$dir/f_$(printf %04d $f).png" ]; do echo "file '$PWD/$dir/f_$(printf %04d $f).png'" >> "$list"; f=$((f + 2)); n=$((n + 1)); done
    [ "$n" -gt 0 ] || { echo "no frames from the start in $dir"; exit 1; }
    [ "$1" = full ] && [ "$n" -ne 1800 ] && { echo "$dir has $n of 1800 odd frames in a row"; exit 1; }
    dur=$(python3 -c "print(round($n / 30, 4))")
    read -r w h < <(python3 -c "from PIL import Image; print(*Image.open('$dir/f_0001.png').size)")
    if [ "$w" -lt 1920 ] && [ "$3" != native ]; then up="$up1080,"; name="1080p30_from${h}p"; else up=""; name="${h}p30"; fi
    [ "$1" = sofar ] && name="${name}_first$(python3 -c "print(int($dur))")s"
    out="out/biome_run_${name}.mp4"
    ffmpeg -y -hide_banner -loglevel warning -r 30 -f concat -safe 0 -i "$list" -i "$AUDIO" \
      -vf "settb=1/30,setpts=N/30/TB,${up}$(fades $dur),$yuv,format=yuv420p" -r 30 \
      $x264_hq -level 4.1 -pix_fmt yuv420p $tags $aac -t "$dur" -movflags +faststart "$out"
    rm -f "$list"
    echo "$out ($n frames, ${dur}s, from ${w}x${h} frames)" ;;
  30)
    n=$(count "out/frames/f_???[13579].png"); [ "$n" -eq 1800 ] || { echo "out/frames has $n of 1800 odd frames"; exit 1; }
    ffmpeg -y -hide_banner -loglevel warning -framerate 30 -pattern_type glob -i 'out/frames/f_???[13579].png' -i "$AUDIO" \
      -vf "$(fades $DUR),$yuv,format=yuv420p" \
      $x264_hq -level 4.1 -pix_fmt yuv420p $tags $aac -shortest -movflags +faststart out/biome_run_1080p30.mp4
    echo out/biome_run_1080p30.mp4 ;;
  60)
    n=$(count "out/frames/f_????.png"); [ "$n" -eq 3600 ] || { echo "out/frames has $n of 3600 frames"; exit 1; }
    ffmpeg -y -hide_banner -loglevel warning -framerate 60 -pattern_type glob -i 'out/frames/f_????.png' -i "$AUDIO" \
      -vf "$(fades $DUR),$yuv,format=yuv420p" \
      $x264_hq -level 4.2 -pix_fmt yuv420p $tags $aac -shortest -movflags +faststart out/biome_run_1080p60.mp4
    echo out/biome_run_1080p60.mp4 ;;
  4k)
    n=$(count "out/frames/f_????.png"); [ "$n" -eq 3600 ] || { echo "out/frames has $n of 3600 frames"; exit 1; }
    ffmpeg -y -hide_banner -loglevel warning -framerate 60 -pattern_type glob -i 'out/frames/f_????.png' -i "$AUDIO" \
      -vf "$(fades $DUR),scale=3840:2160:flags=lanczos+accurate_rnd+full_chroma_int,unsharp=5:5:0.35:5:5:0,$yuv,format=yuv420p10le" \
      -c:v libx265 -preset slow -crf 17 -x265-params "aq-mode=3:log-level=error" -tag:v hvc1 \
      -pix_fmt yuv420p10le $tags $aac -shortest -movflags +faststart out/biome_run_2160p60_upscaled.mp4
    echo out/biome_run_2160p60_upscaled.mp4 ;;
  *)
    sed -n 2,12p "$0"; exit 1 ;;
esac

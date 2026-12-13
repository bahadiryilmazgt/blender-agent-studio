#!/usr/bin/env bash
# Encode a PNG sequence (0001.png ...) into an H.264 MP4 without audio, and
# build a contact sheet of the critical frames.
#
#   scripts/encode_video.sh <frames_dir> <output.mp4> [crf] [contact_sheet.png]
#
# Uses FFmpeg (libx264, yuv420p, +faststart) so the file plays everywhere.
set -euo pipefail

frames_dir="$1"
output="$2"
crf="${3:-18}"
sheet="${4:-}"

count=$(find "$frames_dir" -maxdepth 1 -name '[0-9][0-9][0-9][0-9].png' | wc -l)
if [ "$count" -ne 360 ]; then
  echo "expected 360 frames in $frames_dir, found $count" >&2
  exit 1
fi

mkdir -p "$(dirname "$output")"
ffmpeg -hide_banner -loglevel error -y \
  -framerate 24 -start_number 1 -i "$frames_dir/%04d.png" \
  -c:v libx264 -preset slow -crf "$crf" -profile:v high -pix_fmt yuv420p \
  -r 24 -movflags +faststart -an \
  -metadata title="Panda and the Red Ball - Episode 001" \
  "$output"

ffprobe -v error -show_entries stream=codec_name,width,height,r_frame_rate,nb_frames,pix_fmt \
  -show_entries format=duration,size -of default=noprint_wrappers=1 "$output"

if [ -n "$sheet" ]; then
  # critical frames: entrance, notice, ball stops | curious, contact, release |
  # follow, hop apex, wave, last frame (labels are 1-based scene frame numbers)
  sel=""
  for f in 20 50 88 120 148 153 190 234 300 352; do
    n=$((f - 1))
    sel="${sel:+$sel+}eq(n\\,$n)"
  done
  ffmpeg -hide_banner -loglevel error -y -i "$output" \
    -vf "drawtext=text='%{eif\\:n+1\\:d}':x=20:y=20:fontsize=h/14:fontcolor=white:box=1:boxcolor=black@0.5:boxborderw=8,select='$sel',scale=480:-1,tile=5x2:padding=4:color=white" \
    -frames:v 1 -fps_mode vfr "$sheet" 2>/dev/null || \
  ffmpeg -hide_banner -loglevel error -y -i "$output" \
    -vf "select='$sel',scale=480:-1,tile=5x2:padding=4:color=white" \
    -frames:v 1 -fps_mode vfr "$sheet"
  echo "contact sheet: $sheet"
fi

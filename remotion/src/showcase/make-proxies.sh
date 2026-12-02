#!/usr/bin/env bash
# Generate the Showcase composition's test proxies (1080x1920, 30 fps, with preRoll/postRoll material) into
# remotion/public/showcase/. Proxy frame n == preRoll gets a green corner marker and the clip's last main
# frame a red one, so renders show whether proxies are addressed correctly. Real CC footage from
# assets/real/footage is used when present, otherwise ffmpeg test patterns.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../../.." && pwd)"
out="$root/remotion/public/showcase"
mkdir -p "$out"
foot="$root/assets/real/footage"
src_for() {
  case "$1" in
    s0) echo "real:nasa_orion_mission_control_broll.webm:12" ;;
    s1) echo "lavfi:testsrc2=size=1080x1920:rate=30" ;;
    s2) echo "real:nasa_gpm_data_processing_servers.mp4:20" ;;
    s3) echo "real:shanghai_night_skyline.webm:15" ;;
    s4) echo "lavfi:testsrc=size=1080x1920:rate=30" ;;
    s5) echo "real:falcon9_starlink_launch.webm:30" ;;
    s6) echo "real:hongkong_stanley_drone.webm:20" ;;
    s7) echo "real:shanghai_lujiazui_timelapse.webm:20" ;;
    *)  echo "lavfi:mandelbrot=size=1080x1920:rate=30" ;;
  esac
}
python3 -c '
import json,sys
p=json.load(open(sys.argv[1]))
for c in p["clips"]: print(c["id"], c["preRoll"], c["durationFrames"], c["postRoll"])
' "$here/showcase.json" | while read -r id pre dur post; do
  n=$((pre + dur + post)); last=$((pre + dur - 1))
  spec="$(src_for "$id")"; kind="${spec%%:*}"; rest="${spec#*:}"
  marks="drawbox=x=0:y=0:w=160:h=160:color=0x00ff00:t=fill:enable='eq(n,$pre)',drawbox=x=0:y=0:w=160:h=160:color=0xff0000:t=fill:enable='eq(n,$last)'"
  if [[ "$kind" == real && -f "$foot/${rest%%:*}" ]]; then
    f="${rest%%:*}"; ss="${rest##*:}"
    input=(-ss "$ss" -i "$foot/$f")
    vf="fps=30,setpts=N/(30*TB),scale=-2:1920:flags=lanczos,crop=1080:1920,setsar=1,$marks"
  else
    lav="$rest"; [[ "$kind" == real ]] && lav="testsrc2=size=1080x1920:rate=30"
    input=(-f lavfi -i "$lav")
    vf="setsar=1,$marks"
  fi
  ffmpeg -nostdin -loglevel error -y "${input[@]}" -frames:v "$n" -vf "$vf" -an -c:v libx264 -preset veryfast -crf 20 \
    -pix_fmt yuv420p -threads 2 "$out/$id.mp4"
  echo "$id: $n frames"
done
ffmpeg -loglevel error -y -f lavfi -i anullsrc=r=48000:cl=stereo -t 8 "$out/audio.wav"

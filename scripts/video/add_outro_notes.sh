#!/usr/bin/env bash
# Add the Trendi outro music notes (assets/audio/trendi-outro-notes.wav, from the Trendi Concierge promo r8VJ5L-xyP4) to the end of a video.
# Usage: add_outro_notes.sh in.mp4 out.mp4 [extend|overlay]
#   extend  (default) holds the last frame for the length of the notes and plays them after the video's own audio.
#   overlay mixes the notes under the last seconds of the video (no extra length); use when the video already ends on a card.
set -euo pipefail
IN="$1"; OUT="$2"; MODE="${3:-extend}"
NOTES="$(cd "$(dirname "$0")/../.." && pwd)/assets/audio/trendi-outro-notes.wav"
ND=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$NOTES"); VD=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$IN")
HAS_A=$(ffprobe -v error -select_streams a -show_entries stream=codec_type -of csv=p=0 "$IN" | head -1)
if [ "$MODE" = overlay ]; then
  DELAY=$(python3 -c "print(max(0,int(($VD-$ND)*1000)))")
  if [ -n "$HAS_A" ]; then F="[1:a]adelay=${DELAY}|${DELAY}[n];[0:a][n]amix=inputs=2:duration=first:normalize=0[a]"; else F="[1:a]adelay=${DELAY}|${DELAY}[a]"; fi
  ffmpeg -v error -y -i "$IN" -i "$NOTES" -filter_complex "$F" -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 192k -t "$VD" "$OUT"
else
  if [ -n "$HAS_A" ]; then F="[0:v]tpad=stop_mode=clone:stop_duration=${ND}[v];[0:a]apad=pad_dur=${ND}[p];[1:a]adelay=$(python3 -c "print(int($VD*1000))")|$(python3 -c "print(int($VD*1000))")[n];[p][n]amix=inputs=2:duration=longest:normalize=0[a]"
  else F="[0:v]tpad=stop_mode=clone:stop_duration=${ND}[v];[1:a]adelay=$(python3 -c "print(int($VD*1000))")|$(python3 -c "print(int($VD*1000))")[a]"; fi
  ffmpeg -v error -y -i "$IN" -i "$NOTES" -filter_complex "$F" -map "[v]" -map "[a]" -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -t "$(python3 -c "print($VD+$ND)")" "$OUT"
fi
echo "wrote $OUT ($MODE)"

#!/bin/sh
# Turn the API's staged message for one voicemail drop into an 8 kHz mono wav Asterisk can play.
# Usage: vmdrop-prepare <spool dir> <drop id>. The API writes <id>.txt (spoken text) or <id>.src (downloaded audio) into the spool.
set -eu
dir="$1"; id="$2"
case "$id" in *[!0-9a-f-]*|"") exit 2;; esac
case "$dir" in /*) ;; *) exit 2;; esac
out="$dir/$id.wav"
[ -f "$out" ] && exit 0
if [ -f "$dir/$id.src" ]; then
  ffmpeg -nostdin -loglevel error -y -i "$dir/$id.src" -ar 8000 -ac 1 -f wav "$out"
elif [ -f "$dir/$id.txt" ]; then
  espeak-ng -f "$dir/$id.txt" -w "$dir/$id.tts.wav"
  ffmpeg -nostdin -loglevel error -y -i "$dir/$id.tts.wav" -ar 8000 -ac 1 -f wav "$out"
  rm -f "$dir/$id.tts.wav"
else
  exit 3
fi

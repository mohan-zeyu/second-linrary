#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Make demo.mp4, demo.srt and script.md from the narration, the results of both repositories and the
# recorded terminal sessions.
#
#   demo-video/make_video.sh          the film: about ten minutes on four free processors
#   demo-video/make_video.sh record   run the commands of the terminal scenes again, then the film
#   demo-video/make_video.sh draft    only build/draft.mp4, small and coarse, to look at
#
# If the results do not support a sentence of the film, this ends with a message and status 1.
#
# environment variables:
#   VOICE            en_US-ryan-high.onnx from huggingface.co/rhasspy/piper-voices, with its .json
#   PYTHON           a Python 3.12 or newer with piper-tts and numpy, python3
#   POCKETFFT_RVV    a checkout of pocketfft-rvv, by default beside this repository
#   QEMU_PREFIX, UBUNTU_RISCV64   for record, see demo/build.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

PYTHON=${PYTHON:-python3}
SHORTEST=280 LONGEST=360   # seconds
LARGEST=16                 # megabytes

die() {
  echo "make_video.sh: $*" >&2
  exit 1
}

usage() {
  awk 'NR > 4 { if (!/^#/) exit; sub(/^# ?/, ""); print }' make_video.sh
}

check_tools() {
  local program font
  for program in node ffmpeg ffprobe fc-list; do
    command -v "$program" > /dev/null || die "$program is missing"
  done
  for font in Inter Inconsolata; do
    fc-list : family | grep -qw "$font" ||
      die "the font $font is missing (Ubuntu: fonts-inter, fonts-inconsolata)"
  done
  "$PYTHON" -c 'import numpy, onnxruntime, piper_tts' 2> /dev/null ||
    die "$PYTHON has no piper-tts; PYTHON names another one"
  [[ -e ${VOICE:-} ]] || die "VOICE has to name the voice, see --help"
  node render.js --check
}

# join <pictures> <film>: add the sound, at the loudness that is usual for speech
join() {
  ffmpeg -y -loglevel error -i "$1" -i build/narration.wav -c:v copy \
    -af loudnorm=I=-16:TP=-1.5 -c:a aac -b:a 96k -ar 48000 -ac 1 -movflags +faststart "$2"
}

# check_film <film>: length and size
check_film() {
  local seconds bytes
  seconds=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$1")
  bytes=$(stat --format=%s "$1")
  printf '%s: %d:%02d minutes, %d.%d MB\n' "$1" $((${seconds%.*} / 60)) $((${seconds%.*} % 60)) \
    $((bytes / 1000000)) $((bytes / 100000 % 10))
  ((${seconds%.*} >= SHORTEST && ${seconds%.*} < LONGEST)) ||
    die "the film should take $SHORTEST to $LONGEST seconds: shorten or extend narration.py"
  ((bytes <= LARGEST * 1000000)) ||
    die "the film should have at most $LARGEST MB: see render.js --crf"
}

task=${1:-film}
case $task in
  -h | --help) usage; exit ;;
  film | record | draft) ;;
  *) usage >&2; exit 2 ;;
esac
check_tools
if [[ $task == record ]]; then
  demo/build.sh
  capture/record.py
fi
./claims.py
"$PYTHON" make_audio.py
./make_page_data.py
if [[ $task == draft ]]; then
  node render.js --browsers 2 --scale 0.5 --crf 30 build/pictures.mp4
  join build/pictures.mp4 build/draft.mp4
  check_film build/draft.mp4
else
  node render.js build/pictures.mp4
  join build/pictures.mp4 demo.mp4
  check_film demo.mp4
fi

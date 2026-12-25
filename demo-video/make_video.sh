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
#   VOICE            the file en_US-ljspeech-high.onnx, with its .json beside it; see README.md
#   PYTHON           a Python 3.12 or newer with piper-tts and numpy, python3
#   POCKETFFT_RVV    a checkout of pocketfft-rvv, by default beside this repository
#   QEMU_PREFIX, UBUNTU_RISCV64   for record, see demo/build.sh
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/lib.sh"

PYTHON=${PYTHON:-python3}
FILM=$REPO/demo-video
SHORTEST=300 LONGEST=375   # seconds
LARGEST=16                 # megabytes

check_tools() {
  local font
  need node nodejs
  need npm npm
  need ffmpeg ffmpeg
  need fc-list fontconfig
  for font in Inter Inconsolata; do
    fc-list : family | grep -qw "$font" ||
      die "the font $font is missing (Ubuntu: apt-get install fonts-inter fonts-inconsolata)"
  done
  "$PYTHON" -c 'import numpy, onnxruntime, piper_tts' 2> /dev/null ||
    die "$PYTHON has no piper-tts; PYTHON names another one"
  [[ -e ${VOICE:-} && -e $VOICE.json ]] || die "VOICE has to name the voice, see README.md"
  node "$FILM/render.js" --check
}

# join <pictures> <film>: add the sound, at the loudness that is usual for speech
join() {
  ffmpeg -y -loglevel error -i "$1" -i "$FILM/build/narration.wav" -c:v copy \
    -af loudnorm=I=-16:TP=-1.5 -c:a aac -b:a 96k -ar 48000 -ac 1 -movflags +faststart "$2"
}

# check_film <film>: length and size
check_film() {
  local seconds bytes
  seconds=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$1")
  bytes=$(stat --format=%s "$1")
  seconds=${seconds%.*}
  printf '%s: %d:%02d minutes, %d.%d MB\n' "${1##*/}" $((seconds / 60)) $((seconds % 60)) \
    $((bytes / 1000000)) $((bytes / 100000 % 10))
  ((seconds >= SHORTEST && seconds < LONGEST)) ||
    die "the film should take $SHORTEST to $LONGEST seconds: shorten or extend narration.py"
  ((bytes <= LARGEST * 1000000)) ||
    die "the film should have at most $LARGEST MB: see render.js --crf"
}

task=${1:-film}
case $task in
  -h | --help) usage; exit ;;
  film | record | draft) ;;
  *) die "unknown argument $1 (see --help)" ;;
esac
check_tools
if [[ $task == record ]]; then
  "$FILM/demo/build.sh"
  "$FILM/capture/record.py"
fi
"$FILM/claims.py"
"$PYTHON" "$FILM/make_audio.py"
"$FILM/make_page_data.py"
pictures=$FILM/build/pictures.mp4
if [[ $task == draft ]]; then
  result=$FILM/build/draft.mp4
  node "$FILM/render.js" --browsers 2 --scale 0.5 --crf 30 "$pictures"
else
  result=$FILM/demo.mp4
  node "$FILM/render.js" "$pictures"
fi
join "$pictures" "$result"
check_film "$result"

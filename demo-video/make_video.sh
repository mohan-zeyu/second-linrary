#!/usr/bin/env bash
# Build the demo video end to end.   ./make_video.sh [record]
#   record     re-run the demo commands under QEMU first (capture/sessions.json); needs the builds of both repos
# Needs: python3 with piper-tts + numpy, the Piper voice (VOICE=...), node with playwright (Chromium), ffmpeg,
#        fonts Inter and Inconsolata, and the sibling checkout ../../pocketfft-rvv (POCKETFFT_RVV=...).
set -euo pipefail
cd "$(dirname "$0")"
[ "${1:-}" = record ] && python3 capture/record.py
python3 make_audio.py                                   # audio/ cache, build/narration.wav, build/timeline.json, demo.srt
python3 build_html.py                                   # build/video.html (scenes + timeline + sessions + numbers)
node render.js build/video.html build/silent.mp4        # 1920x1080, 30 fps, frame-accurate
ffmpeg -y -loglevel error -i build/silent.mp4 -i build/narration.wav -c:v copy -c:a aac -b:a 160k -ar 44100 \
       -shortest -movflags +faststart demo.mp4
ffprobe -v error -show_entries format=duration,size -of default=nw=1 demo.mp4

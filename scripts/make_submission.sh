#!/usr/bin/env bash
# Assemble the submission folder: both codebases (tracked files only) under one directory with a top-level README
# and the demo video.
#   scripts/make_submission.sh <output-dir> [<path to the pocketfft-rvv checkout>]
set -euo pipefail
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
OUT=${1:?usage: make_submission.sh <output-dir> [pocketfft-rvv checkout]}
FFT=${2:-$(dirname "$REPO")/pocketfft-rvv}
[ -e "$OUT" ] && { echo "$OUT exists; choose a new directory" >&2; exit 1; }
for r in "$REPO" "$FFT"; do
  [ -z "$(git -C "$r" status --porcelain --untracked-files=no)" ] || { echo "$r has uncommitted changes" >&2; exit 1; }
done
mkdir -p "$OUT/gf-complete-rvv" "$OUT/pocketfft-rvv"
git -C "$REPO" archive HEAD | tar -x -C "$OUT/gf-complete-rvv"
git -C "$FFT" archive HEAD | tar -x -C "$OUT/pocketfft-rvv"
find "$OUT" -name .DS_Store -delete
mv "$OUT/gf-complete-rvv/demo-video/demo.mp4" "$OUT/demo.mp4"          # one copy of the video, at the top
mv "$OUT/gf-complete-rvv/submission/README.md" "$OUT/README.md"
sed -i 's|^`demo.mp4` (1920x1080|`../../demo.mp4` (moved to the top of the submission folder; 1920x1080|' "$OUT/gf-complete-rvv/demo-video/README.md"
rmdir "$OUT/gf-complete-rvv/submission"
rm -f "$OUT/gf-complete-rvv/HANDOFF.md"                                    # internal working notes, and the link to them
sed -i 's/, \[HANDOFF.md\](HANDOFF.md)//' "$OUT/gf-complete-rvv/README.md"
sed -i "s/@EC_COMMIT@/$(git -C "$REPO" rev-parse --short HEAD)/; s/@FFT_COMMIT@/$(git -C "$FFT" rev-parse --short HEAD)/" "$OUT/README.md"
echo "$OUT: $(find "$OUT" -type f | wc -l) files, $(du -sh "$OUT" | cut -f1)"

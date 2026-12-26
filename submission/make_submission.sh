#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Put both repositories, the video and a README into one directory: the submission.
#
#   submission/make_submission.sh <new directory> [<clone of pocketfft-rvv>]
#
# The second repository is expected beside this one if it is not named.  Only committed files are
# taken.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/lib.sh"

case ${1:-} in
  "") usage >&2; exit 2 ;;
  -h | --help) usage; exit ;;
esac
out=$1
fft=${2:-$(dirname "$REPO")/pocketfft-rvv}
ec_copy=$out/gf-complete-rvv

[[ ! -e $out ]] || die "$out exists; name a new directory"
for clone in "$REPO" "$fft"; do
  changes=$(git -C "$clone" status --porcelain --untracked-files=no) || die "$clone is no clone"
  [[ -z $changes ]] || die "$clone has changes that are not committed"
done

mkdir -p "$ec_copy" "$out/pocketfft-rvv"
git -C "$REPO" archive HEAD | tar -x -C "$ec_copy"
git -C "$fft" archive HEAD | tar -x -C "$out/pocketfft-rvv"

# the video and the README stand at the top, the makers' notes to each other stay at home
mv "$ec_copy/demo-video/demo.mp4" "$ec_copy/submission/README.md" "$out"
sed -i '0,/demo\.mp4/s||../../demo.mp4|' "$ec_copy/demo-video/README.md"
sed -i -e '/^| \[/s|demo-video/demo\.mp4|../demo.mp4|g' -e '/(submission)/d' "$ec_copy/README.md"
rm -r "$ec_copy/submission" "$ec_copy/docs/development/HANDOFF.md"
sed -i '/(HANDOFF\.md)/d' "$ec_copy/docs/development/README.md"
sed -i -e "s/@EC_COMMIT@/$(git -C "$REPO" rev-parse --short HEAD)/" \
  -e "s/@FFT_COMMIT@/$(git -C "$fft" rev-parse --short HEAD)/" "$out/README.md"
! grep -n '@[A-Z_]*_COMMIT@' "$out/README.md" || die "the README has a placeholder left"
echo "$out: $(find "$out" -type f | wc -l) files, $(du -sh "$out" | cut -f1)"

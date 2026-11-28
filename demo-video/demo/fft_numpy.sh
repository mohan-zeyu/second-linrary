#!/usr/bin/env bash
# pocketfft: run the one dispatch binary build/fftdump on four vector lengths and on a CPU without V, and
# compare each output with NumPy on the host (tests/compare_numpy.py).   usage: fft_numpy.sh <kind> <type> <n>
# core command: rv <vlen|nov> build/fftdump <kind> <type> <n> 1 <out> && python3 tests/compare_numpy.py <same>
. "$(dirname "$0")/env.sh"
kind=$1; typ=$2; n=$3; d=$(mktemp -d); fwd=1; [ $kind = c2r ] && fwd=0
printf "%-20s %s\n" "emulated CPU" "tests/compare_numpy.py: $kind $typ n=$n against numpy.fft"
for c in 128 256 512 1024 nov; do
  rv $c build/fftdump $kind $typ $n $fwd $d/$c || echo "rc=$?"
  [ $c = nov ] && l="without V" || l="V, VLEN $c"
  printf "%-20s %s\n" "$l" "$(python3 tests/compare_numpy.py $kind $typ $n $fwd $d/$c | cut -d: -f2-)"; done
rm -rf $d

#!/usr/bin/env bash
# pocketfft: dynamic instructions per transform. Baseline: the scalar build (POCKETFFT_NO_RVV) on a CPU without V;
# then the one dispatch binary build/fftdump on a CPU without V and at three vector lengths.
# usage: fft_counts.sh <kind: x2c|c2c|r2c> <n>      (x2c = the plan->exec kernel NumPy runs per row)
# count = (instructions of 11 transforms - instructions of 1) / 10, QEMU libinsn plugin
. "$(dirname "$0")/env.sh"
kind=$1; n=$2; d=$(mktemp -d)
per() { local a b; a=$(insn $1 $2 $kind double $n 1 $d/o 1); b=$(insn $1 $2 $kind double $n 1 $d/o 11); echo $(( (b-a)/10 )); }
s=$(per nov build/fftdump_scalar)
printf "%-32s %11s  instructions / transform\n" "scalar build, CPU without V" "$(echo $s | commas)"
for v in nov 128 256 512; do r=$(per $v build/fftdump)
  if [ $v = nov ]; then
    printf "%-32s %11s  %s\n" "build/fftdump, CPU without V" "$(echo $r | commas)" "$(awk -v s=$s -v r=$r 'BEGIN{printf "%.4f", r/s}')x the scalar count: kernels not used"
  else
    printf "%-32s %11s  %sx fewer\n" "build/fftdump, VLEN $v" "$(echo $r | commas)" "$(awk -v s=$s -v r=$r 'BEGIN{printf "%.1f", s/r}')"; fi; done
rm -rf $d

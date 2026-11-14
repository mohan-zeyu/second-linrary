#!/usr/bin/env bash
# pocketfft: dynamic instructions per transform, scalar build vs RVV build at three vector lengths.
# usage: fft_counts.sh <kind: x2c|c2c|r2c> <n>      (x2c = the plan->exec kernel NumPy runs per row)
. "$(dirname "$0")/env.sh"
kind=$1; n=$2; d=$(mktemp -d)
per() { local a b; a=$(insn $1 $2 $kind double $n 1 $d/o 1); b=$(insn $1 $2 $kind double $n 1 $d/o 11); echo $(( (b-a)/10 )); }
s=$(per nov build/fftdump_scalar)
printf "%-22s %12s  instructions / transform\n" "scalar (rv64gc)" "$(echo $s | commas)"
for v in 128 256 512; do r=$(per $v build/fftdump_rvv)
  printf "%-22s %12s  %sx fewer\n" "RVV, VLEN $v" "$(echo $r | commas)" "$(awk -v s=$s -v r=$r 'BEGIN{printf "%.1f", s/r}')"; done
rm -rf $d

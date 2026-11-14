#!/usr/bin/env bash
# jerasure Reed-Solomon encode with Ceph's call pattern: instructions per data byte, one binary,
# RVV on vs GF_COMPLETE_DISABLE_RVV=1.   usage: ec_ab.sh <k> <m> <w>
. "$(dirname "$0")/env.sh"
k=$1; m=$2; w=$3; chunk=1048576; B=build/rv-rvv-gcc/bin/jerasure_bench
run() { perbyte $1 $((k*chunk)) 9 $B count reed_sol_van:enc $k $m $w $chunk; }
s=$(GF_COMPLETE_DISABLE_RVV=1 run 256)
printf "%-34s %7s insns / data byte\n" "GF_COMPLETE_DISABLE_RVV=1 (scalar)" $s
for v in 128 256 512; do r=$(run $v)
  printf "%-34s %7s   %sx fewer\n" "RVV, VLEN $v" $r "$(awk -v s=$s -v r=$r 'BEGIN{printf "%.1f", s/r}')"; done

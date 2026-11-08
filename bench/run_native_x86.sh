#!/usr/bin/env bash
# T5: native x86-64 wall-clock of the same library and benchmarks, SSSE3 build vs scalar build.
# Purpose: show on real silicon what an instruction-count reduction of a pshufb/vrgather-class split-table
# kernel turns into in time (memory traffic and the scalar parts limit it).  Median of 5 runs, pinned to one CPU.
#   bench/run_native_x86.sh  -> results/native_x86_timing.csv
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
B=$REPO/build; OUT=$REPO/results/native_x86_timing.csv
CPU=${CPU:-$(( $(nproc) - 1 ))}
med() { sort -n | awk '{a[NR]=$1} END{print a[int((NR+1)/2)]}'; }
region() { local b=$1 w=$2 m=$3; for i in 1 2 3 4 5; do taskset -c $CPU $B/$b/bin/gf_region_bench time $w $m 1048576 400 1 | grep -o 'MB/s=[0-9.]*' | cut -d= -f2; done | med; }
jer() { local b=$1 t=$2 k=$3 m=$4 field=$5; for i in 1 2 3 4 5; do taskset -c $CPU $B/$b/bin/jerasure_bench time $t $k $m 8 1048576 40 2048 | grep -o "${field}_MB/s=[0-9.]*" | cut -d= -f2; done | med; }
echo "bench,x86_scalar_MBps,x86_sse_MBps,speedup" > "$OUT"
row() { echo "$1,$2,$3,$(python3 -c "print(f'{$3/$2:.1f}x')")" >> "$OUT"; }
for w in 8 16 32; do row "region multiply-xor w=$w 1 MiB" "$(region x86-scalar $w DEFAULT)" "$(region x86-sse $w DEFAULT)"; done
row "region XOR 1 MiB" "$(region x86-scalar 8 XOR)" "$(region x86-sse 8 XOR)"
for t in reed_sol_van cauchy_good; do for ph in encode decode; do
  row "jerasure $t 7+3 1 MiB chunks $ph" "$(jer x86-scalar $t 7 3 $ph)" "$(jer x86-sse $t 7 3 $ph)"; done; done
cat "$OUT"

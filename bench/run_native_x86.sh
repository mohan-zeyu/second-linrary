#!/usr/bin/env bash
# T5: native x86-64 wall-clock of the same library and benchmarks, SSSE3 build vs scalar build.
# Purpose: show on real silicon what an instruction-count reduction of a pshufb/vrgather-class split-table
# kernel turns into in time (memory traffic and the scalar parts limit it).
# Method: one pinned CPU; the two builds are run alternately (scalar, SSE, scalar, SSE, ...) so that drift of
# a shared cloud host affects both alike; median of RUNS runs per build, plus the min-max range.
#   bench/run_native_x86.sh  -> results/native_x86_timing.csv
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
B=$REPO/build; OUT=$REPO/results/native_x86_timing.csv
CPU=${CPU:-$(( $(nproc) - 1 ))}
RUNS=${RUNS:-9}
HOST=$(lscpu | sed -n 's/^Model name: *//p' | head -1)
stats() { sort -n | awk '{a[NR]=$1} END{printf "%s %s %s", a[int((NR+1)/2)], a[1], a[NR]}'; }   # median min max
measure() {   # measure <grep-field> <cmd...>   (the cmd's "{}" is replaced by the build name)
  local field=$1; shift
  local s=$(mktemp) v=$(mktemp)
  for i in $(seq "$RUNS"); do
    for b in x86-scalar x86-sse; do
      local out; out=$(taskset -c "$CPU" "${@//\{\}/$b}" | grep -o "${field}=[0-9.]*" | cut -d= -f2)
      [ $b = x86-scalar ] && echo "$out" >> "$s" || echo "$out" >> "$v"
    done
  done
  echo "$(stats < "$s") $(stats < "$v")"; rm -f "$s" "$v"; }
echo "bench,x86_scalar_MBps,x86_sse_MBps,speedup,scalar_range,sse_range,runs,host" > "$OUT"
row() { set -- "$1" $2
  echo "$1,$2,$5,$(python3 -c "print(f'{$5/$2:.1f}x')"),$3-$4,$6-$7,$RUNS,$HOST" >> "$OUT"; }
for w in 8 16 32; do
  row "region multiply-xor w=$w 1 MiB" "$(measure MB/s $B/{}/bin/gf_region_bench time $w DEFAULT 1048576 400 1)"
done
row "region XOR 1 MiB" "$(measure MB/s $B/{}/bin/gf_region_bench time 8 XOR 1048576 400 1)"
for t in reed_sol_van cauchy_good; do for ph in encode decode; do
  row "jerasure $t 7+3 1 MiB chunks $ph" "$(measure ${ph}_MB/s $B/{}/bin/jerasure_bench time $t 7 3 8 1048576 40 2048)"
done; done
cat "$OUT"

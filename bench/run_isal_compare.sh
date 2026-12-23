#!/usr/bin/env bash
# T11: Reed-Solomon encode, ISA-L (its RVV assembly, and its C base code on a CPU without V) against
# jerasure on this repository's gf-complete (RVV and scalar), same k, m and chunk size.
#   bench/run_isal_compare.sh         -> results/isal_compare.csv
#   bench/run_isal_compare.sh build   only builds build/isal-bench/isal_bench (for bench/cycles.py)
# Needs: scripts/build.sh (rv-rvv-gcc, rv-scalar-gcc) and upstream/isa-l (scripts/fetch_upstream.sh).
# Method as bench/counts.py: (count(N) - count(1)) / (N - 1) / (k * chunk), QEMU libinsn plugin.
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
I=$REPO/upstream/isa-l; O=$REPO/build/isal-bench; R=$REPO/results; mkdir -p "$O"
DEFS="-DHAVE_RVV=1 -DHAVE_ASM_HWPROBE_H=1 -I$I/include -I$I/erasure_code"
objs=""
# C files for the scalar ISA (so the binary also runs on a CPU without V, where ISA-L's dispatcher selects its
# C base code); only the assembly kernels need V in -march.
for f in $I/erasure_code/ec_base.c $I/erasure_code/riscv64/ec_riscv64_dispatcher.c $I/erasure_code/riscv64/ec_riscv64_highlevel_func.c; do
  o=$O/$(basename ${f%.c}).o; $RV_GCC -O2 -march=$RV_MARCH_BASE $DEFS -c $f -o $o || exit 1; objs="$objs $o"; done
for f in $I/erasure_code/riscv64/ec_multibinary_riscv64.S $I/erasure_code/riscv64/gf_*_rvv.S; do
  o=$O/$(basename ${f%.S}).o; $RV_GCC -O2 -march=$RV_MARCH_V -D__ASSEMBLY__ $DEFS -c $f -o $o || exit 1; objs="$objs $o"; done
$RV_GCC -O2 -march=$RV_MARCH_BASE -I$I/include "$REPO/bench/isal_bench.c" $objs -o $O/isal_bench || exit 1
[ "${1:-}" = build ] && exit 0

per() { # per <cpu> <bytes> <reps> cmd...   -> insns per data byte
  local cpu=$1 by=$2 n=$3; shift 3; local a b
  a=$(icount "$Q_RV" "$cpu" "$@" 1) && b=$(icount "$Q_RV" "$cpu" "$@" "$n") || return 1
  awk -v a="$a" -v b="$b" -v n="$n" -v by="$by" 'BEGIN{printf "%.4f", (b-a)/(n-1)/by}'
}
out=$R/isal_compare.csv
echo "library,build,k,m,chunk,cpu,reps,insns_per_data_byte,output" > "$out"
for km in "2 2" "4 2" "7 3" "8 3" "10 4"; do set -- $km; k=$1; m=$2
  for chunk in 4096 1048576; do
    reps=$(( chunk == 4096 ? 257 : 5 )); by=$(( k * chunk ))
    for v in nov 128 256 512; do
      [ $v = nov ] && cpu=$RV_CPU_NOV || cpu=$(rv_cpu $v)
      h=$("$Q_RV" -cpu "$cpu" "$O/isal_bench" $k $m $chunk 1) || exit 1
      echo "isa-l,isal-bench,$k,$m,$chunk,$v,$reps,$(per "$cpu" $by $reps "$O/isal_bench" $k $m $chunk),${h#coding_hash=}" >> "$out"
      b=$([ $v = nov ] && echo rv-scalar-gcc || echo rv-rvv-gcc); J=$REPO/build/$b/bin/jerasure_bench
      h=$("$Q_RV" -cpu "$cpu" "$J" count reed_sol_van:enc $k $m 8 $chunk 1 | grep -o 'coding_hash=.*') || exit 1
      echo "jerasure+gf-complete,$b,$k,$m,$chunk,$v,$reps,$(per "$cpu" $by $reps "$J" count reed_sol_van:enc $k $m 8 $chunk),${h#coding_hash=}" >> "$out"
    done
  done
done
echo "wrote $out ($(($(wc -l < "$out") - 1)) rows)"

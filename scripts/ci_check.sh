#!/usr/bin/env bash
# CI tier of the correctness matrix: minutes instead of hours, no QEMU plugins, nothing from the network.
#   scripts/ci_check.sh           (after: scripts/build.sh rv-rvv-gcc rv-rvv-clang rv-scalar-gcc rv-rvv-gcc-ubsan)
# Checks, all under qemu-riscv64 user mode:
#   1. tests/gf_region_check <w> quick for w = 4, 8, 16, 32: every region method against the bit-serial oracle,
#      RVV builds of both compilers at VLEN 128/256/512/1024, the RVV build with GF_COMPLETE_DISABLE_RVV set,
#      the RVV build on a CPU without V, and the scalar build. Zero mismatches, and one output hash per
#      (w, method) across all of these situations.
#   2. run-time detection: RVV selected with V, not selected without V or when disabled, nor with the draft V 0.7.1
#      (tests/v071_check, simulated).
#   3. gf-complete's own unit test for the default method of each width, and jerasure encode + decode
#      (verify=OK) for the three technique families, at VLEN 256.
#   4. tests/jerasure_check: every region function of jerasure against upstream's jerasure on scalar code, random shapes, matrices,
#      alignments and erasures; also with agnostic elements set to ones and with vl below VLMAX where the standard allows it.
#      tests/regions_check: gf-complete's functions for many regions called directly, in the same situations.
#      tests/alloc_check: every single allocation of jerasure's functions fails once.
#   5. tests/first_call: every function that can be the first one of a process; tests/jerasure_threads: four threads whose first calls
#      coincide.
# With QEMU from a distribution package: QEMU_PREFIX=/usr scripts/ci_check.sh
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
B=$REPO/build; T=$(mktemp -d); fail=0
note() { echo "$*"; }
bad()  { echo "FAIL: $*"; fail=1; }

# ---- 1. region check
jobs=$T/jobs; : > "$jobs"
add() { echo "$1 > $T/rc_$2.csv 2> $T/rc_$2.err || echo rc=\$? > $T/rc_$2.rc" >> "$jobs"; }
for w in 4 8 16 32; do
  for b in rv-rvv-gcc rv-rvv-clang; do for v in 128 256 512 1024; do
    add "$Q_RV -cpu $(rv_cpu $v) $B/$b/bin/gf_region_check $w quick" "${b}_v${v}_w${w}"
  done; done
  add "$Q_RV -E GF_COMPLETE_DISABLE_RVV=1 -cpu $(rv_cpu 256) $B/rv-rvv-gcc/bin/gf_region_check $w quick" "rv-rvv-gcc_off_w${w}"
  add "$Q_RV -cpu $RV_CPU_NOV $B/rv-rvv-gcc/bin/gf_region_check $w quick" "rv-rvv-gcc_nov_w${w}"
  add "$Q_RV -cpu $RV_CPU_NOV $B/rv-scalar-gcc/bin/gf_region_check $w quick" "rv-scalar-gcc_nov_w${w}"
done
xargs -d '\n' -P "${JOBS:-$(nproc)}" -I{} bash -c '{}' < "$jobs"
runs=0
for f in "$T"/rc_*.csv; do
  n=${f##*/rc_}; n=${n%.csv}; runs=$((runs+1))
  [ -e "$T/rc_$n.rc" ] && bad "gf_region_check $n: $(cat "$T/rc_$n.rc") $(tail -1 "$T/rc_$n.err")"
  awk -F, 'NR>1 && $7!=0 {exit 1}' "$f" || bad "gf_region_check $n: mismatches"
  [ "$(wc -l < "$f")" -gt 1 ] || bad "gf_region_check $n: no output"
done
# one hash per (w, method) over all situations; "-NOSIMD" methods are the scalar twins and must agree as well
hashes=$(cat "$T"/rc_*.csv | awk -F, '$1 ~ /^[0-9]+$/ {m=$2; sub(/-NOSIMD$/, "", m); print $1 "," m "," $8}' | sort -u)
dups=$(echo "$hashes" | cut -d, -f1,2 | sort | uniq -d)
[ -z "$dups" ] || bad "different output hashes for: $(echo $dups)"
bytes=$(cat "$T"/rc_*.csv | awk -F, '$1 ~ /^[0-9]+$/ {s+=$6} END {printf "%.3e", s}')
note "region check: $runs runs, $(echo "$hashes" | wc -l) (w, method) pairs each with one hash, $bytes bytes compared"

# ---- 2. detection (gf_region_check ends with rvv=0 or rvv=1 on stderr)
for b in rv-rvv-gcc rv-rvv-clang; do
  rvv() { $Q_RV "$@" "$B/$b/bin/gf_region_check" 8 quick 2>&1 >/dev/null | grep -o 'rvv=[01]'; }
  on=$(rvv -cpu "$(rv_cpu 256)"); off=$(rvv -E GF_COMPLETE_DISABLE_RVV=1 -cpu "$(rv_cpu 256)"); nov=$(rvv -cpu "$RV_CPU_NOV")
  [ "$on,$off,$nov" = rvv=1,rvv=0,rvv=0 ] || bad "detection, $b: with V $on, disabled $off, without V $nov"
done
note "detection: with V $on, disabled $off, without V $nov"
for b in rv-rvv-gcc rv-rvv-clang; do
  $Q_RV -cpu "$RV_CPU_NOV" "$B/$b/bin/v071_check" > "$T/v071.out" 2>&1 || bad "v071_check $b: $(tail -1 "$T/v071.out")"
done
note "$(tail -1 "$T/v071.out")"

# ---- 3. upstream unit test and jerasure round trips
for w in 4 8 16 32; do
  $Q_RV -cpu "$(rv_cpu 256)" "$B/rv-rvv-gcc/bin/gf_unit" $w A 1 - > "$T/unit_$w.out" 2>&1 || bad "gf_unit $w A 1 -: $(tail -1 "$T/unit_$w.out")"
done
for t in "reed_sol_van 7 3 8" "reed_sol_van 10 4 16" "reed_sol_van 4 2 32" "reed_sol_r6_op 4 2 8" "cauchy_good 7 3 8"; do
  for v in 128 256 512; do
    $Q_RV -cpu "$(rv_cpu $v)" "$B/rv-rvv-gcc/bin/jerasure_bench" count $t 65536 2 | grep -q verify=OK || bad "jerasure_bench $t at VLEN $v"
  done
done
note "gf_unit (w = 4, 8, 16, 32) and jerasure encode/decode (5 configurations x 3 VLEN): done"

# ---- 4. jerasure against upstream's jerasure, gf-complete's functions for many regions
N=${CASES:-120}; seed=1; jobs=$T/jobs4; : > "$jobs"
check() {      # both programs must succeed, and say whether they used the vector kernels
  local jc="kernels: RVV" rg="kernels: yes"
  case "$2 $3" in *v=false*|*DISABLE*) jc="kernels: none" rg="kernels: no" ;; esac
  echo "$Q_RV $3 -cpu $2 $B/$1/bin/jerasure_check $N $seed > $T/jc_$seed.out 2>&1 && grep -q '$jc' $T/jc_$seed.out || echo '$1 $2 $3 seed $seed' > $T/jc_$seed.bad" >> "$jobs"
  echo "$Q_RV $3 -cpu $2 $B/$1/bin/regions_check $((10*N)) $seed > $T/rg_$seed.out 2>&1 && grep -q '$rg' $T/rg_$seed.out || echo '$1 $2 $3 seed $seed' > $T/rg_$seed.bad" >> "$jobs"
  seed=$((seed+1))
}
ones=,rvv_ta_all_1s=true,rvv_ma_all_1s=true; half=,rvv_vl_half_avl=true
for o in ones half; do      # older versions of QEMU do not know them
  "$Q_RV" -cpu "$(rv_cpu 128)${!o}" "$B/rv-rvv-gcc/bin/gf_methods" 8 -A -L > /dev/null 2>&1 || { note "this QEMU has no option ${!o#,}"; declare $o=; }
done
for b in rv-rvv-gcc rv-rvv-clang; do
  for v in 128 256 512 1024; do check $b "$(rv_cpu $v)" ""; done
  check $b "$(rv_cpu 128)$ones" ""; check $b "$(rv_cpu 256)$half" ""; check $b "$(rv_cpu 512)$ones$half" ""
  check $b "$RV_CPU_NOV" ""; check $b "$(rv_cpu 256)" "-E GF_COMPLETE_DISABLE_RVV=1"
done
check rv-rvv-gcc-ubsan "$(rv_cpu 256)" ""     # traps at undefined behaviour
xargs -d '\n' -P "${JOBS:-$(nproc)}" -I{} bash -c '{}' < "$jobs"
for f in "$T"/jc_*.bad; do [ -e "$f" ] && bad "jerasure_check $(cat "$f"): $(tail -3 "${f%.bad}.out")"; done
for f in "$T"/rg_*.bad; do [ -e "$f" ] && bad "regions_check $(cat "$f"): $(tail -3 "${f%.bad}.out")"; done
for b in rv-rvv-gcc rv-rvv-gcc-ubsan; do
  $Q_RV -cpu "$(rv_cpu 128)" "$B/$b/bin/alloc_check" 8 > "$T/alloc.out" 2>&1 || bad "alloc_check $b: $(grep -m 3 FAILED "$T/alloc.out")"
  note "$(tail -1 "$T/alloc.out")"
done
note "jerasure_check: $((seed-1)) runs, $(sed -n 's/.*, \([0-9]*\) checks.*/\1/p' "$T"/jc_*.out | awk '{s+=$1} END {print s}') comparisons with upstream's jerasure"
note "regions_check: $((seed-1)) runs, $(sed -n 's/.*, \([0-9]*\) checks.*/\1/p' "$T"/rg_*.out | awk '{s+=$1} END {print s}') comparisons with a bit-serial reference"

# ---- 5. first calls, threads
for b in rv-rvv-gcc rv-rvv-clang; do for c in "$(rv_cpu 128)" "$(rv_cpu 512)" "$RV_CPU_NOV"; do
  $Q_RV -cpu "$c" "$B/$b/bin/first_call" > "$T/first.out" 2>&1 || bad "first_call $b $c: $(tail -1 "$T/first.out")"
done; done
note "$(tail -1 "$T/first.out") in each of 6 runs"
for c in "$(rv_cpu 128)" "$(rv_cpu 256)" "$RV_CPU_NOV"; do for i in 1 2 3 4 5 6; do
  timeout 120 $Q_RV -cpu "$c" "$B/rv-rvv-gcc/bin/jerasure_threads" 4 2 > "$T/thr.out" 2>&1 || bad "jerasure_threads $c: $(tail -1 "$T/thr.out")"
done; done
note "jerasure_threads: 18 processes with 4 threads each"
[ $fail = 0 ] && echo "CI CHECK PASSED" || echo "CI CHECK FAILED"
exit $fail

#!/usr/bin/env bash
# The other architectures must be unaffected by the RVV work, and the out-of-bounds fix (dist/gf-complete/0001)
# applies to all of them:  tests/gf_region_check <w> quick  on the x86-64 SSE build and the scalar build
# (native) and on the AArch64 NEON build (qemu-aarch64). Zero mismatches, and one output hash per (w, method).
#   scripts/ci_check_other.sh      (after: scripts/build.sh x86-sse x86-scalar a64-neon)
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
B=$REPO/build; T=$(mktemp -d); fail=0
# The SSE and NEON kernels of upstream gf-complete assert that source and destination are congruent modulo 16;
# keep the scalar build to the same cases so that all three produce the same hashes.
export GF_REGION_CHECK_CONGRUENT_ONLY=1
for w in 4 8 16 32; do
  "$B/x86-sse/bin/gf_region_check" $w quick > "$T/x86-sse_$w.csv" 2> "$T/x86-sse_$w.err" || { echo "FAIL x86-sse w=$w"; fail=1; } &
  "$B/x86-scalar/bin/gf_region_check" $w quick > "$T/x86-scalar_$w.csv" 2> "$T/x86-scalar_$w.err" || { echo "FAIL x86-scalar w=$w"; fail=1; } &
  "$Q_A64" -E GF_REGION_CHECK_CONGRUENT_ONLY=1 "$B/a64-neon/bin/gf_region_check" $w quick > "$T/a64-neon_$w.csv" 2> "$T/a64-neon_$w.err" || { echo "FAIL a64-neon w=$w"; fail=1; } &
  wait
done
grep -l . "$T"/*.err 2>/dev/null | while read -r e; do grep -q "mismatches=0" "$e" || { echo "stderr of $(basename "$e"):"; tail -3 "$e"; }; done
for f in "$T"/*.csv; do
  awk -F, 'NR>1 && $7!=0 {exit 1}' "$f" || { echo "FAIL: mismatches in $(basename "$f")"; fail=1; }
  [ "$(wc -l < "$f")" -gt 1 ] || { echo "FAIL: no output in $(basename "$f")"; fail=1; }
done
hashes=$(cat "$T"/*.csv | awk -F, '$1 ~ /^[0-9]+$/ {m=$2; sub(/-NOSIMD$/, "", m); print $1 "," m "," $8}' | sort -u)
dups=$(echo "$hashes" | cut -d, -f1,2 | sort | uniq -d)
[ -z "$dups" ] || { echo "FAIL: different output hashes for: $(echo $dups)"; fail=1; }
# the shared code of jerasure changed as well: against upstream's jerasure (x86-64 native, AArch64 under QEMU), and with threads
for r in "x86-sse|" "x86-scalar|" "a64-neon|$Q_A64"; do
  b=${r%%|*}; q=${r#*|}
  $q "$B/$b/bin/jerasure_check" 5 "${CASES:-300}" > "$T/jc.out" 2>&1 || { echo "FAIL jerasure_check $b: $(tail -3 "$T/jc.out")"; fail=1; }
  echo "$b: $(tail -1 "$T/jc.out")"
  $q "$B/$b/bin/gf_regions_test" 5 5000 > "$T/rg.out" 2>&1 || { echo "FAIL gf_regions_test $b: $(tail -3 "$T/rg.out")"; fail=1; }
  $q "$B/$b/bin/alloc_check" 1 15 > "$T/alloc.out" 2>&1 || { echo "FAIL alloc_check $b: $(tail -3 "$T/alloc.out")"; fail=1; }
  $q "$B/$b/bin/first_call" > "$T/first.out" 2>&1 || { echo "FAIL first_call $b: $(tail -1 "$T/first.out")"; fail=1; }
  for i in 1 2 3 4 5; do timeout 120 $q "$B/$b/bin/jerasure_threads" 4 2 > "$T/thr.out" 2>&1 || { echo "FAIL jerasure_threads $b: $(tail -1 "$T/thr.out")"; fail=1; }; done
done
echo "x86-64 SSE, x86-64 scalar, AArch64 NEON: $(ls "$T"/*.csv | wc -l) runs, $(echo "$hashes" | wc -l) (w, method) pairs each with one hash"
[ $fail = 0 ] && echo "CI CHECK (other architectures) PASSED" || echo "CI CHECK (other architectures) FAILED"
exit $fail

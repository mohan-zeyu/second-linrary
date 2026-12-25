#!/usr/bin/env bash
# C9: Swift's own erasure-coding code (Ubuntu's python3-swift 2.35.0) on the same swap.
#
# liberasurecode/distro/swift_ec_path.py imports chunk_transformer and ECAppIter from
# swift.proxy.controllers.obj, ObjectReconstructor from swift.obj.reconstructor and ECStoragePolicy from
# swift.common.storage_policy, and drives them with in-memory fragment archives: the proxy's PUT transform,
# the proxy's GET decode and the reconstructor's rebuild. NO Swift service is started (no proxy, no object
# server, no ring, no disk): this is Swift's EC code path, not a Swift cluster.
#
#   liberasurecode/distro/run_swift_layer.sh
#
# Needs: fetch_sysroot.sh --with-swift, and run_distro_swift.sh run AFTER that (it checks the sysroot's files
# against the packages and writes ubuntu_packages.csv, which this script's collector reads).
# Same situations as run_distro_swift.sh (common.sh). For each: `check` (hash of all fragment archives, GETs
# from several sets of k nodes, every node's archive rebuilt) and `count put|get` (4 MiB object = 4 segments)
# at 1, 5 and 9 repetitions under the insn plugin.
# Output: results/ubuntu_swift_layer.csv, results/ubuntu_swift_layer_instructions.csv, build/logs/c9_swift_layer.log
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"
LOGD=$REPO/build/logs/c9_swift_layer
LOG=$REPO/build/logs/c9_swift_layer.log
PK=$RES/ubuntu_packages.csv
P=swift_ec_path.py
DP=usr/lib/python3/dist-packages
[ -d "$SYSROOT/$DP/swift" ] || { echo "no python3-swift in the sysroot: run fetch_sysroot.sh --with-swift" >&2; exit 1; }
[ -f "$PK" ] || { echo "run liberasurecode/distro/run_distro_swift.sh first" >&2; exit 1; }
mkdir -p "$LOGD"

COUNTS="put jerasure_rs_vand 10 4 4194304
get jerasure_rs_vand 10 4 4194304
put jerasure_rs_cauchy 10 4 4194304
get jerasure_rs_cauchy 10 4 4194304"
export C9_REPS="1 5 9"

{
echo "# C9 Swift-layer run, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "# host: $(uname -srm); qemu: $("$Q_RV" --version | head -1); ASLR control: ${ASLR:-none}"
} > "$LOG"
grep -q ',python3-swift,.*swift/proxy/controllers/obj.py' "$PK" \
  || { echo "ubuntu_packages.csv has no python3-swift file rows: rerun run_distro_swift.sh" >&2; exit 1; }

qpy $P nov - - - check jerasure_rs_vand:4:2 --size 4096 > /dev/null 2>&1     # warm the bytecode cache
run_sit() {
  local name=$1 cpu=$3 dir=$4 env=$5
  qpy $P "$cpu" "$dir" "$env" - check > "$LOGD/$name.check.txt" 2>&1; echo "EXIT $?" >> "$LOGD/$name.check.txt"
}
n=0
while IFS='|' read -r name lib cpu dir env; do
  run_sit "$name" "$lib" "$cpu" "$dir" "$env" &
  n=$((n+1)); [ $((n % JOBS)) = 0 ] && wait
done <<< "$SITS"
wait
echo "check: $(grep -l '^EXIT 0' "$LOGD"/*.check.txt | wc -l) of $(echo "$SITS" | wc -l) situations exited 0"

n=0; : > "$LOGD/counts.raw"
while IFS='|' read -r name lib cpu dir env; do
  while read -r op ec k m bytes; do
    for r in $C9_REPS; do
      count_one $P "$LOGD/counts.raw" "$LOGD" "$name" "$cpu" "$dir" "$env" "$op" "$ec" "$k" "$m" "$bytes" "$r" &
      n=$((n+1)); [ $((n % JOBS)) = 0 ] && wait
    done
  done <<< "$COUNTS"
done <<< "$SITS"
wait
find "$LOGD" -name 'plugin.*.log' -delete
sort -o "$LOGD/counts.raw" "$LOGD/counts.raw"
echo "counts: $(wc -l < "$LOGD/counts.raw") instrumented runs"

python3 "$HERE/c9_collect.py" swift "$SYSROOT" "$LOGD" >> "$LOG"
rc=$?
echo "wrote results/ubuntu_swift_layer.csv, ubuntu_swift_layer_instructions.csv; log ${LOG#$REPO/}"
exit $rc

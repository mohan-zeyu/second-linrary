#!/usr/bin/env bash
# C9: the drop-in claim with real distribution binaries.
#
# The UNMODIFIED Ubuntu 25.04 riscv64 packages (python3.13, python3-pyeclib, liberasurecode1, libjerasure2,
# libgf-complete1t64, glibc; unpacked by fetch_sysroot.sh) run liberasurecode/distro/pyeclib_dropin.py under
# qemu-riscv64, first as shipped, then with ONE file replaced: LD_LIBRARY_PATH points at a directory that
# holds nothing but this repository's libgf_complete.so.1 (build_dropin.sh), so libJerasure.so.2,
# liberasurecode.so.1, pyeclib_c and Python stay the distribution's.
#
#   liberasurecode/distro/run_distro_swift.sh            everything
#   liberasurecode/distro/run_distro_swift.sh abi        only the symbol comparison
#
# Situations (one row each in results/ubuntu_liberasurecode.csv; defined in common.sh):
#   ubuntu-nov  ubuntu-v256                 stock libgf_complete on a CPU without V / with V at VLEN 256
#   rvv-v128 rvv-v256 rvv-v512 rvv-v1024    ours swapped in, CPU with V
#   rvv-nov  rvv-nov-nozb                   ours on a CPU without V (and without V, Zba, Zbb, Zbs)
#   rvv-v256-disabled                       ours, V present, GF_COMPLETE_DISABLE_RVV=1
#   rvvO1-v256  rvvO1-nov                   ours built at the Ubuntu package's optimisation level (-O1)
#   rvvzb-v256                              the C7 library build/lec/rv-rvv-gcc (rv64gc_zba_zbb_zbs hooks)
# For each: `info` (which files are mapped, their SHA-256, gf-complete's dispatch flag), `check` (fragment
# hashes, decode and reconstruct for 1..m erasures) and `count` at 1, 17 and 33 repetitions under the insn
# plugin.
#
# Output: results/ubuntu_liberasurecode.csv    one row per situation
#         results/ubuntu_instructions.csv   every instruction-count measurement with its three raw counts
#         results/ubuntu_abi.csv      exported symbols, SONAME, DT_NEEDED, glibc versions: Ubuntu vs ours
#         results/ubuntu_packages.csv the packages of the sysroot (name, version, SHA256) and the EC files
#         build/logs/c9_distro_swift.log, build/logs/c9_distro/<situation>.{info,check}.txt
# Exit status 0 iff every situation verified and produced the stock fragment hash.
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"
LOGD=$REPO/build/logs/c9_distro
LOG=$REPO/build/logs/c9_distro_swift.log
GFLIB=$SYSROOT/usr/lib/$MA/libgf_complete.so.1.0.0
NM=riscv64-linux-gnu-nm; RE=riscv64-linux-gnu-readelf
P=pyeclib_dropin.py
mkdir -p "$LOGD"

# ---------------------------------------------------------------------------------------------- ABI
abi() {
  local out=$RES/ubuntu_abi.csv rc=0 a b=$GFLIB d need miss rem add st s
  syms() { $NM -D --defined-only "$1" | awk '{print $2" "$3}' | sort; }
  dyn() { { $RE -d "$1" | grep -E "$2" || true; } | sed -E 's/.*\[(.*)\].*/\1/' | sort | tr '\n' ' ' | sed 's/ $//'; }
  glibc() { $RE -V "$1" | grep -oE 'GLIBC_[0-9.]+' | sort -uV | tail -1; }
  echo "library,new,ref,soname_new,soname_ref,needed_new,needed_ref,max_glibc_new,max_glibc_ref,symbols_new,symbols_ref,removed,added,jerasure_imports,jerasure_imports_missing,status,detail" > "$out"
  # what the distribution's libJerasure.so.2 actually imports from libgf_complete
  need=$($NM -D --undefined-only "$SYSROOT/usr/lib/$MA/libJerasure.so.2" | awk '{print $2}' | grep -E '^(gf_|galois_)' | sort | tr '\n' ' ' | sed 's/ $//')
  for d in $DROPINS; do
    a=$d/libgf_complete.so.1; [ -f "$a" ] || continue
    st=PASS
    rem=$(comm -23 <(syms "$b") <(syms "$a") | awk '{print $2}' | tr '\n' ' ' | sed 's/ $//')
    add=$(comm -13 <(syms "$b") <(syms "$a") | awk '{print $2}' | tr '\n' ' ' | sed 's/ $//')
    miss=""; for s in $need; do syms "$a" | grep -q " $s\$" || miss="$miss $s"; done
    [ -n "$rem" ] && st=FAIL; [ -n "$miss" ] && st=FAIL
    [ "$(dyn "$a" SONAME)" = "$(dyn "$b" SONAME)" ] || st=FAIL
    [ "$(dyn "$a" NEEDED)" = "$(dyn "$b" NEEDED)" ] || st=FAIL
    [ $st = PASS ] || rc=1
    echo "libgf_complete.so.1,$(basename "$d"),ubuntu-plucky,$(dyn "$a" SONAME),$(dyn "$b" SONAME),\"$(dyn "$a" NEEDED)\",\"$(dyn "$b" NEEDED)\",$(glibc "$a"),$(glibc "$b"),$(syms "$a" | wc -l),$(syms "$b" | wc -l),$(echo $rem | wc -w),$(echo $add | wc -w),$(echo $need | wc -w),$(echo $miss | wc -w),$st,\"removed: ${rem:-none}; added: ${add:-none}; libJerasure.so.2 imports: $need\"" >> "$out"
  done
  cut -d, -f1-3,8-16 "$out"
  return $rc
}
if [ "${1:-}" = abi ]; then abi; exit $?; fi

# instruction-count measurements: op ec_type k m bytes   (1 MiB = Swift's default ec_object_segment_size)
COUNTS="enc jerasure_rs_vand 10 4 1048576
dec jerasure_rs_vand 10 4 1048576
enc jerasure_rs_vand 4 2 1048576
enc jerasure_rs_vand 8 4 1048576
enc jerasure_rs_cauchy 10 4 1048576
dec jerasure_rs_cauchy 10 4 1048576"
export C9_REPS="1 17 33"

{
echo "# C9 distro drop-in run, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "# host: $(uname -srm); qemu: $("$Q_RV" --version | head -1); insn plugin: $PL_INSN"
echo "# sysroot: $SYSROOT ($(($(wc -l < "$SYSROOT/MANIFEST.csv") - 1)) packages in MANIFEST.csv); ASLR control: ${ASLR:-none}"
} > "$LOG"

# ---------------------------------------------------------------------------------------------- 1. integrity
# The files of the EC stack in the sysroot must be bit-identical to the contents of the verified .deb files.
PK=$RES/ubuntu_packages.csv
echo "kind,package,version,sha256,file" > "$PK"
awk -F, 'NR>1{print "package," $1 "," $2 "," $4 "," $5}' "$SYSROOT/MANIFEST.csv" >> "$PK"
check_file libgf-complete1t64 usr/lib/$MA/libgf_complete.so.1.0.0 "$PK" "$LOG"
check_file libjerasure2 usr/lib/$MA/libJerasure.so.2.0.0 "$PK" "$LOG"
check_file liberasurecode1 usr/lib/$MA/liberasurecode.so.1.6.3 "$PK" "$LOG"
check_file python3-pyeclib usr/lib/python3/dist-packages/pyeclib_c.abi3.so "$PK" "$LOG"
check_file python3-pyeclib usr/lib/python3/dist-packages/pyeclib/ec_iface.py "$PK" "$LOG"
check_file python3.13-minimal usr/bin/python3.13 "$PK" "$LOG"
check_file libc6 usr/lib/$MA/libc.so.6 "$PK" "$LOG"
check_file libc6 usr/lib/$MA/ld-linux-riscv64-lp64d.so.1 "$PK" "$LOG"
if [ -d "$SYSROOT/usr/lib/python3/dist-packages/swift" ]; then      # only with fetch_sysroot.sh --with-swift
  for f in swift/proxy/controllers/obj.py swift/obj/reconstructor.py swift/common/storage_policy.py; do
    check_file python3-swift "usr/lib/python3/dist-packages/$f" "$PK" "$LOG"
  done
fi
[ $integrity_rc = 0 ] || { echo "sysroot differs from the packages; aborting" >&2; exit 1; }
for d in $DROPINS; do
  [ -f "$d/libgf_complete.so.1" ] || continue
  echo "file,(this repository),$(basename "$d"),$(sha256sum "$d/libgf_complete.so.1" | cut -d' ' -f1),${d#$REPO/}/libgf_complete.so.1" >> "$PK"
done
echo "integrity: sysroot EC-stack files equal the package contents"

# ---------------------------------------------------------------------------------------------- 2. ABI
{ echo; echo "## ABI: Ubuntu libgf_complete.so.1 vs ours"; abi; } >> "$LOG" 2>&1 || { echo "ABI check failed" >&2; exit 1; }
echo "abi: $(tail -n +2 "$RES/ubuntu_abi.csv" | cut -d, -f2,16 | tr '\n' ' ')"

# ---------------------------------------------------------------------------------------------- 3. info + check
qpy $P nov - - - info > /dev/null 2>&1     # warm the bytecode cache before anything runs in parallel
run_sit() {
  local name=$1 cpu=$3 dir=$4 env=$5
  qpy $P "$cpu" "$dir" "$env" - info  > "$LOGD/$name.info.txt" 2>&1;  echo "EXIT $?" >> "$LOGD/$name.info.txt"
  qpy $P "$cpu" "$dir" "$env" - check > "$LOGD/$name.check.txt" 2>&1; echo "EXIT $?" >> "$LOGD/$name.check.txt"
}
n=0
while IFS='|' read -r name lib cpu dir env; do
  run_sit "$name" "$lib" "$cpu" "$dir" "$env" &
  n=$((n+1)); [ $((n % JOBS)) = 0 ] && wait
done <<< "$SITS"
wait
echo "check: $(grep -l '^EXIT 0' "$LOGD"/*.check.txt | wc -l) of $(echo "$SITS" | wc -l) situations exited 0"

# the dynamic loader's own account of the swap (LD_DEBUG=libs), for the stock and the swapped case
{
  echo; echo "## LD_DEBUG=libs excerpt (lines naming libgf_complete or libJerasure)"
  echo "# ubuntu-v256"; qpy $P 256 - LD_DEBUG=libs - info 2>&1 | grep -E 'libgf_complete|libJerasure' | sed -E -e 's/^ +[0-9]+:\s*//' -e "s|$SYSROOT|<sysroot>|g" -e "s|$REPO/||g"
  echo "# rvv-v256";    qpy $P 256 "$OURS" LD_DEBUG=libs - info 2>&1 | grep -E 'libgf_complete|libJerasure' | sed -E -e 's/^ +[0-9]+:\s*//' -e "s|$SYSROOT|<sysroot>|g" -e "s|$REPO/||g"
} >> "$LOG"

# ---------------------------------------------------------------------------------------------- 4. counts
qpy $P nov - - - count enc jerasure_rs_vand 10 4 4096 1 > /dev/null 2>&1    # cache warm-up for the count imports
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

# ---------------------------------------------------------------------------------------------- 5. CSV
python3 "$HERE/c9_collect.py" pyeclib "$SYSROOT" "$LOGD" >> "$LOG"
rc=$?
echo "wrote results/ubuntu_liberasurecode.csv, ubuntu_instructions.csv, ubuntu_abi.csv, ubuntu_packages.csv; log ${LOG#$REPO/}"
exit $rc

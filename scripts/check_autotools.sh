#!/usr/bin/env bash
# Exercise gf-complete's autotools integration of the RVV backend on scratch copies: autoreconf -> configure
# --host=riscv64-linux-gnu -> make -> gf_unit under QEMU, on a CPU with V and on one without.
#   default        user CFLAGS with their own -march, which must not drop the V -march of src/rvv
#   disable-rvv    no vector kernels wanted
#   disable-sse    must not switch off RVV as well
#   vpath          configured in another directory
#   old-compiler   one without -mrvv-vector-bits and without segment intrinsics, like GCC 13: a library without vector kernels
#   fixed-length   everything compiled for V with registers of 256 bits; the kernels in src/rvv must not depend on that
# Log: build/logs/autotools.log
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
LOG=$REPO/build/logs/autotools.log; mkdir -p "$REPO/build/logs"; : > "$LOG"
WORK=$REPO/build/autotools-check; rm -rf "$WORK"; mkdir -p "$WORK"
OLD=$WORK/old-gcc
printf '%s\n' '#!/bin/sh' \
  'for a; do case $a in -mrvv-vector-bits=*) echo "error: unrecognized command-line option $a" >&2; exit 1 ;; esac; done' \
  'exec riscv64-linux-gnu-gcc-14 -D__riscv_vlseg4e8_v_u8m1x4=not_in_this_compiler "$@"' > "$OLD"
chmod +x "$OLD"

vector_objects() { local n=0 o; for o in "$@"; do [ -e "$o" ] && [ "$(riscv64-linux-gnu-objdump -d "$o" | grep -cP '\tv[a-z0-9.]+\t')" -gt 0 ] && n=$((n+1)); done; echo $n; }

# check <tag> <compiler> <CFLAGS> <options> <objects of src/rvv with V instructions: yes or no> <CPUs>
check() {
  local tag=$1 cc=$2 cf=$3 extra=$4 expected=$5 cpus=$6 D=$WORK/$1 B kernels others ok=0 tot=0 w cpu flags
  mkdir -p "$D"; cp -a "$REPO/gf-complete" "$D/src"
  ( cd "$D/src" && autoreconf -fi ) >> "$LOG" 2>&1 || { echo "$tag: autoreconf FAIL" | tee -a "$LOG"; return 1; }
  B=$D/src; [ $tag = vpath ] && { B=$D/obj; mkdir -p "$B"; }
  ( cd "$B" && "$D/src/configure" --host=riscv64-linux-gnu CC="$cc" CFLAGS="$cf" --disable-shared $extra ) >> "$LOG" 2>&1 \
    || { echo "$tag: configure FAIL" | tee -a "$LOG"; return 1; }
  ( cd "$B" && make -j2 ) >> "$LOG" 2>&1 || { echo "$tag: make FAIL" | tee -a "$LOG"; return 1; }
  kernels=$(vector_objects "$B"/src/rvv/*.o); others=$(vector_objects "$B"/src/*.o)
  for w in 4 8 16 32; do
    for cpu in $cpus; do
      tot=$((tot+1)); $Q_RV -cpu "$cpu" -L /usr/riscv64-linux-gnu "$B/test/gf_unit" $w A 1 - > /dev/null 2>&1 && ok=$((ok+1))
    done
  done
  flags=$(grep -E '^(SIMD_FLAGS|RVV_FLAGS) =' "$B/src/Makefile" | tr '\n' ' ')
  echo "$tag: build ok; V instructions in $kernels objects of src/rvv and in $others others; gf_unit $ok/$tot pass; $flags" | tee -a "$LOG"
  [ $ok = $tot ] || return 1
  if [ $expected = yes ]; then [ "$kernels" -ge 4 ]; else [ "$kernels" = 0 ]; fi
}

GCC=riscv64-linux-gnu-gcc-14 BOTH="$(rv_cpu 256) $RV_CPU_NOV" FAILED=""
check default      $GCC   "-O2 -march=rv64gc_zba_zbb" "" yes "$BOTH" || FAILED+=" default"
check disable-rvv  $GCC   "-O2" --disable-rvv no "$BOTH" || FAILED+=" disable-rvv"
check disable-sse  $GCC   "-O2" --disable-sse yes "$BOTH" || FAILED+=" disable-sse"
check vpath        $GCC   "-O2" "" yes "$BOTH" || FAILED+=" vpath"
check old-compiler "$OLD" "-O2" "" no "$BOTH" || FAILED+=" old-compiler"
check fixed-length $GCC   "-O2 -march=rv64gcv_zvl256b -mrvv-vector-bits=zvl" "" yes "$(rv_cpu 256)" || FAILED+=" fixed-length"
if [ -n "$FAILED" ]; then echo "AUTOTOOLS CHECK FAILED:$FAILED" | tee -a "$LOG"; exit 1; fi
echo "AUTOTOOLS CHECK PASSED" | tee -a "$LOG"

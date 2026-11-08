#!/usr/bin/env bash
# Exercise gf-complete's autotools integration of the RVV backend on a scratch copy:
# autoreconf -> configure --host=riscv64-linux-gnu -> make -> make check-style gf_unit runs under QEMU,
# with a user CFLAGS that sets its own -march (the case that must not drop the V -march of src/rvv),
# plus a --disable-rvv build.  Log: results/autotools_check.log
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
LOG=$REPO/results/autotools_check.log; : > "$LOG"
for cfg in "default|-O2 -march=rv64gc_zba_zbb|" "disable-rvv|-O2|--disable-rvv" "vpath|-O2|"; do
  IFS='|' read -r tag cf extra <<< "$cfg"
  D=$REPO/build/autotools-check/$tag; rm -rf "$D"; mkdir -p "$D"; cp -a "$REPO/gf-complete" "$D/src"
  ( cd "$D/src" && autoreconf -fi ) >> "$LOG" 2>&1 || { echo "$tag: autoreconf FAIL" | tee -a "$LOG"; continue; }
  B=$D/src; [ $tag = vpath ] && { B=$D/obj; mkdir -p "$B"; }
  ( cd "$B" && "$D/src/configure" --host=riscv64-linux-gnu CC=riscv64-linux-gnu-gcc-14 CFLAGS="$cf" --disable-shared $extra ) >> "$LOG" 2>&1 \
    || { echo "$tag: configure FAIL" | tee -a "$LOG"; continue; }
  ( cd "$B" && make -j2 ) >> "$LOG" 2>&1 || { echo "$tag: make FAIL" | tee -a "$LOG"; continue; }
  nrvv=$(ls "$B"/src/rvv/*.o 2>/dev/null | wc -l)
  bad=0; for o in "$B"/src/*.o; do [ "$(riscv64-linux-gnu-objdump -d "$o" | grep -cP '\tv[a-z0-9.]+\t')" -gt 0 ] && bad=$((bad+1)); done
  ok=0; tot=0
  for w in 4 8 16 32; do
    for cpu in "$(rv_cpu 256)" "$RV_CPU_NOV"; do
      tot=$((tot+1)); $Q_RV -cpu "$cpu" -L /usr/riscv64-linux-gnu "$B/test/gf_unit" $w A 1 - > /dev/null 2>&1 && ok=$((ok+1))
    done
  done
  dbg=$(grep -E '^(SIMD_FLAGS|RVV_FLAGS) =' "$B/src/Makefile" | tr '\n' ' ')
  echo "$tag: build ok; $nrvv RVV objects; $bad non-RVV objects with V instructions; gf_unit $ok/$tot pass (V and no-V CPU); $dbg" | tee -a "$LOG"
done

#!/usr/bin/env bash
# Configure/build the Ceph CMake emulation (ceph/cmake-emulation) for riscv64 with the patched and the
# unpatched Ceph jerasure CMakeLists.txt, inspect the objects and run the programs under QEMU.
#   ceph/run_emulation.sh   -> results/ceph_cmake_emulation.log, results/ceph_cmake_emulation.csv
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
S=$REPO/ceph/cmake-emulation; B=$REPO/build/ceph-emulation
LOG=$REPO/results/ceph_cmake_emulation.log; CSV=$REPO/results/ceph_cmake_emulation.csv
: > "$LOG"; echo "config,check,result,detail" > "$CSV"
row() { echo "$1,$2,$3,$4" >> "$CSV"; echo "  $1 | $2 | $3 | $4" | tee -a "$LOG"; }
vscan() {  # number of gf-complete objects (outside src/rvv) that contain vector instructions
  local n=0 list=""
  local o
  for o in $(find "$1" -path '*gf-complete_objs*' -name '*.o'); do
    case $o in */rvv/*) continue ;; esac
    # count, not grep -q: with pipefail an early grep exit SIGPIPEs objdump and reads as "no match"
    if [ "$(riscv64-linux-gnu-objdump -d "$o" | grep -cP '\tv[a-z0-9.]+\t')" -gt 0 ]; then n=$((n+1)); list="$list $(basename $o)"; fi
  done; echo "$n${list:+:}${list// /;}"; }
for cfg in patched unpatched patched-debug patched-lto patched-cflags-lto; do
  d=$B/$cfg; rm -rf "$d"
  opts="-DCEPH_PATCHED=ON"; [ $cfg = unpatched ] && opts="-DCEPH_PATCHED=OFF"; [ $cfg = patched-debug ] && opts="-DCEPH_PATCHED=ON -DGF_DEBUG_CPU=ON"
  tool=riscv64-clang
  [ $cfg = patched-lto ] && { tool=riscv64-gcc; opts="-DCEPH_PATCHED=ON -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=ON"; }
  [ $cfg = patched-cflags-lto ] && { tool=riscv64-gcc; opts="-DCEPH_PATCHED=ON -DCMAKE_C_FLAGS=-flto=auto"; }
  echo "== configure $cfg ($opts)" | tee -a "$LOG"
  cmake -S "$S" -B "$d" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$S/$tool.cmake" -DCMAKE_BUILD_TYPE=Release $opts >> "$LOG" 2>&1 || { row $cfg configure FAIL "see log"; continue; }
  grep -E 'SIMDExt:|RISC-V Extension' "$LOG" | tail -2 | tee -a "$LOG" >/dev/null
  cmake --build "$d" -j 2 >> "$LOG" 2>&1 || { row $cfg build FAIL "see log"; continue; }
  row $cfg build pass "$(ls $d/*_test_gf $d/gf_unit $d/jerasure_bench 2>/dev/null | wc -l) programs"
  nrvv=$(find "$d" -path '*gf-complete_objs*' -path '*rvv*' -name '*.o' | wc -l)
  row $cfg "RVV objects in jerasure_vendored" info "$nrvv"
  row $cfg "non-RVV gf-complete objects containing V instructions" info "$(vscan $d)"
  [ $cfg = unpatched ] && { 
    out=$($Q_RV -cpu $(rv_cpu 256) $d/reed_sol_test_gf 7 3 8 1 - 2>&1); row $cfg "reed_sol_test_gf 7 3 8 (V cpu)" $([ $? = 0 ] && echo pass || echo FAIL) "$(echo "$out" | grep -o 'Encoding and decoding were both successful' | head -1)"
    # Ceph main applies SIMD_COMPILE_FLAGS (-march=rv64gcv...) to all of gf-complete: expected to fault without V
    out=$($Q_RV -cpu $RV_CPU_NOV $d/gf_unit 8 A 1 - 2>&1); rc=$?
    row $cfg "gf_unit 8 A on CPU without V (current Ceph main)" $([ $rc = 132 ] && echo "SIGILL-preexisting" || echo "rc=$rc") "rc=$rc: auto-vectorized scalar code"
    continue; }
  if [ $cfg = patched-debug ]; then
    for cpu in "$(rv_cpu 256)" "$(rv_cpu 128)" "$RV_CPU_NOV"; do
      out=$($Q_RV -cpu $cpu $d/reed_sol_test_gf 7 3 8 1 - 2>&1 | grep '^#' | head -1)
      row $cfg "detected SIMD ($(echo $cpu | grep -o 'v=[a-z]*,vlen=[0-9]*\|v=false'))" info "${out:-none}"
    done
    continue
  fi
  if [[ $cfg = *lto ]]; then      # GCC with link-time optimization
    row $cfg "RVV kernels built" $([ "$nrvv" = 5 ] && echo pass || echo FAIL) "$nrvv of 5"
    out=$($Q_RV -cpu $(rv_cpu 256) $d/gf_region_check 8 quick 2>&1 >/dev/null | tail -1)
    row $cfg "gf_region_check 8 quick [vlen=256]" $(grep -q 'rvv=1 total mismatches=0' <<< "$out" && echo pass || echo FAIL) "$out"
    for cpu in "$(rv_cpu 256)" "$RV_CPU_NOV"; do
      out=$($Q_RV -cpu $cpu $d/jerasure_bench count reed_sol_van 7 3 8 65536 2 2>&1); rc=$?
      row $cfg "jerasure_bench reed_sol_van 7+3 [$(echo $cpu | grep -o 'vlen=[0-9]*\|v=false')]" $([ $rc = 0 ] && grep -q verify=OK <<< "$out" && echo pass || echo FAIL) "$(echo $out | grep -o 'verify=[A-Z]* coding_hash=[0-9a-f]*')"
    done
    continue
  fi
  for cpu in "$(rv_cpu 128)" "$(rv_cpu 256)" "$(rv_cpu 512)" "$RV_CPU_NOV"; do
    tag=$(echo $cpu | grep -o 'vlen=[0-9]*\|v=false')
    for envv in "" "GF_COMPLETE_DISABLE_RVV=1"; do
      [ "$tag" = v=false ] && [ -n "$envv" ] && continue
      out=$(env $envv $Q_RV -cpu $cpu $d/reed_sol_test_gf 7 3 8 1 - 2>&1); rc=$?
      row $cfg "reed_sol_test_gf 7 3 8 [$tag ${envv:-default}]" $([ $rc = 0 ] && grep -q 'successful' <<< "$out" && echo pass || echo FAIL) "rc=$rc"
      out=$(env $envv $Q_RV -cpu $cpu $d/jerasure_bench count reed_sol_van 7 3 8 65536 2 2>&1); rc=$?
      row $cfg "jerasure_bench reed_sol_van 7+3 [$tag ${envv:-default}]" $([ $rc = 0 ] && echo pass || echo FAIL) "$(echo $out | grep -o 'verify=[A-Z]* coding_hash=[0-9a-f]*')"
      for w in 8 16 32; do
        out=$(env $envv $Q_RV -cpu $cpu $d/gf_unit $w A 1 - 2>&1); rc=$?
        row $cfg "gf_unit $w A [$tag ${envv:-default}]" $([ $rc = 0 ] && echo pass || echo FAIL) "rc=$rc"
      done
    done
  done
  out=$($Q_RV -cpu $(rv_cpu 256) $d/gf_region_check 8 quick 2>&1 >/dev/null | tail -1)
  row $cfg "gf_region_check 8 quick [vlen=256]" $(grep -q 'rvv=1 total mismatches=0' <<< "$out" && echo pass || echo FAIL) "$out"
done
echo "summary: $(awk -F, 'NR>1&&$3=="pass"{p++} NR>1&&$3=="FAIL"{f++} NR>1&&$3~/SIGILL/{x++} END{print p+0" pass, "f+0" fail, "x+0" pre-existing SIGILL in unpatched Ceph main"}' "$CSV")" | tee -a "$LOG"

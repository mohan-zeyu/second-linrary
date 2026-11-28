#!/usr/bin/env bash
# Direct-compile build of gf-complete + jerasure (no autotools), one output tree per variant.
#
#   scripts/build.sh <variant> [<variant> ...]      e.g. rv-rvv-clang rv-scalar-gcc x86-sse a64-neon
#   scripts/build.sh all                            every variant listed below
#
# Variants
#   rv-scalar-{clang,gcc}         riscv64, -march=rv64gc_zba_zbb_zbs, no RISCV_RVV  (= what RISC-V runs today)
#   rv-rvv-{clang,gcc}            riscv64, RISCV_RVV, src/rvv/*.c with -march=rv64gcv_zba_zbb_zbs (LMUL 1, unroll 2)
#   rv-rvv-{clang,gcc}-m{1u1,2,4} LMUL / unroll variants of the RVV kernels (benchmarks only)
#   rv-rvv-gcc-ubsan              RVV build with -fsanitize=undefined -fsanitize-trap=all (C8)
#   up-<variant>                  same flags on the pristine upstream/ sources (reference for pre-existing behaviour)
#   <any>-dbg                     adds -DDEBUG_FUNCTIONS -DDEBUG_CPU_DETECTION (tests print the selected kernel)
#   x86-sse, x86-scalar           x86-64, SIMD flags as gf-complete's m4/ax_ext.m4 sets them / none
#   a64-neon, a64-scalar          aarch64, -DARM_NEON -DARCH_AARCH64 + src/neon/*.c / none
#
# Output: build/<variant>/{lib/libgf_complete.a,lib/libJerasure.a,bin/*}
# Only src/rvv/*.c ever gets a V-enabled -march: the rest of the library stays loadable on cores without V.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
G=$REPO/gf-complete
J=$REPO/jerasure
GF_SRCS="gf gf_wgen gf_w4 gf_w8 gf_w16 gf_w32 gf_w64 gf_w128 gf_rand gf_general gf_cpu gf_method"
NEON_SRCS="gf_w4_neon gf_w8_neon gf_w16_neon gf_w32_neon gf_w64_neon"
JER_SRCS="cauchy galois jerasure liberation reed_sol timing"
GF_TOOLS="test/gf_unit tools/gf_time tools/gf_methods tools/gf_mult tools/gf_div tools/gf_inline_time"
JER_EXAMPLES="jerasure_01 jerasure_02 jerasure_03 jerasure_04 jerasure_05 jerasure_06 jerasure_07 jerasure_08
  reed_sol_01 reed_sol_02 reed_sol_03 reed_sol_04 cauchy_01 cauchy_02 cauchy_03 cauchy_04 liberation_01
  reed_sol_test_gf reed_sol_time_gf encoder decoder"
ALL_VARIANTS="rv-scalar-clang rv-scalar-gcc rv-rvv-clang rv-rvv-gcc rv-rvv-clang-m1u1 rv-rvv-clang-m2 rv-rvv-clang-m4
  rv-rvv-gcc-m1u1 rv-rvv-gcc-m2 rv-rvv-gcc-m4 x86-sse x86-scalar a64-neon a64-scalar"

PIDS=()
waitall() { local p rc=0; for p in "${PIDS[@]}"; do wait "$p" || rc=1; done; PIDS=(); [ $rc = 0 ] || { echo "build failed ($CURRENT)" >&2; exit 1; }; }
run() { "$@" & PIDS+=($!); }

build_one() {
  CURRENT=$1
  local v=$1
  # up-<variant>: same flags, pristine upstream sources (A/B reference for pre-existing behaviour)
  G=$REPO/gf-complete; J=$REPO/jerasure
  case $v in up-*) G=$REPO/upstream/gf-complete; J=$REPO/upstream/jerasure ;; esac
  local CC AR BASE EXTRA_DEFS="" SIMD_CF="" SIMD_KIND="" KNOBS="" SAN=""
  case $v in
    rv-*-clang*|up-rv-*-clang*) CC=$RV_CLANG; AR=$RV_AR ;;
    rv-*-gcc*|up-rv-*-gcc*)     CC=$RV_GCC;   AR=$RV_AR ;;
    x86-*|up-x86-*)             CC=$X86_GCC;  AR=ar ;;
    a64-*|up-a64-*)             CC=$A64_GCC;  AR=$A64_AR ;;
    *) echo "unknown variant $v" >&2; return 1 ;;
  esac
  case ${v#up-} in
    rv-*)  BASE="-march=$RV_MARCH_BASE" ;;
    x86-*) BASE="" ;;
    a64-*) BASE="-march=armv8-a" ;;
  esac
  case ${v#up-} in
    rv-rvv-*) SIMD_KIND=rvv; EXTRA_DEFS="-DRISCV_RVV"; SIMD_CF="-march=$RV_MARCH_V" ;;
    x86-sse)  SIMD_KIND=x86; EXTRA_DEFS="-msse -DINTEL_SSE -msse2 -DINTEL_SSE2 -msse3 -DINTEL_SSE3 -mssse3 -DINTEL_SSSE3 -mpclmul -DINTEL_SSE4_PCLMUL -msse4.1 -msse4.2 -DINTEL_SSE4" ;;
    a64-neon) SIMD_KIND=neon; EXTRA_DEFS="-DARCH_AARCH64 -march=armv8-a+simd -DARM_NEON" ;;
  esac
  case $v in
    *-m1u1*) KNOBS="-DGF_RVV_LMUL=1 -DGF_RVV_UNROLL=1" ;;
    *-m2*)   KNOBS="-DGF_RVV_LMUL=2 -DGF_RVV_UNROLL=1" ;;
    *-m4*)   KNOBS="-DGF_RVV_LMUL=4 -DGF_RVV_UNROLL=1" ;;
  esac
  case $v in *-ubsan) SAN="-fsanitize=undefined -fsanitize-trap=all" ;; esac
  case $v in *-dbg) SAN="$SAN -DDEBUG_FUNCTIONS -DDEBUG_CPU_DETECTION" ;; esac

  local O=$REPO/build/$v
  rm -rf "$O"; mkdir -p "$O/obj/gf" "$O/obj/jer" "$O/lib" "$O/bin" "$O/include"
  touch "$O/include/config.h"
  local CF="-O3 -fPIC -w $BASE $SAN -I$G/include -I$O/include"
  # gf_method.c is built without SIMD flags upstream (strcmp auto-vectorisation); mirror that.
  for f in $GF_SRCS; do
    local fcf="$CF $EXTRA_DEFS"
    [ "$f" = gf_method ] && fcf="$CF"
    [ "$SIMD_KIND" = rvv ] && fcf="$CF -DRISCV_RVV"      # hooks only; no V instructions in these objects
    run $CC $fcf -c "$G/src/$f.c" -o "$O/obj/gf/$f.o" 2>>"$O/build.log"
  done
  if [ "$SIMD_KIND" = rvv ]; then
    RVV_SRCS=$(cd "$G/src/rvv" && ls *.c | sed "s/\.c$//")
    for f in $RVV_SRCS; do
      run $CC $CF -DRISCV_RVV $SIMD_CF $KNOBS -I$G/src/rvv -c "$G/src/rvv/$f.c" -o "$O/obj/gf/$f.o"
    done
  fi
  if [ "$SIMD_KIND" = neon ]; then
    for f in $NEON_SRCS; do run $CC $CF $EXTRA_DEFS -c "$G/src/neon/$f.c" -o "$O/obj/gf/$f.o"; done
  fi
  waitall
  $AR rcs "$O/lib/libgf_complete.a" "$O"/obj/gf/*.o
  local JCF="-O3 -fPIC -w $BASE $SAN -I$J/include -I$G/include -I$O/include"
  for f in $JER_SRCS; do run $CC $JCF -c "$J/src/$f.c" -o "$O/obj/jer/$f.o"; done
  waitall
  $AR rcs "$O/lib/libJerasure.a" "$O"/obj/jer/*.o
  local LIBS="$O/lib/libJerasure.a $O/lib/libgf_complete.a"
  for t in $GF_TOOLS; do run $CC $CF "$G/$t.c" "$O/lib/libgf_complete.a" -o "$O/bin/$(basename $t)"; done
  for e in $JER_EXAMPLES; do run $CC $JCF "$J/Examples/$e.c" $LIBS -lm -o "$O/bin/$e"; done
  waitall
  # our own tests and benchmarks, when present
  local T
  for T in $REPO/tests/*.c $REPO/bench/*.c; do
    [ -e "$T" ] || continue
    case $(basename $T) in isal_oracle.c|rsvand16_oracle.c|isal_bench.c) continue ;; esac   # built by their scripts
    run $CC $JCF -I$REPO/tests "$T" $LIBS -lm -o "$O/bin/$(basename ${T%.c})"
  done
  waitall
  echo "built $v -> $O ($(ls "$O/bin" | wc -l) programs)"
}

[ $# -ge 1 ] || { sed -n 2,16p "$0"; exit 2; }
if [ "$1" = all ]; then set -- $ALL_VARIANTS; fi
for v in "$@"; do build_one "$v"; done

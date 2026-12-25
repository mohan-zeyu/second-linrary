#!/usr/bin/env bash
# Direct-compile build of gf-complete + jerasure (no autotools), one output tree per variant.
#
#   scripts/build.sh <variant> [<variant> ...]      e.g. rv-rvv-clang rv-scalar-gcc x86-sse a64-neon
#   scripts/build.sh all                            every variant listed below
#
# Variants
#   rv-scalar-{clang,gcc}         riscv64, -march=rv64gc_zba_zbb_zbs, no RISCV_RVV  (= what RISC-V runs today)
#   rv-rvv-{clang,gcc}            riscv64, RISCV_RVV, src/rvv/*.c with -march=rv64gcv_zba_zbb_zbs
#   rv-rvv-gcc-ubsan              RVV build with -fsanitize=undefined -fsanitize-trap=all (C8)
#   up-<variant>                  same flags on the pristine upstream/ sources (reference for pre-existing behaviour)
#   r2-<variant>                  same flags on the library sources of the second round (git commit $ROUND2): bench/cycles.py
#   <any>-dbg                     adds -DDEBUG_FUNCTIONS -DDEBUG_CPU_DETECTION (tests print the selected kernel)
#   x86-sse, x86-scalar           x86-64, SIMD flags as gf-complete's m4/ax_ext.m4 sets them / none
#   a64-neon, a64-scalar          aarch64, -DARM_NEON -DARCH_AARCH64 + src/neon/*.c / none
#
# Output: build/<variant>/{lib/libgf_complete.a,lib/libJerasure.a,bin/*}
# Only src/rvv/*.c ever gets a V-enabled -march: the rest of the library stays loadable on cores without V.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
GF_SRCS="gf gf_regions gf_wgen gf_w4 gf_w8 gf_w16 gf_w32 gf_w64 gf_w128 gf_rand gf_general gf_cpu gf_method"
NEON_SRCS="gf_w4_neon gf_w8_neon gf_w16_neon gf_w32_neon gf_w64_neon"
JER_SRCS="cauchy galois jerasure liberation reed_sol timing"
GF_TOOLS="test/gf_unit tools/gf_time tools/gf_methods tools/gf_mult tools/gf_div tools/gf_inline_time"
JER_EXAMPLES="jerasure_01 jerasure_02 jerasure_03 jerasure_04 jerasure_05 jerasure_06 jerasure_07 jerasure_08
  reed_sol_01 reed_sol_02 reed_sol_03 reed_sol_04 cauchy_01 cauchy_02 cauchy_03 cauchy_04 liberation_01
  reed_sol_test_gf reed_sol_time_gf encoder decoder"
ALL_VARIANTS="rv-scalar-clang rv-scalar-gcc rv-rvv-clang rv-rvv-gcc x86-sse x86-scalar a64-neon a64-scalar"
ROUND2=dcfccda          # the last commit of the second round

# sources_of <commit>: the library sources of a commit of this repository, unpacked once
sources_of() {
  local d=$REPO/build/sources/$1
  if [ ! -d "$d" ]; then
    mkdir -p "$d.part" && git -C "$REPO" archive "$1" gf-complete jerasure | tar -x -C "$d.part" && mv "$d.part" "$d"
  fi
  echo "$d"
}

# reference_sources: upstream's jerasure, which tests/jerasure_check.c compares with: as imported, from the history of this
# repository; without it (a package, a shallow clone) the copy that scripts/fetch_upstream.sh downloads.  Prints nothing if there is neither.
IMPORT=6bb0b46          # the commit that imported gf-complete and jerasure unchanged
reference_sources() {
  if [ -d "$REPO/build/sources/$IMPORT" ] || git -C "$REPO" cat-file -e $IMPORT^{commit} 2>/dev/null; then sources_of $IMPORT
  elif [ -e "$REPO/upstream/jerasure/src/jerasure.c" ]; then echo "$REPO/upstream"; fi
}

PIDS=()
waitall() { local p rc=0; for p in "${PIDS[@]}"; do wait "$p" || rc=1; done; PIDS=(); [ $rc = 0 ] || { echo "build failed ($CURRENT)" >&2; exit 1; }; }
run() { "$@" & PIDS+=($!); }

build_one() {
  CURRENT=$1
  local v=$1
  # up-<variant>, r2-<variant>: same flags, other library sources
  local S=$REPO flags=${v#up-}; flags=${flags#r2-}
  case $v in up-*) S=$REPO/upstream ;; r2-*) S=$(sources_of $ROUND2) ;; esac
  local G=$S/gf-complete J=$S/jerasure
  local CC AR BASE EXTRA_DEFS="" SIMD_CF="" SIMD_KIND="" SAN="" BIN=riscv64-linux-gnu-
  case $flags in
    rv-*-clang*) CC=$RV_CLANG; AR=$RV_AR ;;
    rv-*-gcc*)   CC=$RV_GCC;   AR=$RV_AR ;;
    x86-*)       CC=$X86_GCC;  AR=ar; BIN= ;;
    a64-*)       CC=$A64_GCC;  AR=$A64_AR; BIN=aarch64-linux-gnu- ;;
    *) echo "unknown variant $v" >&2; return 1 ;;
  esac
  case $flags in
    rv-*)  BASE="-march=$RV_MARCH_BASE" ;;
    x86-*) BASE="" ;;
    a64-*) BASE="-march=armv8-a" ;;
  esac
  case $flags in
    rv-rvv-*) SIMD_KIND=rvv; EXTRA_DEFS="-DRISCV_RVV"; SIMD_CF="-march=$RV_MARCH_V" ;;
    x86-sse)  SIMD_KIND=x86; EXTRA_DEFS="-msse -DINTEL_SSE -msse2 -DINTEL_SSE2 -msse3 -DINTEL_SSE3 -mssse3 -DINTEL_SSSE3 -mpclmul -DINTEL_SSE4_PCLMUL -msse4.1 -msse4.2 -DINTEL_SSE4" ;;
    a64-neon) SIMD_KIND=neon; EXTRA_DEFS="-DARCH_AARCH64 -march=armv8-a+simd -DARM_NEON" ;;
  esac
  case $v in *-ubsan) SAN="-fsanitize=undefined -fsanitize-trap=all" ;; esac
  case $v in *-dbg) SAN="$SAN -DDEBUG_FUNCTIONS -DDEBUG_CPU_DETECTION" ;; esac

  local O=$REPO/build/$v
  rm -rf "$O"; mkdir -p "$O/obj/gf" "$O/obj/jer" "$O/lib" "$O/bin" "$O/include"
  touch "$O/include/config.h"
  local CF="-O3 -fPIC -w $BASE $SAN -I$G/include -I$O/include"
  # gf_method.c is built without SIMD flags upstream (strcmp auto-vectorisation); mirror that.
  for f in $GF_SRCS; do
    [ -e "$G/src/$f.c" ] || continue                     # gf_regions.c is new
    local fcf="$CF $EXTRA_DEFS"
    [ "$f" = gf_method ] && fcf="$CF"
    [ "$SIMD_KIND" = rvv ] && fcf="$CF -DRISCV_RVV"      # hooks only; no V instructions in these objects
    # upstream's gf_w32_euclid() and gf_wgen_euclid() shift a signed 1 into the sign bit
    case $v-$f in *-ubsan-gf_w32|*-ubsan-gf_wgen) fcf="$fcf -fno-sanitize=shift" ;; esac
    run $CC $fcf -c "$G/src/$f.c" -o "$O/obj/gf/$f.o" 2>>"$O/build.log"
  done
  if [ "$SIMD_KIND" = rvv ]; then
    RVV_SRCS=$(cd "$G/src/rvv" && ls *.c | sed "s/\.c$//")
    for f in $RVV_SRCS; do
      run $CC $CF -DRISCV_RVV $SIMD_CF -I$G/src/rvv -c "$G/src/rvv/$f.c" -o "$O/obj/gf/$f.o"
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
  # what tests/jerasure_check.c compares with: upstream's jerasure on this gf-complete without vector kernels, one object with every
  # global symbol renamed to ref_*
  local U; U=$(reference_sources)
  if [ -z "$U" ]; then
    echo "no jerasure_check in $v: it needs upstream's sources, from the history (git fetch --unshallow) or scripts/fetch_upstream.sh" >&2
  else
  U=$U/jerasure
  mkdir -p "$O/obj/ref"
  for f in $GF_SRCS; do [ ! -e "$G/src/$f.c" ] || run $CC -O2 -w $BASE -I$G/include -I$O/include -c "$G/src/$f.c" -o "$O/obj/ref/gf_$f.o"; done
  for f in $JER_SRCS; do run $CC -O2 -w $BASE -I$U/include -I$G/include -I$O/include -c "$U/src/$f.c" -o "$O/obj/ref/jer_$f.o"; done
  waitall
  ${BIN}ld -r -o "$O/obj/ref.o" "$O"/obj/ref/*.o
  ${BIN}nm --defined-only "$O/obj/ref.o" | awk '$2 ~ /[A-Z]/ {print $3, "ref_" $3}' | sort -u > "$O/obj/ref.names"
  ${BIN}objcopy --redefine-syms="$O/obj/ref.names" "$O/obj/ref.o"
  fi
  local LIBS="$O/lib/libJerasure.a $O/lib/libgf_complete.a"
  for t in $GF_TOOLS; do run $CC $CF "$G/$t.c" "$O/lib/libgf_complete.a" -o "$O/bin/$(basename $t)"; done
  for e in $JER_EXAMPLES; do run $CC $JCF "$J/Examples/$e.c" $LIBS -lm -o "$O/bin/$e"; done
  waitall
  # our own tests and benchmarks, when present
  local T REF WRAP
  for T in $REPO/tests/*.c $REPO/gf-complete/test/gf_regions_test.c $REPO/bench/*.c; do
    [ -e "$T" ] || continue
    REF="" WRAP=""
    case $(basename $T) in
      isal_oracle.c|rsvand16_oracle.c|isal_bench.c) continue ;;                             # built by their scripts
      jerasure_check.c) REF=$O/obj/ref.o; [ -n "$U" ] || continue
        case $v in up-*|r2-*) continue ;; esac ;;                                            # needs gf_regions_in_one_pass()
      gf_regions_test.c) case $v in up-*|r2-*) continue ;; esac ;;                           # likewise
      v071_check.c) case $v in rv-rvv-*) WRAP="-Wl,--wrap=getauxval,--wrap=syscall" ;; *) continue ;; esac ;;
      first_call.c) case $v in up-*) continue ;; esac ;;                                     # reads gf_cpu_supports_riscv_rvv
      alloc_check.c) WRAP="-Wl,--wrap=malloc,--wrap=calloc,--wrap=free"; case $v in up-*|r2-*) continue ;; esac ;;   # upstream's code needs its memory
    esac
    run $CC $JCF -I$REPO/tests "$T" $REF $LIBS -lm $WRAP -o "$O/bin/$(basename ${T%.c})"
  done
  waitall
  echo "built $v -> $O ($(ls "$O/bin" | wc -l) programs)"
}

[ $# -ge 1 ] || { sed -n 2,16p "$0"; exit 2; }
if [ "$1" = all ]; then shift; set -- $ALL_VARIANTS "$@"; fi          # all and, if there are any, the variants named after it
for v in "$@"; do build_one "$v"; done

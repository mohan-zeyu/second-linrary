#!/usr/bin/env bash
# C7 build recipe: OpenStack Swift's erasure-coding stack (liberasurecode) on top of our gf-complete/jerasure,
# as SHARED libraries, exactly the way a distro installs it:
#
#   liberasurecode.so.1 ──dlopen("libJerasure.so.2")──▶ libJerasure.so.2 ──DT_NEEDED──▶ libgf_complete.so.1
#        │                                                  (jerasure_rs_vand, jerasure_rs_cauchy backends)
#        ├─DT_NEEDED─▶ libXorcode.so.1, liberasurecode_rs_vand.so.1, libnullcode.so.1   (builtin backends)
#        └─static────▶ zlib (crc32 for fragment checksums; the riscv64 cross sysroot has no zlib)
#
# No autotools are run: every library is compiled from an explicit file list (same policy as scripts/build.sh).
# liberasurecode's own sources are compiled unmodified; config_liberasurecode.h is written here with the values
# its configure would produce on glibc (no SSE flags: they only matter for x86 and only in libXorcode).
#
#   liberasurecode/build.sh <variant> [...]     variants:
#     rv-rvv-gcc  rv-scalar-gcc  rv-rvv-clang  rv-scalar-clang   riscv64 (same flags as scripts/build.sh)
#     up-rv-scalar-gcc                                          riscv64, pristine upstream/ gf-complete+jerasure
#     x86-sse  x86-scalar                                       native x86-64 control builds
#   liberasurecode/build.sh all
#
# Output: build/lec/<variant>/{lib/*.so*,bin/{liberasurecode_test,liberasurecode_threaded_test,lec_interop,...}}
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
L=$REPO/upstream/liberasurecode
Z=$REPO/upstream/zlib
ZLIB_TAG=v1.3.1
[ -d "$L/src" ] || { echo "run scripts/fetch_upstream.sh first (needs upstream/liberasurecode)" >&2; exit 1; }
if [ ! -d "$Z/.git" ]; then git clone -q https://github.com/madler/zlib.git "$Z"; fi
git -C "$Z" checkout -q "$ZLIB_TAG"

GF_SRCS="gf gf_regions gf_wgen gf_w4 gf_w8 gf_w16 gf_w32 gf_w64 gf_w128 gf_rand gf_general gf_cpu gf_method"
JER_SRCS="cauchy galois jerasure liberation reed_sol timing"
Z_SRCS="adler32 crc32 deflate infback inffast inflate inftrees trees zutil compress uncompr"   # no gz* file I/O: unused
LEC_SRCS="erasurecode erasurecode_helpers erasurecode_preprocessing erasurecode_postprocessing
  utils/chksum/crc32 utils/chksum/alg_sig utils/chksum/md5 backends/null/null backends/xor/flat_xor_hd
  backends/jerasure/jerasure_rs_vand backends/jerasure/jerasure_rs_cauchy backends/isa-l/isa_l_common
  backends/isa-l/isa_l_rs_vand backends/isa-l/isa_l_rs_vand_inv backends/isa-l/isa_l_rs_lrc
  backends/isa-l/isa_l_rs_cauchy backends/rs_vand/liberasurecode_rs_vand backends/shss/shss
  backends/phazrio/libphazr"
ALL="rv-rvv-gcc rv-scalar-gcc rv-rvv-clang rv-scalar-clang up-rv-scalar-gcc x86-sse x86-scalar"

PIDS=()
waitall() { local p rc=0; for p in "${PIDS[@]}"; do wait "$p" || rc=1; done; PIDS=(); [ $rc = 0 ] || { echo "build failed ($CUR)" >&2; exit 1; }; }
run() { "$@" & PIDS+=($!); }

write_config_h() {   # what liberasurecode's configure writes on Linux/glibc (minus host SIMD probes)
  { for h in CALLOC CTYPE_H DLFCN_H ERRNO_H FREE INTTYPES_H LIMITS_H MALLOC MALLOC_H MEMORY_H OPENLOG \
             PTHREAD_H REALLOC SIGNAL_H STDARG_H STDDEF_H STDINT_H STDIO_H STDLIB_H STRINGS_H STRING_H \
             SYSLOG_H SYS_STAT_H SYS_TYPES_H UNISTD_H; do echo "#define HAVE_$h 1"; done
    echo "#define STDC_HEADERS 1"; echo '#define PACKAGE "liberasurecode"'; } > "$1"
}

build_one() {
  CUR=$1; local v=$1 CC BASE="" DEFS="" VCF="" G=$REPO/gf-complete J=$REPO/jerasure
  case $v in up-*) G=$REPO/upstream/gf-complete; J=$REPO/upstream/jerasure ;; esac
  case ${v#up-} in
    rv-*-gcc)   CC=${RV_GCC% -static};   BASE="-march=$RV_MARCH_BASE" ;;
    rv-*-clang) CC=${RV_CLANG% -static}; BASE="-march=$RV_MARCH_BASE" ;;
    x86-*)      CC=gcc ;;
    *) echo "unknown variant $v" >&2; return 1 ;;
  esac
  case ${v#up-} in
    rv-rvv-*) DEFS="-DRISCV_RVV"; VCF="-march=$RV_MARCH_V" ;;
    x86-sse)  DEFS="-msse -DINTEL_SSE -msse2 -DINTEL_SSE2 -msse3 -DINTEL_SSE3 -mssse3 -DINTEL_SSSE3 -mpclmul -DINTEL_SSE4_PCLMUL -msse4.1 -msse4.2 -DINTEL_SSE4" ;;
  esac
  local O=$REPO/build/lec/$v
  rm -rf "$O"; mkdir -p "$O"/obj/{gf,jer,z,lec,xor,rsv,null} "$O/lib" "$O/bin" "$O/include"
  touch "$O/include/config.h"; write_config_h "$O/include/config_liberasurecode.h"
  local CF="-O3 -fPIC -w $BASE -I$G/include -I$O/include"

  # libgf_complete.so.1 — hooks compiled with the base -march, only src/rvv/*.c with V (as scripts/build.sh)
  for f in $GF_SRCS; do
    [ -e "$G/src/$f.c" ] || continue      # gf_regions.c is new
    local fcf="$CF $DEFS"; [ "$f" = gf_method ] && fcf="$CF"; [ -n "$VCF" ] && fcf="$CF $DEFS"
    run $CC $fcf -c "$G/src/$f.c" -o "$O/obj/gf/$f.o"
  done
  if [ -n "$VCF" ]; then
    for s in "$G"/src/rvv/*.c; do run $CC $CF $DEFS $VCF -I$G/src/rvv -c "$s" -o "$O/obj/gf/$(basename ${s%.c}).o"; done
  fi
  local JCF="-O3 -fPIC -w $BASE -I$J/include -I$G/include -I$O/include"
  for f in $JER_SRCS; do run $CC $JCF -c "$J/src/$f.c" -o "$O/obj/jer/$f.o"; done
  for f in $Z_SRCS; do run $CC -O2 -fPIC -w $BASE -I$Z -c "$Z/$f.c" -o "$O/obj/z/$f.o"; done
  # liberasurecode: upstream CFLAGS (-O2 -g -D_GNU_SOURCE=1 -std=c99 -DARCH_64), warnings not fatal here
  local LCF="-O2 -fPIC -D_GNU_SOURCE=1 -std=c99 -DARCH_64 -w $BASE -I$O/include -I$Z
    -I$L/include -I$L/include/erasurecode -I$L/include/xor_codes -I$L/include/rs_vand -I$L/include/isa_l -I$L/include/shss"
  for f in $LEC_SRCS; do run $CC $LCF -c "$L/src/$f.c" -o "$O/obj/lec/$(echo $f | tr / _).o"; done
  for f in xor_code xor_hd_code; do run $CC $LCF -c "$L/src/builtin/xor_codes/$f.c" -o "$O/obj/xor/$f.o"; done
  for f in rs_galois liberasurecode_rs_vand; do run $CC $LCF -c "$L/src/builtin/rs_vand/$f.c" -o "$O/obj/rsv/$f.o"; done
  run $CC $LCF -c "$L/src/builtin/null_code/null_code.c" -o "$O/obj/null/null_code.o"
  waitall

  local D=$O/lib
  ar rcs "$D/libz_pic.a" "$O"/obj/z/*.o
  so() { local name=$1 soname=$2; shift 2; $CC -shared -Wl,-soname,$soname -o "$D/$soname" "$@"; ln -sf $soname "$D/$name"; }
  so libgf_complete.so libgf_complete.so.1 "$O"/obj/gf/*.o
  so libJerasure.so    libJerasure.so.2    "$O"/obj/jer/*.o -L"$D" -lgf_complete -lm
  so libXorcode.so     libXorcode.so.1     "$O"/obj/xor/*.o
  so liberasurecode_rs_vand.so liberasurecode_rs_vand.so.1 "$O"/obj/rsv/*.o
  so libnullcode.so    libnullcode.so.1    "$O"/obj/null/*.o
  so liberasurecode.so liberasurecode.so.1 "$O"/obj/lec/*.o -L"$D" -lnullcode -lXorcode -lerasurecode_rs_vand "$D/libz_pic.a" -ldl -lpthread -lm

  # liberasurecode's own test programs (unmodified sources) + our interop program
  local TCF="-O2 -D_GNU_SOURCE=1 -std=c99 -DARCH_64 -w $BASE -I$O/include -I$Z -I$L/include -I$L/include/erasurecode -I$L/include/xor_codes -I$L/include/rs_vand -I$L/test"
  local TLD="-L$D -Wl,-rpath-link,$D -lerasurecode $D/libz_pic.a -ldl -lpthread -lm"
  run $CC $TCF "$L/test/liberasurecode_test.c" $TLD -o "$O/bin/liberasurecode_test"
  run $CC $TCF "$L/test/liberasurecode_threaded_test.c" $TLD -o "$O/bin/liberasurecode_threaded_test"
  # the builtin-code unit tests link their library statically upstream (-static-libtool-libs): same here
  run $CC $TCF "$L/test/builtin/xor_codes/test_xor_hd_code.c" "$O"/obj/xor/*.o $TLD -o "$O/bin/test_xor_hd_code"
  run $CC $TCF "$L/test/builtin/rs_vand/liberasurecode_rs_vand_test.c" "$O"/obj/rsv/*.o -o "$O/bin/liberasurecode_rs_vand_test"
  run $CC $TCF "$L/test/builtin/rs_vand/rs_galois_test.c" "$O"/obj/rsv/*.o -o "$O/bin/rs_galois_test"
  run $CC $TCF "$REPO/liberasurecode/lec_interop.c" $TLD -o "$O/bin/lec_interop"
  waitall
  echo "built $v -> $O ($(ls "$D"/*.so.[0-9] | wc -l) shared libs, $(ls "$O/bin" | wc -l) programs)"
}

[ $# -ge 1 ] || { sed -n 2,21p "$0"; exit 2; }
[ "$1" = all ] && set -- $ALL
for v in "$@"; do build_one "$v"; done

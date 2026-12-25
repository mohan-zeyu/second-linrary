#!/usr/bin/env bash
# C9: build the ONE library that is swapped into the distribution stack: libgf_complete.so.1 from this
# repository's gf-complete/, for the distribution's baseline ISA.
#
# Same file list and defines as liberasurecode/build.sh (variant rv-rvv-gcc). The -march differs: Ubuntu's
# riscv64 port targets plain rv64gc, so the hooks are compiled for rv64gc and only src/rvv/*.c for rv64gcv.
# The result needs nothing beyond what every Ubuntu 25.04 binary needs (no Zba/Zbb/Zbs), and V only where
# gf_cpu_identify() has found it at run time.
#
#   liberasurecode/distro/build_dropin.sh
#
# Output (each directory holds nothing but the library: it is put on LD_LIBRARY_PATH and must not shadow
# libJerasure/liberasurecode):
#   build/distro/dropin-rv64gc/libgf_complete.so.1   -O3, the flags of this repository's builds
#   build/distro/dropin-debO1/libgf_complete.so.1    the optimisation level of the Ubuntu/Debian package:
#        debian/rules of gf-complete 1.0.2+2017.04.10.git.ea75cdf-9 appends -O1 to CFLAGS, which overrides
#        the -O3 of src/Makefile.am. The flags here are that -O1 plus the usual dpkg-buildflags hardening
#        (an approximation of the package build, not a reproduction of it: no LTO, no dh, no libtool).
#   build/distro/dropin-zb/libgf_complete.so.1       copy of build/lec/rv-rvv-gcc's library (C7; its hooks
#        are compiled for rv64gc_zba_zbb_zbs), if that build exists
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../../scripts/env.sh"
G=$REPO/gf-complete
CC=${RV_GCC% -static}
GF_SRCS="gf gf_regions gf_wgen gf_w4 gf_w8 gf_w16 gf_w32 gf_w64 gf_w128 gf_rand gf_general gf_cpu gf_method"
BASE="-march=rv64gc" VCF="-march=rv64gcv" DEFS="-DRISCV_RVV"
DEB_FLAGS="-g -O2 -fstack-protector-strong -fstack-clash-protection -Wformat -Werror=format-security -D_FORTIFY_SOURCE=3 -O1"

build() {   # <variant> <flags after "-O3 -fPIC">
  local O=$REPO/build/distro/$1 T=$REPO/build/distro/obj-$1 extra=$2 f s p pids=()
  mkdir -p "$O" "$T/include"
  touch "$T/include/config.h"
  local CF="-O3 -fPIC $extra $BASE -I$G/include -I$T/include"
  for f in $GF_SRCS; do $CC $CF $DEFS -c "$G/src/$f.c" -o "$T/$f.o" & pids+=($!); done
  for s in "$G"/src/rvv/*.c; do $CC $CF $DEFS $VCF -I"$G/src/rvv" -c "$s" -o "$T/$(basename "${s%.c}").o" & pids+=($!); done
  for p in "${pids[@]}"; do wait "$p"; done
  $CC -shared -Wl,-soname,libgf_complete.so.1 -o "$O/libgf_complete.so.1" "$T"/*.o
  echo "built build/distro/$1/libgf_complete.so.1 ($(riscv64-linux-gnu-nm -D --defined-only "$O/libgf_complete.so.1" | wc -l) exported symbols)"
}
build dropin-rv64gc "-w"
build dropin-debO1 "-w $DEB_FLAGS"

Z=$REPO/build/lec/rv-rvv-gcc/lib/libgf_complete.so.1
if [ -f "$Z" ]; then
  mkdir -p "$REPO/build/distro/dropin-zb"
  cp -fL "$Z" "$REPO/build/distro/dropin-zb/libgf_complete.so.1"
  echo "copied build/lec/rv-rvv-gcc/lib/libgf_complete.so.1 -> build/distro/dropin-zb/"
fi

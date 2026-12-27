#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Build both libraries and the test programs without autotools, each variant in a directory of its
# own: build/<variant>/lib and build/<variant>/bin.
#
#   scripts/build.sh [-j jobs] [--libraries | --programs name,...] <variant>...
#
#   --libraries   only the libraries, static and shared
#   --programs    only these programs, and the libraries that they need
#
# Variants:
#   rv-rvv-gcc    rv-rvv-clang      riscv64 with the RVV kernels, which are chosen at run time
#   rv-scalar-gcc rv-scalar-clang   riscv64 without them
#   x86-sse       x86-scalar        x86-64 with the kernels of upstream, and without
#   a64-neon      a64-scalar        AArch64, likewise
# and with one of these additions:
#   <variant>-ubsan    undefined behaviour ends the program
#   <variant>-asan     with AddressSanitizer (x86-64 only)
#   <variant>-tsan     with ThreadSanitizer (x86-64 only)
#   <variant>-dbg      gf-complete tells which kernels it chooses
#   <variant>-rv64gc   for the baseline of the distributions, without Zba, Zbb and Zbs
#   <variant>-debian   the same with the flags of Debian's package of gf-complete, among them -O1
#   up-<variant>       upstream's libraries, from upstream/ (scripts/fetch_upstream.sh)
#   v1.1-<variant>     version 1.1 of the libraries, from the history of this repository
#
# environment variables:
#   RV_MARCH_BASE   -march for riscv64, rv64gc_zba_zbb_zbs
#   RV_MARCH_V      -march of the RVV kernels, rv64gcv_zba_zbb_zbs.  Nothing else is compiled for V,
#                   so the libraries also run on a processor without it.
#   CLANG           clang-18
#   V=1             show the commands
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
unset MAKEFLAGS MFLAGS MAKELEVEL # of the make that may have started this script

CLANG=${CLANG:-clang-18}

RELEASE_1_1=dcfccda                # the last commit of version 1.1
REFERENCE=tests/reference/jerasure # upstream's jerasure, unchanged

# The flags of upstream's m4/ax_ext.m4 for a processor with all of these extensions.
SSE_FLAGS="-msse -DINTEL_SSE -msse2 -DINTEL_SSE2 -msse3 -DINTEL_SSE3 -mssse3 -DINTEL_SSSE3 \
-mpclmul -DINTEL_SSE4_PCLMUL -msse4.1 -msse4.2 -DINTEL_SSE4"
NEON_FLAGS="-DARCH_AARCH64 -march=armv8-a+simd -DARM_NEON"
# debian/rules of gf-complete adds -O1 to the flags of dpkg-buildflags; the last -O counts.  With it
# GCC no longer sees that the kernels use only what they have loaded, and gives a false alarm.
DEBIAN_FLAGS="-g -O2 -fstack-protector-strong -fstack-clash-protection -O1 -Wno-maybe-uninitialized"

# sources_of <commit>: a directory with the two libraries as they were then
sources_of() {
  local directory=build/sources/$1
  if [[ ! -d $directory ]]; then
    git cat-file -e "$1^{commit}" 2> /dev/null ||
      die "commit $1 is not in this clone: git fetch --unshallow"
    mkdir -p "$directory.part"
    git archive "$1" gf-complete jerasure | tar -x -C "$directory.part"
    mv "$directory.part" "$directory"
  fi
  echo "$directory"
}

# compiler <basic variant>: the settings CC, LINKER and TOOLS
compiler() {
  case $1 in
    rv-*-gcc)
      need riscv64-linux-gnu-gcc-14 "gcc-14-riscv64-linux-gnu libc6-dev-riscv64-cross"
      echo "CC := riscv64-linux-gnu-gcc-14"
      echo "TOOLS := riscv64-linux-gnu-"
      ;;
    rv-*-clang)
      need "$CLANG" clang-18
      need "ld.lld-${CLANG##*-}" lld-18
      echo "CC := $CLANG --target=riscv64-linux-gnu --gcc-toolchain=/usr"
      echo "LINKER := -fuse-ld=lld-${CLANG##*-}"
      echo "TOOLS := riscv64-linux-gnu-"
      ;;
    a64-*)
      need aarch64-linux-gnu-gcc-14 "gcc-14-aarch64-linux-gnu libc6-dev-arm64-cross"
      echo "CC := aarch64-linux-gnu-gcc-14"
      echo "TOOLS := aarch64-linux-gnu-"
      ;;
    x86-*)
      need gcc gcc
      echo "CC := gcc"
      ;;
  esac
}

# architecture <basic variant> <-march for riscv64> <-march of the RVV kernels>: the settings ARCH,
# KERNEL_ARCH, SIMD and SIMD_FLAGS
architecture() {
  case $1 in
    rv-*) printf '%s\n' "ARCH := -march=$2" "KERNEL_ARCH := -march=$3" ;;
    a64-*) echo "ARCH := -march=armv8-a" ;;
  esac
  case $1 in
    rv-rvv-*) printf '%s\n' "SIMD := rvv" "SIMD_FLAGS := -DRISCV_RVV" ;;
    x86-sse) printf '%s\n' "SIMD := sse" "SIMD_FLAGS := $SSE_FLAGS" ;;
    a64-neon) printf '%s\n' "SIMD := neon" "SIMD_FLAGS := $NEON_FLAGS" ;;
  esac
}

# settings <variant>: what scripts/build.mk has to know about it
settings() {
  local basic=$1 libraries=. extra="" programs="" static=-static
  local march=${RV_MARCH_BASE:-rv64gc_zba_zbb_zbs}
  local kernel_march=${RV_MARCH_V:-rv64gcv_zba_zbb_zbs}
  case $1 in
    up-* | v1.1-*) # the tests need the present interface
      programs="ec_shapes ec_setup"
      extra=-DSKIPS_NULL=0
      ;;&
    up-*)
      basic=${basic#up-}
      libraries=upstream
      [[ -d upstream/jerasure ]] || die "$1 needs upstream/: run scripts/fetch_upstream.sh"
      ;;
    v1.1-*)
      basic=${basic#v1.1-}
      libraries=$(sources_of $RELEASE_1_1)
      ;;
    *-ubsan)
      extra="-fsanitize=undefined -fsanitize-trap=all"
      ;;
    *-asan)
      extra="-g -fsanitize=address -fno-omit-frame-pointer"
      static=""
      ;;
    *-tsan)
      extra="-g -fsanitize=thread"
      static=""
      programs="jerasure_threads jerasure_threads_upstream"
      ;;
    *-dbg)
      extra="-DDEBUG_FUNCTIONS -DDEBUG_CPU_DETECTION"
      programs=gf_region_check
      ;;
    *-rv64gc | *-debian)
      march=rv64gc
      kernel_march=rv64gcv
      [[ $1 != *-debian ]] || extra=$DEBIAN_FLAGS
      ;;
  esac
  basic=$(sed -E 's/-(ubsan|asan|tsan|dbg|rv64gc|debian)$//' <<< "$basic")
  case $basic in
    rv-rvv-gcc | rv-rvv-clang | rv-scalar-gcc | rv-scalar-clang) ;;
    x86-sse | x86-scalar | a64-neon | a64-scalar) ;;
    *) die "unknown variant $1 (see --help)" ;;
  esac
  [[ -d $REFERENCE/src ]] || die "upstream's jerasure is missing in $REFERENCE"
  compiler "$basic"
  architecture "$basic" "$march" "$kernel_march"
  printf '%s\n' "VARIANT := $1" "LIBRARIES := $libraries" "REFERENCE := $REFERENCE" \
    "EXTRA := $extra" "STATIC := $static" "PROGRAMS := $programs"
}

# build <variant> <target of build.mk>
build() {
  local out=build/$1
  local silent=(--silent)
  [[ -z ${V:-} ]] || silent=()
  mkdir -p "$out/include"
  [[ -e $out/include/config.h ]] || touch "$out/include/config.h" # upstream includes it
  settings "$1" > "$out/settings.new"
  if cmp -s "$out/settings.new" "$out/settings.mk"; then
    rm "$out/settings.new"
  else
    mv "$out/settings.new" "$out/settings.mk" # everything is compiled again
  fi
  make "${silent[@]}" -j "$jobs" -f scripts/build.mk OUT="$out" \
    ${programs:+PROGRAMS="${programs//,/ }"} "$2" ||
    die "$1 cannot be built"
  echo "built $out"
}

jobs=$(nproc)
target=programs
programs="" # all
variants=()
while (($#)); do
  case $1 in
    -h | --help) usage; exit ;;
    -j) jobs=${2:?-j needs a number}; shift ;;
    --libraries) target=libraries ;;
    --programs) programs=${2:?--programs needs names}; shift ;;
    -*) die "unknown option $1 (see --help)" ;;
    *) variants+=("$1") ;;
  esac
  shift
done
((${#variants[@]})) || die "no variant given (see --help)"

need make make
cd "$REPO"
for variant in "${variants[@]}"; do
  build "$variant" "$target"
done

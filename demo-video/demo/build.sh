#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Build what the terminal scenes show, in demo-video/build/demo/:
#
#   encode, encode-original   demo/encode.c with the libraries of this repository and with
#                             upstream's, which are the same without the patches in dist/
#   report.pdf                the file that they encode: the technical report
#   fft_plugin.so             the extension for PyTorch, from the repository pocketfft-rvv
#   ../../../build/plugins    the plugin with the cost model
#
# environment variables:
#   POCKETFFT_RVV    a checkout of pocketfft-rvv, by default beside this repository
#   UBUNTU_RISCV64   the packages of Ubuntu, see demo/riscv64-python3
#   QEMU_PREFIX      an installation of QEMU, if qemu-riscv64 is not in PATH
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

repo=$(cd .. && pwd)
fft=${POCKETFFT_RVV:-$repo/../pocketfft-rvv}
out=build/demo
warnings="-Wall -Wextra -Werror"
export PATH=$PATH${QEMU_PREFIX:+:$QEMU_PREFIX/bin}

die() {
  echo "demo/build.sh: $*" >&2
  exit 1
}

# need <program> <package of Ubuntu 24.04>
need() {
  command -v "$1" > /dev/null || die "$1 is missing (Ubuntu: apt-get install $2)"
}

# upstream_sources <directory>: both libraries without the patches in dist/
upstream_sources() {
  local library patch
  rm -rf "$1"
  mkdir -p "$1"
  for library in gf-complete jerasure; do
    cp -r "$repo/$library" "$1"
    for patch in $(printf '%s\n' "$repo/dist/$library"/*.patch | sort --reverse); do
      patch --reverse --strip=1 --silent --force --directory="$1/$library" < "$patch" ||
        die "$patch does not fit to $library/"
    done
  done
}

# build_encoder <program> <directory with both libraries>
build_encoder() {
  local compile=(riscv64-linux-gnu-gcc-14 -O3 -march=rv64gc_zba_zbb_zbs
    -I"$2/gf-complete/include" -I"$2/jerasure/include" -I"$out")
  local objects=$out/$1.o source
  rm -rf "$objects"
  mkdir -p "$objects"
  : > "$out/config.h"
  for source in "$2"/gf-complete/src/gf*.c "$2"/jerasure/src/{cauchy,galois,jerasure,liberation,reed_sol}.c; do
    "${compile[@]}" -w -DRISCV_RVV -c "$source" -o "$objects/$(basename "$source" .c).o"
  done
  for source in "$2"/gf-complete/src/rvv/*.c; do
    if [[ -e $source ]]; then
      "${compile[@]}" -march=rv64gcv_zba_zbb_zbs -DRISCV_RVV -c "$source" \
        -o "$objects/$(basename "$source" .c).o"
    fi
  done
  # shellcheck disable=SC2086
  "${compile[@]}" $warnings -static demo/encode.c "$objects"/*.o -o "$out/$1"
}

need riscv64-linux-gnu-gcc-14 "gcc-14-riscv64-linux-gnu libc6-dev-riscv64-cross"
need riscv64-linux-gnu-g++-14 g++-14-riscv64-linux-gnu
need patch patch
need qemu-riscv64 "qemu-user, or build QEMU with plugins and set QEMU_PREFIX"
[[ -e $fft/pytorch/build.sh ]] || die "no pocketfft-rvv in $fft; set POCKETFFT_RVV"
[[ -n ${UBUNTU_RISCV64:-} ]] ||
  die "UBUNTU_RISCV64 has to name the packages with PyTorch, see demo/riscv64-python3"

mkdir -p "$out"
cp "$repo/docs/technical-report/main.pdf" "$out/report.pdf"
for script in cycles.py layer.py riscv64-python3; do
  ln -sf "../../demo/$script" "$out/$script"
done
upstream_sources "$out/original"
build_encoder encode "$repo"
build_encoder encode-original "$out/original"
CXX=riscv64-linux-gnu-g++-14 CXXFLAGS="-O2 -march=rv64gc -Wl,--allow-shlib-undefined" \
  VLEN=0 PYTHON="$out/riscv64-python3" "$fft/pytorch/build.sh" "$out/fft_plugin.so"
"$repo/plugins/build.sh"

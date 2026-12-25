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
#   UBUNTU_RISCV64   a directory with the unpacked packages of Ubuntu 25.04 for riscv64: PyTorch, its
#                    headers and all that it needs; by default build/distro/root in pocketfft-rvv
#   QEMU_PREFIX      an installation of QEMU, if qemu-riscv64 is not in PATH
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../../scripts/lib.sh"

fft=${POCKETFFT_RVV:-$REPO/../pocketfft-rvv}
ubuntu=${UBUNTU_RISCV64:-$fft/build/distro/root}
film=$REPO/demo-video
out=$film/build/demo
export PATH=$PATH${QEMU_PREFIX:+:$QEMU_PREFIX/bin}

# All that is needed, before anything is compiled.
check_tools() {
  local file
  need riscv64-linux-gnu-gcc-14 "gcc-14-riscv64-linux-gnu libc6-dev-riscv64-cross"
  need riscv64-linux-gnu-g++-14 g++-14-riscv64-linux-gnu
  need gcc gcc
  need patch patch
  need pkg-config pkg-config
  pkg-config --exists glib-2.0 || die "GLib is missing (Ubuntu: apt-get install libglib2.0-dev)"
  need qemu-riscv64 "qemu-user, or build QEMU with plugins and set QEMU_PREFIX"
  [[ -e $fft/pytorch/build.sh ]] || die "no pocketfft-rvv in $fft; set POCKETFFT_RVV"
  for file in usr/lib/python3/dist-packages/{numpy,torch} usr/include/ATen; do
    [[ -e $ubuntu/$file ]] || die "$ubuntu has no $file: unpack Ubuntu's packages there with
  scripts/distro/torch/run.py cycles in pocketfft-rvv, or set UBUNTU_RISCV64"
  done
}

# upstream_sources <directory>: both libraries without the patches in dist/
upstream_sources() {
  local library patch
  rm -rf "$1"
  mkdir -p "$1"
  for library in gf-complete jerasure; do
    cp -r "$REPO/$library" "$1"
    for patch in $(printf '%s\n' "$REPO/dist/$library"/*.patch | sort --reverse); do
      patch --reverse --strip=1 --silent --force --directory="$1/$library" < "$patch" ||
        die "$patch does not fit to $library/"
    done
  done
}

# build_encoder <program> <directory with both libraries>
build_encoder() {
  local gf=$2/gf-complete jerasure=$2/jerasure objects=$out/$1.o source
  local compile=(riscv64-linux-gnu-gcc-14 -O3 -march=rv64gc_zba_zbb_zbs
    -I"$gf/include" -I"$jerasure/include" -I"$out")
  rm -rf "$objects"
  mkdir -p "$objects"
  : > "$out/config.h"
  for source in "$gf"/src/gf*.c "$jerasure"/src/{cauchy,galois,jerasure,liberation,reed_sol}.c; do
    "${compile[@]}" -w -DRISCV_RVV -c "$source" -o "$objects/$(basename "$source" .c).o"
  done
  for source in "$gf"/src/rvv/*.c; do
    if [[ -e $source ]]; then
      "${compile[@]}" -march=rv64gcv_zba_zbb_zbs -DRISCV_RVV -c "$source" \
        -o "$objects/$(basename "$source" .c).o"
    fi
  done
  "${compile[@]}" -Wall -Wextra -Werror -static "$film/demo/encode.c" "$objects"/*.o -o "$out/$1"
}

case ${1:-} in
  "") ;;
  -h | --help) usage; exit ;;
  *) die "unknown argument $1 (see --help)" ;;
esac
check_tools
"$REPO/plugins/build.sh"

mkdir -p "$out"
ln -sfn "$(realpath "$ubuntu")" "$out/ubuntu"
cp "$REPO/docs/technical-report/main.pdf" "$out/report.pdf"
for script in cycles.py layer.py riscv64-python3; do
  ln -sf "../../demo/$script" "$out/$script"
done
upstream_sources "$out/original"
build_encoder encode "$REPO"
build_encoder encode-original "$out/original"
CXX=riscv64-linux-gnu-g++-14 CXXFLAGS="-O2 -march=rv64gc -Wl,--allow-shlib-undefined" \
  VLEN=0 PYTHON="$out/riscv64-python3" "$fft/pytorch/build.sh" "$out/fft_plugin.so"

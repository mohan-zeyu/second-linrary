# shellcheck shell=bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# What the shell scripts have in common: where tools are found, processors for the emulator, help
# and error messages.  Source it after `set -euo pipefail`.  scripts/toolchain.py is its twin for
# Python.
#
# environment variables:
#   QEMU_PREFIX   an installation of QEMU, if qemu-riscv64 and the others are not in PATH

# shellcheck disable=SC2034  # for the scripts that source this file
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

die() {
  echo "${0##*/}: $*" >&2
  exit 1
}

# The help of a script is the comment at its top, below the licence.
usage() {
  awk 'NR > 4 { if (!/^#/) exit; sub(/^# ?/, ""); print }' "$0"
}

# need <program> <package of Ubuntu 24.04>
need() {
  command -v "$1" > /dev/null || die "$1 is missing (Ubuntu: apt-get install $2)"
}

# qemu <architecture>: the path of the user-mode emulator
qemu() {
  command -v "qemu-$1" || command -v "${QEMU_PREFIX:-}/bin/qemu-$1" ||
    die "qemu-$1 is not in PATH (Ubuntu: apt-get install qemu-user);" \
      "for another installation set QEMU_PREFIX"
}

# rv_cpu <bits>: QEMU's name of a processor with vector registers of that length; 0: without vectors
rv_cpu() {
  local vectors=v=false
  [[ $1 == 0 ]] || vectors="v=true,vext_spec=v1.0,vlen=$1,elen=64"
  echo "rv64,$vectors,zba=true,zbb=true,zbs=true"
}

# count_vector_instructions <object>...: how many RISC-V vector instructions they contain together
count_vector_instructions() {
  need riscv64-linux-gnu-objdump binutils-riscv64-linux-gnu
  riscv64-linux-gnu-objdump -d "$@" | grep -cP '\tv[a-z0-9.]+\t' || true
}

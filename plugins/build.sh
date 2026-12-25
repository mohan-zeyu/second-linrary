#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the pocketfft-rvv and gf-complete-rvv authors
#
# Build the QEMU plugins of this directory: build/plugins/lib<name>.so from every <name>.c.
#
#   plugins/build.sh
#
# Needs a QEMU that was configured with --enable-plugins and installed with its header qemu-plugin.h
# (tested with 11.1.3), and the development files of GLib (Ubuntu: libglib2.0-dev, pkg-config).  If
# that QEMU is not in PATH, QEMU_PREFIX names its installation.
set -euo pipefail

usage() { awk 'NR > 4 { if (!/^#/) exit; sub(/^# ?/, ""); print }' "$0"; }

# The directory of qemu-plugin.h: of QEMU_PREFIX, or of the QEMU in PATH.
header_directory() {
  local qemu prefix
  qemu=$(command -v qemu-riscv64 || true)
  for prefix in "${QEMU_PREFIX:-}" "${qemu%/bin/qemu-riscv64}" /usr; do
    if [[ -n $prefix && -e $prefix/include/qemu-plugin.h ]]; then
      echo "$prefix/include"
      return
    fi
  done
  echo "plugins/build.sh: no qemu-plugin.h; set QEMU_PREFIX to an installation of QEMU" >&2
  return 1
}

case ${1:-} in
  "") ;;
  -h | --help) usage; exit ;;
  *) usage >&2; exit 2 ;;
esac

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
out=$here/../build/plugins
include=$(header_directory)
read -ra glib <<< "$(pkg-config --cflags --libs glib-2.0)"
mkdir -p "$out"
for source in "$here"/*.c; do
  name=$(basename "$source" .c)
  # the signatures of the callbacks are QEMU's, whether all arguments are of use or not
  ${CC:-gcc} -O2 -Wall -Wextra -Werror -Wno-unused-parameter -shared -fPIC -I"$include" \
    "$source" -o "$out/lib$name.so" "${glib[@]}" -lm
  echo "built build/plugins/lib$name.so"
done

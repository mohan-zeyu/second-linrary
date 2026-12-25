#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Download the sources of other projects into upstream/, each at a fixed revision.
#
#   scripts/fetch_upstream.sh
#
#   gf-complete, jerasure   the revisions that Ceph uses and that this repository changes: for the
#                           variants up-* of scripts/build.sh and for scripts/make_patches.sh
#   isa-l                   for the checks and benchmarks that compare with Intel's library
#   liberasurecode, zlib    for the checks of OpenStack Swift's stack
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

# pin <name> <address> <revision>
pin() {
  local directory=upstream/$1
  if [[ $(git -C "$directory" rev-parse HEAD 2> /dev/null || true) != "$3" ]]; then
    git init -q "$directory"
    git -C "$directory" fetch -q --depth 1 "$2" "$3"
    git -C "$directory" checkout -q --detach FETCH_HEAD
  fi
  echo "$directory is $2 at $3"
}

case ${1:-} in
  "") ;;
  -h | --help) usage; exit ;;
  *) die "unknown argument $1 (see --help)" ;;
esac

need git git
cd "$REPO"
pin gf-complete https://github.com/ceph/gf-complete.git a6862d10c9db467148f20eef2c6445ac9afd94d8
pin jerasure https://github.com/ceph/jerasure.git de1739cc8483696506829b52e7fda4f6bb195e6a
pin isa-l https://github.com/intel/isa-l.git ab01645a2d9ab581477c703103fe3450c4696845
pin liberasurecode https://github.com/openstack/liberasurecode.git \
  8005b07721e4d017463621cf2445aa6b1f4c1b6d
pin zlib https://github.com/madler/zlib.git 51b7f2abdade71cd9bb0e7a373ef2610ec6f9daf # v1.3.1

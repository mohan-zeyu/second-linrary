#!/usr/bin/env bash
# Fetch the pinned upstream sources used as references / oracles into upstream/ (not committed).
#   gf-complete, jerasure : pristine copies of the code vendored (and, for gf-complete, patched) in this repo
#   isa-l                 : correctness oracle (C5) and prior art (its riscv64 RVV erasure code)
#   liberasurecode        : OpenStack Swift's EC library (C6 oracle, C7 end-to-end)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p upstream
pin() { local name=$1 url=$2 rev=$3
  if [ ! -d upstream/$name/.git ]; then git clone -q "$url" upstream/$name; fi
  git -C upstream/$name fetch -q origin "$rev" 2>/dev/null || true
  git -C upstream/$name checkout -q "$rev"
  echo "$name @ $(git -C upstream/$name log -1 --format='%h %cd' --date=short)"; }
pin gf-complete    https://github.com/ceph/gf-complete.git      a6862d10c9db467148f20eef2c6445ac9afd94d8
pin jerasure       https://github.com/ceph/jerasure.git         de1739cc8483696506829b52e7fda4f6bb195e6a
pin liberasurecode https://github.com/openstack/liberasurecode.git 8005b07721e4d017463621cf2445aa6b1f4c1b6d
pin isa-l          https://github.com/intel/isa-l.git           ab01645a2d9ab581477c703103fe3450c4696845

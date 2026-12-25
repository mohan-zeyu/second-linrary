#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Build liberasurecode, the library under OpenStack Swift's erasure codes, with shared libraries
# like a distribution:
#
#   liberasurecode.so.1 --dlopen--> libJerasure.so.2 --> libgf_complete.so.1
#
#   liberasurecode/build.sh [-j jobs] <variant>...
#
# The variants are those of scripts/build.sh, which builds the last two libraries.  liberasurecode
# is compiled unchanged from upstream/ (scripts/fetch_upstream.sh), without autotools.
#
# Results, in build/liberasurecode/<variant>: the libraries in lib/, and in bin/ upstream's test
# programs and lec_interop.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/lib.sh"
unset MAKEFLAGS MFLAGS MAKELEVEL # of the make that may have started this script

jobs=$(nproc)
variants=()
while (($#)); do
  case $1 in
    -h | --help) usage; exit ;;
    -j) jobs=${2:?-j needs a number}; shift ;;
    -*) die "unknown option $1 (see --help)" ;;
    *) variants+=("$1") ;;
  esac
  shift
done
((${#variants[@]})) || die "no variant given (see --help)"

cd "$REPO"
for source in liberasurecode zlib; do
  [[ -d upstream/$source ]] || die "upstream/$source is missing: run scripts/fetch_upstream.sh"
done
scripts/build.sh -j "$jobs" --libraries "${variants[@]}"
for variant in "${variants[@]}"; do
  make --silent -j "$jobs" -f liberasurecode/build.mk VARIANT="$variant" ||
    die "$variant cannot be built"
  echo "built build/liberasurecode/$variant"
done

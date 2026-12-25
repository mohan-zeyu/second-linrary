#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Write the changes to gf-complete, jerasure and Ceph as patches for upstream into dist/.
#
#   scripts/make_patches.sh
#
#   dist/gf-complete/*.patch    a patch for each commit that changes gf-complete/, for `git am`
#   dist/jerasure/*.patch       likewise for jerasure/
#   dist/gf-complete-rvv.patch  all changes to gf-complete in one, for `patch -p1`
#   dist/ceph/*.patch           the patch for Ceph's build, from ceph/
#
# Needs the whole history and scripts/fetch_upstream.sh.  dist/ is replaced only after all patches
# have been applied to the upstream revisions and have given what stands in this repository.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

# checkout <library>: a copy of its upstream revision in $work
checkout() {
  git clone -q "upstream/$1" "$work/$1"
  git -C "$work/$1" checkout -q "$(git -C "upstream/$1" rev-parse HEAD)"
}

# The first commit of this repository has upstream's files without the manuals.  They are not part of
# the patches.
MANUAL_OF_GF_COMPLETE=manual
MANUAL_OF_JERASURE=Manual.pdf

# compare <library> <manual>
compare() {
  diff -r -q -x .git -x "$2" "$work/$1" "$1" || die "the patches of $1 do not give $1/"
}

# series <library> <manual>: one patch for each commit, and a trial
series() {
  git format-patch -q --relative="$1" -o "$work/dist/$1" "$base"..HEAD -- "$1" ":!$1/$2"
  checkout "$1"
  git -C "$work/$1" -c user.name=trial -c user.email=trial@example.invalid \
    am -q --whitespace=nowarn "$work/dist/$1"/*.patch
  compare "$1" "$2"
}

case ${1:-} in
  "") ;;
  -h | --help) usage; exit ;;
  *) die "unknown argument $1 (see --help)" ;;
esac

need git git
need patch patch
cd "$REPO"
[[ $(git rev-parse --is-shallow-repository) == false ]] ||
  die "this clone does not have the whole history: git fetch --unshallow"
base=$(git log --format=%H --diff-filter=A -- gf-complete/src/gf.c | tail -1) # upstream's files
for library in gf-complete jerasure; do
  [[ -d upstream/$library ]] || die "upstream/$library is missing: run scripts/fetch_upstream.sh"
done

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/dist/ceph"
cp ceph/*.patch "$work/dist/ceph"
series gf-complete $MANUAL_OF_GF_COMPLETE
series jerasure $MANUAL_OF_JERASURE

git diff "$base" HEAD --relative=gf-complete -- gf-complete ":!gf-complete/$MANUAL_OF_GF_COMPLETE" \
  > "$work/dist/gf-complete-rvv.patch"
rm -rf "$work/gf-complete"
checkout gf-complete
patch -s -p1 -d "$work/gf-complete" < "$work/dist/gf-complete-rvv.patch"
compare gf-complete $MANUAL_OF_GF_COMPLETE

rm -rf dist
mv "$work/dist" dist
find dist -name '*.patch' | sort

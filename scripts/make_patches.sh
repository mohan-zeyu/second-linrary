#!/usr/bin/env bash
# Produce dist/ patches from the git history (path-relative, apply with `git am` or `patch -p1` inside a
# checkout of the respective upstream project) and verify they apply to the pinned upstream commits.
#   dist/gf-complete/000N-*.patch     one patch per commit touching gf-complete/ (bug fix first, then RVV)
#   dist/gf-complete-rvv.patch        the same as one cumulative diff against ceph/gf-complete a6862d1
#   dist/jerasure/000N-*.patch        one patch per commit touching jerasure/ (example fix, then one pass over the memory)
#   dist/ceph/0001-*.patch            Ceph CMake patch (copy of ceph/0001-*.patch)
set -euo pipefail
cd "$(dirname "$0")/.."
BASE=$(git log --format=%H --diff-filter=A -- gf-complete/src/gf.c | tail -1)   # the "vendor pristine" commit
rm -rf dist; mkdir -p dist/gf-complete dist/jerasure dist/ceph
git format-patch -q --relative=gf-complete -o dist/gf-complete "$BASE"..HEAD -- gf-complete
git format-patch -q --relative=jerasure -o dist/jerasure "$BASE"..HEAD -- jerasure
git diff "$BASE" HEAD --relative=gf-complete -- gf-complete > dist/gf-complete-rvv.patch
cp ceph/0001-erasure-code-jerasure-build-gf-complete-RVV-on-riscv64.patch dist/ceph/
# verify against the pinned upstream commits
T=$(mktemp -d)
git clone -q upstream/gf-complete "$T/gf"; git -C "$T/gf" checkout -q a6862d10c9db467148f20eef2c6445ac9afd94d8
git -C "$T/gf" -c user.email=x@y -c user.name=x am -q "$PWD"/dist/gf-complete/*.patch && echo "dist/gf-complete/*.patch: git am onto ceph/gf-complete a6862d1 OK"
git -C "$T/gf" diff --quiet HEAD -- && diff -r -q -x .git "$T/gf" gf-complete --exclude=manual && echo "  result identical to gf-complete/ in this repository"
git clone -q upstream/gf-complete "$T/gf2"; git -C "$T/gf2" checkout -q a6862d10c9db467148f20eef2c6445ac9afd94d8
( cd "$T/gf2" && patch -p1 -s < "$OLDPWD/dist/gf-complete-rvv.patch" ) && echo "dist/gf-complete-rvv.patch: patch -p1 onto a6862d1 OK"
git clone -q upstream/jerasure "$T/je"; git -C "$T/je" checkout -q de1739cc8483696506829b52e7fda4f6bb195e6a
git -C "$T/je" -c user.email=x@y -c user.name=x am -q "$PWD"/dist/jerasure/*.patch && echo "dist/jerasure/*.patch: git am onto ceph/jerasure de1739c OK"
rm -rf "$T"
ls -1 dist/*/ dist/*.patch

#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Keep the patches for upstream, in dist/, equal to the libraries gf-complete/ and jerasure/.
#
#   scripts/make_patches.sh [--check]         apply the patches to upstream's revisions: that has to
#                                             give exactly the files of both libraries.  Exit
#                                             status 1 if it does not
#
# After a change in a library, these two bring it into the patches:
#
#   scripts/make_patches.sh --open <library>  make a git clone, build/patches/<library>, with one
#                                             commit for each patch.  The change is staged there.
#                                             Commit it: with --fixup=<commit> if it belongs to one
#                                             of these patches, otherwise as a new one
#   scripts/make_patches.sh --save <library>  put the fixups into their patches, write all patches
#                                             to dist/<library>, check them and delete the clone
#
# The files of a library are those that git knows, as they are here, committed or not.
# Needs upstream's sources: scripts/fetch_upstream.sh.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

# apply_patches <library> <clone>: makes the clone, with the branches "upstream" and "patches"
apply_patches() {
  [[ -d upstream/$1 ]] || die "upstream/$1 is missing: run scripts/fetch_upstream.sh"
  git -c advice.detachedHead=false clone -q --no-local "upstream/$1" "$2"
  git -C "$2" checkout -q -B upstream
  git -C "$2" checkout -q -b patches
  # The lines of gf-complete's manual end with CR LF: --keep-cr keeps that, and quotedCr=nowarn
  # says that it is intended
  git -C "$2" -c user.name=make_patches.sh -c user.email=none@example.invalid \
    -c commit.gpgSign=false -c mailinfo.quotedCr=nowarn \
    am -q --keep-cr --whitespace=nowarn "$REPO/dist/$1"/*.patch ||
    die "the patches in dist/$1 do not apply to upstream/$1"
}

# stage_library <library> <clone>: replaces all files of the clone by those of the library, and
# stages what is different then
stage_library() {
  local tree
  cp "$(git rev-parse --git-path index)" "$work/index"
  GIT_INDEX_FILE=$work/index git add --update -- "$1"
  tree=$(GIT_INDEX_FILE=$work/index git write-tree --prefix="$1/")
  git -C "$2" rm -r -q .
  git archive "$tree" | tar -x -C "$2"
  git -C "$2" add --all --force .
}

# check_patches <library>
check_patches() {
  local clone=$work/$1
  apply_patches "$1" "$clone"
  stage_library "$1" "$clone"
  if ! git -C "$clone" diff --cached --quiet; then
    git -C "$clone" diff --cached --stat >&2
    die "the patches in dist/$1 do not add up to $1/, they lack the change above." \
      "\"scripts/make_patches.sh --help\" tells how it gets into them"
  fi
  echo "dist/$1: $(git -C "$clone" rev-list --count upstream..) patches that add up to $1/"
}

# open_patches <library>
open_patches() {
  local clone=build/patches/$1
  [[ ! -e $clone ]] || die "$clone exists already: use --save $1, or delete it"
  mkdir -p build/patches
  apply_patches "$1" "$clone"
  stage_library "$1" "$clone"
  echo "The patches are commits in $clone:"
  git -C "$clone" log --reverse --format='  %h %s' upstream..
  echo "Staged there is what they lack:"
  git -C "$clone" diff --cached --stat
  echo "Commit it (--fixup=<commit> puts it into a patch), then use --save $1"
}

# save_patches <library>
save_patches() {
  local clone=build/patches/$1
  [[ -d $clone ]] || die "$clone does not exist: use --open $1 first"
  [[ -z $(git -C "$clone" status --porcelain --untracked-files=no) ]] ||
    die "commit the changes in $clone first"
  GIT_SEQUENCE_EDITOR=: git -C "$clone" rebase -q --interactive --autosquash upstream ||
    die "finish the rebase in $clone, then use --save $1 again"
  rm -rf "dist/$1"
  # The same files for everybody: without the user's configuration, and without what depends on the
  # clone or on the version of git
  GIT_CONFIG_GLOBAL=/dev/null git -C "$clone" format-patch -q --no-numbered --zero-commit \
    --no-signature --abbrev=10 --base=upstream -o "$REPO/dist/$1" upstream..
  check_patches "$1"
  rm -rf "$clone"
}

need git git
cd "$REPO"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

case "${1:---check} ${2:-}" in
  "--check ")
    check_patches gf-complete
    check_patches jerasure
    ;;
  "--open gf-complete" | "--open jerasure") open_patches "$2" ;;
  "--save gf-complete" | "--save jerasure") save_patches "$2" ;;
  "-h " | "--help ") usage ;;
  *) die "unknown arguments $* (see --help)" ;;
esac

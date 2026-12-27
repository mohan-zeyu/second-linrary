#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Check the style of the files of this project, or correct it.  Upstream's files are left alone:
# a file belongs to this project if it has its copyright line.
#
#   scripts/lint.sh            check; exit status 1 if anything is wrong
#   scripts/lint.sh --format   format the C and Python files
#
# C: clang-format 18 (.clang-format).  Python: ruff (ruff.toml).  Shell: shellcheck (.shellcheckrc).
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

OWNER="gf-complete-rvv authors" # plugins/ belongs to the authors of pocketfft-rvv, too

# own_files <pattern of git>...: the files of this project, separated by zero bytes
own_files() {
  git grep -lz --fixed-strings "$OWNER" -- "$@"
}

format=0
case ${1:-} in
  "") ;;
  --format) format=1 ;;
  -h | --help) usage; exit ;;
  *) die "unknown argument $1 (see --help)" ;;
esac

need clang-format-18 clang-format-18
need ruff "pipx, then: pipx install ruff"
need shellcheck shellcheck
cd "$REPO"
git rev-parse --git-dir > /dev/null 2>&1 || die "this is no clone; git has to list the files"
if ((format)); then
  own_files '*.c' '*.h' | xargs -0 clang-format-18 -i
  ruff check --fix
  ruff format
  exit
fi

failed=0
own_files '*.c' '*.h' | xargs -0 clang-format-18 --dry-run -Werror || failed=1
ruff format --check || failed=1
ruff check || failed=1
own_files '*.sh' | xargs -0 shellcheck || failed=1
# every program and script of this project says whose it is and under which licence
while IFS= read -r file; do
  echo "$file: no licence line"
  failed=1
done < <(git grep -L SPDX-License-Identifier: -- Makefile '*.mk' '*.cmake' '*.yml' '*.toml' \
  bench ceph/*.py ceph/cmake-emulation liberasurecode plugins/*.[ch] plugins/*.py plugins/*.sh \
  scripts submission/*.sh tests docs/*.py docs/technical-report/tools \
  ':!tests/reference' ':!ceph/upstream-files' ':!*.md' ':!*.csv')
exit "$failed"

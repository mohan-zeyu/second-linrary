#!/usr/bin/env bash
# C9: PyECLib's OWN unit tests (test/test_pyeclib_api.py, test/test_pyeclib_c.py from the PyPI sdist of
# pyeclib 1.6.1, the version Ubuntu 25.04 packages) run by the distribution's Python against the
# distribution's PyECLib / liberasurecode / jerasure, with libgf_complete.so.1 as shipped and with ours.
#
#   liberasurecode/distro/run_pyeclib_tests.sh
#
# Needs the sysroot with the tests group: liberasurecode/distro/fetch_sysroot.sh --with-tests
# (the test module imports distutils.version; on Python 3.13 that is python3-setuptools' shim).
# Only the sdist's test/ directory is extracted, so `import pyeclib` resolves to the Ubuntu package; the test
# files are not modified.
# Situations: ubuntu-v256 (reference), rvv-v256 (ours, V at VLEN 256), rvv-nov (ours, CPU without V).
# Each situation is run twice: once exactly as upstream (the tests draw their inputs from an unseeded
# `random`, so every run sees different data) and once with the global generator seeded to 7 by the runner
# before the tests are loaded (all situations then see the same data). Before that, `rangeprobe` records how
# the stack answers a byte range that ends one past the object: the request test_pyeclib_c makes whenever
# its inclusive randint() happens to draw the object length.
# Output: results/ubuntu_pyeclib_tests.csv, build/logs/c9_pyeclib_tests.log. Exit 0 iff no failure or error.
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"
P=pyeclib_dropin.py
SDIST_URL=https://files.pythonhosted.org/packages/c8/9a/3c4362db5f46d5b1391b5fe827d070fe247674d503f98938aef0805f249d/pyeclib-1.6.1.tar.gz
SDIST_SHA=3a364cefb59c06d0b57e87f0ab7a184b28828220d1c218c4c1c594d5af6ceb9d
SDIST=$REPO/build/distro/pyeclib-1.6.1.tar.gz
T=$REPO/build/distro/pyeclib-tests
OUT=$RES/ubuntu_pyeclib_tests.csv
LOG=$REPO/build/logs/c9_pyeclib_tests.log
MODS="test.test_pyeclib_api test.test_pyeclib_c"
SEED=7
TSITS="ubuntu-v256 rvv-v256 rvv-nov"

[ -d "$SYSROOT/usr/lib/python3/dist-packages/_distutils_hack" ] || { echo "run fetch_sysroot.sh --with-tests first" >&2; exit 1; }
if [ ! -f "$SDIST" ] || [ "$(sha256sum "$SDIST" | cut -d' ' -f1)" != "$SDIST_SHA" ]; then
  curl -fsSL --retry 3 -o "$SDIST" "$SDIST_URL" || exit 1
fi
[ "$(sha256sum "$SDIST" | cut -d' ' -f1)" = "$SDIST_SHA" ] || { echo "sdist SHA256 mismatch" >&2; exit 1; }
if [ ! -f "$T/test/test_pyeclib_api.py" ]; then
  mkdir -p "$T"; tar -xzf "$SDIST" -C "$T" --strip-components=1 pyeclib-1.6.1/test
fi
# the extracted tests must be the sdist's files, byte for byte
for f in test_pyeclib_api.py test_pyeclib_c.py; do
  [ "$(tar -xzOf "$SDIST" "pyeclib-1.6.1/test/$f" | sha256sum)" = "$(sha256sum < "$T/test/$f")" ] \
    || { echo "$T/test/$f differs from the sdist" >&2; exit 1; }
done

sit() { echo "$SITS" | awk -F'|' -v n="$1" '$1==n'; }
{
echo "# C9 PyECLib unit tests, $(date -u +%Y-%m-%dT%H:%M:%SZ); sdist pyeclib-1.6.1.tar.gz sha256 $SDIST_SHA"
echo; echo "## rangeprobe: a byte range ending at the last byte, and one byte past it"
for s in $TSITS; do
  IFS='|' read -r name lib cpu dir env <<< "$(sit "$s")"
  echo "# $s"; qpy $P "$cpu" "$dir" "$env" - rangeprobe 2>&1 | grep '^RANGEPROBE' | sed -e "s|$SYSROOT|<sysroot>|g" -e "s|$REPO/||g"
done
} > "$LOG"

run() {   # <situation> <seed|none>
  local name lib cpu dir env seedargs=()
  IFS='|' read -r name lib cpu dir env <<< "$(sit "$1")"
  [ "$2" = none ] || seedargs=(--seed "$2")
  qpy $P "$cpu" "$dir" "$env" - tests "$T" "${seedargs[@]}" $MODS > "$T/$1.seed-$2.out" 2>&1
  echo "EXIT $?" >> "$T/$1.seed-$2.out"
}
n=0
for seed in none $SEED; do
  for s in $TSITS; do
    run "$s" "$seed" &
    n=$((n+1)); [ $((n % JOBS)) = 0 ] && wait
  done
done
wait

echo "situation,libgf_complete,cpu,env,seed,module,ran,passed,failures,errors,skipped,result,rvv_dispatch,vlen,libgf_loaded_from,libgf_sha256,pyeclib_from_ubuntu_package" > "$OUT"
rc=0
for seed in none $SEED; do
  for s in $TSITS; do
    IFS='|' read -r name lib cpu dir env <<< "$(sit "$s")"
    f=$T/$s.seed-$seed.out
    gf=$(awk '$1=="LIB" && $2=="libgf_complete"{print $3}' "$f"); gfsha=$(awk '$1=="LIB" && $2=="libgf_complete"{print $4}' "$f")
    disp=$(grep -oE 'gf_cpu_supports_riscv_rvv=[^ ]+' "$f" | cut -d= -f2); vlen=$(grep -oE ' vlen=[^ ]+' "$f" | cut -d= -f2)
    frompkg=no; grep -q "^PYECLIB_FILE $SYSROOT/usr/lib/python3/dist-packages/pyeclib/__init__.py" "$f" && frompkg=yes
    gfrel=${gf/#$SYSROOT/<sysroot>}; gfrel=${gfrel/#$REPO\//}
    n=0
    while read -r line; do
      n=$((n+1))
      get() { echo "$line" | grep -oE " $1=[^ ]+" | cut -d= -f2; }
      echo "$s,$lib,$cpu,$env,$seed,$(get module),$(get ran),$(get passed),$(get failures),$(get errors),$(get skipped),$(get result),${disp:-?},${vlen:-?},$gfrel,$gfsha,$frompkg" >> "$OUT"
      [ "$(get result)" = OK ] || rc=1
    done < <(grep '^TESTS ' "$f")
    [ $n = 2 ] || { echo "$s seed $seed: expected 2 TESTS lines, got $n" >&2; rc=1; }
    grep -q '^EXIT 0' "$f" || rc=1
    { echo; echo "## $s, seed $seed"; sed -e "s|$SYSROOT|<sysroot>|g" -e "s|$REPO/||g" "$f"; } >> "$LOG"
  done
done
cut -d, -f1,5-12,13,17 "$OUT"
exit $rc

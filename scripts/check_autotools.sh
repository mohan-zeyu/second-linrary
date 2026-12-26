#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Build both libraries with autotools, as distributions do, in copies below build/autotools/.
#
#   scripts/check_autotools.sh [-j jobs] [--quick] [--update] [configuration]...
#
#   native         both libraries on this machine: configure, make, make check and make install,
#                  jerasure against the installed gf-complete
#   default        gf-complete for riscv64, with an -march in CFLAGS that must not take away the V
#                  from the files in src/rvv
#   disable-rvv    without vector kernels
#   disable-sse    must not switch off the RVV kernels
#   vpath          configured in another directory
#   old-compiler   a compiler without -mrvv-vector-bits and without intrinsics for segments, like
#                  GCC 13: no error, but a library without vector kernels
#   fixed-length   everything compiled for V with registers of 256 bits: the kernels must stay
#                  independent of the length
#
# Those for riscv64 run gf_unit in QEMU, on processors with V and without.  Without a name all
# configurations are built.
#
#   -j jobs    so many configurations at a time; if there are fewer, `make` gets the rest
#   --quick    without the unit tests of gf-complete for w = 64 and 128, which jerasure does not use
#              and which take longer than everything else, and in QEMU on one processor only
#   --update   copy the result, build/results/autotools.csv, to results/ if all is well
#
# The output of the builds is in build/logs/autotools-<name>.log.  Exit status 1 if anything fails.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
unset MAKEFLAGS MFLAGS MAKELEVEL # of the make that may have started this script

GCC=riscv64-linux-gnu-gcc-14
WORK=$REPO/build/autotools
LOGS=$REPO/build/logs
RESULT=$REPO/build/results/autotools.csv
CONFIGURATIONS="native default disable-rvv disable-sse vpath old-compiler fixed-length"
KERNEL_FILES=("$REPO"/gf-complete/src/rvv/gf_w*_rvv.c)

# ---- one configuration, in a process of its own; its line of the result goes to $WORK/<name>/row

# report <name> <problem or ""> <objects of src/rvv with vector code> <others with it> <passed>
#   <tests>
report() {
  local result=pass status="ok    "
  if [[ -n $2 ]]; then
    result=FAIL
    status=FAILED
  fi
  echo "$1,$result,$3,$4,$5,$6" > "$WORK/$1/row"
  echo "$status  $1: $5 of $6 tests pass${2:+; $2 (build/logs/autotools-$1.log)}"
}

# objects_with_vectors <object>...: how many of them contain vector instructions
objects_with_vectors() {
  local object n=0
  for object in "$@"; do
    [[ ! -e $object || $(count_vector_instructions "$object") == 0 ]] || n=$((n + 1))
  done
  echo "$n"
}

# build_for_riscv64 <source> <directory> <compiler> <CFLAGS> <option of configure or "">
build_for_riscv64() (
  set -e
  (cd "$1" && ./autogen.sh)
  mkdir -p "$2"
  cd "$2"
  "$1/configure" --host=riscv64-linux-gnu CC="$3" CFLAGS="$4" --disable-shared ${5:+"$5"}
  make -j "$make_jobs"
)

# cross <name> <compiler> <CFLAGS> <option or ""> <all or none: kernels with vector code> <vlen>...
cross() {
  local name=$1 compiler=$2 cflags=$3 option=$4 expected=$5
  shift 5
  local source=$WORK/$name/source build=$WORK/$name/source log=$LOGS/autotools-$name.log
  ((!quick)) || set -- "$1"
  local vlen w output kernels others passed=0 tests=0 problem=""
  [[ $name != vpath ]] || build=$WORK/$name/build
  cp -a "$REPO/gf-complete" "$source"
  if ! build_for_riscv64 "$source" "$build" "$compiler" "$cflags" "$option" > "$log" 2>&1; then
    report "$name" "the build fails" "" "" 0 0
    return
  fi
  kernels=$(objects_with_vectors "$build"/src/rvv/*.o)
  others=$(objects_with_vectors "$build"/src/*.o)
  for vlen in "$@"; do
    for w in 4 8 16 32; do
      tests=$((tests + 1))
      if output=$("$QEMU" -cpu "$(rv_cpu "$vlen")" -L /usr/riscv64-linux-gnu \
        "$build/test/gf_unit" "$w" A 1 - 2>&1) && [[ $output == Args:* ]]; then
        passed=$((passed + 1))
      fi
      echo "$output" >> "$log"
    done
  done
  [[ $passed == "$tests" ]] || problem="gf_unit fails"
  # with a V in CFLAGS the compiler may use it everywhere
  [[ $others == 0 || $cflags == *rv64gcv* ]] || problem="vector code outside src/rvv"
  case $expected in
    none) ((kernels == 0)) || problem="there are vector kernels" ;;
    all) ((kernels >= ${#KERNEL_FILES[@]})) || problem="kernels without vector code" ;;
  esac
  report "$name" "$problem" "$kernels" "$others" "$passed" "$tests"
}

# A compiler that refuses what GCC 13 does not know.
make_old_compiler() {
  cat > "$1" << END
#!/bin/sh
for a; do
  case \$a in
    -mrvv-vector-bits=*) echo "error: unrecognized command-line option \$a" >&2; exit 1 ;;
  esac
done
exec $GCC -D__riscv_vlseg4e8_v_u8m1x4=not_in_this_compiler "\$@"
END
  chmod +x "$1"
}

# build_natively <directory>: both libraries, installed in <directory>/installed
build_natively() (
  set -e
  local prefix=$1/installed
  export LD_LIBRARY_PATH=$prefix/lib
  export GF_COMPLETE_DIR=$prefix/bin # jerasure's tests call gf_methods
  cd "$1/gf-complete"
  ./autogen.sh
  ./configure --prefix="$prefix"
  make -j "$make_jobs"
  if ((quick)); then
    make -C tools TESTS="gf_unit_w4.sh gf_unit_w8.sh gf_unit_w16.sh gf_unit_w32.sh" check
    make -C test check
  else
    make check
  fi
  make install
  cd "$1/jerasure"
  autoreconf --force --install -I m4
  ./configure --prefix="$prefix" CPPFLAGS="-I$prefix/include" LDFLAGS="-L$prefix/lib"
  make -j "$make_jobs"
  make check
  make install
)

native() {
  local log=$LOGS/autotools-native.log problem="" passed tests
  cp -a "$REPO/gf-complete" "$REPO/jerasure" "$WORK/native"
  build_natively "$WORK/native" > "$log" 2>&1 || problem="a build or a test fails"
  passed=$(awk '/^# PASS:/ { n += $3 } END { print n + 0 }' "$log")
  tests=$(awk '/^# TOTAL:/ { n += $3 } END { print n + 0 }' "$log")
  [[ $tests -gt 0 ]] || problem=${problem:-"no tests"}
  report native "$problem" "" "" "$passed" "$tests"
}

# check <name>
check() {
  mkdir -p "$WORK/$1"
  case $1 in
    native) native ;;
    default) cross "$1" $GCC "-O2 -march=rv64gc_zba_zbb" "" all 256 0 ;;
    disable-rvv) cross "$1" $GCC -O2 --disable-rvv none 256 0 ;;
    disable-sse) cross "$1" $GCC -O2 --disable-sse all 256 0 ;;
    vpath) cross "$1" $GCC -O2 "" all 256 0 ;;
    old-compiler)
      make_old_compiler "$WORK/$1/gcc"
      cross "$1" "$WORK/$1/gcc" -O2 "" none 256 0
      ;;
    fixed-length)
      cross "$1" $GCC "-O2 -march=rv64gcv_zvl256b -mrvv-vector-bits=zvl" "" all 256
      ;;
  esac
}

# ---- all of them -------------------------------------------------------------------------------

jobs=$(nproc)
quick=0
update=0
names=()
while (($#)); do
  case $1 in
    -h | --help) usage; exit ;;
    -j) jobs=${2:?-j needs a number}; shift ;;
    --quick) quick=1 ;;
    --update) update=1 ;;
    -*) die "unknown option $1 (see --help)" ;;
    *)
      [[ " $CONFIGURATIONS " == *" $1 "* ]] ||
        die "unknown configuration $1; there are $CONFIGURATIONS"
      names+=("$1")
      ;;
  esac
  shift
done

((!update || (!quick && !${#names[@]}))) ||
  die "--update needs the complete tests: not with --quick or with names"
((${#names[@]})) || read -ra names <<< "$CONFIGURATIONS"
make_jobs=$((jobs > ${#names[@]} ? jobs / ${#names[@]} : 1))

need autoreconf autoconf
need automake automake
need libtoolize libtool
need $GCC "gcc-14-riscv64-linux-gnu libc6-dev-riscv64-cross"
QEMU=$(qemu riscv64)
rm -rf "$WORK"
mkdir -p "$WORK" "$LOGS" "$(dirname "$RESULT")"

running=0
for name in "${names[@]}"; do
  if ((running == jobs)); then
    wait -n || true # who failed is seen below
    running=$((running - 1))
  fi
  check "$name" &
  running=$((running + 1))
done
wait

failed=()
echo "configuration,result,kernels_with_v,other_objects_with_v,tests_passed,tests" > "$RESULT"
for name in "${names[@]}"; do
  row=$(cat "$WORK/$name/row" 2> /dev/null || echo "$name,FAIL,,,0,0")
  echo "$row" >> "$RESULT"
  [[ $row == "$name,pass,"* ]] || failed+=("$name")
done
if ((${#failed[@]})); then
  echo "autotools: failed: ${failed[*]}"
  exit 1
fi
((!update)) || "$REPO/scripts/result_files.py" publish autotools.csv

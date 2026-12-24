#!/usr/bin/env bash
# Rebuild everything and make the result files again (three to four hours on 4 cores), except c9 and mistakes.csv (docs/correctness-report.md).
#   scripts/run_all.sh            all steps
#   scripts/run_all.sh <step>...  any of: build correctness oracles ceph autotools c7 counts isal cycles native tables c9
# Prerequisites: a clone with its whole history (the second round is built from it), scripts/fetch_upstream.sh (pinned upstream sources),
# toolchains and QEMU as in scripts/env.sh.
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$REPO"
steps=${*:-build correctness oracles ceph autotools c7 counts isal cycles native tables}
log() { echo "[$(date +%H:%M:%S)] $*"; }
for s in $steps; do
  log "== $s"
  case $s in
    build)       scripts/build.sh all r2-rv-rvv-gcc rv-rvv-gcc-dbg rv-scalar-gcc-dbg rv-rvv-gcc-ubsan up-x86-sse up-a64-neon && plugins/build.sh ;;
    correctness) JOBS=${JOBS:-3} tests/run_correctness.sh ;;
    oracles)     tests/run_oracles.sh ;;
    ceph)        ceph/run_emulation.sh | tail -1 ;;
    autotools)   scripts/check_autotools.sh ;;
    c7)          if [ -x tests/run_c7_liberasurecode.sh ]; then
                   tests/run_c7_liberasurecode.sh && liberasurecode/abi_check.sh && python3 liberasurecode/gen_c7_tables.py
                 else log "c7 driver not present, skipped"; fi ;;
    counts)      JOBS=${JOBS:-3} python3 bench/counts.py all ;;
    isal)        bench/run_isal_compare.sh | tail -1 ;;
    cycles)      JOBS=${JOBS:-3} python3 bench/cycles.py ;;       # needs the ISA-L build of the step before
    native)      bench/run_native_x86.sh ;;
    c9)          # not in the default list: downloads Ubuntu riscv64 packages (liberasurecode/distro/)
                 liberasurecode/distro/fetch_sysroot.sh --with-tests --with-swift && liberasurecode/distro/build_dropin.sh &&
                 liberasurecode/distro/run_distro_swift.sh && liberasurecode/distro/run_pyeclib_tests.sh &&
                 liberasurecode/distro/run_swift_layer.sh && python3 liberasurecode/distro/gen_c9_tables.py ;;
    tables)      python3 docs/gen_tables.py ;;
    *) echo "unknown step $s" >&2; exit 2 ;;
  esac || log "step $s FAILED"
done
log "done"

# Toolchain / emulator locations. Source this file; every script in scripts/ does.
# Override any variable from the environment before sourcing.
: "${QEMU_PREFIX:=/opt/qemu}"
: "${QEMU_BUILD:=/home/user/env/qemu-11.1.3/build}"
export Q_RV="$QEMU_PREFIX/bin/qemu-riscv64"
export Q_A64="$QEMU_PREFIX/bin/qemu-aarch64"
export Q_X86="$QEMU_PREFIX/bin/qemu-x86_64"
export PL_INSN="$QEMU_BUILD/tests/tcg/plugins/libinsn.so"
export PL_HOTBLOCKS="$QEMU_BUILD/contrib/plugins/libhotblocks.so"
: "${REPO:=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
export REPO
export PL_RVVCLASS="$REPO/build/plugins/libinstruction_classes.so"
# riscv64 compilers (Ubuntu 24.04 packages)
: "${CLANG:=clang-18}"
export RV_CLANG="$CLANG --target=riscv64-linux-gnu --gcc-toolchain=/usr -fuse-ld=lld-18 -static"
export RV_GCC="riscv64-linux-gnu-gcc-14 -static"
export RV_AR="riscv64-linux-gnu-ar"
export A64_GCC="aarch64-linux-gnu-gcc-14 -static"
export A64_AR="aarch64-linux-gnu-ar"
export X86_GCC="gcc -static"
# -march strings; for processors without Zba, Zbb and Zbs set RV_MARCH_BASE=rv64gc RV_MARCH_V=rv64gcv
export RV_MARCH_BASE="${RV_MARCH_BASE:-rv64gc_zba_zbb_zbs}"
export RV_MARCH_V="${RV_MARCH_V:-rv64gcv_zba_zbb_zbs}"
rv_cpu() { echo "rv64,v=true,vlen=${1:-256},elen=64,zba=true,zbb=true,zbs=true"; }
export RV_CPU_NOV="rv64,v=false,zba=true,zbb=true,zbs=true"
# count <qemu> <cpu> cmd... -> prints total dynamic instruction count
icount() { local q=$1 cpu=$2; shift 2; local t; t=$(mktemp); "$q" -cpu "$cpu" -plugin "$PL_INSN" -d plugin -D "$t" "$@" >/dev/null 2>&1; grep -oE 'total insns: *[0-9]+' "$t" | grep -oE '[0-9]+$'; rm -f "$t"; }

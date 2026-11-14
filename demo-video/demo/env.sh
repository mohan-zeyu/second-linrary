# Helpers used in the recorded terminal sessions of the demo video. Source this file.
#   rv <vlen> cmd...     run a riscv64 binary under QEMU user mode on a CPU with V at the given VLEN
#   norv cmd...          the same on a riscv64 CPU without the V extension
#   insn <vlen> cmd...   total dynamic instruction count of one run (QEMU TCG plugin libinsn)
#   perbyte <vlen> <bytes> <N> cmd...   (insn(cmd N) - insn(cmd 1)) / (N-1) / bytes : cost of one repetition
QEMU=${QEMU:-/opt/qemu/bin/qemu-riscv64}
LIBINSN=${LIBINSN:-/home/user/env/qemu-11.1.3/build/tests/tcg/plugins/libinsn.so}
EXT=zba=true,zbb=true,zbs=true
rv()   { local v=$1; shift; "$QEMU" -cpu rv64,v=true,vlen=$v,elen=64,$EXT "$@"; }
norv() { "$QEMU" -cpu rv64,v=false,$EXT "$@"; }
_cpu() { [ "$1" = nov ] && echo "rv64,v=false,$EXT" || echo "rv64,v=true,vlen=$1,elen=64,$EXT"; }
insn() { local v=$1 t; shift; t=$(mktemp); "$QEMU" -cpu "$(_cpu $v)" -plugin "$LIBINSN" -d plugin -D "$t" "$@" >/dev/null
         grep -oE 'total insns: *[0-9]+' "$t" | grep -oE '[0-9]+$'; rm -f "$t"; }
perbyte() { local v=$1 bytes=$2 n=$3; shift 3; local a b; a=$(insn $v "$@" 1); b=$(insn $v "$@" $n)
            awk -v a=$a -v b=$b -v n=$n -v by=$bytes 'BEGIN{printf "%.3f\n", (b-a)/(n-1)/by}'; }
# lec <build> <vlen|nov> args...   run liberasurecode's lec_interop from the shared Swift stack build/lec/<build>
lec() { local b=build/lec/$1 v=$2; shift 2
        "$QEMU" -cpu "$(_cpu $v)" -L /usr/riscv64-linux-gnu -E LD_LIBRARY_PATH=$b/lib $b/bin/lec_interop "$@"; }
commas() { sed -E ':a;s/([0-9])([0-9]{3})($|[^0-9])/\1,\2\3/;ta'; }

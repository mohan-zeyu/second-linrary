# C9 shared definitions for run_distro_swift.sh and run_swift_layer.sh. Source it.
#
# The situations, how the distribution's Python is started under qemu-riscv64, and the check that a file in
# the sysroot is bit-identical to the content of its verified .deb.
. "$(dirname "${BASH_SOURCE[0]}")/../../scripts/env.sh"
SYSROOT=${DISTRO_SYSROOT:-/home/user/env/distro/plucky-riscv64}
DEBS=${DISTRO_DEBS:-$(dirname "$SYSROOT")/debs-plucky-riscv64}
HERE=$REPO/liberasurecode/distro
OURS=$REPO/build/distro/dropin-rv64gc      # holds ONLY libgf_complete.so.1 (rv64gc hooks, V in src/rvv only)
OURSO1=$REPO/build/distro/dropin-debO1     # holds ONLY the same library at the Ubuntu package's -O1
OURSZB=$REPO/build/distro/dropin-zb        # holds ONLY the C7 library of build/lec/rv-rvv-gcc
DROPINS="$OURS $OURSO1 $OURSZB"
RES=$REPO/results
PYC=$REPO/build/distro/pycache             # bytecode cache OUTSIDE the sysroot: the packages stay untouched
JOBS=${JOBS:-$(nproc)}
MA=riscv64-linux-gnu

[ -x "$SYSROOT/usr/bin/python3.13" ] || { echo "no sysroot: run liberasurecode/distro/fetch_sysroot.sh first" >&2; exit 1; }
{ [ -f "$OURS/libgf_complete.so.1" ] && [ -f "$OURSO1/libgf_complete.so.1" ]; } || "$HERE/build_dropin.sh" || exit 1
mkdir -p "$PYC" "$REPO/build/logs"

# name | libgf_complete | cpu | LD_LIBRARY_PATH directory | extra guest environment
SITS="ubuntu-nov|ubuntu|nov|-|-
ubuntu-v256|ubuntu|256|-|-
rvv-v128|rvv-rv64gc|128|$OURS|-
rvv-v256|rvv-rv64gc|256|$OURS|-
rvv-v512|rvv-rv64gc|512|$OURS|-
rvv-v1024|rvv-rv64gc|1024|$OURS|-
rvv-nov|rvv-rv64gc|nov|$OURS|-
rvv-nov-nozb|rvv-rv64gc|nov-nozb|$OURS|-
rvv-v256-disabled|rvv-rv64gc|256|$OURS|GF_COMPLETE_DISABLE_RVV=1
rvvO1-v256|rvv-debO1|256|$OURSO1|-
rvvO1-nov|rvv-debO1|nov|$OURSO1|-"
[ -f "$OURSZB/libgf_complete.so.1" ] && SITS="$SITS
rvvzb-v256|rvv-zb|256|$OURSZB|-"
export C9_SITS="$SITS"

# Host ASLR off for the emulator (if the container allows it): makes guest addresses, hence counts, repeatable
ASLR=""; setarch "$(uname -m)" -R true 2>/dev/null && ASLR="setarch $(uname -m) -R"

cpu_of() {
  case $1 in
    nov) echo "$RV_CPU_NOV" ;;
    nov-nozb) echo "rv64,v=false,zba=false,zbb=false,zbs=false" ;;
    *) rv_cpu "$1" ;;
  esac
}

# qpy <script> <cpu-key> <libdir|-> <env|-> <plugin logfile|-> args...   run a script in the distribution's Python
qpy() {
  local script=$1 cpu=$2 lib=$3 env=$4 plog=$5; shift 5
  local a=(-cpu "$(cpu_of "$cpu")" -L "$SYSROOT" -E PYTHONHASHSEED=0 -E "PYTHONPYCACHEPREFIX=$PYC")
  [ "$lib" = - ] || a+=(-E "LD_LIBRARY_PATH=$lib")
  [ "$env" = - ] || a+=(-E "$env")
  [ "$plog" = - ] || a+=(-plugin "$PL_INSN" -d plugin -D "$plog")
  $ASLR "$Q_RV" "${a[@]}" "$SYSROOT/usr/bin/python3.13" "$HERE/$script" "$@"
}

# check_file <package> <path inside the package> <csv to append to> <log>: sysroot file == content of the .deb
integrity_rc=0
check_file() {
  local pkg=$1 path=$2 csv=$3 log=$4 deb ver want got
  deb=$DEBS/$(awk -F, -v p="$pkg" '$1==p{print $5}' "$SYSROOT/MANIFEST.csv")
  ver=$(awk -F, -v p="$pkg" '$1==p{print $2}' "$SYSROOT/MANIFEST.csv")
  want=$(dpkg-deb --fsys-tarfile "$deb" | tar -xO "./$path" | sha256sum | cut -d' ' -f1)
  got=$(sha256sum "$SYSROOT/$path" | cut -d' ' -f1)
  if [ "$want" = "$got" ]; then echo "integrity OK   $pkg $path $got" >> "$log"
  else echo "integrity FAIL $pkg $path: sysroot $got, deb $want" | tee -a "$log" >&2; integrity_rc=1; fi
  echo "file,$pkg,$ver,$got,$path" >> "$csv"
}

# count_one <script> <rawfile> <logdir> <situation> <cpu> <dir> <env> count-args...   one instrumented run
count_one() {
  local script=$1 rawf=$2 logd=$3 name=$4 cpu=$5 dir=$6 env=$7; shift 7
  local tag out; tag="$name.$(echo "$*" | tr ' ' '.')"
  out=$(qpy "$script" "$cpu" "$dir" "$env" "$logd/plugin.$tag.log" count "$@" 2>&1 | grep '^COUNT ')
  echo "$name $* $(grep -oE 'total insns: *[0-9]+' "$logd/plugin.$tag.log" | grep -oE '[0-9]+$') ${out:-COUNT missing}" >> "$rawf"
}

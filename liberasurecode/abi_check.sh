#!/usr/bin/env bash
# C7 ABI evidence: the patched shared libraries must be drop-in replacements for the distro ones that
# liberasurecode dlopen()s. Compares the SONAME, DT_NEEDED and exported dynamic symbols of each library of
# build/lec/<new> against build/lec/<ref> (default: rv-rvv-gcc vs the pristine upstream up-rv-scalar-gcc).
# A removed symbol is an ABI break; added symbols are allowed (the RVV twins of the exported NEON init
# functions). Writes results/swift_abi.csv (one row per library and symbol difference).
#   liberasurecode/abi_check.sh [new] [ref]
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
NEW=${1:-rv-rvv-gcc} REF=${2:-up-rv-scalar-gcc}
NM=riscv64-linux-gnu-nm; RE=riscv64-linux-gnu-readelf
case $NEW in x86-*) NM=nm; RE=readelf ;; esac
OUT=$REPO/results/swift_abi.csv
syms() { $NM -D --defined-only "$1" | awk '{print $2" "$3}' | sort; }
dyn() { { $RE -d "$1" | grep -E "$2" || true; } | sed -E 's/.*\[(.*)\].*/\1/' | sort | tr '\n' ' ' | sed 's/ $//'; }
echo "library,new_build,ref_build,soname_new,soname_ref,needed_new,needed_ref,symbols_new,symbols_ref,removed,added,status,detail" > "$OUT"
rc=0
for lib in libgf_complete.so.1 libJerasure.so.2 liberasurecode.so.1 libXorcode.so.1 liberasurecode_rs_vand.so.1 libnullcode.so.1; do
  a=$REPO/build/lec/$NEW/lib/$lib b=$REPO/build/lec/$REF/lib/$lib
  rem=$(comm -23 <(syms "$b") <(syms "$a") | awk '{print $2}' | tr '\n' ' ' | sed 's/ $//')
  add=$(comm -13 <(syms "$b") <(syms "$a") | awk '{print $2}' | tr '\n' ' ' | sed 's/ $//')
  sn_a=$(dyn "$a" SONAME) sn_b=$(dyn "$b" SONAME) nd_a=$(dyn "$a" NEEDED) nd_b=$(dyn "$b" NEEDED)
  st=PASS; [ -n "$rem" ] && st=FAIL; [ "$sn_a" != "$sn_b" ] && st=FAIL; [ "$nd_a" != "$nd_b" ] && st=FAIL
  [ $st = PASS ] || rc=1
  echo "$lib,$NEW,$REF,$sn_a,$sn_b,\"$nd_a\",\"$nd_b\",$(syms "$a" | wc -l),$(syms "$b" | wc -l),$(echo $rem | wc -w),$(echo $add | wc -w),$st,\"removed: ${rem:-none}; added: ${add:-none}\"" >> "$OUT"
done
cut -d, -f1,8-12 "$OUT"
exit $rc

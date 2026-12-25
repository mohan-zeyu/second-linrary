#!/usr/bin/env bash
# C5 (ISA-L oracle) and C6 (liberasurecode GF(2^16) oracle).
# Builds the oracle programs from upstream/isa-l and upstream/liberasurecode sources (direct compile,
# no upstream build scripts) against this repo's RVV and scalar builds, runs them under QEMU.
#   tests/run_oracles.sh      -> results/c5_isal_oracle.csv, results/c6_rsvand16_oracle.csv
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
U=$REPO/upstream; R=$REPO/results; O=$REPO/build/oracles; mkdir -p "$O" "$R/logs"
I=$U/isa-l
ISAL_C="$I/erasure_code/ec_base.c $I/erasure_code/riscv64/ec_riscv64_dispatcher.c $I/erasure_code/riscv64/ec_riscv64_highlevel_func.c"
ISAL_S="$I/erasure_code/riscv64/ec_multibinary_riscv64.S $(ls $I/erasure_code/riscv64/gf_*_rvv.S)"
ISAL_DEFS="-DHAVE_RVV=1 -DHAVE_ASM_HWPROBE_H=1 -I$I/include -I$I/erasure_code"
for b in rv-rvv-gcc rv-scalar-gcc; do
  L=$REPO/build/$b
  INC="-I$REPO/jerasure/include -I$REPO/gf-complete/include"
  # ISA-L (its own RVV assembly needs V in -march; it dispatches at run time via hwprobe)
  objs=""
  for f in $ISAL_C; do o=$O/isal_$(basename ${f%.c}).o; $RV_GCC -O2 -march=$RV_MARCH_V $ISAL_DEFS -c $f -o $o || exit 1; objs="$objs $o"; done
  for f in $ISAL_S; do o=$O/isal_$(basename ${f%.S}).o; $RV_GCC -O2 -march=$RV_MARCH_V -D__ASSEMBLY__ $ISAL_DEFS -c $f -o $o || exit 1; objs="$objs $o"; done
  $RV_GCC -O2 -march=$RV_MARCH_BASE $INC -I$I/include -I$REPO/tests "$REPO/tests/isal_oracle.c" "$REPO/tests/common.c" $objs $L/lib/libJerasure.a $L/lib/libgf_complete.a -o $O/isal_oracle.$b || exit 1
  $RV_GCC -O2 -march=$RV_MARCH_BASE $INC -I$U/liberasurecode/include/rs_vand -I$REPO/tests "$REPO/tests/rsvand16_oracle.c" "$REPO/tests/common.c" \
     $U/liberasurecode/src/builtin/rs_vand/rs_galois.c $L/lib/libJerasure.a $L/lib/libgf_complete.a -o $O/rsvand16_oracle.$b || exit 1
done
c5=$R/c5_isal_oracle.csv; c6=$R/c6_rsvand16_oracle.csv
echo "build,cpu,check,k,m,chunk,bytes_compared,mismatches" > $c5
echo "build,cpu,check,cases,elements_compared,mismatches" > $c6
for cfg in "rv-rvv-gcc 128" "rv-rvv-gcc 256" "rv-rvv-gcc 512" "rv-scalar-gcc 256" "rv-scalar-gcc nov"; do
  set -- $cfg; b=$1; [ "$2" = nov ] && cpu=$RV_CPU_NOV || cpu=$(rv_cpu $2)
  tag="$b,$( [ "$2" = nov ] && echo no-V || echo vlen=$2 )"
  $Q_RV -cpu $cpu $O/isal_oracle.$b 2> $R/logs/c5_${b}_$2.err | tail -n +2 | sed "s/^/$tag,/" >> $c5
  $Q_RV -cpu $cpu $O/rsvand16_oracle.$b 2> $R/logs/c6_${b}_$2.err | tail -n +2 | sed "s/^/$tag,/" >> $c6
done
# Evidence that ISA-L executed its own RVV code: instruction classes of the oracle run with gf-complete's RVV
# switched off, so that every vrgather counted is ISA-L's (needs plugins/build.sh; skipped without the plugin).
if [ -e "$PL_RVVCLASS" ]; then
  cls=$R/c5_isal_rvvclass.csv
  echo "cpu,gf_complete_rvv,total,scalar,vsetvl,vload,vstore,vgather,valu" > $cls
  for v in 128 256 512 nov; do
    [ $v = nov ] && cpu=$RV_CPU_NOV || cpu=$(rv_cpu $v)
    t=$(mktemp); $Q_RV -E GF_COMPLETE_DISABLE_RVV=1 -cpu $cpu -plugin $PL_RVVCLASS -d plugin -D $t $O/isal_oracle.rv-rvv-gcc >/dev/null 2>&1
    echo "$( [ $v = nov ] && echo no-V || echo vlen=$v ),disabled,$(sed -E 's/[a-z]+=//g; s/ +/,/g' $t)" >> $cls; rm -f $t
  done
fi
awk -F, 'NR>1{n++; b+=$8; s+=$7} END{printf "C5: %d rows, %.3e bytes compared, %d mismatches\n", n, s, b}' $c5
awk -F, 'NR>1{n++; b+=$6; s+=$5} END{printf "C6: %d rows, %.3e elements compared, %d mismatches\n", n, s, b}' $c6

#!/usr/bin/env bash
# Correctness matrix (PLAN.md section 7).  Every item writes a CSV under results/ and logs under results/logs/.
#
#   tests/run_correctness.sh [c1] [c1x] [c2] [c3] [c4] [c8] [c10] [c11] [c12]      (default: all of them)
#
#   C1  tests/gf_region_check (full): every region method vs a GF_MULT_SHIFT oracle, guard bytes,
#       for w = 4/8/16/32, RVV builds (clang 18, GCC 14) at VLEN 128/256/512/1024, the RVV build with
#       GF_COMPLETE_DISABLE_RVV=1, and the scalar builds; output hashes must agree across all of them.
#   C1x PLAN.md section 7 multiplier coverage for w=16/32 (all 65,536 / 65,536 random multipliers), same configurations.
#   C2  gf-complete's own suite: every "gf_unit ..." line that gf_methods <w> -A -U generates
#       (= upstream "make check"), w = 4..128, RVV builds at VLEN 128/256/512, scalar build.
#   C3  jerasure Examples: stdout of the RVV build at VLEN 128/256/512 must be byte-identical to the
#       scalar build (they print the data/coding/decoded bytes), plus reed_sol_test_gf / test_galois.
#   C4  jerasure encoder/decoder file round trip for the Ceph techniques; sha256 of the restored file.
#   C8  robustness: UBSan (trap) RVV build, RVV binary on a CPU without V (dispatch must fall back), a simulated CPU with the draft
#       V 0.7.1 (tests/v071_check), every function that can be the first call of a process (tests/first_call), VLEN 1024 (in C1).
#   C10 tests/jerasure_check: every region function of jerasure against upstream's jerasure on scalar code: random shapes, matrices,
#       alignments and erasures, guard bytes and inaccessible pages.  Also with agnostic elements set to ones and with vl below VLMAX
#       where the standard allows it, on a CPU without V, with RVV disabled, on x86-64 SSE and AArch64 NEON.
#   C11 tests/jerasure_threads: four threads whose first calls coincide, in fresh processes, and under ThreadSanitizer on x86-64.
#       The second round is the control: it must fail.   (C5-C7, C9: tests/run_oracles.sh, liberasurecode/)
#   C12 gf-complete/test/gf_regions_test: the functions of gf-complete for many regions called directly, with arguments that jerasure never passes.
# Uses JOBS parallel QEMU processes (default 2).
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
R=$REPO/results; L=$R/logs; mkdir -p "$L"
JOBS=${JOBS:-2}
what=${*:-c1 c1x c2 c3 c4 c8 c10 c11 c12}
B=$REPO/build

par() { xargs -d '\n' -P "$JOBS" -I{} bash -c '{}'; }
export -f rv_cpu 2>/dev/null || true

# ---------------------------------------------------------------- C1
c1() {
  local jobs=$L/c1.jobs; : > "$jobs"
  for b in rv-rvv-clang rv-rvv-gcc; do for v in 128 256 512 1024; do for w in 4 8 16 32; do
    echo "$Q_RV -cpu $(rv_cpu $v) $B/$b/bin/gf_region_check $w full > $L/c1_${b}_v${v}_w${w}_on.csv 2> $L/c1_${b}_v${v}_w${w}_on.err; echo \$? > $L/c1_${b}_v${v}_w${w}_on.rc" >> "$jobs"
  done; done; done
  for w in 4 8 16 32; do
    echo "GF_COMPLETE_DISABLE_RVV=1 $Q_RV -cpu $(rv_cpu 256) $B/rv-rvv-gcc/bin/gf_region_check $w full > $L/c1_rv-rvv-gcc_v256_w${w}_off.csv 2> $L/c1_rv-rvv-gcc_v256_w${w}_off.err; echo \$? > $L/c1_rv-rvv-gcc_v256_w${w}_off.rc" >> "$jobs"
    for b in rv-scalar-gcc rv-scalar-clang; do
      echo "$Q_RV -cpu $RV_CPU_NOV $B/$b/bin/gf_region_check $w full > $L/c1_${b}_v0_w${w}_on.csv 2> $L/c1_${b}_v0_w${w}_on.err; echo \$? > $L/c1_${b}_v0_w${w}_on.rc" >> "$jobs"
    done
  done
  par < "$jobs"
  { echo "build,vlen,rvv_env,rc,w,method,multipliers,cases,bytes_compared,mismatches,hash"
    for f in "$L"/c1_*.csv; do
      local base=${f##*/}; base=${base#c1_}; base=${base%.csv}
      local b=${base%%_v*} rest=${base#*_v}; local v=${rest%%_*} env=${rest##*_}
      local rc; rc=$(cat "${f%.csv}.rc")
      tail -n +2 "$f" | awk -F, -v b="$b" -v v="$v" -v e="$env" -v rc="$rc" 'BEGIN{OFS=","} {print b,(v==0?"-":v),(e=="off"?"GF_COMPLETE_DISABLE_RVV=1":"default"),rc,$1,$2,$4,$5,$6,$7,$8}'
    done; } > "$R/c1_region_check.csv"
  # dispatch table (which kernel each method installs), from the DEBUG_FUNCTIONS build
  { echo "build,vlen,rvv_env,w,method,region_fn"
    for env in default off; do for w in 4 8 16 32; do
      local pre=""; [ $env = off ] && pre="GF_COMPLETE_DISABLE_RVV=1"
      env $pre $Q_RV -cpu $(rv_cpu 256) $B/rv-rvv-gcc-dbg/bin/gf_region_check $w quick 2>/dev/null | grep -v '^#' | tail -n +2 | \
        awk -F, -v e="$([ $env = off ] && echo GF_COMPLETE_DISABLE_RVV=1 || echo default)" 'BEGIN{OFS=","} {print "rv-rvv-gcc-dbg",256,e,$1,$2,$3}'
    done; done
    for w in 4 8 16 32; do $Q_RV -cpu $RV_CPU_NOV $B/rv-rvv-gcc-dbg/bin/gf_region_check $w quick 2>/dev/null | grep -v '^#' | tail -n +2 | \
        awk -F, 'BEGIN{OFS=","} {print "rv-rvv-gcc-dbg","no-V-cpu","default",$1,$2,$3}'; done
  } > "$R/c1_dispatch.csv"
  python3 - "$R/c1_region_check.csv" <<'EOF'
import csv, sys, collections
rows = list(csv.DictReader(open(sys.argv[1])))
bad = [r for r in rows if r["mismatches"] != "0" or r["rc"] != "0"]
h = collections.defaultdict(set)
for r in rows: h[(r["w"], r["method"])].add(r["hash"])
diverge = {k: v for k, v in h.items() if len(v) != 1}
tot = sum(float(r["bytes_compared"]) for r in rows)
print(f"C1: {len(rows)} rows, {len(bad)} with mismatches/rc!=0, {len(diverge)} (w,method) with diverging hashes, {tot:.3e} bytes compared")
for k, v in diverge.items(): print("  DIVERGING", k, v)
EOF
}

# ---------------------------------------------------------------- C1x
# PLAN.md section 7 multiplier coverage for the wide fields (DEFAULT method): w=16 all 65,536 multipliers at one
# length + 4,096 random at every length/offset; w=32 65,536 random multipliers at one length.
c1x() {
  local jobs=$L/c1x.jobs; : > "$jobs"
  local cfgs="rv-rvv-gcc:128:on rv-rvv-gcc:256:on rv-rvv-gcc:512:on rv-rvv-gcc:1024:on rv-rvv-clang:128:on rv-rvv-clang:256:on
              rv-rvv-clang:512:on rv-rvv-clang:1024:on rv-rvv-gcc:256:off rv-scalar-gcc:0:on"
  for c in $cfgs; do
    IFS=: read -r b v env <<< "$c"
    local cpu pre=""; [ "$v" = 0 ] && cpu=$RV_CPU_NOV || cpu=$(rv_cpu $v); [ "$env" = off ] && pre="GF_COMPLETE_DISABLE_RVV=1"
    for w in 16 32; do
      local t=$L/c1x_${b}_v${v}_w${w}_${env}
      echo "$pre $Q_RV -cpu $cpu $B/$b/bin/gf_region_check $w exhaustive > $t.csv 2> $t.err; echo \$? > $t.rc" >> "$jobs"
    done
  done
  par < "$jobs"
  { echo "build,vlen,rvv_env,rc,w,method,multipliers,cases,bytes_compared,mismatches,hash"
    for f in "$L"/c1x_*.csv; do
      local base=${f##*/}; base=${base#c1x_}; base=${base%.csv}
      local b=${base%%_v*} rest=${base#*_v}; local v=${rest%%_*} env=${rest##*_}
      tail -n +2 "$f" | awk -F, -v b="$b" -v v="$v" -v e="$env" -v rc="$(cat "${f%.csv}.rc")" 'BEGIN{OFS=","} {print b,(v==0?"-":v),(e=="off"?"GF_COMPLETE_DISABLE_RVV=1":"default"),rc,$1,$2,$4,$5,$6,$7,$8}'
    done; } > "$R/c1x_exhaustive.csv"
  python3 - "$R/c1x_exhaustive.csv" <<'PY'
import csv, sys, collections
rows = list(csv.DictReader(open(sys.argv[1])))
h = collections.defaultdict(set)
for r in rows: h[(r["w"], r["method"])].add(r["hash"])
bad = [r for r in rows if r["mismatches"] != "0" or r["rc"] != "0"]
print(f"C1x: {len(rows)} rows, {len(bad)} failing, {sum(len(v) > 1 for v in h.values())} diverging hashes, "
      f"{sum(float(r['bytes_compared']) for r in rows):.3e} bytes compared")
PY
}

# ---------------------------------------------------------------- C2
c2() {
  local jobs=$L/c2.jobs; : > "$jobs"
  for cfg in "rv-rvv-gcc 128" "rv-rvv-gcc 256" "rv-rvv-gcc 512" "rv-rvv-clang 256" "rv-scalar-gcc 0"; do
    set -- $cfg; local b=$1 v=$2 cpu
    [ "$v" = 0 ] && cpu=$RV_CPU_NOV || cpu=$(rv_cpu $v)
    for w in 4 8 16 32 64 128; do
      $Q_RV -cpu "$cpu" $B/$b/bin/gf_methods $w -A -U | while read -r line; do
        local args=${line#../test/gf_unit }
        local tag; tag=$(echo "$b v$v $args" | tr -c 'A-Za-z0-9\n' '_')
        echo "$Q_RV -cpu $cpu $B/$b/bin/gf_unit $args > $L/c2_$tag.out 2>&1; echo \"$b,$v,$w,$args,\$?,\$(grep -vc '^Args:\|^size (bytes)' $L/c2_$tag.out)\" > $L/c2_$tag.row" >> "$jobs"
      done
    done
  done
  par < "$jobs"
  { echo "build,vlen,w,gf_unit_args,rc,unexpected_output_lines"; cat "$L"/c2_*.row | sort; } > "$R/c2_gf_unit.csv"
  awk -F, 'NR>1{n++; if($5!=0||$6!=0)b++} END{printf "C2: %d gf_unit runs, %d failing\n", n, b}' "$R/c2_gf_unit.csv"
}

# ---------------------------------------------------------------- C3
c3() {
  local ex=(
    "jerasure_01 3 15 8" "jerasure_02 3 15 8" "jerasure_03 4 8" "jerasure_04 4 8"
    "jerasure_05 3 2 8 8 1" "jerasure_05 7 3 16 64 2" "jerasure_05 4 2 32 64 3"
    "jerasure_06 3 2 8 8 1" "jerasure_06 7 3 8 32 2" "jerasure_07 7 3 8 1" "jerasure_08 6 8 1"
    "reed_sol_01 7 7 8 1" "reed_sol_01 6 4 16 2" "reed_sol_01 6 4 32 3" "reed_sol_02 6 4 8"
    "reed_sol_03 7 8 1" "reed_sol_03 7 16 2" "reed_sol_04 8 1" "reed_sol_04 16 2" "reed_sol_04 32 3"
    "cauchy_01 255 8" "cauchy_02 7 3 8 1" "cauchy_03 7 3 8 1" "cauchy_04 7 3 8 1" "liberation_01 7 7 1"
    "reed_sol_test_gf 4 2 8 1 -" "reed_sol_test_gf 7 3 8 2 -" "reed_sol_test_gf 10 4 16 3 -" "reed_sol_test_gf 6 3 32 4 -"
    "reed_sol_test_gf 8 3 8 5 -m SPLIT 8 4 -" "reed_sol_test_gf 8 3 16 6 -m SPLIT 16 4 -" "reed_sol_test_gf 8 3 32 7 -m SPLIT 32 4 -")
  echo "example,args,build,vlen,rc,stdout_sha256,identical_to_scalar,success_line" > "$R/c3_examples.csv"
  for e in "${ex[@]}"; do
    local prog=${e%% *} args=${e#* }
    # both sides hashed the same way (raw bytes through a pipe; no $(...) newline stripping)
    local ref; ref=$($Q_RV -cpu $RV_CPU_NOV $B/rv-scalar-gcc/bin/$prog $args 2>&1 | sha256sum | cut -c1-16)
    echo "$prog,$args,rv-scalar-gcc,-,0,$ref,reference," >> "$R/c3_examples.csv"
    for cfg in "rv-rvv-gcc 128" "rv-rvv-gcc 256" "rv-rvv-gcc 512" "rv-rvv-clang 256" "rv-rvv-clang 1024"; do
      set -- $cfg
      local out rc h succ
      local tmp; tmp=$(mktemp)
      $Q_RV -cpu $(rv_cpu $2) $B/$1/bin/$prog $args > "$tmp" 2>&1; rc=$?
      h=$(sha256sum < "$tmp" | cut -c1-16)
      succ=$(grep -ci 'success' "$tmp" || true); rm -f "$tmp"
      echo "$prog,$args,$1,$2,$rc,$h,$([ "$h" = "$ref" ] && echo yes || echo NO),$succ" >> "$R/c3_examples.csv"
    done
  done
  awk -F, 'NR>1 && $3!="rv-scalar-gcc"{n++; if($7!="yes"||$5!=0)b++} END{printf "C3: %d example runs vs scalar reference, %d differing\n", n, b}' "$R/c3_examples.csv"
}

# ---------------------------------------------------------------- C4
c4() {
  local T; T=$(mktemp -d)
  head -c 3000017 /dev/urandom > "$T/input.bin"   # odd size: exercises padding
  local orig; orig=$(sha256sum < "$T/input.bin" | cut -c1-64)
  echo "build,vlen,technique,k,m,w,packetsize,erased,restored_sha256_matches" > "$R/c4_roundtrip.csv"
  # technique k m w packetsize   (encoder: inputfile k m coding_technique w packetsize buffersize)
  local cases=("reed_sol_van 7 3 8 0" "reed_sol_van 4 2 16 0" "reed_sol_van 6 3 32 0" "reed_sol_r6_op 6 2 8 0"
               "cauchy_orig 7 3 8 2048" "cauchy_good 7 3 8 2048" "cauchy_good 4 2 8 8"
               "liberation 7 2 7 2048" "blaum_roth 6 2 6 2048" "liber8tion 6 2 8 2048")
  for cfg in "rv-scalar-gcc 0" "rv-rvv-gcc 128" "rv-rvv-gcc 256" "rv-rvv-clang 512"; do
    set -- $cfg; local b=$1 v=$2 cpu
    [ "$v" = 0 ] && cpu=$RV_CPU_NOV || cpu=$(rv_cpu $v)
    for c in "${cases[@]}"; do
      set -- $c; local tech=$1 k=$2 m=$3 w=$4 ps=$5
      local D; D=$(mktemp -d); cp "$T/input.bin" "$D/"
      ( cd "$D" && $Q_RV -cpu "$cpu" $B/$b/bin/encoder input.bin $k $m $tech $w $ps 65536 > enc.log 2>&1 )
      # erase m fragments: the first data fragments (data reconstruction) ...
      local erased=""
      for i in $(seq 1 $m); do rm -f "$D"/Coding/input_k$i.bin; erased="$erased k$i"; done
      ( cd "$D" && $Q_RV -cpu "$cpu" $B/$b/bin/decoder input.bin > dec.log 2>&1 )
      local got; got=$(sha256sum < "$D/Coding/input_decoded.bin" 2>/dev/null | cut -c1-64)
      echo "$b,${v/#0/-},$tech,$k,$m,$w,$ps,${erased# },$([ "$got" = "$orig" ] && echo yes || echo NO)" >> "$R/c4_roundtrip.csv"
      # ... and a mixed data+coding erasure
      ( cd "$D" && rm -rf Coding && $Q_RV -cpu "$cpu" $B/$b/bin/encoder input.bin $k $m $tech $w $ps 65536 > enc2.log 2>&1 \
          && rm -f Coding/input_k1.bin Coding/input_m1.bin && $Q_RV -cpu "$cpu" $B/$b/bin/decoder input.bin > dec2.log 2>&1 )
      got=$(sha256sum < "$D/Coding/input_decoded.bin" 2>/dev/null | cut -c1-64)
      echo "$b,${v/#0/-},$tech,$k,$m,$w,$ps,k1 m1,$([ "$got" = "$orig" ] && echo yes || echo NO)" >> "$R/c4_roundtrip.csv"
      rm -rf "$D"
    done
  done
  rm -rf "$T"
  awk -F, 'NR>1{n++; if($9!="yes")b++} END{printf "C4: %d round trips, %d failing\n", n, b}' "$R/c4_roundtrip.csv"
}

# ---------------------------------------------------------------- C8
c8() {
  echo "check,build,cpu,result,detail" > "$R/c8_robustness.csv"
  for w in 4 8 16 32; do
    local out rc
    out=$($Q_RV -cpu $(rv_cpu 256) $B/rv-rvv-gcc-ubsan/bin/gf_region_check $w quick 2>&1); rc=$?
    echo "ubsan-trap gf_region_check w=$w,rv-rvv-gcc-ubsan,vlen=256,$([ $rc = 0 ] && echo pass || echo FAIL),rc=$rc" >> "$R/c8_robustness.csv"
    out=$($Q_RV -cpu $RV_CPU_NOV $B/rv-rvv-gcc/bin/gf_region_check $w quick 2>&1); rc=$?
    local flag; flag=$(printf '%s\n' "$out" | grep -o 'rvv=[0-9-]*' | head -1)
    echo "RVV binary on CPU without V w=$w,rv-rvv-gcc,v=false,$([ $rc = 0 ] && [ "$flag" = rvv=0 ] && echo pass || echo FAIL),rc=$rc $flag" >> "$R/c8_robustness.csv"
  done
  local out rc
  out=$($Q_RV -cpu $(rv_cpu 256) $B/rv-rvv-gcc-ubsan/bin/reed_sol_test_gf 7 3 8 1 - 2>&1); rc=$?
  echo "ubsan-trap reed_sol_test_gf 7 3 8,rv-rvv-gcc-ubsan,vlen=256,$([ $rc = 0 ] && echo pass || echo FAIL),rc=$rc" >> "$R/c8_robustness.csv"
  out=$($Q_RV -cpu $RV_CPU_NOV $B/rv-rvv-gcc/bin/jerasure_bench count reed_sol_van 7 3 8 65536 2 2>&1); rc=$?
  echo "RVV binary on CPU without V: jerasure encode/decode,rv-rvv-gcc,v=false,$([ $rc = 0 ] && echo pass || echo FAIL),rc=$rc $(echo $out | grep -o 'verify=[A-Z]*')" >> "$R/c8_robustness.csv"
  for b in rv-rvv-gcc rv-rvv-clang; do
    out=$($Q_RV -cpu $RV_CPU_NOV $B/$b/bin/v071_check 2>&1); rc=$?
    echo "V 0.7.1 and a kernel without riscv_hwprobe,$b,simulated,$([ $rc = 0 ] && echo pass || echo FAIL),rc=$rc $(echo "$out" | tail -1 | sed 's/^v071_check: //; s/,/;/g')" >> "$R/c8_robustness.csv"
  done
  for b in rv-rvv-gcc rv-rvv-clang rv-rvv-gcc-ubsan x86-sse a64-neon; do
    local q=""; case $b in rv-*) q="$Q_RV -cpu $(rv_cpu 256)" ;; a64-*) q=$Q_A64 ;; esac
    out=$($q $B/$b/bin/first_call 2>&1); rc=$?
    echo "every function that can be the first call of a process,$b,$([ -n "$q" ] && echo emulated || echo native),$([ $rc = 0 ] && echo pass || echo FAIL),rc=$rc $(echo "$out" | tail -1 | sed 's/^first_call: //; s/,/;/g')" >> "$R/c8_robustness.csv"
  done
  for b in rv-rvv-gcc rv-rvv-clang rv-rvv-gcc-ubsan x86-sse; do
    local q="" n=40; case $b in rv-*) q="$Q_RV -cpu $(rv_cpu 128)" n=15 ;; esac
    out=$($q $B/$b/bin/alloc_check $n 2>&1); rc=$?
    echo "every allocation fails once,$b,$([ -n "$q" ] && echo vlen=128 || echo native),$([ $rc = 0 ] && echo pass || echo FAIL),rc=$rc $(echo "$out" | tail -1 | sed 's/^alloc_check: //; s/,/;/g')" >> "$R/c8_robustness.csv"
  done
  # no vector instruction may appear in objects outside src/rvv (loadable on non-V cores)
  local bad=""
  for o in $B/rv-rvv-gcc/obj/gf/*.o $B/rv-rvv-gcc/obj/jer/*.o; do
    case $o in */gf_rvv.o|*_rvv.o) continue ;; esac
    # count, not grep -q: with pipefail an early grep exit SIGPIPEs objdump and reads as "no match"
    [ "$(riscv64-linux-gnu-objdump -d "$o" | grep -cP '\tv[a-z0-9.]+\t')" -gt 0 ] && bad="$bad ${o##*/}"
  done
  local ctl=0; for o in $B/rv-rvv-gcc/obj/gf/*_rvv.o; do ctl=$((ctl + $(riscv64-linux-gnu-objdump -d "$o" | grep -cP '\tv[a-z0-9.]+\t'))); done
  echo "no V instructions outside src/rvv objects,rv-rvv-gcc,objdump,$([ -z "$bad" ] && [ $ctl -gt 0 ] && echo pass || echo FAIL),${bad:-none} (positive control: $ctl V instructions in src/rvv objects)" >> "$R/c8_robustness.csv"
  awk -F, 'NR>1{n++; if($4!="pass")b++} END{printf "C8: %d checks, %d failing\n", n, b}' "$R/c8_robustness.csv"
}

# ---------------------------------------------------------------- C10, C12
# random_cases <program> <cases> <csv>: the program in every build and situation, each time with another seed
random_cases() {
  local program=$1 n=$2 csv=$3 jobs=$L/$1.jobs D seed=1; D=$(mktemp -d); : > "$jobs"
  local ones=,rvv_ta_all_1s=true,rvv_ma_all_1s=true half=,rvv_vl_half_avl=true
  add() {
    local args="$n $seed" last="s/.* ([0-9]+) checks, ([0-9]+) failed, [^:]*: (.*)/\\1,\\2,\\3/"
    [ $program = gf_regions_test ] && args="$seed $n" last="s/.*kernels: ([a-z]+),.* ([0-9]+) comparisons, ([0-9]+) failed/\\2,\\3,\\1/"
    echo "$4 $3 $B/$1/bin/$program $args > $D/$seed.out 2>&1; echo \"$1,$2,$seed,\$?,\$(tail -1 $D/$seed.out | sed -E '$last')\" > $D/$seed.row" >> "$jobs"; seed=$((seed+1))
  }
  for b in rv-rvv-gcc rv-rvv-clang; do
    for v in 128 256 512 1024; do add $b "vlen=$v" "-cpu $(rv_cpu $v)" $Q_RV; done
    add $b "vlen=128$ones" "-cpu $(rv_cpu 128)$ones" $Q_RV; add $b "vlen=256$half" "-cpu $(rv_cpu 256)$half" $Q_RV
    add $b "vlen=512$ones$half" "-cpu $(rv_cpu 512)$ones$half" $Q_RV
    add $b "no V" "-cpu $RV_CPU_NOV" $Q_RV; add $b "vlen=256 GF_COMPLETE_DISABLE_RVV=1" "-E GF_COMPLETE_DISABLE_RVV=1 -cpu $(rv_cpu 256)" $Q_RV
  done
  add rv-rvv-gcc-ubsan "vlen=256" "-cpu $(rv_cpu 256)" $Q_RV
  add rv-scalar-gcc "no V" "-cpu $RV_CPU_NOV" $Q_RV; add x86-sse native "" ""; add x86-scalar native "" ""; add a64-neon qemu "" $Q_A64
  par < "$jobs"
  { echo "build,situation,seed,rc,comparisons,failed,one_pass_kernels"; for i in $(seq 1 $((seed-1))); do cat $D/$i.row | sed 's/,rvv_/ rvv_/g'; done; } > "$csv"
  awk -F, -v p=$program 'NR>1{n++; s+=$5; if($4!=0||$6!=0)b++; if(($1~/^rv-rvv/ && $2~/vlen/ && $2!~/DISABLE/) != ($7=="RVV"||$7=="yes"))k++}
    END{printf "%s: %d runs, %.3e comparisons, %d runs failing, %d runs with other kernels than expected\n", p, n, s, b, k}' "$csv"
  rm -rf "$D" "$jobs"
}
c10() { random_cases jerasure_check ${CASES:-1500} "$R/c10_jerasure_check.csv"; }
c12() { random_cases gf_regions_test ${CASES:-10000} "$R/c12_regions_check.csv"; }

# ---------------------------------------------------------------- C11
c11() {
  local n=${PROCESSES:-60} T b code tsan x86; T=$(mktemp -d); touch "$T/config.h"
  echo "code,build,check,processes,failing" > "$R/c11_threads.csv"
  times() { local n=$1 limit=$2 f=0 i; shift 2; for i in $(seq $n); do timeout $limit "$@" > "$T/out" 2>&1 || f=$((f+1)); done; echo "$n,$f"; }
  for b in r2-rv-rvv-gcc rv-rvv-gcc; do
    code=now; tsan="10 60"
    [ $b = r2-rv-rvv-gcc ] && { code="round 2"; tsan="2 15"; }     # hangs under ThreadSanitizer
    echo "$code,$b,\"1 thread, vlen=256\",$(times 3 60 $Q_RV -cpu $(rv_cpu 256) $B/$b/bin/jerasure_threads 1 2)" >> "$R/c11_threads.csv"
    echo "$code,$b,\"4 threads, vlen=256\",$(times $n 60 $Q_RV -cpu $(rv_cpu 256) $B/$b/bin/jerasure_threads 4 2)" >> "$R/c11_threads.csv"
    echo "$code,$b,\"4 threads, no V\",$(times $n 60 $Q_RV -cpu $RV_CPU_NOV $B/$b/bin/jerasure_threads 4 2)" >> "$R/c11_threads.csv"
    # the same sources natively on x86-64, with and without SSE, plain and with ThreadSanitizer
    local S=$REPO; [ "$code" = "round 2" ] && S=$(ls -d $B/sources/*/ | while read -r d; do [ -d "$d/gf-complete/src/rvv" ] && echo "$d"; done | head -1)
    for x86 in SSE,plain SSE,tsan scalar,plain scalar,tsan; do
      local F="-g -O2 -w -I$T -I$S/gf-complete/include -I$S/jerasure/include" simd=${x86%,*}; x86=${x86#*,}
      [ $simd = SSE ] && F="$F -msse2 -mssse3 -msse4.1 -mpclmul -DINTEL_SSE -DINTEL_SSE2 -DINTEL_SSE3 -DINTEL_SSSE3 -DINTEL_SSE4 -DINTEL_SSE4_PCLMUL"
      [ $x86 = tsan ] && F="$F -fsanitize=thread"
      gcc $F "$REPO/tests/jerasure_threads.c" "$S"/gf-complete/src/*.c \
        "$S"/jerasure/src/{cauchy,galois,jerasure,liberation,reed_sol}.c -lm -lpthread -o "$T/threads" || { echo "C11: build failed"; return; }
      if [ $x86 = plain ]; then
        echo "$code,x86-64 $simd native,1 thread,$(times 3 60 "$T/threads" 1 2)" >> "$R/c11_threads.csv"
        echo "$code,x86-64 $simd native,4 threads,$(times $((5*n)) 60 "$T/threads" 4 2)" >> "$R/c11_threads.csv"
      else
        echo "$code,x86-64 $simd ThreadSanitizer,4 threads,$(TSAN_OPTIONS=exitcode=66 times $tsan setarch -R "$T/threads" 4 2)" >> "$R/c11_threads.csv"
      fi
    done
  done
  cat "$R/c11_threads.csv"
  python3 - "$R/c11_threads.csv" <<'PY'
import csv, sys
rows = list(csv.DictReader(open(sys.argv[1])))
bad = [r for r in rows if r["code"] == "now" and r["failing"] != "0"]
control = [r for r in rows if r["code"] == "round 2" and "4 threads" in r["check"] and r["failing"] == "0"]
print(f"C11: {len(bad)} failing checks of this version; {len(control)} checks that did not catch the second round")
PY
  rm -rf "$T"
}

for x in $what; do echo "== $x"; $x; done

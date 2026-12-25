#!/usr/bin/env bash
# C7 — OpenStack Swift interface evidence: liberasurecode end-to-end on riscv64, A/B scalar vs RVV.
#
# Swift's ECStoragePolicy → pyeclib → liberasurecode.so.1 → dlopen("libJerasure.so.2") → libgf_complete.so.1.
# Everything below runs that exact shared-library chain (built by liberasurecode/build.sh) under qemu-riscv64,
# with liberasurecode and its tests UNMODIFIED. Phases:
#   build   liberasurecode/build.sh for every variant
#   suite   liberasurecode_test (upstream, all backends; the jerasure_rs_vand / jerasure_rs_cauchy cases are the
#           ones that reach gf-complete), liberasurecode_threaded_test, and the builtin-code unit tests, for every
#           (build, VLEN, RVV on/off) run; plus lec_interop check on Swift-shaped policies
#   xbuild  fragments written by one build/arch are decoded and reconstructed by another
#           (RVV <-> pristine upstream scalar, x86 SSE <-> RVV): a mixed cluster must interoperate
#   counts  dynamic instructions per data byte of liberasurecode_encode / _decode (Swift's call), RVV vs scalar
#
#   tests/run_c7_liberasurecode.sh [build] [suite] [xbuild] [counts]      (default: all four)
# Smoke test: C7_RUNS="x86-sse:native:- rv-rvv-gcc:256:on" C7_SIZES=4099 C7_SHAPES=... R=/tmp/x <phases>
# Results: results/c7_{suite,interop,xbuild,counts}.csv, results/c7_summary.txt, logs in results/logs/c7/
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
SYS=/usr/riscv64-linux-gnu
R=${C7_RESULTS:-$REPO/results}; LOG=$REPO/build/logs/swift; mkdir -p "$LOG"
JOBS=${JOBS:-4}
PHASES=${*:-build suite xbuild counts}
has() { case " $PHASES " in *" $1 "*) return 0 ;; esac; return 1; }

# run spec = build:cpu:rvv   cpu ∈ {128,256,512,1024 (V, that VLEN), nov (no V), native (x86 host)}
#                            rvv ∈ {on, off (GF_COMPLETE_DISABLE_RVV=1), -}
RUNS=${C7_RUNS:-"rv-rvv-gcc:128:on rv-rvv-gcc:256:on rv-rvv-gcc:512:on rv-rvv-gcc:1024:on rv-rvv-gcc:256:off rv-rvv-gcc:nov:-
  rv-rvv-clang:128:on rv-rvv-clang:256:on rv-rvv-clang:512:on rv-rvv-clang:1024:on rv-rvv-clang:256:off
  rv-scalar-gcc:nov:- rv-scalar-clang:nov:- up-rv-scalar-gcc:nov:- up-rv-scalar-gcc:256:-
  x86-sse:native:- x86-scalar:native:-"}
# Swift-shaped policies (backend k m w). jerasure_rs_vand defaults to w=16 in liberasurecode;
# liberasurecode_rs_vand never touches gf-complete (control).
SHAPES=${C7_SHAPES:-"jerasure_rs_vand:10:4:16 jerasure_rs_vand:4:2:16 jerasure_rs_vand:6:3:16 jerasure_rs_vand:4:2:8
  jerasure_rs_vand:8:3:8 jerasure_rs_vand:6:3:32 jerasure_rs_cauchy:10:4:4 jerasure_rs_cauchy:4:2:4
  jerasure_rs_cauchy:4:2:8 jerasure_rs_cauchy:4:8:8 liberasurecode_rs_vand:10:4:16"}
SIZES=${C7_SIZES:-"1048579 65543 4099 1"}    # ~Swift 1 MiB segment (odd), 64 KiB, 4 KiB, 1 byte (all deliberately unaligned)
SEED=20261108

# q <build> <cpu> <rvv> prog args...   (run a program of build/lec/<build> the way the run spec says)
q() {
  local b=$1 cpu=$2 rvv=$3; shift 3
  local D=$REPO/build/lec/$b prog=$1; shift
  if [ "$cpu" = native ]; then LD_LIBRARY_PATH=$D/lib "$D/bin/$prog" "$@"; return; fi
  local c; if [ "$cpu" = nov ]; then c=$RV_CPU_NOV; else c=$(rv_cpu "$cpu"); fi
  local e=(); [ "$rvv" = off ] && e=(-E GF_COMPLETE_DISABLE_RVV=1)
  "$Q_RV" -L "$SYS" -E LD_LIBRARY_PATH="$D/lib" "${e[@]}" -cpu "$c" ${QPLUGIN:-} "$D/bin/$prog" "$@"
}

if has build; then
  "$REPO/liberasurecode/build.sh" $(for r in $RUNS; do echo ${r%%:*}; done | sort -u) > "$LOG/build.log" 2>&1 \
    || { echo "C7 build failed, see $LOG/build.log" >&2; tail -20 "$LOG/build.log" >&2; exit 1; }
  grep '^built' "$LOG/build.log"
fi

one_run() {   # one (build,cpu,rvv) run: suite + interop. Writes per-run CSV fragments.
  local spec=$1 b cpu rvv; IFS=: read -r b cpu rvv <<< "$spec"
  local tag=${b}_${cpu}_${rvv//-/x}
  local out=$LOG/run_$tag      # (separate statement: words of one `local` are expanded before any assignment)
  : > "$out.suite.csv"; : > "$out.interop.csv"
  # upstream liberasurecode_test: per-case lines "N - {fn}: backend (idx=i) ... ok"; unavailable backends print
  # "Backend library not available!" before "ok"; a failing assert aborts the program (non-zero exit).
  q "$b" "$cpu" "$rvv" liberasurecode_test > "$out.lec_test.log" 2>&1; local rc=$?
  python3 - "$out.lec_test.log" "$b,$cpu,$rvv,liberasurecode_test" $rc >> "$out.suite.csv" <<'EOF'
import re, sys, collections
log, prefix, rc = sys.argv[1], sys.argv[2], int(sys.argv[3])
st = collections.defaultdict(lambda: [0, 0, 0])      # backend -> pass, not-available, unfinished
cur = None
for line in open(log, errors='replace'):
    mm = re.match(r'^(\d+) - \{[^}]*\}: (\S*) \(idx=\d+\) \.\.\. (.*)$', line.rstrip('\n'))
    if mm:
        if cur: st[cur][2] += 1
        be, rest = mm.group(2) or '(generic)', mm.group(3)
        if rest == 'ok': st[be][0] += 1; cur = None
        elif rest.startswith('Backend library not available'): st[be][1] += 1; cur = None
        else: cur = be                                 # result line comes later (stderr noise in between)
    elif line.strip() == 'ok' and cur: st[cur][0] += 1; cur = None
    elif 'not available' in line and cur: st[cur][1] += 1; cur = None
if cur: st[cur][2] += 1
for be in sorted(st):
    p, na, uf = st[be]
    print(f"{prefix},{be},{p},{na},{uf},{rc},{'PASS' if rc == 0 and uf == 0 else 'FAIL'}")
EOF
  q "$b" "$cpu" "$rvv" liberasurecode_threaded_test > "$out.threaded.log" 2>&1; rc=$?
  echo "$b,$cpu,$rvv,liberasurecode_threaded_test,(all),$(grep -c ' ok$' "$out.threaded.log"),$(grep -c 'skip' "$out.threaded.log"),0,$rc,$([ $rc = 0 ] && echo PASS || echo FAIL)" >> "$out.suite.csv"
  for t in test_xor_hd_code liberasurecode_rs_vand_test rs_galois_test; do
    q "$b" "$cpu" "$rvv" $t > "$out.$t.log" 2>&1; rc=$?
    echo "$b,$cpu,$rvv,$t,(builtin),,,,$rc,$([ $rc = 0 ] && echo PASS || echo FAIL)" >> "$out.suite.csv"
  done
  local s z line
  for s in $SHAPES; do for z in $SIZES; do
    IFS=: read -r be k m w <<< "$s"
    line=$(q "$b" "$cpu" "$rvv" lec_interop check $be $k $m $w $z $SEED 2>>"$out.interop.err"); rc=$?
    echo "check,$b,$cpu,$rvv,${line#RESULT },$([ $rc = 0 ] && [ -n "$line" ] && echo PASS || echo FAIL)" >> "$out.interop.csv"
  done; done
  echo "done $spec"
}
export -f one_run q; export REPO LOG SYS SHAPES SIZES SEED Q_RV RV_CPU_NOV; export -f rv_cpu

if has suite; then
  rm -f "$LOG"/run_*
  printf '%s\n' $RUNS | xargs -P "$JOBS" -I{} bash -c 'one_run "$@"' _ {} > "$LOG/suite_progress.log" 2>&1
  { echo "build,cpu,rvv,program,backend,pass,not_available,unfinished,exit,status"; cat "$LOG"/run_*.suite.csv; } > "$R/swift_liberasurecode_suite.csv"
  { echo "mode,build,cpu,rvv,backend,k,m,w,bytes,frag_len,frag_hash,patterns,decode_bad,recon_bad,status"; cat "$LOG"/run_*.interop.csv; } > "$R/swift_interoperability.csv"
fi

if has xbuild; then
  # writer spec -> reader spec, same object, Swift-shaped policies at the 1 MiB segment size
  PAIRS="rv-rvv-gcc:256:on>up-rv-scalar-gcc:nov:- up-rv-scalar-gcc:nov:->rv-rvv-clang:128:on
         x86-sse:native:->rv-rvv-gcc:512:on rv-rvv-gcc:1024:on>x86-scalar:native:-
         rv-rvv-clang:256:on>rv-rvv-gcc:256:off x86-scalar:native:->rv-rvv-clang:1024:on"
  echo "writer,reader,backend,k,m,w,bytes,writer_hash,reader_hash,patterns,decode_bad,recon_bad,status" > "$R/swift_cross_builds.csv"
  for p in $PAIRS; do
    wr=${p%%>*}; rd=${p##*>}
    for s in $SHAPES; do
      IFS=: read -r be k m w <<< "$s"; d=$(mktemp -d)
      IFS=: read -r b1 c1 v1 <<< "$wr"; IFS=: read -r b2 c2 v2 <<< "$rd"
      l1=$(q $b1 $c1 $v1 lec_interop write $be $k $m $w 1048579 $SEED "$d" 2>>"$LOG/xbuild.err")
      l2=$(q $b2 $c2 $v2 lec_interop read  $be $k $m $w 1048579 $SEED "$d" 2>>"$LOG/xbuild.err"); rc=$?
      IFS=, read -r _ _ _ _ _ _ h1 _ <<< "${l1#RESULT }"; IFS=, read -r _ _ _ _ _ _ h2 pt db rb <<< "${l2#RESULT }"
      st=FAIL; [ $rc = 0 ] && [ -n "$h1" ] && [ "$h1" = "$h2" ] && st=PASS
      echo "$wr,$rd,$be,$k,$m,$w,1048579,$h1,$h2,$pt,$db,$rb,$st" >> "$R/swift_cross_builds.csv"
      rm -rf "$d"
    done
  done
fi

if has counts; then
  # insns per data byte = (I(reps=4) - I(reps=1)) / 3 / bytes, libinsn plugin, 1 MiB object
  echo "build,cpu,rvv,op,backend,k,m,w,bytes,insns_per_data_byte" > "$R/swift_instructions.csv"
  CSHAPES="jerasure_rs_vand:10:4:16 jerasure_rs_vand:4:2:16 jerasure_rs_vand:4:2:8 jerasure_rs_vand:8:3:8
           jerasure_rs_vand:6:3:32 jerasure_rs_cauchy:10:4:4 jerasure_rs_cauchy:4:2:8 liberasurecode_rs_vand:10:4:16"
  CRUNS="rv-rvv-gcc:128:on rv-rvv-gcc:256:on rv-rvv-gcc:512:on rv-rvv-gcc:256:off
         rv-rvv-clang:128:on rv-rvv-clang:256:on rv-rvv-clang:512:on rv-rvv-clang:256:off up-rv-scalar-gcc:nov:-"
  cnt() { local t; t=$(mktemp); QPLUGIN="-plugin $PL_INSN -d plugin -D $t" q "$@" > /dev/null 2>&1
          grep -oE 'total insns: *[0-9]+' "$t" | grep -oE '[0-9]+$'; rm -f "$t"; }
  for r in $CRUNS; do IFS=: read -r b c v <<< "$r"
    for s in $CSHAPES; do IFS=: read -r be k m w <<< "$s"
      for op in enc dec; do
        a=$(cnt $b $c $v lec_interop $op $be $k $m $w 1048576 $SEED 1)
        z=$(cnt $b $c $v lec_interop $op $be $k $m $w 1048576 $SEED 4)
        echo "$b,$c,$v,$op,$be,$k,$m,$w,1048576,$(python3 -c "print(f'{($z-$a)/3/1048576:.4f}')")" >> "$R/swift_instructions.csv"
      done
    done
  done
fi

# summary
python3 - "$R" > "$LOG/summary.txt" <<'EOF'
import csv, sys, collections, os
R = sys.argv[1]
def rows(f):
    p = os.path.join(R, f)
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []
s, i, x, c = rows('swift_liberasurecode_suite.csv'), rows('swift_interoperability.csv'), rows('swift_cross_builds.csv'), rows('swift_instructions.csv')
print("C7 liberasurecode / OpenStack Swift path")
if s:
    bad = [r for r in s if r['status'] != 'PASS']
    jer = [r for r in s if r['backend'] in ('jerasure_rs_vand', 'jerasure_rs_cauchy')]
    print(f"suite: {len(set((r['build'],r['cpu'],r['rvv']) for r in s))} runs, {len(s)} rows, {len(bad)} failing; "
          f"jerasure cases passed: {sum(int(r['pass']) for r in jer)} (not available: {sum(int(r['not_available'] or 0) for r in jer)})")
    for r in bad: print("  FAIL", r)
if i:
    bad = [r for r in i if r['status'] != 'PASS' or r['decode_bad'] != '0' or r['recon_bad'] != '0']
    h = collections.defaultdict(set)
    for r in i: h[(r['backend'], r['k'], r['m'], r['w'], r['bytes'])].add(r['frag_hash'])
    split = {key: v for key, v in h.items() if len(v) != 1}
    print(f"interop check: {len(i)} rows, {sum(int(r['patterns'] or 0) for r in i)} erasure patterns, {len(bad)} failing; "
          f"{len(h)} (policy,size) groups, fragment hash identical across all builds/VLENs/RVV on-off/x86: "
          f"{'YES' if not split else 'NO ' + str(split)}")
    for r in bad[:10]: print("  FAIL", r)
if x:
    bad = [r for r in x if r['status'] != 'PASS']
    print(f"cross-build/cross-arch fragment interop: {len(x)} (writer,reader,policy) cases, {len(bad)} failing")
    for r in bad: print("  FAIL", r)
if c:
    print("insns per data byte (1 MiB object): op backend k m w | " + " | ".join(sorted(set(f"{r['build']}@{r['cpu']}/{r['rvv']}" for r in c))))
    g = collections.defaultdict(dict)
    for r in c: g[(r['op'], r['backend'], r['k'], r['m'], r['w'])][f"{r['build']}@{r['cpu']}/{r['rvv']}"] = r['insns_per_data_byte']
    cols = sorted(set(f"{r['build']}@{r['cpu']}/{r['rvv']}" for r in c))
    for key in sorted(g): print("  " + " ".join(key) + " | " + " | ".join(g[key].get(k, '') for k in cols))
EOF
cat "$LOG/summary.txt"

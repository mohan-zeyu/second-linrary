# Hardware run guide — gf-complete / jerasure RVV backend on real RISC-V boards

Status: **procedure, not results.** Nothing in this repository has been measured on RISC-V silicon; every
number in the reports comes from QEMU (instruction counts, and cycles estimated from published instruction costs) or native x86.
This guide is the exact procedure for getting wall-clock numbers on a board, with an A/B switch
that keeps everything else identical.

## 1. What the A/B switch is

One binary or library contains both the RVV kernels and the original scalar code. Runtime dispatch
(`gf_cpu_identify()` in `gf-complete/src/gf_cpu.c`) chooses RVV when the process may use the V
extension (AT_HWCAP 'V'), `riscv_hwprobe` does not contradict (`RISCV_HWPROBE_IMA_V`) **and** VLEN ≥ 128.

| Environment | Effect |
|---|---|
| `GF_COMPLETE_DISABLE_RVV` **unset** | RVV kernels (when the CPU and kernel support V) |
| `GF_COMPLETE_DISABLE_RVV=1` | original scalar paths, same binary |

Caution: the check is presence-based (`getenv(...) != NULL`). **Any value, including `0` or an empty string,
disables RVV.** To enable RVV, unset the variable; don't set it to 0.

Every measurement below is run twice, once with the variable unset and once with it set, on the same core,
back to back.

## 2. Boards and prerequisites

| Board / SoC | Cores | Vector | Expected behaviour |
|---|---|---|---|
| SpacemiT K1/M1 (Banana Pi BPI-F3, Milk-V Jupiter, LicheePi 3A) | 8× X60 | RVV 1.0, VLEN 256 | RVV path |
| Sophgo SG2044 | 64× C920v2 | RVV 1.0, VLEN 128 | RVV path |
| Canaan K230 (big core) | C908 | RVV 1.0, VLEN 128 | RVV path |
| SpacemiT K3 | X100 | RVV 1.0 (check `vlenb`, §3) | RVV path |
| Sophgo SG2042 (Milk-V Pioneer), T-Head TH1520 (LicheePi 4A), Allwinner D1 | C920 / C910 / C906 | RVV **0.7.1** (XTheadVector) | **must fall back to scalar**: a useful negative test |

Requirements:
* Linux ≥ 6.5 (user-space V support and the hwprobe IMA_V bit). Check with `uname -r`, and check that
  `grep -m1 isa /proc/cpuinfo` lists `v` (for example `rv64imafdcv_...`).
* For native builds on the board: Ubuntu 24.04 / Debian 13 riscv64 with `gcc-14`, `clang-18`, `lld-18`.
  On those distributions the triplet names used by `scripts/env.sh` (`riscv64-linux-gnu-gcc-14`) are also the
  native compiler names. The simpler route is to cross-build in the container and copy (§4).
* Quiet machine: set the performance governor where cpufreq exists
  (`echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor`), pin to one core with
  `taskset -c 2`, and stop other workloads. Report the core you pinned to and the kernel version.

## 3. Confirm the dispatch decision first

```bash
scripts/build.sh rv-rvv-gcc-dbg                 # -DDEBUG_CPU_DETECTION: prints the decision
build/rv-rvv-gcc-dbg/bin/gf_unit 8 A 1 - 2>&1 | grep -m1 riscv_rvv
# RVV 1.0 board: "#gf_cpu_supports_riscv_rvv (VLEN=256)"  (VLEN=128 on SG2044 / K230)
GF_COMPLETE_DISABLE_RVV=1 build/rv-rvv-gcc-dbg/bin/gf_unit 8 A 1 - 2>&1 | grep -c riscv_rvv   # prints 0
```

The processors with V 0.7.1 (SG2042, TH1520, D1) lack Zba, Zbb and Zbs as well. Build with `RV_MARCH_BASE=rv64gc RV_MARCH_V=rv64gcv` in the environment for them. The first command must print nothing there, and every test below must
still pass. That run shows the library is safe to ship in a generic riscv64 distribution build.

## 4. Getting binaries onto the board

**Option A, cross-build in the container and copy** (recommended; identical binaries to the QEMU runs):

```bash
scripts/build.sh rv-scalar-gcc rv-rvv-gcc rv-rvv-clang r2-rv-rvv-gcc                    # static binaries; r2-: the second round, from the git history
liberasurecode/build.sh rv-rvv-gcc up-rv-scalar-gcc                                     # shared Swift stack
tar czf gf-rvv-board.tgz build/rv-* build/r2-rv-rvv-gcc build/lec/rv-rvv-gcc build/lec/up-rv-scalar-gcc scripts tests
scp gf-rvv-board.tgz board:      # then on the board: tar xzf gf-rvv-board.tgz
```

The static binaries run on any riscv64 Linux whose processor has Zba, Zbb and Zbs (X60, X100, C920v2 and C908 have them). The `build/lec/*` shared stack needs board glibc ≥ the build
sysroot's glibc (2.39, Ubuntu 24.04), and always runs with `LD_LIBRARY_PATH=$PWD/build/lec/<variant>/lib`.

**Option B, native build on the board:** the same commands, run on the board from a checkout of this repository.

## 5. Correctness on silicon (run this before any timing)

```bash
for w in 4 8 16 32; do
  build/rv-rvv-gcc/bin/gf_region_check $w full > rvv_$w.txt;    echo "w=$w rc=$?"
  GF_COMPLETE_DISABLE_RVV=1 build/rv-rvv-gcc/bin/gf_region_check $w full > sc_$w.txt
  diff -q rvv_$w.txt sc_$w.txt && echo "w=$w identical"
done
build/rv-rvv-gcc/bin/gf_unit 8 A 1 -     # gf-complete's own unit test (trailing '-' required)
build/rv-rvv-gcc/bin/jerasure_check 1500 1                      # every region function against upstream's jerasure; "0 failed ... RVV"
for i in $(seq 100); do build/rv-rvv-gcc/bin/jerasure_threads 8 2 || echo FAILED; done | grep -c FAILED    # must print 0
# Swift path, full upstream liberasurecode suite + mixed-cluster interop against the pristine library:
L=build/lec/rv-rvv-gcc; U=build/lec/up-rv-scalar-gcc
LD_LIBRARY_PATH=$L/lib $L/bin/liberasurecode_test > lec_test.log; echo "liberasurecode_test rc=$?"
mkdir -p frag && LD_LIBRARY_PATH=$L/lib $L/bin/lec_interop write jerasure_rs_vand 10 4 16 1048579 1 frag
LD_LIBRARY_PATH=$U/lib $U/bin/lec_interop read jerasure_rs_vand 10 4 16 1048579 1 frag    # rc 0 = interoperable
```

The output hashes of `gf_region_check` and the `frag_hash` column of `lec_interop` must equal the QEMU values
in `results/` (they are bit-identical across VLEN 128–1024, both compilers and x86).

## 6. Timing runs (A/B each, five repetitions each, report the median)

Use buffers larger than the last-level cache (K1: 512 KiB L2 per cluster; SG2044: check `lscpu`) and also a
4 KiB size (Ceph stripe unit), so that both the compute-bound and the cache/overhead-bound regimes appear.

```bash
AB() { echo "== RVV";    taskset -c 2 "$@"
       echo "== scalar"; GF_COMPLETE_DISABLE_RVV=1 taskset -c 2 "$@"; }
B=build/rv-rvv-gcc/bin
# 6.0 whole calls: twelve of those in tables E1 to E3 of the performance report (results/cycles.csv), three versions; prints MB/s of data
R=build/r2-rv-rvv-gcc/bin
while read -r s; do
  for run in "scalar env GF_COMPLETE_DISABLE_RVV=1 $B" "round2 env $R" "now env $B"; do
    set -- $run; name=$1; shift; echo "$name $(taskset -c 2 "$@"/ec_shapes $s)"; done
done <<'EOF'
encode 7 3 8 4096 100000
encode 10 4 8 1048576 200
encode 10 4 16 104858 2000 0 0 80
decode 7 3 8 4096 100000 0,1,2
decode 7 3 8 4096 100000 0,8,9
repair 7 3 8 4096 100000 0,8,9
raid6 6 2 8 4096 100000
schedule 7 3 8 1048576 200 0 2048
bits 10 4 4 106496 2000 0 1024 80
decode 2 1 8 256 1000000 0
multiply 2 1 8 4096 1000000
delta 7 3 8 4096 300000 3
EOF
# 6.1 kernel level: region multiply by a constant (same harness as the QEMU counts
#     in results/region_counts.csv); prints MB/s of source bytes; xor=1 is jerasure's accumulate case
for w in 4 8 16 32; do for n in 4096 65536 1048576 16777216; do
  AB $B/gf_region_bench time $w DEFAULT $n $(( (1<<28) / n )) 1; done; done
for n in 4096 1048576 16777216; do AB $B/gf_region_bench time 8 XOR $n $(( (1<<28) / n )) 1; done
#     cross-check with gf-complete's own timer (prints MB/s per region operation)
for w in 8 16 32; do AB $B/gf_time $w G 1 1048576 200 -; done
# 6.2 jerasure level, Ceph's call pattern (results/jerasure_counts.csv): one encode + one decode with the
#     first m data chunks erased per iteration; prints encode_MB/s, decode_MB/s and verify=OK
for km in "2 2" "4 2" "7 3" "8 3" "10 4"; do for c in 4096 65536 1048576; do
  AB $B/jerasure_bench time reed_sol_van $km 8 $c 200; done; done
AB $B/jerasure_bench time reed_sol_van 10 4 16 1048576 100        # w=16 (liberasurecode's default w)
AB $B/jerasure_bench time cauchy_good 4 2 8 1048576 100 2048       # pure region XOR (schedule) path
AB $B/jerasure_bench time reed_sol_r6_op 4 2 8 1048576 100
#     cross-check with jerasure's own timer ("Encode/Decode throughput ... MB/s")
AB $B/reed_sol_time_gf 4 2 8 1 50 1048576 -
# 6.3 Swift path (liberasurecode -> libJerasure.so.2 -> libgf_complete.so.1); prints MB/s of object data
L=build/lec/rv-rvv-gcc
for s in "jerasure_rs_vand 10 4 16" "jerasure_rs_vand 4 2 16" "jerasure_rs_cauchy 10 4 4"; do
  for op in enc dec; do AB env LD_LIBRARY_PATH=$L/lib $L/bin/lec_interop $op $s 1048576 1 200; done
done
```

Questions that only hardware can answer ([design.md](design.md), section 7):

* On the X60, would look-ups with half registers (`vrgather.vv` at LMUL 1/2, 1 cycle instead of 4) be faster? The estimate says between 4 and 33 %.
* On cores with VLEN 512 and more, `vrgather.vv` may cost dozens of cycles per register. If the RVV build is not clearly faster than the scalar one there, the kernels
  need a version that limits VL to 16 bytes.
* Are the ratios between the second round and now larger than estimated for chunks beyond the L2 cache? The estimate leaves out the time of cache misses.

Optional, where the kernel exposes the PMU (`perf` works on K1 through SBI PMU):
`perf stat -e cycles,instructions -- <cmd>` gives instructions as well as cycles, so hardware instruction
counts can be checked against the QEMU tables directly.

## 7. Framework level

**OpenStack Swift (pyeclib / liberasurecode).** Install the distribution packages (`python3-pyeclib`,
`liberasurecode1`, `libjerasure2`, `libgf-complete1`), then point the dynamic loader at the patched libraries.
liberasurecode `dlopen()`s `libJerasure.so.2`, which loads `libgf_complete.so.1`, so `LD_LIBRARY_PATH` is
enough. A distribution rebuild with the patch has the same effect for every user.

```bash
export LD_LIBRARY_PATH=$PWD/build/lec/rv-rvv-gcc/lib
python3 - <<'EOF'
import os, time
from pyeclib.ec_iface import ECDriver
d = ECDriver(k=10, m=4, ec_type='jerasure_rs_vand')     # Swift's ec_type; liberasurecode default w=16
data = os.urandom(1 << 20)                               # = ec_object_segment_size 1048576
t = time.perf_counter(); [d.encode(data) for _ in range(100)]; te = time.perf_counter() - t
f = d.encode(data)
t = time.perf_counter(); [d.decode(f[4:]) for _ in range(100)]; td = time.perf_counter() - t
assert d.decode(f[4:]) == data
print(f"encode {100/te:.1f} MiB/s  decode(4 data missing) {100/td:.1f} MiB/s")
EOF
GF_COMPLETE_DISABLE_RVV=1 python3 ...      # same script, scalar
```

A Swift proxy uses the same driver through this storage policy in `/etc/swift/swift.conf`:

```ini
[storage-policy:1]
name = ec104
policy_type = erasure_coding
ec_type = jerasure_rs_vand
ec_num_data_fragments = 10
ec_num_parity_fragments = 4
ec_object_segment_size = 1048576
```

For a whole-proxy A/B, set `GF_COMPLETE_DISABLE_RVV=1` in the proxy service's environment. One example is a
systemd drop-in with `[Service] Environment=GF_COMPLETE_DISABLE_RVV=1`. Then restart and compare PUT/GET
throughput with any Swift benchmark client. That run is CPU-bound only when the network and disks are fast
enough; report which regime you were in.

**Ceph (jerasure / shec / lrc / clay plugins).** Ceph links its *vendored* gf-complete statically into
`libec_jerasure.so`, so `LD_LIBRARY_PATH` does not apply. Build Ceph with the RVV patch from `ceph/`
(gf-complete submodule bumped to the RVV commit), then:

```bash
B=build/bin/ceph_erasure_code_benchmark       # prints "<seconds>\t<KiB processed>"
for w in encode decode; do
  AB $B --plugin jerasure --erasure-code-dir build/lib --workload $w --iterations 100 \
        --size $((80*1024*1024)) --erasures 2 --parameter technique=reed_sol_van \
        --parameter k=4 --parameter m=2 --parameter jerasure-per-chunk-alignment=true
done
# the full plugin/technique/(k,m) sweep, as Ceph's own QA does:
PLUGIN_DIRECTORY=build/lib CEPH_ERASURE_CODE_BENCHMARK=$B qa/workunits/erasure-code/bench.sh fplot jerasure
```

Throughput = KiB processed / seconds. On a running cluster, set `GF_COMPLETE_DISABLE_RVV=1` in the OSD
environment (systemd drop-in for `ceph-osd@.service`, or the container environment with cephadm). Then compare
`rados bench -p <ec-pool> 60 write` on a pool created with `plugin=jerasure technique=reed_sol_van k=4 m=2`.

## 8. What to record

One row per measurement in `results/hw_<board>.csv`:

```
board,soc,kernel,core,vlen,build,rvv,tool,args,metric,value
bpi-f3,K1,6.6.36,2,256,rv-rvv-gcc,on,reed_sol_time_gf,"4 2 8 1 50 1048576 -",encode_MBps,...
```

Include `uname -a`, `lscpu` and `/proc/cpuinfo` in `results/logs/hw_<board>/`. Report medians of five runs,
the ratios to the scalar code and to the second round per row, and next to them the estimated ratio for the same row from
`results/cycles.csv`. Do not expect them to agree, and do not assume a direction. Arguments for a speedup
below the estimate: latencies and dependencies, and large chunks that are
memory-bound for both codes. Argument for a speedup above it: the scalar table loop is a chain of dependent
byte loads, slower per instruction than the average; on the x86 build host the SSSE3 twin of the w=8 kernel is
about 12 times faster for 7.5 times fewer instructions (performance report, T5). Report both ratios, and do
not tune the tables to match.

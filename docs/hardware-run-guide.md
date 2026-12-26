# Measuring on a RISC-V board

All speeds in this repository are estimates. This guide replaces them by measurements. It is for
somebody who has a board with vectors and wants to know how fast erasure coding is on it.

## 1. What you need

**A processor with RVV 1.0** and registers of at least 128 bits:

| processor | boards | register | what makes it interesting |
|:---|:---|---:|:---|
| SpacemiT X60 (K1, M1) | Banana Pi BPI-F3, Milk-V Jupiter, LicheePi 3A | 256 bits | works in order, closest to the cost model |
| SpacemiT X100 (K3) | K3 Pico-ITX, Milk-V Jupiter 2 | 256 bits | works out of order |
| XuanTie C920v2 (SG2044) | servers | 128 bits | works out of order, short registers |

The C906, C910 and the first C920 (Allwinner D1, TH1520, SG2042) have the draft V 0.7.1. The library
recognizes them and stays scalar.

**Linux 6.5 or later.** This shows whether programs may use vectors:

```bash
grep -m1 isa /proc/cpuinfo
cat /proc/sys/abi/riscv_v_default_allow
```

The first line must contain a `v` among the single letters, the second one must be 1.

**GCC 14, make and Python 3** on the board:

```bash
sudo apt-get install gcc-14 make python3 git
```

The programs can also be built on another computer with a cross compiler
([README.md](../README.md)). Then the board needs only Python.

## 2. Build

In a checkout of this repository, on the board or on the other computer:

```bash
scripts/build.sh rv-rvv-gcc
```

The programs are static. If they were built elsewhere, copy these directories to the board:

```bash
tar czf board.tgz build/rv-rvv-gcc/bin bench results
```

The programs use the extensions Zba, Zbb and Zbs, which all processors in the table have. For
others, put `RV_MARCH_BASE=rv64gc RV_MARCH_V=rv64gcv` before the command.

## 3. First check that the results are right

```bash
build/rv-rvv-gcc/bin/jerasure_check 1 1500
for w in 4 8 16 32; do build/rv-rvv-gcc/bin/gf_region_check $w quick > /dev/null; done
```

The first program compares with upstream's jerasure. Its last line has to say `vector kernels: yes`
and `0 failed`. The second one compares with a multiplication bit by bit and has to say `rvv=1 total
mismatches=0` four times. If the kernels are not used, section 6 has the usual reasons.

## 4. Measure

Fix the clock, stop other work, and start one command. It takes a few minutes:

```bash
echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor
python3 bench/board.py --core x60 --cpu 2
```

It makes all calls of the [performance report](performance-report.md) with one binary: once with the
kernels and once with `GF_COMPLETE_DISABLE_RVV=1`, five times each in turn. For each call it prints
the median speeds in MB of data per second, their ratio, and the ratio that was estimated for the
core. The results are in `build/results/board.csv`, a description of the machine is in `board.txt`
beside it. `--only encode` measures only one kind of call, and `--help` explains the rest.

## 5. What to look at first

1. **`encode 7+3 w=8 4096 bytes`** is the default code of Ceph's plugin `jerasure`. If its ratio is
   far from the estimate, all others are doubtful, too.
2. **The same with 1048576 bytes.** The estimate has no time for cache misses. Both versions wait
   for the main memory, so the measured ratio should be smaller than the estimated one. The
   difference shows how much the memory limits the kernels.
3. **`raid6` and `schedule`** need no look-ups. They show how good the vector loads and stores are.
4. **`encode 10+4 w=16` and `w=32`** depend on segment loads and `vrgather.vv`.
5. **`xor` and the small `decode 2+1`** are the calls for which the estimate promises little.

Some decisions in the kernels wait for a board ([design.md](design.md), section 9):

* Are look-ups in half registers faster on the X60? The published costs suggest it.
* Is `vrgather.vv` on registers of 512 bits and more too slow for these kernels?
* Are pairs of registers better than groups of four and eight on cores like the P870? XOR would
  gain most.

## 6. How to read and report the results

* Report medians and ratios, not the best run. Say which board, core, version of Linux and compiler
  it was; all but the name of the board is in `board.txt`.
* A ratio below the estimate can come from latencies, which the model does not know, or from memory
  that limits both versions. A ratio above it can come from scalar look-ups, which wait for each
  other.
* Results from a board are welcome as an issue or a pull request, also if they contradict the
  estimates.

**When the kernels are not used:**

* `GF_COMPLETE_DISABLE_RVV` is set. Any value switches the kernels off, also `0`. Unset the
  variable.
* Linux does not allow vectors for the process, see section 1.
* The processor has the draft V 0.7.1.

**When the numbers jump:**

* Boards without a fan get slower after a minute. Watch the temperature, and compare the first calls
  with a second run.
* Some processors have several kinds of cores. The K3 has X100 cores and others with registers of
  1,024 bits. Choose one with `--cpu`.

## 7. In Swift and in Ceph

**PyECLib**, as Swift uses it. Install the packages of the distribution, build the two libraries
([README.md](../README.md)), and run this with `LD_LIBRARY_PATH` set to their directory, then again
with `GF_COMPLETE_DISABLE_RVV=1`:

```python
import os, time
from pyeclib.ec_iface import ECDriver

driver = ECDriver(k=10, m=4, ec_type="jerasure_rs_vand")
segment = os.urandom(1 << 20)
fragments = driver.encode(segment)
for name, work in [
    ("encode", lambda: driver.encode(segment)),
    ("decode, four data fragments lost", lambda: driver.decode(fragments[4:])),
]:
    start = time.perf_counter()
    for _ in range(100):
        work()
    print(f"{name}: {100 / (time.perf_counter() - start):.0f} MiB/s")
```

**Ceph** has its own benchmark. Build it with the patch ([integration.md](integration.md), section
2) and compare `ceph_erasure_code_benchmark --plugin jerasure` with and without
`GF_COMPLETE_DISABLE_RVV=1`, for `--workload encode` and `--workload decode`.

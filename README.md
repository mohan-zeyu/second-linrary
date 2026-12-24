# gf-complete and jerasure for RISC-V vectors: erasure coding for Ceph and OpenStack Swift

[gf-complete](gf-complete) is the Galois-field library under [jerasure](jerasure), and jerasure is the erasure-coding library in Ceph's `jerasure`, `shec` and `clay` plugins and in OpenStack Swift's
`jerasure_rs_vand` and `jerasure_rs_cauchy` policies. gf-complete had kernels for SSE and NEON and nothing for RISC-V, so riscv64 ran a table look-up per byte.

This repository adds RVV 1.0 kernels of any vector length, chosen at run time, and makes jerasure use them well: up to four coding regions are calculated in one pass over the data. (With 32-bit words, and with 16-bit words if there are only two coding regions, matrix codes still calculate one after
the other.) The interface, the format of the data and
all other architectures stay as they were, and every result is bit-identical.

<!-- BEGIN TH -->
| call | X60, cycles per byte of data: scalar → second round → now | times faster than scalar code, four cores | than the second round |
| --- | ---: | ---: | ---: |
| Ceph `reed_sol_van` 7+3, 4 KiB: encode | 15.37 → 1.87 → 1.19 | 7.8 to 12.9 | 1.6 to 1.8 |
| the same, 1 MiB | 15.31 → 1.75 → 1.15 | 7.9 to 13.3 | 1.5 to 1.7 |
| the same, 4 KiB, three data devices lost: decode | 17.35 → 2.16 → 1.44 | 6.8 to 12.0 | 1.5 to 1.7 |
| Ceph `reed_sol_van` 4+2, 4 KiB: encode | 7.11 → 1.05 → 0.77 | 5.3 to 9.3 | 1.3 to 1.5 |
| Ceph `reed_sol_r6_op` 4+2, 4 KiB: encode | 2.39 → 1.19 → 0.34 | 2.5 to 7.1 | 2.9 to 3.7 |
| Ceph `cauchy_good` 7+3, 1 MiB: encode | 4.82 → 2.23 → 0.93 | 1.8 to 5.2 | 2.4 to 2.7 |
| Swift `jerasure_rs_vand` 10+4, 1 MiB segment: encode | 10.63 → 4.23 → 3.34 | 1.9 to 3.2 | 1.2 to 1.4 |
| the same: rebuild one fragment | 0.66 → 0.29 → 0.15 | 1.5 to 4.5 | 2.0 to 2.4 |
<!-- END TH -->

These are **estimates**: cycles from the published cost of each vector instruction on four real cores (SpacemiT X60 and X100, T-Head C920v2, SiFive P870), without the time of cache misses. No RISC-V board was available.
[docs/performance-report.md](docs/performance-report.md) says how far they can be trusted; [docs/hardware-run-guide.md](docs/hardware-run-guide.md), section 6.0, is how to replace them.

## What is where

| | |
|---|---|
| Kernels | [`gf-complete/src/rvv/`](gf-complete/src/rvv) |
| Callers | [`jerasure/src/`](jerasure/src): `jerasure.c`, `galois.c`, `reed_sol.c`, `cauchy.c` |
| Patches against the versions that Ceph uses | [`dist/`](dist): gf-complete `a6862d1`, jerasure `de1739c`, Ceph's build |
| How it works, and why | [docs/design.md](docs/design.md) |
| What the third round found and changed | [docs/round3.md](docs/round3.md) |
| Is it correct? | [docs/correctness-report.md](docs/correctness-report.md) |
| Is it fast? | [docs/performance-report.md](docs/performance-report.md) |
| Ceph, Swift and others: what to replace, and what callers can do themselves | [docs/integration.md](docs/integration.md) |
| Measuring on a board | [docs/hardware-run-guide.md](docs/hardware-run-guide.md) |
| Record of the second round | [docs/technical-report/main.pdf](docs/technical-report/main.pdf), [demo-video/](demo-video), [PLAN.md](PLAN.md), [HANDOFF.md](HANDOFF.md), [prototype/](prototype) |
| All measured numbers | [`results/`](results); the tables in the documents are generated from them by `docs/gen_tables.py` |

## Using it

Two shared libraries belong together: `libgf_complete` has the kernels, `libJerasure` calls them for several regions at once. Each works with an old version of the other one, without the gain that needs both. Ceph compiles both
into its plugin and needs the patch in `ceph/`. Details, also for Swift's distribution packages: [docs/integration.md](docs/integration.md).

* Vectors are used if the kernel reports them for the process (`AT_HWCAP`). The same binary runs on a CPU without them.
* `GF_COMPLETE_DISABLE_RVV=1` in the environment switches them off.
* GCC 14 or clang 17 is needed for `src/rvv/`; with an older compiler the build leaves the kernels out.

## Checking it

With packages of Ubuntu 24.04 only; this is what the riscv64 job of the CI runs on every push. One test compares with upstream's jerasure, which is in the history of this repository. In a copy without the history (the submission folder, a downloaded archive,
a shallow clone), run `scripts/fetch_upstream.sh` first, which downloads it from GitHub:

```bash
sudo apt-get install gcc-14-riscv64-linux-gnu libc6-dev-riscv64-cross clang-18 lld-18 qemu-user
```

```bash
QEMU_PREFIX=/usr scripts/build.sh rv-rvv-gcc rv-rvv-clang rv-scalar-gcc rv-rvv-gcc-ubsan
```

```bash
QEMU_PREFIX=/usr scripts/ci_check.sh
```

The measurements in `results/` again, except C9 (`scripts/run_all.sh c9`, which downloads Ubuntu's riscv64 packages) and `mistakes.csv`, in three to four hours on four cores. This needs a clone with the whole history (the second round is built from it for
comparison), QEMU 11 built with plugins (paths in `scripts/env.sh`), the cross compilers for riscv64 and AArch64, autotools, CMake and Ninja, and the pinned upstream sources that serve as references:

```bash
scripts/fetch_upstream.sh
```

```bash
scripts/run_all.sh
```

## Layout

```
gf-complete/  jerasure/   the two libraries, changed
dist/                     the changes as patches (scripts/make_patches.sh)
ceph/                     patch for Ceph's build, and an emulation of that build
liberasurecode/           Swift's stack: built from source (C7), and with Ubuntu's packages (C9)
tests/                    the checks C1 to C12
bench/                    ec_shapes.c: the calls of Ceph and Swift; cycles.py: their estimated cost; counts.py: instruction counts
                          (against upstream's library, with ec_setup.c for the functions that prepare matrices and schedules)
plugins/                  QEMU plugins: rvvcost (cost model, simulated caches), rvvclass (instruction classes)
scripts/  results/  docs/
```

## Licence

gf-complete and jerasure are BSD-3-Clause (`COPYING`, `License.txt`). The new files are offered under the same terms.

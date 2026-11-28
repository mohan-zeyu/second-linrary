# gf-complete / jerasure for RISC-V Vector: erasure coding for Ceph and OpenStack Swift

This adds a **RISC-V Vector (RVV 1.0) backend to gf-complete**, the Galois-field library under jerasure, which is
in turn under Ceph's `jerasure` / `shec` / `lrc` / `clay` erasure-code plugins and OpenStack Swift's
`jerasure_rs_vand` / `jerasure_rs_cauchy` backends. gf-complete has hand-written SSSE3 and NEON kernels and had
nothing for RISC-V, so riscv64 ran a byte-at-a-time table loop. The new `vrgather.vv` split-table kernels,
selected at run time, make GF(2^w) region multiplication and region XOR vector-length agnostic. They are
bit-exact against the scalar code, an independent oracle, Intel ISA-L and liberasurecode, and they require no
change to jerasure, Ceph, liberasurecode or Swift.

<!-- BEGIN TH -->
| QEMU dynamic instruction count (GCC 14) | scalar (today) | RVV VLEN 128 | RVV VLEN 256 | RVV VLEN 512 | fewer @256 |
| --- | ---: | ---: | ---: | ---: | ---: |
| GF(2^8) region multiply-XOR (1 MiB), insns/byte | 12.00 | 0.750 | 0.375 | 0.188 | 32.0× |
| region XOR (1 MiB), insns/byte | 0.875 | 0.070 | 0.035 | 0.018 | 24.9× |
| Ceph reed_sol_van w=8 7+3 encode, insns/data byte | 21.52 | 1.54 | 0.868 | 0.531 | 24.8× |
| Ceph reed_sol_van w=8 7+3 decode, insns/data byte | 24.31 | 1.66 | 0.896 | 0.514 | 27.1× |
| Ceph reed_sol_van w=8 10+4 encode, insns/data byte | 33.37 | 2.27 | 1.23 | 0.704 | 27.2× |
| Ceph reed_sol_van w=8 10+4 decode, insns/data byte | 36.30 | 2.39 | 1.25 | 0.679 | 29.1× |
| Swift jerasure_rs_vand w=16 (RS 7+3 encode), insns/data byte | 10.81 | 1.76 | 0.978 | 0.587 | 11.1× |
| Ceph cauchy_good 7+3 encode, insns/data byte | 6.14 | 1.11 | 0.898 | 0.790 | 6.8× |
| Ceph reed_sol_r6_op 4+2 encode, insns/data byte | 3.13 | 1.27 | 0.748 | 0.488 | 4.2× |
<!-- END TH -->

All numbers are dynamic instruction counts under QEMU (the emulator-admissible trend metric) from
`results/*.csv`. No RISC-V hardware was available; [docs/hardware-run-guide.md](docs/hardware-run-guide.md)
gives the procedure for silicon.

Second round (2026-11-28), added after the first submission:

* **Against ISA-L's RVV assembly** (performance report, T11): on the same Reed-Solomon shapes jerasure on this
  gf-complete executes 1.1 to 2.5 times fewer instructions per data byte than ISA-L's hand-written RVV code at
  VLEN 128, between as many and 1.75 times fewer at VLEN 256, and within 25 % either way at VLEN 512
  (`results/isal_compare.csv`; the report states why this is not a like-for-like comparison).
* **Distribution binaries** (C9, `docs/sections/c9-distro-swift.md`): the unmodified Ubuntu 25.04 riscv64
  packages of PyECLib, liberasurecode and libJerasure with only `libgf_complete.so.1` replaced by this build.
* **CI** (`.github/workflows/ci.yml`): the quick tier of the correctness matrix under QEMU on every push
  (both compilers, VLEN 128 to 1024, RVV disabled, a CPU without V), plus the x86-64 SSE and AArch64 NEON builds.
* Four stale statements in the documents corrected, and the ISA-L `vrgather` evidence of C5 now has a results file.

## Deliverables

| Item | Where |
|---|---|
| Source code | `gf-complete/` (patched, ceph/gf-complete @ a6862d1), `jerasure/` (ceph/jerasure @ de1739c; library unchanged); new code in [`gf-complete/src/rvv/`](gf-complete/src/rvv); patches against upstream in [`dist/`](dist) (`gf-complete/000{1..4}`, cumulative `gf-complete-rvv.patch`, Ceph, jerasure example fix) |
| Design document | [docs/design.md](docs/design.md): kernel selection, hooks, detection and build, kernels, VLEN/LMUL policy, contract decisions, problems found |
| Functional correctness report | [docs/correctness-report.md](docs/correctness-report.md): C1–C8 (oracle, gf-complete's suite, jerasure examples, file round trips, ISA-L, liberasurecode, Swift end to end, robustness), Ceph build emulation, autotools |
| Performance report | [docs/performance-report.md](docs/performance-report.md): region kernels by w/VLEN/size/LMUL/compiler, jerasure encode/decode for Ceph shapes, cross-ISA (x86 SSSE3, AArch64 NEON), instruction classes, native x86 wall-clock |
| Framework integration | [docs/integration.md](docs/integration.md): Ceph CMake patch + emulation, Swift/liberasurecode chain and packaging |
| Hardware procedure | [docs/hardware-run-guide.md](docs/hardware-run-guide.md) |
| Technical report (LaTeX/PDF) | [docs/technical-report/main.pdf](docs/technical-report/main.pdf): all of the above in one 39-page report with 40 figures (22 plots generated from `results/*.csv`, 18 TikZ diagrams) and 17 generated tables; sources and generators in [`docs/technical-report/`](docs/technical-report) |
| Plan this work executed | [PLAN.md](PLAN.md) (written 2026-11-08), feasibility prototype in [`prototype/`](prototype) |

## What changed in gf-complete

* `src/rvv/`: w=4 single table, w=8 split 8,4 (the jerasure/Ceph/Swift hot path), w=8 BYTWO_b (jerasure's
  RAID-6 multiply-by-2), w=16 split 4,16 (2-field segment loads), w=32 split 4,32 (4-field segment loads),
  region XOR: about 600 lines in all.
* Run-time dispatch: `gf_cpu_identify()` enables RVV when `riscv_hwprobe` (or `AT_HWCAP`) reports V and
  VLEN ≥ 128; `GF_COMPLETE_DISABLE_RVV=1` forces scalar. Every SSSE3/NEON selection site also consults the RVV
  flag.
* Only `src/rvv/*.c` are compiled with the V `-march`, so the library still runs on riscv64 cores without V
  (verified: 0 vector instructions outside `src/rvv/`, scalar fallback on a no-V CPU).
* Build integration: autotools (`--disable-rvv`), Ceph CMake (`ceph/0001-*.patch`), and a direct-compile build
  (`scripts/build.sh`).
* Two pre-existing bugs fixed in separate commits: an out-of-bounds access in `gf_set_region_data()` (all
  architectures) and an off-by-one in jerasure's example decoder. A Ceph build issue was found and fixed by the
  Ceph patch: on riscv64 the V `-march` is applied to all of gf-complete, so the plugin faults on cores without V.

## Execution against PLAN.md

| Plan item | Status |
|---|---|
| S0–S2, A1–A2: detection, w=8 / XOR / w=4 / w=16 / w=32 kernels, all NEON selection sites mirrored | done; plus a w=8 BYTWO_b kernel the plan did not list (jerasure's RAID-6 multiply-by-2 has an SSE2 kernel but no NEON one) |
| optional w=64 | not done, by decision: jerasure rejects w > 32 and Ceph and liberasurecode accept only w ∈ {8,16,32}, so no framework can reach a w=64 kernel (design.md §7) |
| C1–C8 correctness matrix | done, plus C1x: the §7 multiplier coverage (w=16 all 65,536, w=32 65,536 random), which C1's full mode did not reach (C7 built by a helper session; `docs/sections/c7-*.md`) |
| buffer: GCC codegen fixes | done: a GCC-only `no-schedule-insns` pragma in the w=16/w=32 kernels removes GCC's extra spills (w=32 1.59 → 1.23 insns/byte, on par with clang) |
| P1–P7 performance (counts, VLEN/LMUL sweeps, cross-ISA, rvvclass, native x86) | done; hardware numbers are a procedure, as planned |
| Ceph patch + CMake emulation, liberasurecode/Swift | done; the emulation runs Ceph's own CMake code and exposed the riscv64 SIMDExt `-march` problem |
| autotools integration | written and **executed** (the planning session expected it to be blocked), which found and fixed a `CFLAGS` ordering problem |

Deviations from the plan's environment: the downloaded clang 23 and bootlin GCC 15.3 toolchains could not be
used in this session (the permission classifier blocks running downloaded binaries), so everything was built
with Ubuntu's clang 18 and GCC 14. Both support the RVV v0.12 intrinsics, including tuple types. The
prototype's counts reproduce exactly with them. The scalar baseline is 10–12 instructions per byte with GCC 14,
against the plan's 8.0 with GCC 15.3. QEMU 11.1.3 was built from source with plugins.

## Repository layout

```
gf-complete/  jerasure/        patched / vendored sources (the deliverable source tree)
dist/                          patches against the pinned upstream commits (scripts/make_patches.sh)
ceph/                          Ceph CMake patch, pinned Ceph files, CMake emulation (run_emulation.sh)
liberasurecode/                Swift/liberasurecode build recipe and API driver (C7)
tests/                         correctness checks C1-C8 and their drivers
bench/                         benchmarks, QEMU count matrix (counts.py), native x86 timing
plugins/                       rvvclass QEMU plugin (instruction classes)
scripts/                       env.sh, build.sh, run_all.sh, fetch_upstream.sh, make_patches.sh, check_autotools.sh
results/                       every measured number (*.csv) and logs
docs/                          design, reports, integration, hardware guide, gen_tables.py
prototype/  PLAN.md            planning-session prototype and plan
```

## Reproduce

Requirements: Ubuntu 24.04 with `clang-18 lld-18 gcc-14-riscv64-linux-gnu libc6-dev-riscv64-cross
gcc-14-aarch64-linux-gnu`, cmake and ninja, and QEMU ≥ 9 user mode built with plugins. The paths are in
`scripts/env.sh`: QEMU 11.1.3 at `/opt/qemu`, built from the source tarball with
`--target-list=riscv64-linux-user,aarch64-linux-user,x86_64-linux-user --enable-plugins`.

```bash
scripts/fetch_upstream.sh
```

```bash
scripts/run_all.sh
```

Or step by step: `scripts/build.sh rv-rvv-gcc rv-scalar-gcc`, then
`qemu-riscv64 -cpu rv64,v=true,vlen=256 build/rv-rvv-gcc/bin/gf_region_check 8 full`, then
`python3 bench/counts.py region`.

## Licence

gf-complete and jerasure are BSD-3-Clause (their `COPYING` / `License.txt` files are kept). The new files in
`gf-complete/src/rvv/` and everything outside `gf-complete/` and `jerasure/` are offered under the same terms.

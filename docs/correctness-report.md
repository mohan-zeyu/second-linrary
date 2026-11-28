# Functional correctness report: gf-complete / jerasure RVV backend

**Result.** Every region kernel of the RVV backend produces **bit-identical output** to the scalar
gf-complete code it replaces, to an independent bit-serial oracle, to Intel ISA-L (the mainstream
erasure-coding library, including ISA-L's own RVV assembly) and to liberasurecode's GF(2^16) arithmetic. This
holds at VLEN 128, 256, 512 and 1024, with clang 18 and GCC 14, with RVV disabled at run time and on a CPU
without V. The competition's tolerance ("error ≤ 1e-5 versus mainstream libraries") is met as exact equality:
GF(2^w) arithmetic is integer and bitwise, so any deviation would be a bug, and none was found.

Tables are generated from `results/*.csv` by `docs/gen_tables.py`; the scripts that produce each CSV are named
per item. All runs are under QEMU 11.1.3 user mode (`-cpu rv64,v=true,vlen=V,elen=64,zba,zbb,zbs`; the "no-V CPU"
is `v=false`).

## Status of the final re-run (read this first)

Everything in this report, C1–C8 and C1x, the Ceph CMake emulation and the autotools check, was measured on the
final code: commit 8940ae9 and later, with the BYTWO_b kernel and the GCC scheduling pragma. It all came from one
run of `scripts/run_all.sh`, including the helper session's C7 driver. The C1–C6 result files are byte-identical
to the runs made before those last two commits, so neither the new kernel nor the GCC pragma changed any output.

## Summary

<!-- BEGIN T9 -->
| check | scope | compared | result |
| --- | --- | ---: | --- |
| C1 region multiply vs GF_MULT_SHIFT oracle (w=4/8/16/32, all methods) | 11 build×VLEN×env configurations, 198 method runs | 7.14e+10 bytes | 0 failing runs; 0 diverging output hashes |
| C1x exhaustive multipliers, DEFAULT path (w=16: all 65,536; w=32: 65,536 random), PLAN §7 | 10 configurations, 30 runs | 2.07e+10 bytes | 0 failing runs; 0 diverging output hashes |
| C2 gf-complete's own suite (gf_methods -A -U lines = make check), w=4..128 | 465 gf_unit runs | – | 0 failing |
| C3 jerasure Examples, stdout vs scalar build | 160 runs (32 programs/args) | full stdout | 0 differing |
| C4 encoder/decoder file round trip, 10 techniques, 2 erasure patterns | 80 round trips | 3,000,017-byte file | 0 failing |
| C5 Intel ISA-L oracle (gf_mul, RS encode vs ISA-L base and ISA-L RVV, interop decode) | 565 checks | 6.29e+08 bytes | 0 mismatches |
| C6 liberasurecode built-in GF(2^16) oracle | 10 checks | 1.88e+08 elements | 0 mismatches |
| C7 liberasurecode / OpenStack Swift end to end (upstream test suite + Swift-shaped policies) | 17 build×CPU×dispatch runs; 2584 jerasure-backend suite cases; 748 interop rows | fragments, objects | 0 failing suite rows |
| C8 robustness (UBSan trap, no-V fallback, no V outside src/rvv) | 11 checks | – | 0 failing |
| Ceph CMake emulation (patched Ceph jerasure CMakeLists.txt, riscv64) | 37 runs (patched) | – | 0 failing |
<!-- END T9 -->

## C1 Region multiply vs an independent oracle (`tests/gf_region_check.c`, `tests/run_correctness.sh c1`)

Through gf-complete's public API, every region method of w = 4, 8, 16 and 32 is checked: the DEFAULT path that
jerasure/Ceph/Swift use, every explicit SIMD-capable method, their `GF_REGION_NOSIMD` scalar twins, and
unrelated methods (TABLE, LOG, BYTWO_b, SPLIT 16 8, SPLIT 32 8) as controls. Each is compared with an oracle
built from `GF_MULT_SHIFT` (bit-serial shift-and-add multiply, independent of every table and SIMD path; for
w=4/8 as a full product table, for w=16 as log/antilog tables generated from it).

* multipliers: all 16 (w=4) and all 256 (w=8); for w=16/32 eight edge values (0, 1, 2, 3, max, max−1, top bit,
  0x5a5a…) plus 2,048 (w=16) / 512 (w=32) random ones
* lengths 1–40, 63–65, 127–129, 255–257, 1000, 4095–4097 and 65,549 bytes (rounded down to whole words)
* source offsets 0–15 within a 64-byte-aligned buffer (word-aligned for w ≥ 16); for w=8 additionally a
  destination that is *not* congruent to the source, because the scalar w=8 paths accept that and the RVV kernel
  keeps that contract (design.md §7)
* `xor` = 0 and 1; 64 guard bytes on both sides of the destination are compared too (catches out-of-bounds stores)
* configurations: RVV builds with clang 18 and GCC 14 at VLEN 128/256/512/1024, the RVV build with
  `GF_COMPLETE_DISABLE_RVV=1`, and the scalar builds of both compilers

Each run prints an FNV-1a hash of everything the library produced. The hash is identical across all
configurations for every (w, method), so the RVV output equals the scalar output byte for byte at every VLEN:

<!-- BEGIN T9b -->
| w | method | configurations | bytes compared | mismatches | output hash (all configurations) |
| ---: | --- | ---: | ---: | ---: | --- |
| 4 | DEFAULT | 11 | 1.53e+08 | 0 | 4705e7acfe097379 |
| 4 | TABLE | 11 | 1.53e+08 | 0 | 4705e7acfe097379 |
| 4 | TABLE-NOSIMD | 11 | 1.53e+08 | 0 | 4705e7acfe097379 |
| 8 | BYTWO_b | 11 | 2.45e+09 | 0 | 0204881e65fd7b3b |
| 8 | BYTWO_b-NOSIMD | 11 | 2.45e+09 | 0 | 0204881e65fd7b3b |
| 8 | DEFAULT | 11 | 4.90e+09 | 0 | 673e8e13002cebb3 |
| 8 | LOG | 11 | 2.45e+09 | 0 | 0204881e65fd7b3b |
| 8 | SPLIT-8-4 | 11 | 4.90e+09 | 0 | 673e8e13002cebb3 |
| 8 | SPLIT-8-4-NOSIMD | 11 | 4.90e+09 | 0 | 673e8e13002cebb3 |
| 8 | TABLE | 11 | 4.90e+09 | 0 | 673e8e13002cebb3 |
| 16 | DEFAULT | 11 | 9.78e+09 | 0 | d07fd3f1cebfc947 |
| 16 | SPLIT-16-4 | 11 | 9.78e+09 | 0 | d07fd3f1cebfc947 |
| 16 | SPLIT-16-4-NOSIMD | 11 | 9.78e+09 | 0 | d07fd3f1cebfc947 |
| 16 | SPLIT-16-8 | 11 | 9.78e+09 | 0 | d07fd3f1cebfc947 |
| 32 | DEFAULT | 11 | 1.22e+09 | 0 | 8447f1e4944db8fb |
| 32 | SPLIT-32-4 | 11 | 1.22e+09 | 0 | 8447f1e4944db8fb |
| 32 | SPLIT-32-4-NOSIMD | 11 | 1.22e+09 | 0 | 8447f1e4944db8fb |
| 32 | SPLIT-32-8 | 11 | 1.22e+09 | 0 | 8447f1e4944db8fb |
<!-- END T9b -->

`results/c1_dispatch.csv` (from a `DEBUG_FUNCTIONS` build) proves which kernel ran. With V, DEFAULT and the split
methods install the `*_rvv` functions. With `GF_COMPLETE_DISABLE_RVV=1`, and on a CPU without V, the same binary
installs the scalar ones.

## C1x Exhaustive multiplier coverage for the wide fields (`gf_region_check <w> exhaustive`, `tests/run_correctness.sh c1x`)

PLAN.md §7 asks for more multipliers than C1's full mode uses for w=16/32, so C1x adds them for the DEFAULT method
(the path jerasure, Ceph and Swift use), with the same oracle and guard bytes:

* w=16: **all 65,536 multipliers** at one length (1,000 bytes, offset 0, xor on/off), then 4,096 random multipliers
  (+ 8 edge values) at every length of the full list and every word offset
* w=32: **65,536 random multipliers** (+ 8 edge values) at one length (1,000 bytes, offset 0, xor on/off)

It runs in the same 10 configurations as C1, minus the second scalar compiler: RVV GCC/clang at VLEN
128/256/512/1024, `GF_COMPLETE_DISABLE_RVV=1`, and the scalar build on a no-V CPU. Each multiplier set yields a
single output hash across all configurations:

<!-- BEGIN T9c -->
| w | multiplier set | multipliers | configurations | bytes compared | mismatches | output hash (all configurations) |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 16 | 4096-random-all-lengths | 4104 | 10 | 1.77e+10 | 0 | 6d59affa80f5ae67 |
| 16 | all-65536-multipliers | 65536 | 10 | 1.50e+09 | 0 | 8d1536d504d928c3 |
| 32 | 65536-random-multipliers | 65544 | 10 | 1.50e+09 | 0 | c442f35c61a9b4e3 |
<!-- END T9c -->

## C2 gf-complete's own test suite (`tests/run_correctness.sh c2`)

Upstream's `make check` is a script of `gf_unit` lines generated by `gf_methods w -A -U`, one per valid method of
each w = 4, 8, 16, 32, 64, 128. Those lines were generated by the build under test and run in the RVV build at
VLEN 128/256/512 (GCC), VLEN 256 (clang) and in the scalar build on a no-V CPU. With RVV, `gf_methods` lists one
extra valid method per w ≤ 32 (the `-r SIMD` variant), and it passes. `gf_unit` checks single multiply, divide
and inverse against its own references, and region operations with and without xor on random data, aligned and
unaligned.

## C3 jerasure example programs (`tests/run_correctness.sh c3`)

jerasure's 18 example programs print the data, coding and decoded bytes they produce (Reed-Solomon w=8/16/32,
RAID-6, Cauchy original/improved/bit-matrix, Liberation, schedule caching, `reed_sol_test_gf` with SPLIT
methods). 32 program/argument combinations ran in the RVV builds at VLEN 128, 256, 512 (GCC) and 256, 1024
(clang). The complete stdout must be byte-identical to the scalar build's stdout (`results/c3_examples.csv`,
SHA-256 per run).

## C4 File round trip with jerasure's encoder/decoder (`tests/run_correctness.sh c4`)

A 3,000,017-byte random file (odd size: exercises padding) is encoded with jerasure's `encoder` for 10
techniques: Ceph's `reed_sol_van` at w = 8/16/32, `reed_sol_r6_op`, `cauchy_orig`, `cauchy_good` (packet 2048
and 8), `liberation`, `blaum_roth`, `liber8tion`. Then *m* fragments are deleted, either the first *m* data
fragments or one data plus one coding fragment, and `decoder` restores the file. The SHA-256 of the restored file
must equal the original's: scalar build, RVV at VLEN 128/256 (GCC) and 512 (clang).

## C5 Intel ISA-L as oracle (`tests/isal_oracle.c`, `tests/run_oracles.sh`)

ISA-L uses the same field (GF(2^8), polynomial 0x11D). Built from `upstream/isa-l` @ ab01645, including its
riscv64 RVV assembly and run-time dispatcher:

* `gf_mul(a, b)` equals gf-complete's w=8 multiply for all 65,536 pairs
* for (k, m) ∈ {(2,2), (4,2), (6,3), (7,3), (8,3), (10,4), (12,4)} and chunks of 4,096, 4,160, 65,536 and
  1,048,576 bytes, jerasure's RS-Vandermonde coding matrix is fed to ISA-L's `ec_init_tables`. The coding
  chunks from `jerasure_matrix_encode` (our RVV kernel), ISA-L `ec_encode_data_base` (portable C) and ISA-L
  `ec_encode_data` (ISA-L's own RVV assembly when V is present) are byte-identical
* the coding chunks made by ISA-L are decoded by `jerasure_matrix_decode` after erasing *m* data chunks:
  mixed-library interoperation
* ISA-L's own Cauchy matrix (`gf_gen_cauchy1_matrix`) through `jerasure_matrix_encode` equals ISA-L's encode

Runs: RVV build at VLEN 128/256/512, scalar build on a V CPU and on a no-V CPU. The rvvclass plugin confirms that
ISA-L really ran its RVV code on the V CPU: with gf-complete's own RVV switched off (`GF_COMPLETE_DISABLE_RVV`)
the oracle program still executes 45.7 M / 22.9 M / 11.4 M `vrgather` instructions at VLEN 128 / 256 / 512, all of
them ISA-L's, against 0 on the no-V CPU (`results/c5_isal_rvvclass.csv`). So two independent RVV implementations
agree byte for byte.

## C6 liberasurecode's GF(2^16) as oracle (`tests/rsvand16_oracle.c`, `tests/run_oracles.sh`)

OpenStack Swift's built-in backend `liberasurecode_rs_vand` has its own GF(2^16) log/antilog arithmetic
(`src/builtin/rs_vand/rs_galois.c`, polynomial 0x1100b, the same as gf-complete's w=16 default). It checks
`rs_galois_mult` against gf-complete's w=16 multiply for 2^20 random pairs plus every element times
{0, 1, 2, 0xffff}. It also checks `galois_w16_region_multiply` (our RVV split 4,16 kernel) element-wise against
`rs_galois_mult` for 512 multipliers × 6 lengths × xor on/off.

## C7 liberasurecode / OpenStack Swift end to end

See [sections/c7-correctness.md](sections/c7-correctness.md) (`tests/run_c7_liberasurecode.sh`,
`results/c7_*.csv`). The full upstream liberasurecode test suite and Swift-shaped policies run through the
shared-library chain `liberasurecode.so.1 → dlopen("libJerasure.so.2") → libgf_complete.so.1`, with RVV on, RVV
disabled, and on a no-V CPU, plus cross-build fragment interoperability.

## C9 Distribution binaries: Ubuntu's Swift stack with one file replaced

See [sections/c9-distro-swift.md](sections/c9-distro-swift.md) (`liberasurecode/distro/`, `results/c9_*.csv`).
C7 built the whole chain from source. C9 takes the riscv64 packages of Ubuntu 25.04 as they are (PyECLib 1.6.1,
liberasurecode 1.6.3, libJerasure, Python 3.13, Swift 2.35.0; each `.deb` checked against a pinned SHA-256),
runs them under QEMU user mode, and replaces only `libgf_complete.so.1`. In all 12 situations (Ubuntu's own
library; this build at VLEN 128, 256, 512, 1024, without V, without V and Zba/Zbb/Zbs, with
`GF_COMPLETE_DISABLE_RVV`; two more builds of it) the fragments have one SHA-256 and 2,580 erasure patterns per
situation decode. PyECLib's own unit tests pass with the replaced library (174 passed, 36 skipped for backends
Ubuntu does not ship, 0 failures, over three situations and two seeds), and Swift's own erasure-coding code
(`chunk_transformer`, `ECAppIter`, the reconstructor's rebuild iterator) stores, reads and rebuilds objects
with identical archive bytes. The loaded library is identified from inside the process (`/proc/self/maps`,
file hash) in every run. Not done: no Swift proxy or object server was started, and Swift's unit tests are not
in the package. This was added on 2026-11-28, after the run described under "Status of the final re-run"; the
library sources are the same.

## C8 Robustness (`tests/run_correctness.sh c8`)

* An RVV build with `-fsanitize=undefined -fsanitize-trap=all` runs `gf_region_check` for w = 4/8/16/32 and
  `reed_sol_test_gf` without a trap.
* **No-V fallback:** the RVV binary on a CPU without V detects `rvv=0`, installs the scalar kernels and produces
  the same results (including a jerasure encode/decode). This is the case of a distro binary on a core without V.
* **No vector instruction outside `src/rvv/`:** objdump of every other object of the RVV build finds none (0),
  while the RVV objects contain 434 (positive control; `results/c8_robustness.csv`). The library therefore cannot trap on a core without V.
* VLEN 1024 is part of C1 and C3.

## Ceph build integration (`ceph/run_emulation.sh`)

The real Ceph build logic is evaluated for riscv64: `SIMDExt.cmake` from Ceph main and the vendored-library block
of `src/erasure-code/jerasure/CMakeLists.txt`, with and without `ceph/0001-*.patch`. The resulting
`jerasure_vendored` library is linked into `reed_sol_test_gf`, `gf_unit`, `jerasure_bench` and
`gf_region_check`:

<!-- BEGIN T10 -->
| Ceph CMakeLists.txt | RVV objects | other gf-complete objects with V instructions | runs | notes |
| --- | ---: | ---: | --- | --- |
| patched | 5 | 0 | 37 pass / 0 fail | – |
| unpatched | 0 | 9 | 2 pass / 0 fail | gf_unit 8 A on CPU without V (current Ceph main): SIGILL-preexisting |
| patched-debug | 5 | 0 | 1 pass / 0 fail | detected SIMD (v=true: vlen=256); detected SIMD (v=true: vlen=128) |
<!-- END T10 -->

With the patch, 5 RVV objects are built, no other object contains vector instructions, and all runs pass: VLEN
128/256/512, `GF_COMPLETE_DISABLE_RVV=1`, a CPU without V, and `gf_region_check` with RVV active. The debug
configuration prints `#gf_cpu_supports_riscv_rvv (VLEN=256)` and `(VLEN=128)` on V CPUs and nothing on the no-V
CPU. **Unpatched Ceph main** builds no RVV code, yet applies `-march=rv64gcv_zbc_zvbc` to all of gf-complete:
9 of 11 objects contain auto-vectorized V instructions, and `gf_unit` dies with SIGILL on a CPU without V
(design.md §8).

## Build-system integration (`scripts/check_autotools.sh`, `results/autotools_check.log`)

autoreconf → `configure --host=riscv64-linux-gnu` → make, on a copy of the patched gf-complete. Three
configurations: with a user `CFLAGS=-march=rv64gc_zba_zbb` (must not drop the V `-march` of `src/rvv`), with
`--disable-rvv`, and as an out-of-tree (VPATH) build. Each builds 5 (or 0) RVV objects, has no V instructions
elsewhere, and passes `gf_unit` w=4/8/16/32 on V and no-V CPUs.

## Pre-existing defects found by these tests

| Defect | Found by | Status |
|---|---|---|
| gf-complete `gf_set_region_data()`: regions shorter than their alignment gap read and write past the end (all architectures; `gf_multby_one(src, dest, 1, 1)` with `dest % 8 == 1` segfaults) | C1 guard bytes, reproduced on pristine upstream | fixed (separate commit / `dist/0001-*.patch`) |
| jerasure `Examples/decoder.c`: off-by-one heap overflow of the file-name buffer, aborts under `_FORTIFY_SOURCE=3` | C4 with GCC builds | fixed (example only) |
| Ceph main: V `-march` applied to all of gf-complete on riscv64 → SIGILL on cores without V | Ceph CMake emulation | fixed by `ceph/0001-*.patch` |

## Reproduce

```bash
scripts/fetch_upstream.sh
```

```bash
scripts/run_all.sh build correctness oracles ceph autotools c7 tables
```

# Performance report: gf-complete / jerasure RVV backend

**Bottom line.** On the paths Ceph and OpenStack Swift use, the RVV backend cuts the dynamic instruction count
of GF(2^8) region multiplication from 12.0 to 0.375 instructions per byte at VLEN 256 (32× fewer). Ceph's
default jerasure technique (Reed-Solomon Vandermonde, w=8) drops from 21.5 to 0.87 instructions per data byte
for an RS(7,3) encode (25× fewer) and from 24.3 to 0.90 for decode (27× fewer). The counts fall further with
VLEN, are bit-identical in output at every VLEN, and put riscv64 below x86 SSSE3 and AArch64 NEON running the
same library. They are QEMU instruction counts, the trend metric the competition admits under emulation;
wall-clock on silicon is a procedure ([hardware-run-guide.md](hardware-run-guide.md)), not a result.

Every table below is generated from `results/*.csv` by `docs/gen_tables.py` (`--check` verifies that the
document matches the data).

## Status of the measurements (read this first)

Every number in this report was measured on the final code (commit 8940ae9 and later: the BYTWO_b kernel and the
GCC scheduling pragma in the w=16/w=32 kernels) by one run of `scripts/run_all.sh`: 1,202 count measurements,
0 failed, plus the native x86 timing. Relative to the previous full measurement, the pragma moved exactly the rows
it targets: GCC RVV w=16/w=32 (−12 % to −26 %; e.g. w=32 multiply-XOR at VLEN 256: 1.587 → 1.228). Other rows
moved by at most 0.56 % (most by ≤ 0.02 %), with identical output hashes. A given binary's counts are exactly
repeatable, so this residue comes from rebuilt code outside the kernels (benchmark loop code and allocator paths),
two orders of magnitude below any effect reported here. RAID-6 (`reed_sol_r6_op`) encode reflects the RVV
BYTWO_b kernel: 3.13 → 0.75 instructions per data byte at VLEN 256 (4.2×; 1.7× without the kernel). The two
`memcpy` calls of `reed_sol_r6_encode` stay scalar.

## 1. Method

* **Metric.** Dynamic instructions retired, from QEMU 11.1.3 user mode with the TCG `libinsn` plugin. Under TCG,
  instruction counts are exact and deterministic; wall-clock time is not meaningful.
* **Differencing.** `count(N repetitions) − count(1 repetition)`, divided by `(N − 1) ×` bytes. Process start-up,
  argument parsing, field/table creation and the benchmark's buffer initialisation cancel exactly. Bytes are
  bytes of the region (region kernels) or *data* bytes, `k × chunk` (jerasure encode/decode, the convention of
  `ceph_erasure_code_benchmark`). Region benchmarks change the multiplier every repetition (never 0 or 1);
  jerasure benchmarks re-encode or re-decode the same stripe.
* **Benchmarks.** `bench/gf_region_bench.c` calls `gf->multiply_region.w32` of `gf_init_easy(w)`, which is
  exactly jerasure's field, and `gf_multby_one` for XOR. `bench/jerasure_bench.c` reproduces Ceph's calls
  (`ErasureCodeJerasure.cc`): `jerasure_matrix_encode` / `jerasure_matrix_decode(row_k_ones = 1)` with
  `reed_sol_vandermonde_coding_matrix`; `reed_sol_r6_encode`; and the Cauchy path
  `cauchy_good_general_coding_matrix` → `jerasure_smart_bitmatrix_to_schedule` → `jerasure_schedule_encode` /
  `jerasure_schedule_decode_lazy`. Decode erases the first *m* data chunks (full data reconstruction, the
  expensive case). Chunks are 64-byte aligned, as in Ceph. Every run verifies the decoded data and records a
  hash of the coding chunks: the hashes are identical across scalar, RVV, every VLEN, x86 and AArch64
  (column `output` in the CSVs).
* **Builds** (`scripts/build.sh`): riscv64 GCC 14.2 / clang 18, `-O3 -march=rv64gc_zba_zbb_zbs` for the
  library, plus `rv64gcv_zba_zbb_zbs` for `src/rvv/*.c` only. "scalar" = the same sources without
  `RISCV_RVV`, which is what riscv64 runs today. Default RVV build = LMUL 1, unroll 2. QEMU CPU
  `rv64,v=true,vlen=V,elen=64,zba,zbb,zbs`. x86-64 (GCC 13, `-mssse3 -msse4.2 -mpclmul` + gf-complete's
  `INTEL_*` defines) and AArch64 (GCC 14, `ARM_NEON ARCH_AARCH64` + `src/neon`) builds of the same sources
  run under `qemu-x86_64 -cpu max` / `qemu-aarch64`.
* **Scripts.** `bench/counts.py` (T1–T4, T6–T8; 1,200 measurements, 0 failures), `plugins/rvvclass.c`
  (T6 instruction classes), `bench/run_native_x86.sh` (T5).

## 2. Region kernels

### T1 Region kernels, 1 MiB, instructions per byte (GCC 14)
<!-- BEGIN T1 -->
| kernel (GF_MULT_DEFAULT path) | scalar | RVV 128 | RVV 256 | RVV 512 | RVV 1024 | fewer @128 | fewer @256 | fewer @512 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| w=4 multiply | 7.000 | 0.625 | 0.313 | 0.156 | 0.078 | 11.2× | 22.4× | 44.8× |
| w=4 multiply-xor | 9.000 | 0.750 | 0.375 | 0.188 | 0.094 | 12.0× | 24.0× | 48.0× |
| w=8 multiply | 10.000 | 0.625 | 0.313 | 0.156 | 0.078 | 16.0× | 32.0× | 63.9× |
| w=8 multiply-xor | 12.000 | 0.750 | 0.375 | 0.188 | 0.094 | 16.0× | 32.0× | 64.0× |
| w=16 multiply | 5.504 | 0.783 | 0.392 | 0.197 | 0.099 | 7.0× | 14.0× | 27.9× |
| w=16 multiply-xor | 5.754 | 0.877 | 0.439 | 0.221 | 0.111 | 6.6× | 13.1× | 26.1× |
| w=32 multiply | 7.497 | 2.314 | 1.158 | 0.580 | 0.290 | 3.2× | 6.5× | 12.9× |
| w=32 multiply-xor | 7.747 | 2.455 | 1.228 | 0.615 | 0.308 | 3.2× | 6.3× | 12.6× |
| region XOR (gf_multby_one) | 0.875 | 0.070 | 0.035 | 0.018 | 0.009 | 12.4× | 24.9× | 49.7× |
<!-- END T1 -->

The w=4/w=8 split-table kernels and the XOR kernel scale exactly with VLEN: the per-register-group instruction
sequence is fixed, so doubling VLEN halves the count. w=16 needs 8 gathers per 16-bit word vector and w=32
needs 32 per 32-bit word vector, so they cost more per byte. w=32 additionally reloads the tables that do not
fit in the register file (design.md §5.4). Scalar w=8 is 10/12 instructions per byte: the single-table loop is
one load, one table load and one store per byte plus loop overhead, which GCC and clang do not unroll.

### T1b Region size (VLEN 256)
<!-- BEGIN T1b -->
| kernel | region | scalar | RVV 256 | fewer |
| --- | ---: | ---: | ---: | ---: |
| w=8 multiply-xor | 4 KiB | 12.007 | 0.406 | 29.6× |
| w=8 multiply-xor | 64 KiB | 12.000 | 0.377 | 31.8× |
| w=8 multiply-xor | 1024 KiB | 12.000 | 0.375 | 32.0× |
| w=16 multiply-xor | 4 KiB | 6.841 | 0.873 | 7.8× |
| w=16 multiply-xor | 64 KiB | 5.818 | 0.465 | 12.5× |
| w=16 multiply-xor | 1024 KiB | 5.754 | 0.439 | 13.1× |
| w=32 multiply-xor | 4 KiB | 9.863 | 1.596 | 6.2× |
| w=32 multiply-xor | 64 KiB | 7.871 | 1.250 | 6.3× |
| w=32 multiply-xor | 1024 KiB | 7.747 | 1.228 | 6.3× |
| XOR | 4 KiB | 0.899 | 0.046 | 19.7× |
| XOR | 64 KiB | 0.876 | 0.036 | 24.5× |
| XOR | 1024 KiB | 0.875 | 0.035 | 24.9× |
<!-- END T1b -->

At 4 KiB, the Ceph stripe unit and Swift's smallest fragments, the w=16/32 kernels pay their per-call table
construction (64 and 256 single multiplies), which halves their advantage. The w=8 kernel reads gf-complete's
precomputed tables and keeps its full advantage from 4 KiB up.

### T8 LMUL and unrolling (multiply-XOR, 1 MiB)
<!-- BEGIN T8 -->
| build | w=8 @128 | w=8 @256 | w=8 @512 | w=16 @128 | w=16 @256 | w=16 @512 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GCC 14: LMUL 1, no unroll | 0.875 | 0.438 | 0.219 | 0.877 | 0.439 | 0.221 |
| GCC 14: LMUL 1, unroll 2 (default) | 0.750 | 0.375 | 0.188 | 0.877 | 0.439 | 0.221 |
| GCC 14: LMUL 2 | 0.438 | 0.219 | 0.110 | 0.455 | 0.228 | 0.115 |
| GCC 14: LMUL 4 | 0.219 | 0.110 | 0.055 | 0.455 | 0.228 | 0.115 |
| clang 18: LMUL 1, no unroll | 0.875 | 0.438 | 0.219 | 0.877 | 0.439 | 0.220 |
| clang 18: LMUL 1, unroll 2 (default) | 0.750 | 0.375 | 0.188 | 0.877 | 0.439 | 0.220 |
| clang 18: LMUL 2 | 0.438 | 0.219 | 0.110 | 0.439 | 0.220 | 0.111 |
| clang 18: LMUL 4 | 0.219 | 0.110 | 0.055 | 0.439 | 0.220 | 0.111 |
<!-- END T8 -->

Instruction count falls linearly with LMUL. The default (LMUL 1, 2 groups per iteration) deliberately does not
take the LMUL 4 count, because `vrgather.vv` cost grows with LMUL on real cores (design.md §6). Which variant
is fastest is a per-core hardware question, answered by the `-m1u1/-m2/-m4` builds in the hardware guide. The
w=16 kernel caps its register groups at LMUL 2 (eight resident tables). The LMUL-2 rows include the GCC
scheduling pragma: without it, GCC spilled at LMUL 2 (0.299 instead of 0.228 at VLEN 256).

### T7 Compiler comparison (multiply-XOR, 1 MiB)
<!-- BEGIN T7 -->
| kernel | scalar GCC 14 | scalar clang 18 | RVV128 GCC | RVV128 clang | RVV256 GCC | RVV256 clang | RVV512 GCC | RVV512 clang |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| w=4 multiply-xor | 9.000 | 9.000 | 0.750 | 0.750 | 0.375 | 0.375 | 0.188 | 0.188 |
| w=8 multiply-xor | 12.000 | 12.000 | 0.750 | 0.750 | 0.375 | 0.375 | 0.188 | 0.188 |
| w=16 multiply-xor | 5.754 | 5.878 | 0.877 | 0.877 | 0.439 | 0.439 | 0.221 | 0.220 |
| w=32 multiply-xor | 7.747 | 10.226 | 2.455 | 2.408 | 1.228 | 1.204 | 0.615 | 0.603 |
| XOR | 0.875 | 0.875 | 0.070 | 0.070 | 0.035 | 0.035 | 0.018 | 0.018 |
<!-- END T7 -->

With the scheduling pragma in the w=16/w=32 files (design.md §5.4), GCC 14 and clang 18 are within 5 % on every
RVV multiply kernel for regions of 64 KiB–1 MiB (at most 4.5 %, w=32 at VLEN 128). On 4 KiB regions the per-call
entry code differs more, up to 25 % for region XOR, whose total is tiny (0.019 vs 0.015 instructions per byte at
VLEN 1024). Before it, GCC's w=32 kernel needed 1.59 instructions/byte at VLEN 256 (29 % more than clang),
because its first scheduling pass doubled the table reloads. As a *scalar* compiler GCC is the better of the two
on w=32 (7.7 vs 10.2).

### T6 Instruction classes (rvvclass plugin, 1 MiB)
<!-- BEGIN T6 -->
| build | VLEN | kernel | total/byte | scalar | vsetvl | vector load | vector store | vrgather | other vector |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| clang | 128 | w8 xor1 | 0.750 | 0.188 (25%) | 0.000 (0%) | 0.125 (17%) | 0.062 (8%) | 0.125 (17%) | 0.250 (33%) |
| clang | 256 | w8 xor1 | 0.375 | 0.094 (25%) | 0.000 (0%) | 0.062 (17%) | 0.031 (8%) | 0.062 (17%) | 0.125 (33%) |
| clang | 512 | w8 xor1 | 0.188 | 0.047 (25%) | 0.000 (0%) | 0.031 (17%) | 0.016 (8%) | 0.031 (17%) | 0.062 (33%) |
| clang-m1u1 | 128 | w8 xor1 | 0.875 | 0.250 (29%) | 0.062 (7%) | 0.125 (14%) | 0.062 (7%) | 0.125 (14%) | 0.250 (29%) |
| clang-m1u1 | 256 | w8 xor1 | 0.438 | 0.125 (29%) | 0.031 (7%) | 0.062 (14%) | 0.031 (7%) | 0.062 (14%) | 0.125 (29%) |
| clang-m1u1 | 512 | w8 xor1 | 0.219 | 0.063 (29%) | 0.016 (7%) | 0.031 (14%) | 0.016 (7%) | 0.031 (14%) | 0.062 (29%) |
| clang-m2 | 128 | w8 xor1 | 0.438 | 0.125 (29%) | 0.031 (7%) | 0.062 (14%) | 0.031 (7%) | 0.062 (14%) | 0.125 (29%) |
| clang-m2 | 256 | w8 xor1 | 0.219 | 0.063 (29%) | 0.016 (7%) | 0.031 (14%) | 0.016 (7%) | 0.031 (14%) | 0.062 (29%) |
| clang-m2 | 512 | w8 xor1 | 0.110 | 0.031 (29%) | 0.008 (7%) | 0.016 (14%) | 0.008 (7%) | 0.016 (14%) | 0.031 (28%) |
| clang-m4 | 128 | w8 xor1 | 0.219 | 0.063 (29%) | 0.016 (7%) | 0.031 (14%) | 0.016 (7%) | 0.031 (14%) | 0.062 (29%) |
| clang-m4 | 256 | w8 xor1 | 0.110 | 0.031 (29%) | 0.008 (7%) | 0.016 (14%) | 0.008 (7%) | 0.016 (14%) | 0.031 (28%) |
| clang-m4 | 512 | w8 xor1 | 0.055 | 0.016 (29%) | 0.004 (7%) | 0.008 (14%) | 0.004 (7%) | 0.008 (14%) | 0.016 (28%) |
| gcc | 128 | w16 xor1 | 0.877 | 0.127 (14%) | 0.031 (4%) | 0.062 (7%) | 0.031 (4%) | 0.250 (29%) | 0.375 (43%) |
| gcc | 256 | w16 xor1 | 0.439 | 0.064 (15%) | 0.016 (4%) | 0.031 (7%) | 0.016 (4%) | 0.125 (28%) | 0.188 (43%) |
| gcc | 512 | w16 xor1 | 0.221 | 0.033 (15%) | 0.008 (4%) | 0.016 (7%) | 0.008 (4%) | 0.062 (28%) | 0.094 (43%) |
| gcc | 128 | w32 xor1 | 2.455 | 1.001 (41%) | 0.016 (1%) | 0.297 (12%) | 0.016 (1%) | 0.500 (20%) | 0.625 (25%) |
| gcc | 256 | w32 xor1 | 1.228 | 0.501 (41%) | 0.008 (1%) | 0.148 (12%) | 0.008 (1%) | 0.250 (20%) | 0.312 (25%) |
| gcc | 512 | w32 xor1 | 0.615 | 0.251 (41%) | 0.004 (1%) | 0.074 (12%) | 0.004 (1%) | 0.125 (20%) | 0.156 (25%) |
| gcc | 128 | w4 xor1 | 0.750 | 0.188 (25%) | 0.000 (0%) | 0.125 (17%) | 0.062 (8%) | 0.125 (17%) | 0.250 (33%) |
| gcc | 256 | w4 xor1 | 0.375 | 0.094 (25%) | 0.000 (0%) | 0.062 (17%) | 0.031 (8%) | 0.062 (17%) | 0.125 (33%) |
| gcc | 512 | w4 xor1 | 0.188 | 0.047 (25%) | 0.000 (0%) | 0.031 (17%) | 0.016 (8%) | 0.031 (17%) | 0.062 (33%) |
| gcc | 128 | w8 XOR xor1 | 0.070 | 0.031 (44%) | 0.008 (11%) | 0.016 (22%) | 0.008 (11%) | 0.000 (0%) | 0.008 (11%) |
| gcc | 256 | w8 XOR xor1 | 0.035 | 0.016 (45%) | 0.004 (11%) | 0.008 (22%) | 0.004 (11%) | 0.000 (0%) | 0.004 (11%) |
| gcc | 512 | w8 XOR xor1 | 0.018 | 0.008 (45%) | 0.002 (11%) | 0.004 (22%) | 0.002 (11%) | 0.000 (0%) | 0.002 (11%) |
| gcc | 128 | w8 xor0 | 0.625 | 0.188 (30%) | 0.000 (0%) | 0.062 (10%) | 0.062 (10%) | 0.125 (20%) | 0.188 (30%) |
| gcc | 256 | w8 xor0 | 0.313 | 0.094 (30%) | 0.000 (0%) | 0.031 (10%) | 0.031 (10%) | 0.062 (20%) | 0.094 (30%) |
| gcc | 512 | w8 xor0 | 0.156 | 0.047 (30%) | 0.000 (0%) | 0.016 (10%) | 0.016 (10%) | 0.031 (20%) | 0.047 (30%) |
| gcc | 128 | w8 xor1 | 0.750 | 0.188 (25%) | 0.000 (0%) | 0.125 (17%) | 0.062 (8%) | 0.125 (17%) | 0.250 (33%) |
| gcc | 256 | w8 xor1 | 0.375 | 0.094 (25%) | 0.000 (0%) | 0.062 (17%) | 0.031 (8%) | 0.062 (17%) | 0.125 (33%) |
| gcc | 512 | w8 xor1 | 0.188 | 0.047 (25%) | 0.000 (0%) | 0.031 (17%) | 0.016 (8%) | 0.031 (17%) | 0.062 (33%) |
<!-- END T6 -->

In the default w=8 multiply-XOR kernel a quarter of the instructions are scalar (pointer and length updates and
the loop branch, amortised over two register groups), and `vsetvl` disappears from the main loop (VLMAX is set
once outside it). Without unrolling the scalar share is 29 % and every iteration carries one `vsetvl`. The class
mix is the same at every LMUL, only the count per byte changes. Gathers are 2 per register group at w=8, 8 at
w=16 and 32 at w=32.

## 3. jerasure encode / decode (what Ceph and Swift execute)

### T2 Instructions per data byte, 1 MiB chunks
<!-- BEGIN T2 -->
| technique (k+m), 1 MiB chunks | phase | scalar | RVV 128 | RVV 256 | RVV 512 | fewer @128 | fewer @256 | fewer @512 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| RS-Vandermonde w=8 (2+2) | encode | 6.89 | 0.86 | 0.66 | 0.56 | 8.0× | 10.5× | 12.4× |
| RS-Vandermonde w=8 (2+2) | decode | 11.82 | 1.11 | 0.75 | 0.56 | 10.7× | 15.9× | 20.9× |
| RS-Vandermonde w=8 (4+2) | encode | 9.88 | 0.84 | 0.53 | 0.38 | 11.7× | 18.5× | 26.0× |
| RS-Vandermonde w=8 (4+2) | decode | 12.35 | 0.96 | 0.58 | 0.39 | 12.8× | 21.4× | 32.0× |
| RS-Vandermonde w=8 (7+3) | encode | 21.52 | 1.54 | 0.87 | 0.53 | 14.0× | 24.8× | 40.5× |
| RS-Vandermonde w=8 (7+3) | decode | 24.31 | 1.66 | 0.90 | 0.51 | 14.7× | 27.1× | 47.3× |
| RS-Vandermonde w=8 (8+3) | encode | 21.94 | 1.54 | 0.86 | 0.51 | 14.2× | 25.6× | 42.7× |
| RS-Vandermonde w=8 (8+3) | decode | 24.38 | 1.65 | 0.88 | 0.50 | 14.8× | 27.6× | 48.8× |
| RS-Vandermonde w=8 (10+4) | encode | 33.37 | 2.27 | 1.23 | 0.70 | 14.7× | 27.2× | 47.4× |
| RS-Vandermonde w=8 (10+4) | decode | 36.30 | 2.39 | 1.25 | 0.68 | 15.2× | 29.1× | 53.5× |
| RS-Vandermonde w=16 (4+2) | encode | 5.20 | 0.94 | 0.58 | 0.41 | 5.5× | 8.9× | 12.8× |
| RS-Vandermonde w=16 (4+2) | decode | 6.54 | 1.10 | 0.65 | 0.42 | 6.0× | 10.1× | 15.6× |
| RS-Vandermonde w=16 (7+3) | encode | 10.81 | 1.76 | 0.98 | 0.59 | 6.1× | 11.1× | 18.4× |
| RS-Vandermonde w=16 (7+3) | decode | 12.32 | 1.92 | 1.03 | 0.58 | 6.4× | 12.0× | 21.2× |
| RS-Vandermonde w=32 (4+2) | encode | 6.70 | 2.12 | 1.17 | 0.70 | 3.2× | 5.7× | 9.6× |
| RS-Vandermonde w=32 (4+2) | decode | 8.49 | 2.67 | 1.43 | 0.81 | 3.2× | 5.9× | 10.5× |
| RS-Vandermonde w=32 (7+3) | encode | 14.24 | 4.46 | 2.33 | 1.26 | 3.2× | 6.1× | 11.3× |
| RS-Vandermonde w=32 (7+3) | decode | 16.32 | 5.06 | 2.60 | 1.37 | 3.2× | 6.3× | 11.9× |
| RAID-6 reed_sol_r6_op (4+2) | encode | 3.13 | 1.27 | 0.75 | 0.49 | 2.5× | 4.2× | 6.4× |
| RAID-6 reed_sol_r6_op (4+2) | decode | 12.35 | 0.96 | 0.58 | 0.39 | 12.8× | 21.4× | 32.0× |
| cauchy_good w=8 ps=2048 (2+2) | encode | 1.64 | 0.67 | 0.63 | 0.61 | 2.4× | 2.6× | 2.7× |
| cauchy_good w=8 ps=2048 (2+2) | decode | 2.06 | 0.89 | 0.83 | 0.81 | 2.3× | 2.5× | 2.5× |
| cauchy_good w=8 ps=2048 (4+2) | encode | 2.05 | 0.52 | 0.46 | 0.42 | 3.9× | 4.5× | 4.8× |
| cauchy_good w=8 ps=2048 (4+2) | decode | 2.46 | 0.67 | 0.60 | 0.56 | 3.6× | 4.1× | 4.4× |
| cauchy_good w=8 ps=2048 (7+3) | encode | 6.14 | 1.11 | 0.90 | 0.79 | 5.5× | 6.8× | 7.8× |
| cauchy_good w=8 ps=2048 (7+3) | decode | 9.34 | 1.73 | 1.40 | 1.24 | 5.4× | 6.7× | 7.5× |
| cauchy_good w=8 ps=2048 (8+3) | encode | 6.33 | 1.12 | 0.90 | 0.79 | 5.6× | 7.1× | 8.1× |
| cauchy_good w=8 ps=2048 (8+3) | decode | 9.27 | 1.69 | 1.37 | 1.20 | 5.5× | 6.8× | 7.7× |
| cauchy_good w=8 ps=2048 (10+4) | encode | 9.56 | 1.62 | 1.28 | 1.11 | 5.9× | 7.5× | 8.6× |
| cauchy_good w=8 ps=2048 (10+4) | decode | 12.17 | 2.19 | 1.76 | 1.54 | 5.6× | 6.9× | 7.9× |
<!-- END T2 -->

* **Reed-Solomon (Ceph's default `reed_sol_van`; Swift's `jerasure_rs_vand`).** The reduction grows with k:
  each coding row is one `memcpy` of the first data chunk (the matrix entry 1) plus k − 1
  multiply-accumulates, and only the latter are vectorized. glibc's riscv64 `memcpy` stays scalar, as the plan
  anticipated, and the effect is largest for k = 2.
* **Cauchy / bit-matrix codes** are pure region XOR plus jerasure's schedule bookkeeping. The XOR itself drops
  25× (T1), but the scheduling and per-packet call overhead remain, so encode improves 2.6–7.4×.
* **w=16 and w=32 Reed-Solomon** gain 9–12× and 4.6–4.9× at VLEN 256 (5.5–6.4× and 2.5× at VLEN 128),
  following T1.
* **RAID-6 (`reed_sol_r6_op`)** encode is P = XOR of the data plus Q by repeated multiply-by-2 through a
  `GF_MULT_BYTWO_b` field, served by the RVV BYTWO_b kernel (design.md §5.5); the two `memcpy` calls stay
  scalar, so encode gains 4.2× at VLEN 256. Decode is a matrix decode, i.e. the split-table kernel.

### T2b Chunk size (k=7, m=3, VLEN 256)
<!-- BEGIN T2b -->
| technique | chunk | phase | scalar | RVV 256 | fewer |
| --- | ---: | --- | ---: | ---: | ---: |
| reed_sol_van (7+3) | 4 KiB | encode | 21.60 | 0.99 | 21.8× |
| reed_sol_van (7+3) | 4 KiB | decode | 24.67 | 1.30 | 19.0× |
| reed_sol_van (7+3) | 64 KiB | encode | 21.52 | 0.87 | 24.6× |
| reed_sol_van (7+3) | 64 KiB | decode | 24.33 | 0.92 | 26.5× |
| reed_sol_van (7+3) | 1024 KiB | encode | 21.52 | 0.87 | 24.8× |
| reed_sol_van (7+3) | 1024 KiB | decode | 24.31 | 0.90 | 27.1× |
| cauchy_good (7+3, ps=512) | 4 KiB | encode | 7.80 | 2.38 | 3.3× |
| cauchy_good (7+3, ps=512) | 4 KiB | decode | 32.98 | 24.75 | 1.3× |
| cauchy_good (7+3, ps=2048) | 64 KiB | encode | 6.14 | 0.90 | 6.8× |
| cauchy_good (7+3, ps=2048) | 64 KiB | decode | 10.59 | 2.65 | 4.0× |
| cauchy_good (7+3, ps=2048) | 1024 KiB | encode | 6.14 | 0.90 | 6.8× |
| cauchy_good (7+3, ps=2048) | 1024 KiB | decode | 9.34 | 1.40 | 6.7× |
<!-- END T2b -->

Cauchy decode of 4 KiB chunks is dominated by `jerasure_schedule_decode_lazy` rebuilding the decoding matrix
and schedule on every call (scalar, O(k²w²)), which the RVV kernels do not touch. Ceph uses it this way, so
this is a candidate for caching on the Ceph side, outside this library.

### T11 Against ISA-L's RVV assembly (Reed-Solomon encode, instructions per data byte)

ISA-L is the erasure-code library with a finished RVV port (hand-written assembly, `erasure_code/riscv64/`), and
Ceph's current default plugin on new pools. It is the natural yardstick, so the same encode was counted with both
libraries: `bench/isal_bench.c` calls ISA-L the way Ceph's `isa` plugin does for `reed_sol_van`
(`gf_gen_rs_matrix`, `ec_init_tables`, `ec_encode_data`), `bench/jerasure_bench.c` calls jerasure the way Ceph's
`jerasure` plugin does. "No V" is the code each library runs on a CPU without the vector extension (ISA-L: its C
base code; this work: the scalar gf-complete).

<!-- BEGIN T11 -->
| RS encode (k+m, chunk) | ISA-L no V | ISA-L RVV 128 | 256 | 512 | this work no V | this work RVV 128 | 256 | 512 | ISA-L / this work @128 | @256 | @512 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2+2, 1 MiB | 45.42 | 2.125 | 1.062 | 0.531 | 6.89 | 0.864 | 0.659 | 0.556 | 2.46 | 1.61 | 0.96 |
| 4+2, 1 MiB | 41.18 | 1.875 | 0.938 | 0.469 | 9.88 | 0.842 | 0.534 | 0.381 | 2.23 | 1.75 | 1.23 |
| 7+3, 1 MiB | 58.63 | 2.295 | 1.147 | 0.574 | 21.52 | 1.541 | 0.868 | 0.531 | 1.49 | 1.32 | 1.08 |
| 8+3, 1 MiB | 58.18 | 2.273 | 1.137 | 0.568 | 21.94 | 1.544 | 0.857 | 0.514 | 1.47 | 1.33 | 1.11 |
| 10+4, 1 MiB | 76.45 | 2.769 | 1.384 | 0.692 | 33.37 | 2.270 | 1.226 | 0.704 | 1.22 | 1.13 | 0.98 |
| 2+2, 4 KiB | 45.43 | 2.133 | 1.071 | 0.540 | 6.98 | 0.958 | 0.753 | 0.651 | 2.23 | 1.42 | 0.83 |
| 4+2, 4 KiB | 41.18 | 1.879 | 0.942 | 0.473 | 9.95 | 0.928 | 0.620 | 0.466 | 2.03 | 1.52 | 1.01 |
| 7+3, 4 KiB | 58.64 | 2.297 | 1.150 | 0.576 | 21.60 | 1.662 | 0.989 | 0.652 | 1.38 | 1.16 | 0.88 |
| 8+3, 4 KiB | 58.18 | 2.276 | 1.139 | 0.571 | 22.02 | 1.665 | 0.978 | 0.634 | 1.37 | 1.16 | 0.90 |
| 10+4, 4 KiB | 76.46 | 2.771 | 1.386 | 0.694 | 33.47 | 2.429 | 1.385 | 0.863 | 1.14 | 1.00 | 0.80 |
<!-- END T11 -->

Source: `results/isal_compare.csv` (`bench/run_isal_compare.sh`; ISA-L `ab01645`, GCC 14, same counting method as T2).

How to read it, and what it does not say:

* At VLEN 128 jerasure on the RVV gf-complete executes 1.1 to 2.5 times fewer instructions than ISA-L's
  assembly in every shape measured; at VLEN 256 between the same number (10+4 with 4 KiB chunks) and 1.75
  times fewer; at VLEN 512 the two are within 25 % of each other, in either direction.
  ISA-L's cost per data byte halves exactly with VLEN (its loop is all vector code); ours has a part that does
  not shrink, the scalar `memcpy` of glibc that jerasure uses for the matrix entries equal to 1 (section 3).
* The comparison is not like for like in one respect that favours this work: jerasure's Vandermonde matrix has a
  first row and a first column of ones, so `m + k - 1` of the `k * m` products are a copy or an XOR; ISA-L's
  kernels multiply every product, ones included.
* It is not like for like in a second respect that favours ISA-L on hardware and that an instruction count
  cannot show: ISA-L's `gf_Nvect_dot_prod` kernels read each data chunk once and write each coding chunk once,
  while jerasure makes one pass over the coding chunk per data chunk (it is read and written `k` times). For
  chunks larger than the cache the memory traffic, not the instruction count, sets the speed.
* Without V the order is the other way round and the gap is large: ISA-L's C base code needs 41 to 76
  instructions per data byte, scalar jerasure 7 to 33.
* What the table establishes: with this work, a pool or a Swift policy that has to stay on jerasure executes
  about as many instructions per byte on RISC-V as it would with ISA-L's RVV code, or fewer. It does not
  establish which of the two is faster on a board.

## 4. Cross-architecture comparison (same sources, same benchmarks)

### T4 Instructions per byte / per data byte (1 MiB; GCC; x86-64 and AArch64 under QEMU)
<!-- BEGIN T4 -->
| build (same sources, GCC) | w=8 mul-xor | w=16 mul-xor | w=32 mul-xor | XOR | RS 7+3 enc | RS 7+3 dec | cauchy 7+3 enc | cauchy 7+3 dec |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| x86-64 scalar | 8.000 | 4.942 | 7.002 | 0.438 | 14.13 | 16.39 | 3.38 | 5.16 |
| x86-64 SSSE3/PCLMUL | 1.063 | 1.596 | 3.143 | 0.438 | 2.24 | 2.50 | 3.29 | 5.02 |
| AArch64 scalar | 11.000 | 3.754 | 6.996 | 0.438 | 19.23 | 21.80 | 3.26 | 4.98 |
| AArch64 NEON | 0.750 | 0.783 | 1.735 | 0.438 | 1.66 | 1.84 | 3.19 | 4.88 |
| riscv64 scalar | 12.000 | 5.754 | 7.747 | 0.875 | 21.52 | 24.31 | 6.14 | 9.34 |
| riscv64 RVV 128 | 0.750 | 0.877 | 2.455 | 0.070 | 1.54 | 1.66 | 1.11 | 1.73 |
| riscv64 RVV 256 | 0.375 | 0.439 | 1.228 | 0.035 | 0.87 | 0.90 | 0.90 | 1.40 |
| riscv64 RVV 512 | 0.188 | 0.221 | 0.615 | 0.018 | 0.53 | 0.51 | 0.79 | 1.24 |
<!-- END T4 -->

Without RVV, riscv64 needed the most instructions on every row. With RVV at VLEN 128, the same register width
as SSE and NEON, it needs fewer than both for RS encode and decode. At VLEN 256 (SpacemiT K1/X60) it needs
2.6× fewer than x86 SSSE3 for RS(7,3) encode. Caveats: instruction counts compare work, not time; x86
instructions are not RISC-V instructions; and SSE/NEON registers are 128-bit. The x86 and AArch64 compilers
auto-vectorize the "scalar" region XOR with their baseline SIMD (SSE2 and ASIMD are mandatory there), which is
why their scalar and SIMD XOR rows are equal.

### T5 Native x86-64 wall-clock (same library, SSSE3 vs scalar)
<!-- BEGIN T5 -->
| benchmark (native x86-64, one pinned thread) | scalar MB/s (min–max) | SSSE3 MB/s (min–max) | time ratio | instruction ratio (T4) |
| --- | ---: | ---: | ---: | ---: |
| region multiply-xor w=8 1 MiB | 1110 (790.0-1232.9) | 13430 (5830.0-15733.7) | 12.1x | 7.5× |
| region multiply-xor w=16 1 MiB | 2384 (2036.5-2522.6) | 6023 (4914.4-7681.6) | 2.5x | 3.1× |
| region multiply-xor w=32 1 MiB | 2296 (1527.8-2543.1) | 3979 (2930.1-4518.7) | 1.7x | 2.2× |
| region XOR 1 MiB | 20698 (12732.8-25008.1) | 18214 (12239.2-25174.4) | 0.9x | 1.0× |
| jerasure reed_sol_van 7+3 1 MiB chunks encode | 524 (389.1-679.0) | 3323 (3042.9-3887.2) | 6.3x | 6.3× |
| jerasure reed_sol_van 7+3 1 MiB chunks decode | 531 (323.6-590.7) | 3700 (1958.7-4255.6) | 7.0x | 6.6× |
| jerasure cauchy_good 7+3 1 MiB chunks encode | 3641 (2673.4-4038.9) | 3802 (2616.9-4630.3) | 1.0x | 1.0× |
| jerasure cauchy_good 7+3 1 MiB chunks decode | 2587 (1567.8-2784.7) | 2639 (1604.1-2729.9) | 1.0x | 1.0× |

Host: Intel(R) Xeon(R) Processor @ 2.10GHz; median of 9 interleaved runs per build.
<!-- END T5 -->

This is real silicon: the container's x86 host, one pinned thread. The two builds are run alternately so that
drift on the shared cloud host affects both alike (`bench/run_native_x86.sh`). It is the only wall-clock evidence
available here for what a `pshufb`/`vrgather`-class split-table kernel buys over gf-complete's scalar code, and
the relationship it shows is the useful part. Where the SIMD kernel replaces table lookups (w=8, RS encode and
decode), **the time ratio matches or exceeds the instruction-count ratio** (w=8: about 12× in time against 7.5× in
instructions). The scalar loop's dependent table loads cost more than one cycle each, while the SIMD kernel's
instructions each do a register's worth of work. For w=16/32 the time ratio is somewhat below the instruction
ratio. Region XOR and the Cauchy (pure XOR) techniques show 1.0× in both columns: on x86-64, SSE2 is part of the
baseline ISA and GCC auto-vectorizes gf-complete's scalar XOR loop, so there is nothing to gain there. On riscv64
the baseline has no vector unit, so the scalar XOR stays scalar (T1: 0.875 → 0.035 instructions per byte). This is a shared
cloud VM. Single runs spread by ±15–25%, and medians moved by up to 25% between repetitions of the script (w=8
SSSE3 medians of 10.6, 13.3 and 13.4 GB/s in three runs), so read the time ratios as ±25%. The instruction ratios are exact. Whether
RISC-V cores show the same instruction-to-time relationship is the open hardware question: on cores with cheap
LMUL-1 `vrgather.vv` it should look like x86's w=8 row. The hardware guide has the procedure.

## 5. Expectations vs measurements (from PLAN.md §8 P4)

| Plan expectation | Measured |
|---|---|
| region w=8: 8.0 → 0.875 / 0.437 / 0.218 insns/byte (VLEN 128/256/512, prototype, LMUL 1) | library scalar is 10.0 (multiply) / 12.0 (multiply-XOR) with GCC 14 (the prototype's 8.0 used GCC 15.3); RVV 0.625/0.313/0.156 (multiply) and 0.750/0.375/0.188 (multiply-XOR) with unroll 2; LMUL 1 without unroll reproduces the prototype exactly (T8) |
| jerasure encode (4+2) ≈ 22 → ≈ 2.5–3.5 at VLEN 256 | the plan's 22 was encode+decode: measured 9.88 + 12.35 = 22.2 scalar → 0.53 + 0.58 = 1.11 at VLEN 256 (20×), better than expected |
| Cauchy/XOR paths: ~0.6 → ~0.03 insns/byte | region XOR 0.875 → 0.035 at VLEN 256; Cauchy encode 4+2: 2.05 → 0.46 per data byte (scheduling overhead remains) |
| hardware: 4–8× encode throughput on cores with cheap LMUL-1 `vrgather` | not measurable here; procedure in hardware-run-guide.md. The x86 analogue (T5): SSSE3 vs scalar RS(7,3) encode is about 6–7× faster in time for 6.3× fewer instructions |

## 6. Reproduce

```bash
scripts/build.sh all && plugins/build.sh
```

```bash
python3 bench/counts.py all
```

```bash
bench/run_isal_compare.sh
```

```bash
bench/run_native_x86.sh
```

```bash
python3 docs/gen_tables.py
```

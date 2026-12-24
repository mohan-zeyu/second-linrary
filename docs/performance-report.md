# Performance report: gf-complete / jerasure RVV backend

**Bottom line.** Ceph's default code, Reed-Solomon 7+3 with 4 KiB chunks, needs an estimated 0.7 to 1.2 cycles per byte of data to encode on four
RISC-V cores with published instruction costs. That is 8 to 13 times less than the scalar code that riscv64 runs today, and 1.6 to 1.8 times less than the
second round of this work. RAID-6 and the Cauchy codes gain more over the second round (2 to 5 times), and so does the repair of one block when several are missing (3 to 29 times). A single
region multiplication, which the first two rounds were about, is as fast as before. Decoding a few hundred bytes with only two data devices takes up to 36 % longer than in the second round (table E2).

These ratios leave out the time that data takes from and to DRAM, of which there is now much less (table E4), and they assume that the units of a core do not work at the same time. If they overlapped
perfectly, 1.6 to 1.8 would be 1.1 to 2.2 (table E6).

The estimates are not times. No RISC-V hardware was available; the procedure for a board is in [hardware-run-guide.md](hardware-run-guide.md).

Every table below is generated from `results/*.csv` by `docs/gen_tables.py` (`--check` verifies that the document matches the data).

## 1. Two metrics, and what each of them hides

**Estimated cycles** (sections 2 and 3; `bench/cycles.py`, `results/cycles.csv`). `plugins/rvvcost.c`, a QEMU plugin, charges every executed vector instruction the
reciprocal throughput that was *measured* on the core for its mnemonic, element width and register group; the values come from the result pages of rvv-bench
(`plugins/costs/*.tsv`, made by `plugins/make_costs.py`). It simulates L1, L2 and TLB on the real addresses.

| core | order | VLEN | L1 data | L2 | assumed scalar costs: integer, memory, branch |
|---|---|---|---|---|---|
| SpacemiT X60 (K1) | in order | 256 | 32 KiB, 4 ways | 512 KiB | 0.5, 1, 1 |
| T-Head C920v2 (SG2044) | out of order | 128 | 64 KiB, 2 ways | 2 MiB | 0.33, 0.5, 1 |
| SpacemiT X100 (K3) | out of order | 256 | 64 KiB, 4 ways | 4 MiB | 0.25, 0.5, 1 |
| SiFive P870 | out of order | 128 | 64 KiB, 8 ways (assumed) | 2 MiB (assumed) | 0.17, 0.33, 0.5 |

The number in the tables is the sum of all costs, as if one instruction followed the other. It contains no latencies, no overlap of units and no time for cache misses, which
are counted separately. So a program that reads the same region several times is *under*estimated. Table E6 shows how much the ratios depend on the assumption about overlap.

**Instructions** (sections 4 to 6; `bench/counts.py`). The dynamic instruction count of QEMU's `libinsn` plugin: exact, repeatable, and the metric that the competition admits under
emulation. The first two rounds used only this one. It charges a load of four registers, a segment load with four fields and a scalar addition alike, and does not see how
often a region goes through the caches. **The number of instructions per byte was therefore a poor guide to what was left to gain**: by count, encoders were 25 times better than scalar code and seemed finished, while
40 to 55 % of the estimated cycles of a 7+3 encoder went into loads and stores (table E4), without the time of cache misses.

*Differencing.* Both metrics are the difference between a run with N repetitions and one with fewer, divided by the additional repetitions: start-up, creation of fields and
tables, and the set-up of the benchmark cancel. "Per byte of data" means per byte of the k data regions, as in `ceph_erasure_code_benchmark`. Every run of an encoder or decoder of jerasure compares its
results (`ok`, `verify=OK`) before its number is used. The runs for single regions and for ISA-L are not checked here; the correctness report covers those functions (C1, C5, C10).

*Builds* (`scripts/build.sh`). GCC 14.2 and clang 18, `-O3 -march=rv64gc_zba_zbb_zbs`, with `rv64gcv_zba_zbb_zbs` for `src/rvv/*.c` only. "Scalar" is the same source without `RISCV_RVV`, what riscv64
runs today. "Second round" is commit dcfccda, built with the same compiler and flags. x86-64: GCC 13, `-mssse3 -msse4.2 -mpclmul`; AArch64: GCC 14 with `src/neon`.

## 2. Whole calls: estimated cycles

`bench/ec_shapes.c` makes the calls of Ceph's `jerasure` plugin (page-aligned chunks), of liberasurecode for OpenStack Swift (1 MiB segments, fragments behind an 80-byte header) and of
programs that protect network packets.

### E1 Encoding
<!-- BEGIN E1 -->
| encode | region | cycles per byte of data | times faster than scalar code | than the second round |
| --- | --- | ---: | ---: | ---: |
| Reed-Solomon w=8, 2+2 | 4 KiB | 0.74 / 0.60 / 0.46 / 0.46 | 6.8 / 5.2 / 6.1 / 3.9 | 1.30 / 1.09 / 1.22 / 1.25 |
| Reed-Solomon w=8, 4+2 | 4 KiB | 0.77 / 0.57 / 0.46 / 0.48 | 9.3 / 7.7 / 8.6 / 5.3 | 1.37 / 1.35 / 1.38 / 1.52 |
| Reed-Solomon w=8, 7+3 | 4 KiB | 1.19 / 0.77 / 0.69 / 0.70 | 12.9 / 12.5 / 12.5 / 7.8 | 1.56 / 1.78 / 1.66 / 1.70 |
| Reed-Solomon w=8, 8+3 | 4 KiB | 1.20 / 0.77 / 0.69 / 0.71 | 13.0 / 12.7 / 12.8 / 7.9 | 1.57 / 1.80 / 1.67 / 1.72 |
| Reed-Solomon w=8, 8+4 | 4 KiB | 1.63 / 0.99 / 0.92 / 0.93 | 14.2 / 14.6 / 14.2 / 8.8 | 1.64 / 1.95 / 1.77 / 1.74 |
| Reed-Solomon w=8, 10+4 | 4 KiB | 1.64 / 0.99 / 0.92 / 0.94 | 14.5 / 15.0 / 14.4 / 8.9 | 1.64 / 1.98 / 1.78 / 1.76 |
| Reed-Solomon w=8, 2+1 | 128 B | 1.49 / 0.93 / 0.93 / 0.68 | 1.1 / 1.2 / 1.1 / 1.0 | 1.02 / 0.96 / 0.95 / 0.95 |
| Reed-Solomon w=8, 2+2 | 512 B | 1.17 / 0.88 / 0.71 / 0.62 | 4.6 / 3.8 / 4.2 / 3.1 | 1.23 / 1.12 / 1.20 / 1.26 |
| Reed-Solomon w=8, 7+3 | 128 B | 2.53 / 1.63 / 1.49 / 1.18 | 6.8 / 6.6 / 6.5 / 5.3 | 2.22 / 2.37 / 2.46 / 2.51 |
| Reed-Solomon w=8, 7+3 | 512 B | 1.50 / 0.96 / 0.87 / 0.81 | 10.5 / 10.2 / 10.2 / 6.9 | 1.78 / 2.00 / 1.92 / 1.97 |
| Reed-Solomon w=8, 7+3 | 64 KiB | 1.15 / 0.74 / 0.66 / 0.69 | 13.3 / 12.9 / 13.0 / 7.9 | 1.53 / 1.74 / 1.61 / 1.66 |
| Reed-Solomon w=8, 7+3 | 1 MiB | 1.15 / 0.74 / 0.66 / 0.69 | 13.3 / 12.9 / 13.0 / 7.9 | 1.52 / 1.73 / 1.61 / 1.66 |
| Reed-Solomon w=8, 10+4 | 1 MiB | 1.59 / 0.96 / 0.89 / 0.93 | 14.9 / 15.4 / 14.9 / 9.1 | 1.59 / 1.93 / 1.72 / 1.70 |
| Reed-Solomon w=16, 4+2 | 4 KiB | 1.35 / 0.84 / 0.83 / 0.83 | 3.0 / 3.0 / 2.6 / 1.7 | 1.27 / 1.28 / 1.24 / 1.22 |
| Reed-Solomon w=16, 10+4 | 4 KiB | 3.56 / 2.19 / 1.97 / 2.01 | 3.6 / 3.6 / 3.4 / 2.2 | 1.43 / 1.39 / 1.55 / 1.34 |
| Reed-Solomon w=16, 10+4 (Swift) | 104,858 B | 3.34 / 2.09 / 1.84 / 1.94 | 3.2 / 3.1 / 3.0 / 1.9 | 1.26 / 1.20 / 1.40 / 1.22 |
| Reed-Solomon w=16, 2+2 | 4 KiB | 1.07 / 0.73 / 0.68 / 0.77 | 2.7 / 2.5 / 2.3 / 1.3 | 1.31 / 1.18 / 1.21 / 0.99 |
| Reed-Solomon w=32, 7+3 | 4 KiB | 5.21 / 3.18 / 2.88 / 3.02 | 2.0 / 2.1 / 2.0 / 1.2 | 1.07 / 1.12 / 1.06 / 1.08 |
| Reed-Solomon w=32, 7+3 | 64 KiB | 4.86 / 3.03 / 2.69 / 2.90 | 1.6 / 1.6 / 1.6 / 1.0 | 1.03 / 1.07 / 1.03 / 1.06 |
| RAID-6 w=8, 4+2 | 4 KiB | 0.34 / 0.29 / 0.23 / 0.35 | 7.1 / 5.2 / 5.8 / 2.5 | 3.53 / 3.74 / 3.38 / 2.95 |
| RAID-6 w=8, 6+2 | 4 KiB | 0.34 / 0.28 / 0.23 / 0.34 | 7.6 / 5.7 / 6.4 / 2.8 | 3.67 / 4.08 / 3.61 / 3.36 |
| RAID-6 w=8, 8+2 | 4 KiB | 0.34 / 0.28 / 0.23 / 0.33 | 7.8 / 5.9 / 6.6 / 2.9 | 3.74 / 4.26 / 3.72 / 3.57 |
| RAID-6 w=16, 8+2 | 4 KiB | 0.36 / 0.28 / 0.25 / 0.26 | 7.3 / 5.9 / 6.0 / 3.7 | 5.33 / 4.84 / 4.51 / 4.71 |
| RAID-6 w=32, 8+2 | 4 KiB | 0.36 / 0.28 / 0.25 / 0.29 | 7.3 / 6.0 / 6.0 / 3.3 | 5.33 / 4.91 / 4.53 / 4.19 |
| RAID-6 w=8, 8+2 | 64 KiB | 0.33 / 0.28 / 0.23 / 0.33 | 7.6 / 5.8 / 6.4 / 2.8 | 3.56 / 4.12 / 3.56 / 3.49 |
| Local parities w=8, 12+4 | 4 KiB | 0.18 / 0.17 / 0.12 / 0.21 | 3.4 / 2.3 / 2.9 / 1.1 | 1.87 / 1.61 / 1.74 / 1.58 |
| Local parities w=16, 12+4 | 64 KiB | 0.15 / 0.15 / 0.11 / 0.20 | 3.7 / 2.4 / 3.1 / 1.0 | 1.98 / 1.67 / 1.83 / 1.60 |
| Cauchy schedule w=8, 7+3, packets of 2 KiB | 16 KiB | 1.02 / 0.85 / 0.65 / 1.06 | 4.7 / 3.6 / 4.4 / 1.7 | 2.19 / 2.31 / 2.32 / 2.58 |
| Cauchy schedule w=8, 7+3, packets of 2 KiB | 1 MiB | 0.93 / 0.80 / 0.60 / 1.03 | 5.2 / 3.9 / 4.8 / 1.8 | 2.39 / 2.47 / 2.52 / 2.66 |
| Cauchy bit matrix w=4, 10+4, packets of 1 KiB (Swift) | 104 KiB | 1.27 / 1.07 / 0.81 / 1.37 | 5.7 / 4.4 / 5.4 / 2.0 | 2.79 / 2.81 / 2.89 / 2.89 |

Each cell: X60 / C920v2 / X100 / P870. Source: `results/cycles.csv`.
<!-- END E1 -->

* **Reed-Solomon.** Now each data region is read once and each coding region written once, for up to four coding devices. The look-ups remain. The gain over the second round is largest for many coding devices and for small
  regions, where the set-up of k·m calls was the larger part.
* **w = 16 and w = 32** need 4 and 8 look-ups per byte and coding device, which dominate; there is less traffic to save per look-up. With w = 8, 10+4 needs less than half of the cycles of w = 16 (4+2 and 2+2: 56 to 83 %), and 7+3 less than a quarter of those of w = 32. Swift's
  `jerasure_rs_vand` always uses w = 16 ([integration.md](integration.md), section 2).
* **RAID-6** needs no look-ups at all: one doubling per data region.
* **Local parities**: every coding device is the XOR of three data devices of its own, a part of locally repairable codes. Nothing can be shared between the rows here, so each is an XOR on its own.
* **Cauchy codes** consist of XORs. One operation with s sources had s - 1 loads and s stores of its destination, now it has one store.

### E2 Decoding
<!-- BEGIN E2 -->
| decode | region | lost | cycles per byte of data | times faster than scalar code | than the second round |
| --- | --- | --- | ---: | ---: | ---: |
| w=8, 7+3 | 4 KiB | D0 | 0.18 / 0.15 / 0.11 / 0.18 | 3.9 / 2.9 / 3.6 / 1.4 | 1.87 / 1.91 / 1.93 / 2.16 |
| w=8, 7+3 | 4 KiB | D0, D1 | 0.95 / 0.67 / 0.57 / 0.65 | 9.5 / 8.4 / 8.9 / 4.9 | 1.36 / 1.43 / 1.39 / 1.35 |
| w=8, 7+3 | 4 KiB | D0, D1, D2 | 1.44 / 0.93 / 0.84 / 0.91 | 12.0 / 11.7 / 11.6 / 6.8 | 1.50 / 1.69 / 1.58 / 1.47 |
| w=8, 7+3 | 4 KiB | D0, C1 | 0.85 / 0.61 / 0.51 / 0.60 | 9.5 / 8.2 / 8.8 / 4.8 | 1.31 / 1.36 / 1.33 / 1.32 |
| w=8, 7+3 | 4 KiB | D0, C1, C2 | 1.27 / 0.84 / 0.74 / 0.83 | 12.1 / 11.4 / 11.6 / 6.6 | 1.48 / 1.64 / 1.54 / 1.45 |
| w=8, 7+3 | 4 KiB | C0, C1 | 0.80 / 0.58 / 0.48 / 0.49 | 10.0 / 8.7 / 9.4 / 5.8 | 1.37 / 1.44 / 1.41 / 1.60 |
| w=8, 10+4 | 4 KiB | D0, D1, D2, D3 | 1.89 / 1.14 / 1.07 / 1.14 | 13.7 / 14.2 / 13.6 / 8.1 | 1.63 / 1.96 / 1.76 / 1.62 |
| w=16, 10+4 | 104,858 B | D0, D1 | 1.56 / 0.92 / 0.95 / 0.87 | 2.8 / 2.9 / 2.4 / 1.7 | 1.08 / 1.16 / 1.11 / 1.26 |
| w=8, 20+4 | 1,400 B | D3, D7 | 1.04 / 0.70 / 0.62 / 0.66 | 9.0 / 8.3 / 8.5 / 5.0 | 2.05 / 2.15 / 2.11 / 1.85 |
| w=8, 2+1 | 64 B | D0 | 6.36 / 3.92 / 3.78 / 2.34 | 1.0 / 1.0 / 1.0 / 1.0 | 0.87 / 0.85 / 0.86 / 0.85 |
| w=8, 2+1 | 256 B | D0 | 1.60 / 1.08 / 0.95 / 0.75 | 1.2 / 1.2 / 1.2 / 1.0 | 0.95 / 0.92 / 0.93 / 0.93 |
| w=8, 2+1 | 1 KiB | D0 | 0.52 / 0.39 / 0.32 / 0.35 | 1.7 / 1.4 / 1.6 / 0.9 | 1.19 / 1.08 / 1.12 / 1.06 |
| w=8, 4+2 | 64 B | D0 | 3.78 / 2.29 / 2.27 / 1.37 | 1.3 / 1.4 / 1.3 / 1.5 | 1.13 / 1.08 / 1.13 / 1.12 |
| w=8, 4+2 | 256 B | D0 | 0.95 / 0.65 / 0.57 / 0.48 | 1.7 / 1.6 / 1.8 / 1.4 | 1.21 / 1.20 / 1.19 / 1.34 |
| w=8, 4+2 | 1 KiB | D0 | 0.35 / 0.27 / 0.22 / 0.26 | 2.5 / 2.1 / 2.4 / 1.3 | 1.46 / 1.44 / 1.45 / 1.61 |
| w=8, 7+3 | 64 B | D0 | 2.71 / 1.61 / 1.65 / 0.96 | 1.5 / 1.7 / 1.6 / 1.9 | 1.39 / 1.31 / 1.39 / 1.40 |
| w=8, 7+3 | 256 B | D0 | 0.68 / 0.48 / 0.41 / 0.37 | 2.2 / 2.1 / 2.3 / 1.7 | 1.46 / 1.46 / 1.44 / 1.70 |
| w=8, 7+3 | 1 KiB | D0 | 0.28 / 0.22 / 0.17 / 0.22 | 3.1 / 2.6 / 2.9 / 1.5 | 1.67 / 1.71 / 1.70 / 2.00 |
| w=8, 2+1 | 256 B | C0 | 1.67 / 1.12 / 0.99 / 0.78 | 1.2 / 1.1 / 1.2 / 1.0 | 0.76 / 0.74 / 0.74 / 0.78 |
| w=8, 2+2 | 512 B | C1 | 1.44 / 1.00 / 0.85 / 0.68 | 3.5 / 3.2 / 3.4 / 2.6 | 0.78 / 0.74 / 0.78 / 0.74 |
| w=16, 10+4, `jerasure_matrix_dotprod` | 104,858 B | D2 | 0.15 / 0.13 / 0.09 / 0.16 | 4.5 / 3.3 / 4.1 / 1.5 | 2.01 / 2.13 / 2.14 / 2.39 |
| w=8, 7+3, only the first one wanted | 4 KiB | D0, C1, C2 | 0.18 / 0.15 / 0.11 / 0.18 | 3.9 / 2.9 / 3.6 / 1.4 | 10.56 / 9.18 / 9.97 / 6.68 |
| w=8, 10+4, only the first one wanted | 4 KiB | D0, C1, C2, C3 | 0.17 / 0.14 / 0.11 / 0.17 | 4.2 / 3.1 / 3.8 / 1.5 | 15.95 / 13.89 / 15.12 / 9.73 |
| w=8, 7+3, only the first one wanted | 4 KiB | C2, D0, D1 | 0.81 / 0.54 / 0.48 / 0.48 | 10.4 / 9.7 / 9.8 / 6.2 | 2.56 / 2.76 / 2.62 / 2.66 |
| w=16, 10+4, only the first one wanted | 104,858 B | D2, C1, C2, C3 | 0.14 / 0.12 / 0.09 / 0.16 | 4.5 / 3.3 / 4.1 / 1.5 | 29.32 / 20.13 / 27.56 / 14.68 |
| local parities w=8, 12+4 | 4 KiB | D0, D3 | 0.12 / 0.10 / 0.08 / 0.12 | 2.7 / 2.0 / 2.5 / 1.1 | 2.27 / 1.99 / 2.14 / 1.77 |
| local parities w=16, 12+4 | 64 KiB | D0, D3 | 0.08 / 0.08 / 0.05 / 0.10 | 3.7 / 2.4 / 3.1 / 1.0 | 2.02 / 1.70 / 1.87 / 1.62 |
| Cauchy schedule w=8, 7+3 | 16 KiB | D0 | 0.24 / 0.19 / 0.15 / 0.20 | 3.3 / 2.6 / 3.0 / 1.4 | 4.70 / 4.22 / 4.50 / 3.38 |
| Cauchy schedule w=8, 7+3 | 16 KiB | D0, D1 | 0.98 / 0.77 / 0.62 / 0.81 | 3.5 / 2.9 / 3.3 / 1.6 | 3.74 / 3.54 / 3.69 / 3.22 |
| Cauchy schedule w=8, 7+3 | 1 MiB | D0, D1 | 0.61 / 0.52 / 0.39 / 0.67 | 5.1 / 3.8 / 4.7 / 1.8 | 2.42 / 2.50 / 2.54 / 2.67 |
| Cauchy bit matrix w=4, 10+4 | 4 KiB | D0, D1 | 0.92 / 0.72 / 0.58 / 0.78 | 4.1 / 3.4 / 3.9 / 1.9 | 3.98 / 3.71 / 3.86 / 3.35 |
| Cauchy bit matrix w=4, 10+4 | 104 KiB | D0, D1 | 0.63 / 0.53 / 0.40 / 0.67 | 5.6 / 4.3 / 5.3 / 2.0 | 2.87 / 2.87 / 2.96 / 2.91 |

Each cell: X60 / C920v2 / X100 / P870. Source: `results/cycles.csv`.
<!-- END E2 -->

D0, D1, … are data devices, C0, C1, … coding devices.

* One lost data device is an XOR of k regions (the first row of the matrix consists of ones), now in one pass.
* With several lost data devices, the matrix is inverted for them only, and the products of all of them take one pass.
* A decoder with an XOR schedule makes this schedule in every call. The second round spent half to two thirds of a call with 16 KiB on that (on the P870 a third to 44 %).
* "Only the first one wanted": several devices are missing, but the caller needs one of them (the pointers of the others are `NULL`, section 6 of [design.md](design.md)). The second round, like upstream, calculates all of them.
* For small regions and k = 2 the plan of the decoder is visible: 64 to 512 bytes take up to 36 % longer than in the second round, or up to 380 cycles per call on the X60. The planned decoder is the faster one from 1 KiB or
  from four data devices on, except on the P870 for two calls of the clay code (E7) with k = 2 and 8 KiB, which take 6 to 7 % longer.

### E7 A program that makes many small calls: Ceph's clay codes
A clay code repairs a chunk with less network traffic than Reed-Solomon. It cuts each chunk into 8 or 64 sub-chunks and calls jerasure for pairs of them (k = 2) and for whole planes. `bench/clay_calls.py`
has the calls, read from `ErasureCodeClay.cc`; the cycles are those of jerasure only.

<!-- BEGIN E7 -->
| clay code, chunk | operation | calls for k+m and for pairs, region | cycles per byte of data | times faster than scalar code | than the second round |
| --- | --- | --- | ---: | ---: | ---: |
| 4+2, d = 5, 4 KiB | encode | 8 + 12 calls, 512 B | 2.89 / 2.01 / 1.71 / 1.43 | 4.5 / 4.1 / 4.3 / 3.3 | 1.12 / 1.11 / 1.14 / 1.24 |
| 4+2, d = 5, 4 KiB | repair one | 4 + 12 calls, 512 B | 2.31 / 1.61 / 1.38 / 1.18 | 4.0 / 3.6 / 3.8 / 2.8 | 1.14 / 1.11 / 1.14 / 1.15 |
| 4+2, d = 5, 64 KiB | encode | 8 + 12 calls, 8 KiB | 1.40 / 1.07 / 0.85 / 0.89 | 8.4 / 6.8 / 7.7 / 4.7 | 1.28 / 1.20 / 1.25 / 1.31 |
| 4+2, d = 5, 64 KiB | repair one | 4 + 12 calls, 8 KiB | 1.03 / 0.80 / 0.64 / 0.71 | 7.9 / 6.3 / 7.2 / 4.1 | 1.25 / 1.14 / 1.20 / 1.14 |
| 8+4, d = 11, 4 KiB | encode | 64 + 288 calls, 64 B | 21.72 / 12.24 / 12.65 / 7.53 | 2.1 / 2.4 / 2.1 / 2.3 | 1.18 / 1.39 / 1.29 / 1.55 |
| 8+4, d = 11, 4 KiB | repair one | 16 + 144 calls, 64 B | 9.35 / 5.40 / 5.44 / 3.28 | 1.7 / 1.9 / 1.7 / 1.8 | 1.29 / 1.45 / 1.35 / 1.55 |
<!-- END E7 -->

The calls for pairs are the small ones that the plan of the decoder makes slower. The calls for k+m, which are more expensive, make up for it.

### E3 One source, one destination
<!-- BEGIN E3 -->
| one source, one destination | region | cycles per byte of data | times faster than scalar code | than the second round |
| --- | --- | ---: | ---: | ---: |
| multiply-XOR w=8 | 16 B | 6.78 / 4.81 / 4.81 / 3.78 | 0.9 / 0.8 / 0.7 / 0.6 | 0.98 / 0.99 / 0.99 / 0.99 |
| multiply-XOR w=8 | 160 B | 0.99 / 0.72 / 0.67 / 0.60 | 4.5 / 3.9 / 3.7 / 2.6 | 1.00 / 1.02 / 0.99 / 0.94 |
| multiply-XOR w=8 | 4 KiB | 0.40 / 0.27 / 0.25 / 0.26 | 10.5 / 9.9 / 9.4 / 5.7 | 1.04 / 1.12 / 1.01 / 0.86 |
| multiply-XOR w=8 | 64 KiB | 0.38 / 0.25 / 0.24 / 0.25 | 11.1 / 10.5 / 10.0 / 6.0 | 1.04 / 1.13 / 1.01 / 0.86 |
| multiply-XOR w=16 | 4 KiB | 0.76 / 0.43 / 0.46 / 0.38 | 2.9 / 3.2 / 2.5 / 2.0 | 1.13 / 1.18 / 1.12 / 1.10 |
| multiply-XOR w=16 | 64 KiB | 0.70 / 0.39 / 0.42 / 0.35 | 2.6 / 2.9 / 2.2 / 1.8 | 1.01 / 1.04 / 1.02 / 1.02 |
| multiply-XOR w=32 | 4 KiB | 1.47 / 0.88 / 0.81 / 0.82 | 1.9 / 2.0 / 1.9 / 1.2 | 1.02 / 1.07 / 1.01 / 1.02 |
| multiply-XOR w=32 | 64 KiB | 1.32 / 0.81 / 0.72 / 0.76 | 1.6 / 1.6 / 1.6 / 1.0 | 1.02 / 1.05 / 1.01 / 1.02 |
| XOR | 4 KiB | 0.15 / 0.14 / 0.10 / 0.21 | 2.5 / 1.6 / 2.1 / 0.6 | 1.04 / 1.03 / 1.03 / 1.01 |
| XOR | 64 KiB | 0.14 / 0.14 / 0.10 / 0.21 | 2.5 / 1.6 / 2.0 / 0.6 | 1.00 / 1.00 / 1.00 / 1.00 |
| parity delta, 7+3, w=8 | 4 KiB | 0.37 / 0.26 / 0.23 / 0.29 | 7.3 / 6.4 / 6.6 / 3.3 | 1.04 / 1.08 / 1.01 / 0.93 |
| parity delta, 7+3, w=8 | 64 KiB | 0.35 / 0.25 / 0.22 / 0.28 | 7.7 / 6.7 / 6.9 / 3.4 | 1.03 / 1.08 / 1.00 / 0.93 |

Each cell: X60 / C920v2 / X100 / P870. Source: `results/cycles.csv`.
<!-- END E3 -->

These are the kernels of the first two rounds. For 16 bytes the scalar code would be 30 to 50 cycles faster. Loading four registers at a time instead of one saves loop overhead but costs more on the P870, whose loads of register groups are slow. Parity delta
writes in Ceph consist of such calls.

Apart from regions of a few bytes, there are calls that vectors do not improve on the P870: the plain XOR of one region, where the estimate for the scalar loop is 1.6 times lower, the XOR of two regions (2+1, table E2: from 4 % faster to 9 % slower), and
w = 32 with 64 KiB (4 to 5 % slower). For the XOR this rests on the assumption that the core makes three scalar accesses of 8 bytes per cycle; in groups of eight registers, which the loop uses, its measured vector loads move 0.6 and its stores 0.4 registers
of 16 bytes per cycle. From three regions on, the vector XOR is faster on all four.

### E4 Where the time of an encoder goes
Reed-Solomon 7+3, w = 8, regions of 1 MiB:

<!-- BEGIN E4 -->
| core | code | cycles per byte | vector loads | vector stores | vector arithmetic | scalar loads and stores | other scalar | L1 misses per KiB | bytes from and to DRAM per byte |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| X60 | second round | 1.75 | 0.36 | 0.23 | 0.91 | 0.11 | 0.15 | 96 | 9.00 |
| X60 | now | 1.15 | 0.13 | 0.04 | 0.83 | 0.04 | 0.11 | 23 | 1.86 |
| C920v2 | second round | 1.29 | 0.41 | 0.24 | 0.40 | 0.05 | 0.18 | 96 | 4.24 |
| C920v2 | now | 0.74 | 0.14 | 0.04 | 0.33 | 0.04 | 0.18 | 23 | 1.86 |
| X100 | second round | 1.06 | 0.23 | 0.19 | 0.51 | 0.05 | 0.09 | 96 | 3.85 |
| X100 | now | 0.66 | 0.08 | 0.03 | 0.44 | 0.02 | 0.08 | 23 | 1.87 |
| P870 | second round | 1.14 | 0.36 | 0.20 | 0.46 | 0.04 | 0.09 | 96 | 4.24 |
| P870 | now | 0.69 | 0.14 | 0.01 | 0.42 | 0.03 | 0.09 | 23 | 1.86 |
<!-- END E4 -->

Vector arithmetic is nearly the same as before: the products are the same. Loads, stores and the traffic between the caches and to DRAM are what the one-pass kernel removes. The last two columns are not part of the
cycles, so for regions beyond the L2 cache the real advantage should be larger than the ratio of the third column.

### E6 Does the conclusion depend on the model?
<!-- BEGIN E6 -->
| core | second round / now, one after the other | with perfect overlap | scalar / now, one after the other | with perfect overlap | clang 18 / GCC 14 |
| --- | ---: | ---: | ---: | ---: | ---: |
| X60 | 1.96 (0.76 to 29.32) | 1.85 (0.78 to 31.13) | 4.83 (1.00 to 14.88) | 4.50 (1.03 to 10.61) | 1.00 (0.93 to 1.14) |
| C920v2 | 1.97 (0.74 to 20.13) | 2.16 (0.66 to 16.21) | 4.22 (1.04 to 15.41) | 4.98 (1.09 to 20.65) | 1.00 (0.88 to 1.12) |
| X100 | 1.96 (0.74 to 27.56) | 1.85 (0.74 to 22.31) | 4.51 (0.99 to 14.89) | 4.49 (1.10 to 12.44) | 1.00 (0.94 to 1.13) |
| P870 | 1.89 (0.74 to 14.68) | 1.94 (0.65 to 9.67) | 2.53 (0.92 to 9.06) | 2.38 (0.66 to 8.64) | 1.00 (0.93 to 1.08) |

Geometric mean, smallest and largest ratio of the 63 calls in E1 and E2.
<!-- END E6 -->

"Perfect overlap" is the time of the busiest unit (memory, vector arithmetic, scalar) if the three never waited for each other. The truth lies between the two columns. The smallest ratios belong to regions of at most
512 bytes (see E2). Apart from them, for w = 8, RAID-6 and XORs this version is ahead of the second round either way (the closest call: 2 % behind, two lost devices of 7+3 on the X60 with perfect overlap). For w = 16 and 32, where
look-ups are nearly everything, some calls would be up to 11 % slower than in the second round if the overlap were perfect.

## 3. Against ISA-L's RVV assembly

ISA-L is the erasure-code library with a finished RVV port (hand-written assembly, `erasure_code/riscv64/`) and Ceph's default plugin for new pools. `bench/isal_bench.c` calls it the way Ceph's `isa` plugin
does for `reed_sol_van` (`gf_gen_rs_matrix`, `ec_init_tables`, `ec_encode_data`).

### E5 Reed-Solomon encode, estimated cycles
<!-- BEGIN E5 -->
| code | region | ISA-L, cycles per byte of data | jerasure on this gf-complete | times faster than ISA-L |
| --- | ---: | ---: | ---: | ---: |
| 2+2 | 4 KiB | 1.73 / 1.34 / 0.96 / 0.99 | 0.74 / 0.60 / 0.46 / 0.46 | 2.34 / 2.22 / 2.10 / 2.17 |
| 4+2 | 4 KiB | 1.59 / 1.20 / 0.88 / 0.91 | 0.77 / 0.57 / 0.46 / 0.48 | 2.07 / 2.09 / 1.88 / 1.92 |
| 7+3 | 4 KiB | 2.12 / 1.50 / 1.14 / 1.21 | 1.19 / 0.77 / 0.69 / 0.70 | 1.77 / 1.95 / 1.66 / 1.71 |
| 8+3 | 4 KiB | 2.10 / 1.49 / 1.13 / 1.20 | 1.20 / 0.77 / 0.69 / 0.71 | 1.75 / 1.94 / 1.64 / 1.69 |
| 8+4 | 4 KiB | 2.68 / 1.85 / 1.43 / 1.52 | 1.63 / 0.99 / 0.92 / 0.93 | 1.65 / 1.86 / 1.56 / 1.63 |
| 10+4 | 4 KiB | 2.66 / 1.83 / 1.42 / 1.51 | 1.64 / 0.99 / 0.92 / 0.94 | 1.62 / 1.84 / 1.54 / 1.60 |
| 7+3 | 128 B | 2.17 / 1.54 / 1.17 / 1.23 | 2.53 / 1.63 / 1.49 / 1.18 | 0.86 / 0.94 / 0.79 / 1.04 |
| 7+3 | 512 B | 2.13 / 1.51 / 1.15 / 1.21 | 1.50 / 0.96 / 0.87 / 0.81 | 1.42 / 1.57 / 1.32 / 1.49 |
| 7+3 | 64 KiB | 2.11 / 1.50 / 1.14 / 1.20 | 1.15 / 0.74 / 0.66 / 0.69 | 1.83 / 2.02 / 1.72 / 1.75 |
| 7+3 | 1 MiB | 2.11 / 1.50 / 1.14 / 1.20 | 1.15 / 0.74 / 0.66 / 0.69 | 1.84 / 2.02 / 1.72 / 1.75 |
| 10+4 | 64 KiB | 2.66 / 1.83 / 1.41 / 1.51 | 1.60 / 0.96 / 0.89 / 0.93 | 1.67 / 1.90 / 1.58 / 1.63 |
| 10+4 | 1 MiB | 2.66 / 1.83 / 1.41 / 1.51 | 1.59 / 0.96 / 0.89 / 0.93 | 1.67 / 1.90 / 1.59 / 1.63 |
| 2+1 | 128 B | 1.22 / 1.00 / 0.70 / 0.68 | 1.49 / 0.93 / 0.93 / 0.68 | 0.82 / 1.07 / 0.76 / 1.00 |
| 2+2 | 512 B | 1.77 / 1.36 / 0.99 / 1.00 | 1.17 / 0.88 / 0.71 / 0.62 | 1.51 / 1.55 / 1.38 / 1.62 |
<!-- END E5 -->

### T11 The same in instructions per byte of data
"No V" is the code each library runs on a CPU without the vector extension.

<!-- BEGIN T11 -->
| RS encode (k+m, chunk) | ISA-L no V | ISA-L RVV 128 | 256 | 512 | this work no V | this work RVV 128 | 256 | 512 | ISA-L / this work @128 | @256 | @512 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2+2, 1 MiB | 45.42 | 2.125 | 1.062 | 0.531 | 6.89 | 0.813 | 0.407 | 0.203 | 2.61 | 2.61 | 2.61 |
| 4+2, 1 MiB | 41.18 | 1.875 | 0.938 | 0.469 | 9.88 | 0.797 | 0.399 | 0.200 | 2.35 | 2.35 | 2.35 |
| 7+3, 1 MiB | 58.63 | 2.295 | 1.147 | 0.574 | 21.52 | 1.127 | 0.564 | 0.282 | 2.04 | 2.03 | 2.03 |
| 8+3, 1 MiB | 58.18 | 2.273 | 1.137 | 0.568 | 21.94 | 1.129 | 0.565 | 0.282 | 2.01 | 2.01 | 2.01 |
| 10+4, 1 MiB | 76.45 | 2.769 | 1.384 | 0.692 | 33.37 | 1.497 | 0.749 | 0.374 | 1.85 | 1.85 | 1.85 |
| 2+2, 4 KiB | 45.43 | 2.133 | 1.071 | 0.540 | 6.96 | 0.904 | 0.498 | 0.295 | 2.36 | 2.15 | 1.83 |
| 4+2, 4 KiB | 41.18 | 1.879 | 0.942 | 0.473 | 9.94 | 0.857 | 0.458 | 0.259 | 2.19 | 2.06 | 1.83 |
| 7+3, 4 KiB | 58.64 | 2.297 | 1.150 | 0.576 | 21.59 | 1.185 | 0.622 | 0.340 | 1.94 | 1.85 | 1.69 |
| 8+3, 4 KiB | 58.18 | 2.276 | 1.139 | 0.571 | 22.01 | 1.185 | 0.620 | 0.338 | 1.92 | 1.84 | 1.69 |
| 10+4, 4 KiB | 76.46 | 2.771 | 1.386 | 0.694 | 33.45 | 1.562 | 0.813 | 0.439 | 1.77 | 1.70 | 1.58 |
<!-- END T11 -->

Source: `results/isal_compare.csv` (`bench/run_isal_compare.sh`; ISA-L `ab01645`, GCC 14).

* ISA-L reads each data chunk once and writes each coding chunk once. In the second round this work did not, which was stated here as an advantage of ISA-L that the count could not show. Both do now.
* What is left: jerasure's Vandermonde matrix has a first row and a first column of ones, so m + k - 1 of the k·m products are a copy or an XOR; ISA-L multiplies every product.
  Its kernels use one register at a time and load the tables of every product in each iteration, which jerasure's kernel also does, but for four registers of data.
* For 128 bytes, ISA-L is faster on the X60 and the X100 (by 14 to 24 %), and on the other two cores the two are within 7 % of each other: its caller has built the tables beforehand (`ec_init_tables`), jerasure's interface has no place for them.
* Without V the gap is large: ISA-L's C base code needs 41 to 76 instructions per byte of data, scalar jerasure 7 to 33.

## 4. Region kernels: instructions

### T1 1 MiB, instructions per byte (GCC 14)
<!-- BEGIN T1 -->
| kernel (GF_MULT_DEFAULT path) | scalar | RVV 128 | RVV 256 | RVV 512 | RVV 1024 | fewer @128 | fewer @256 | fewer @512 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| w=4 multiply | 7.000 | 0.531 | 0.266 | 0.133 | 0.067 | 13.2× | 26.3× | 52.7× |
| w=4 multiply-xor | 9.000 | 0.610 | 0.305 | 0.152 | 0.076 | 14.8× | 29.5× | 59.0× |
| w=8 multiply | 10.000 | 0.531 | 0.266 | 0.133 | 0.067 | 18.8× | 37.6× | 75.2× |
| w=8 multiply-xor | 12.000 | 0.610 | 0.305 | 0.152 | 0.076 | 19.7× | 39.4× | 78.7× |
| w=16 multiply | 5.504 | 0.782 | 0.391 | 0.196 | 0.098 | 7.0× | 14.1× | 28.1× |
| w=16 multiply-xor | 5.754 | 0.875 | 0.438 | 0.219 | 0.110 | 6.6× | 13.1× | 26.3× |
| w=32 multiply | 5.758 | 1.798 | 0.899 | 0.450 | 0.226 | 3.2× | 6.4× | 12.8× |
| w=32 multiply-xor | 6.258 | 1.907 | 0.954 | 0.478 | 0.239 | 3.3× | 6.6× | 13.1× |
| region XOR (gf_multby_one) | 0.875 | 0.070 | 0.035 | 0.018 | 0.009 | 12.4× | 24.9× | 49.7× |
<!-- END T1 -->

The counts scale exactly with VLEN, because one iteration always handles the same number of registers. For VLEN 512 and 1024 they say nothing about speed on the cores that exist: there `vrgather.vv` costs far more than
one cycle per register ([design.md](design.md), section 7).

### T1b Region size (VLEN 256)
<!-- BEGIN T1b -->
| kernel | region | scalar | RVV 256 | fewer |
| --- | ---: | ---: | ---: | ---: |
| w=8 multiply-xor | 4 KiB | 12.007 | 0.337 | 35.6× |
| w=8 multiply-xor | 64 KiB | 12.000 | 0.307 | 39.1× |
| w=8 multiply-xor | 1024 KiB | 12.000 | 0.305 | 39.4× |
| w=16 multiply-xor | 4 KiB | 6.841 | 0.545 | 12.6× |
| w=16 multiply-xor | 64 KiB | 5.818 | 0.444 | 13.1× |
| w=16 multiply-xor | 1024 KiB | 5.754 | 0.438 | 13.1× |
| w=32 multiply-xor | 4 KiB | 8.372 | 1.210 | 6.9× |
| w=32 multiply-xor | 64 KiB | 6.383 | 0.969 | 6.6× |
| w=32 multiply-xor | 1024 KiB | 6.258 | 0.954 | 6.6× |
| XOR | 4 KiB | 0.901 | 0.049 | 18.5× |
| XOR | 64 KiB | 0.877 | 0.036 | 24.4× |
| XOR | 1024 KiB | 0.875 | 0.035 | 24.9× |
<!-- END T1b -->

For w = 16 and 32 the look-up tables of the multiplier are built in every call. They are calculated with vector instructions, which is why short regions gain more than before.

### T7 Compilers (multiply-XOR, 1 MiB)
<!-- BEGIN T7 -->
| kernel | scalar GCC 14 | scalar clang 18 | RVV128 GCC | RVV128 clang | RVV256 GCC | RVV256 clang | RVV512 GCC | RVV512 clang |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| w=4 multiply-xor | 9.000 | 9.000 | 0.610 | 0.656 | 0.305 | 0.328 | 0.152 | 0.164 |
| w=8 multiply-xor | 12.000 | 12.000 | 0.610 | 0.656 | 0.305 | 0.328 | 0.152 | 0.164 |
| w=16 multiply-xor | 5.754 | 5.878 | 0.875 | 0.875 | 0.438 | 0.438 | 0.219 | 0.219 |
| w=32 multiply-xor | 6.258 | 7.007 | 1.907 | 1.595 | 0.954 | 0.798 | 0.478 | 0.399 |
| XOR | 0.875 | 0.875 | 0.070 | 0.070 | 0.035 | 0.035 | 0.018 | 0.018 |
<!-- END T7 -->

### T6 Classes of instructions (rvvclass plugin, 1 MiB)
<!-- BEGIN T6 -->
| build | VLEN | kernel | total/byte | scalar | vsetvl | vector load | vector store | vrgather | other vector |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| clang | 128 | w8 xor1 | 0.656 | 0.125 (19%) | 0.062 (10%) | 0.031 (5%) | 0.062 (10%) | 0.125 (19%) | 0.250 (38%) |
| clang | 256 | w8 xor1 | 0.328 | 0.063 (19%) | 0.031 (10%) | 0.016 (5%) | 0.031 (10%) | 0.062 (19%) | 0.125 (38%) |
| clang | 512 | w8 xor1 | 0.164 | 0.031 (19%) | 0.016 (10%) | 0.008 (5%) | 0.016 (10%) | 0.031 (19%) | 0.062 (38%) |
| gcc | 128 | w16 xor1 | 0.875 | 0.125 (14%) | 0.031 (4%) | 0.062 (7%) | 0.031 (4%) | 0.250 (29%) | 0.375 (43%) |
| gcc | 256 | w16 xor1 | 0.438 | 0.063 (14%) | 0.016 (4%) | 0.031 (7%) | 0.016 (4%) | 0.125 (29%) | 0.188 (43%) |
| gcc | 512 | w16 xor1 | 0.219 | 0.032 (14%) | 0.008 (4%) | 0.016 (7%) | 0.008 (4%) | 0.062 (29%) | 0.094 (43%) |
| gcc | 128 | w32 xor1 | 1.907 | 0.297 (16%) | 0.078 (4%) | 0.391 (20%) | 0.016 (1%) | 0.500 (26%) | 0.625 (33%) |
| gcc | 256 | w32 xor1 | 0.954 | 0.149 (16%) | 0.039 (4%) | 0.195 (20%) | 0.008 (1%) | 0.250 (26%) | 0.313 (33%) |
| gcc | 512 | w32 xor1 | 0.478 | 0.075 (16%) | 0.019 (4%) | 0.098 (20%) | 0.004 (1%) | 0.125 (26%) | 0.157 (33%) |
| gcc | 128 | w4 xor1 | 0.610 | 0.110 (18%) | 0.031 (5%) | 0.031 (5%) | 0.062 (10%) | 0.125 (21%) | 0.250 (41%) |
| gcc | 256 | w4 xor1 | 0.305 | 0.055 (18%) | 0.016 (5%) | 0.016 (5%) | 0.031 (10%) | 0.062 (21%) | 0.125 (41%) |
| gcc | 512 | w4 xor1 | 0.152 | 0.028 (18%) | 0.008 (5%) | 0.008 (5%) | 0.016 (10%) | 0.031 (20%) | 0.062 (41%) |
| gcc | 128 | w8 XOR xor1 | 0.070 | 0.031 (44%) | 0.008 (11%) | 0.016 (22%) | 0.008 (11%) | 0.000 (0%) | 0.008 (11%) |
| gcc | 256 | w8 XOR xor1 | 0.035 | 0.016 (45%) | 0.004 (11%) | 0.008 (22%) | 0.004 (11%) | 0.000 (0%) | 0.004 (11%) |
| gcc | 512 | w8 XOR xor1 | 0.018 | 0.008 (45%) | 0.002 (11%) | 0.004 (22%) | 0.002 (11%) | 0.000 (0%) | 0.002 (11%) |
| gcc | 128 | w8 xor0 | 0.531 | 0.110 (21%) | 0.031 (6%) | 0.016 (3%) | 0.062 (12%) | 0.125 (24%) | 0.188 (35%) |
| gcc | 256 | w8 xor0 | 0.266 | 0.055 (21%) | 0.016 (6%) | 0.008 (3%) | 0.031 (12%) | 0.062 (24%) | 0.094 (35%) |
| gcc | 512 | w8 xor0 | 0.133 | 0.028 (21%) | 0.008 (6%) | 0.004 (3%) | 0.016 (12%) | 0.031 (23%) | 0.047 (35%) |
| gcc | 128 | w8 xor1 | 0.610 | 0.110 (18%) | 0.031 (5%) | 0.031 (5%) | 0.062 (10%) | 0.125 (21%) | 0.250 (41%) |
| gcc | 256 | w8 xor1 | 0.305 | 0.055 (18%) | 0.016 (5%) | 0.016 (5%) | 0.031 (10%) | 0.062 (21%) | 0.125 (41%) |
| gcc | 512 | w8 xor1 | 0.152 | 0.028 (18%) | 0.008 (5%) | 0.008 (5%) | 0.016 (10%) | 0.031 (20%) | 0.062 (41%) |
<!-- END T6 -->

## 5. jerasure: instructions

### T2 Instructions per byte of data, 1 MiB chunks
<!-- BEGIN T2 -->
| technique (k+m), 1 MiB chunks | phase | scalar | RVV 128 | RVV 256 | RVV 512 | fewer @128 | fewer @256 | fewer @512 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| RS-Vandermonde w=8 (2+2) | encode | 6.89 | 0.81 | 0.41 | 0.20 | 8.5× | 16.9× | 33.9× |
| RS-Vandermonde w=8 (2+2) | decode | 11.82 | 1.11 | 0.67 | 0.44 | 10.7× | 17.8× | 26.7× |
| RS-Vandermonde w=8 (4+2) | encode | 9.88 | 0.80 | 0.40 | 0.20 | 12.4× | 24.8× | 49.5× |
| RS-Vandermonde w=8 (4+2) | decode | 12.35 | 0.91 | 0.51 | 0.32 | 13.6× | 24.1× | 39.0× |
| RS-Vandermonde w=8 (7+3) | encode | 21.52 | 1.13 | 0.56 | 0.28 | 19.1× | 38.2× | 76.3× |
| RS-Vandermonde w=8 (7+3) | decode | 24.31 | 1.24 | 0.67 | 0.39 | 19.6× | 36.2× | 62.6× |
| RS-Vandermonde w=8 (8+3) | encode | 21.94 | 1.13 | 0.56 | 0.28 | 19.4× | 38.8× | 77.7× |
| RS-Vandermonde w=8 (8+3) | decode | 24.38 | 1.22 | 0.66 | 0.38 | 20.0× | 37.1× | 64.8× |
| RS-Vandermonde w=8 (10+4) | encode | 33.37 | 1.50 | 0.75 | 0.37 | 22.3× | 44.6× | 89.1× |
| RS-Vandermonde w=8 (10+4) | decode | 36.30 | 1.58 | 0.84 | 0.47 | 23.0× | 43.2× | 77.0× |
| RS-Vandermonde w=16 (4+2) | encode | 5.20 | 0.78 | 0.41 | 0.22 | 6.7× | 12.7× | 23.3× |
| RS-Vandermonde w=16 (4+2) | decode | 6.54 | 1.04 | 0.59 | 0.36 | 6.3× | 11.2× | 18.3× |
| RS-Vandermonde w=16 (7+3) | encode | 10.81 | 2.19 | 1.09 | 0.55 | 4.9× | 9.9× | 19.8× |
| RS-Vandermonde w=16 (7+3) | decode | 12.32 | 2.24 | 1.18 | 0.65 | 5.5× | 10.4× | 19.0× |
| RS-Vandermonde w=32 (4+2) | encode | 5.58 | 1.59 | 0.84 | 0.46 | 3.5× | 6.7× | 12.2× |
| RS-Vandermonde w=32 (4+2) | decode | 6.98 | 2.12 | 1.15 | 0.67 | 3.3× | 6.1× | 10.5× |
| RS-Vandermonde w=32 (7+3) | encode | 11.67 | 3.51 | 1.83 | 0.99 | 3.3× | 6.4× | 11.7× |
| RS-Vandermonde w=32 (7+3) | decode | 13.26 | 4.09 | 2.17 | 1.21 | 3.2× | 6.1× | 10.9× |
| RAID-6 reed_sol_r6_op (4+2) | encode | 3.13 | 0.09 | 0.04 | 0.02 | 36.4× | 72.9× | 145.7× |
| RAID-6 reed_sol_r6_op (4+2) | decode | 12.35 | 0.91 | 0.51 | 0.32 | 13.6× | 24.1× | 39.0× |
| cauchy_good w=8 ps=2048 (2+2) | encode | 1.61 | 0.18 | 0.09 | 0.05 | 9.1× | 17.6× | 33.3× |
| cauchy_good w=8 ps=2048 (2+2) | decode | 2.01 | 0.35 | 0.26 | 0.22 | 5.7× | 7.7× | 9.3× |
| cauchy_good w=8 ps=2048 (4+2) | encode | 2.01 | 0.15 | 0.08 | 0.04 | 13.5× | 26.4× | 50.9× |
| cauchy_good w=8 ps=2048 (4+2) | decode | 2.39 | 0.25 | 0.17 | 0.13 | 9.7× | 14.3× | 18.8× |
| cauchy_good w=8 ps=2048 (7+3) | encode | 6.02 | 0.34 | 0.17 | 0.09 | 17.6× | 34.8× | 68.1× |
| cauchy_good w=8 ps=2048 (7+3) | decode | 9.09 | 0.57 | 0.33 | 0.21 | 15.8× | 27.6× | 43.7× |
| cauchy_good w=8 ps=2048 (8+3) | encode | 6.21 | 0.35 | 0.18 | 0.09 | 17.9× | 35.5× | 69.6× |
| cauchy_good w=8 ps=2048 (8+3) | decode | 9.02 | 0.56 | 0.32 | 0.20 | 16.2× | 28.5× | 46.0× |
| cauchy_good w=8 ps=2048 (10+4) | encode | 9.37 | 0.51 | 0.26 | 0.13 | 18.5× | 36.6× | 72.1× |
| cauchy_good w=8 ps=2048 (10+4) | decode | 11.83 | 0.71 | 0.40 | 0.25 | 16.6× | 29.5× | 48.2× |
<!-- END T2 -->

### T2b Chunk size (k=7, m=3, VLEN 256)
<!-- BEGIN T2b -->
| technique | chunk | phase | scalar | RVV 256 | fewer |
| --- | ---: | --- | ---: | ---: | ---: |
| reed_sol_van (7+3) | 4 KiB | encode | 21.59 | 0.62 | 34.7× |
| reed_sol_van (7+3) | 4 KiB | decode | 24.50 | 0.82 | 29.8× |
| reed_sol_van (7+3) | 64 KiB | encode | 21.52 | 0.57 | 37.9× |
| reed_sol_van (7+3) | 64 KiB | decode | 24.32 | 0.68 | 35.8× |
| reed_sol_van (7+3) | 1024 KiB | encode | 21.52 | 0.56 | 38.2× |
| reed_sol_van (7+3) | 1024 KiB | decode | 24.31 | 0.67 | 36.2× |
| cauchy_good (7+3, ps=512) | 4 KiB | encode | 7.33 | 0.63 | 11.6× |
| cauchy_good (7+3, ps=512) | 4 KiB | decode | 14.79 | 4.74 | 3.1× |
| cauchy_good (7+3, ps=2048) | 64 KiB | encode | 6.02 | 0.20 | 30.1× |
| cauchy_good (7+3, ps=2048) | 64 KiB | decode | 9.32 | 0.59 | 15.8× |
| cauchy_good (7+3, ps=2048) | 1024 KiB | encode | 6.02 | 0.17 | 34.8× |
| cauchy_good (7+3, ps=2048) | 1024 KiB | decode | 9.09 | 0.33 | 27.6× |
<!-- END T2b -->

`jerasure_schedule_decode_lazy`, which Ceph uses, makes the decoding matrix and its schedule in every call. That work does not depend on the size of the chunks: with 4 KiB it still takes longer than the XORs, with 64 KiB
most of the time goes into the XORs, with 1 MiB nearly all of it. `jerasure_schedule_decode_cache` avoids it for m = 2.

## 6. Other architectures

### T4 Same sources, same benchmarks, instructions per byte (1 MiB)
<!-- BEGIN T4 -->
| build (same sources, GCC) | w=8 mul-xor | w=16 mul-xor | w=32 mul-xor | XOR | RS 7+3 enc | RS 7+3 dec | cauchy 7+3 enc | cauchy 7+3 dec |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| x86-64 scalar | 8.000 | 4.942 | 5.197 | 0.438 | 14.13 | 16.39 | 3.26 | 4.93 |
| x86-64 SSSE3/PCLMUL | 1.063 | 1.596 | 3.143 | 0.438 | 2.24 | 2.50 | 3.23 | 4.89 |
| AArch64 scalar | 11.000 | 3.754 | 4.070 | 0.438 | 19.23 | 21.80 | 3.13 | 4.75 |
| AArch64 NEON | 0.750 | 0.783 | 1.735 | 0.438 | 1.66 | 1.84 | 3.13 | 4.75 |
| riscv64 scalar | 12.000 | 5.754 | 6.258 | 0.875 | 21.52 | 24.31 | 6.02 | 9.09 |
| riscv64 RVV 128 | 0.610 | 0.875 | 1.907 | 0.070 | 1.13 | 1.24 | 0.34 | 0.57 |
| riscv64 RVV 256 | 0.305 | 0.438 | 0.954 | 0.035 | 0.56 | 0.67 | 0.17 | 0.33 |
| riscv64 RVV 512 | 0.152 | 0.219 | 0.478 | 0.018 | 0.28 | 0.39 | 0.09 | 0.21 |
<!-- END T4 -->

Instruction counts across architectures compare work, not time, and SSE and NEON registers have 128 bits. The one-pass kernels exist for RVV only: on x86-64 and AArch64 jerasure works region by region as before.

### T14 What the changes cost there: instructions per call, upstream's library and this one
The same flags, upstream's vector code in both:

<!-- BEGIN T14 -->
| function | call | x86-64: upstream | now | ratio | AArch64: upstream | now | ratio |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `jerasure_matrix_encode` | 2+2, w = 8, 256 B | 1,129 | 1,119 | 0.99 | 920 | 879 | 0.96 |
| `jerasure_matrix_encode` | 2+1, w = 8, 4 KiB | 2,164 | 2,189 | 1.01 | 2,102 | 2,110 | 1.00 |
| `jerasure_matrix_encode` | 4+2, w = 8, 4 KiB | 20,051 | 19,988 | 1.00 | 15,956 | 15,872 | 0.99 |
| `jerasure_matrix_encode` | 7+3, w = 8, 4 KiB | 67,537 | 67,331 | 1.00 | 51,457 | 51,251 | 1.00 |
| `jerasure_matrix_encode` | 7+3, w = 8, 64 KiB | 1,012,176 | 1,011,972 | 1.00 | 765,632 | 765,532 | 1.00 |
| `jerasure_matrix_encode` | 10+4, w = 16, 104,832 B | 4,987,305 | 4,987,035 | 1.00 | 2,673,574 | 2,673,314 | 1.00 |
| `jerasure_matrix_encode` | 7+3, w = 32, 64 KiB | 2,676,095 | 2,675,969 | 1.00 | 1,549,915 | 1,549,745 | 1.00 |
| `jerasure_matrix_decode` | 2+1, w = 8, 1 KiB, lost: D0 | 1,321 | 1,438 | 1.09 | 1,197 | 1,214 | 1.01 |
| `jerasure_matrix_decode` | 4+2, w = 8, 1 KiB, lost: D0 | 2,623 | 2,729 | 1.04 | 2,451 | 2,442 | 1.00 |
| `jerasure_matrix_decode` | 7+3, w = 8, 4 KiB, lost: D0 | 12,569 | 12,623 | 1.00 | 12,400 | 12,342 | 1.00 |
| `jerasure_matrix_decode` | 7+3, w = 8, 4 KiB, lost: D0, D1 | 49,812 | 45,906 | 0.92 | 39,373 | 35,961 | 0.91 |
| `jerasure_matrix_decode` | 7+3, w = 8, 4 KiB, lost: D0, C1, C2 | 68,065 | 68,192 | 1.00 | 51,991 | 51,986 | 1.00 |
| `jerasure_matrix_decode` | 7+3, w = 8, 64 KiB, lost: D0, D1, D2 | 1,151,210 | 1,146,388 | 1.00 | 854,630 | 850,416 | 1.00 |
| `reed_sol_r6_encode` | 8+2, w = 8, 4 KiB | 57,791 | 57,559 | 1.00 | 52,011 | 51,770 | 1.00 |
| `jerasure_schedule_encode` | 7+3, w = 8, 16 KiB | 378,091 | 371,103 | 0.98 | 365,711 | 359,035 | 0.98 |
| `jerasure_schedule_decode_lazy` | 7+3, w = 8, 16 KiB, lost: D0 | 145,565 | 64,924 | 0.45 | 130,830 | 61,051 | 0.47 |
| `jerasure_schedule_decode_lazy` | 7+3, w = 8, 16 KiB, lost: D0, D1 | 469,033 | 286,822 | 0.61 | 447,245 | 270,995 | 0.61 |
| `jerasure_schedule_decode_lazy` | 7+3, w = 8, 1 MiB, lost: D0, D1 | 15,924,639 | 15,465,414 | 0.97 | 15,393,364 | 14,950,956 | 0.97 |
| `jerasure_bitmatrix_encode` | 10+4, w = 4, 104 KiB | 5,855,403 | 5,593,332 | 0.96 | 5,577,624 | 5,341,608 | 0.96 |
| `jerasure_bitmatrix_decode` | 10+4, w = 4, 104 KiB, lost: D0, D1 | 2,905,059 | 2,712,727 | 0.93 | 2,756,598 | 2,589,358 | 0.94 |
| `galois_wNN_region_multiply` | w = 8, 64 B | 312 | 317 | 1.02 | 248 | 252 | 1.02 |
| `galois_wNN_region_multiply` | w = 8, 4 KiB | 4,597 | 4,603 | 1.00 | 3,273 | 3,277 | 1.00 |
| `galois_wNN_region_multiply` | w = 16, 4 KiB | 8,795 | 8,800 | 1.00 | 4,960 | 4,965 | 1.00 |
| `galois_wNN_region_multiply` | w = 32, 4 KiB | 15,584 | 15,589 | 1.00 | 8,149 | 8,153 | 1.00 |
| `galois_region_xor` | 64 B | 199 | 178 | 0.89 | 178 | 160 | 0.90 |
| `galois_region_xor` | 4 KiB | 1,964 | 1,942 | 0.99 | 1,943 | 1,924 | 0.99 |
| `jerasure_do_parity` | k = 2, 64 B | 254 | 268 | 1.06 | 231 | 252 | 1.09 |
| `jerasure_do_parity` | k = 7, 4 KiB | 11,838 | 11,737 | 0.99 | 11,700 | 11,626 | 0.99 |
| `reed_sol_galois_wNN_region_multby_2` | w = 8, 64 B | 296 | 333 | 1.12 | 275 | 307 | 1.12 |
| `reed_sol_galois_wNN_region_multby_2` | w = 8, 4 KiB | 4,328 | 4,365 | 1.01 | 3,551 | 3,583 | 1.01 |
| `reed_sol_vandermonde_coding_matrix` | 7+3, w = 8 | 17,992 | 17,734 | 0.99 | 16,080 | 16,116 | 1.00 |
| `reed_sol_vandermonde_coding_matrix` | 10+4, w = 16 | 55,742 | 54,994 | 0.99 | 47,857 | 47,953 | 1.00 |
| `cauchy_good_general_coding_matrix` | 7+3, w = 8 | 38,542 | 34,548 | 0.90 | 28,943 | 21,936 | 0.76 |
| `jerasure_invert_matrix` | 7+3, w = 8 | 19,382 | 19,054 | 0.98 | 18,149 | 18,137 | 1.00 |
| `jerasure_smart_bitmatrix_to_schedule` | 4+2, w = 4 | 11,644 | 12,485 | 1.07 | 17,424 | 12,087 | 0.69 |
| `jerasure_smart_bitmatrix_to_schedule` | 7+3, w = 8 | 192,059 | 183,660 | 0.96 | 193,243 | 175,906 | 0.91 |
| `jerasure_dumb_bitmatrix_to_schedule` | 4+2, w = 4 | 8,800 | 10,025 | 1.14 | 14,660 | 10,775 | 0.73 |
| `jerasure_dumb_bitmatrix_to_schedule` | 7+3, w = 8 | 177,468 | 182,773 | 1.03 | 174,747 | 186,778 | 1.07 |
| `jerasure_generate_schedule_cache` | 6+2, w = 8 | 4,259,348 | 2,696,668 | 0.63 | 3,978,613 | 2,550,488 | 0.64 |
<!-- END T14 -->

Encoding costs the same, decoding the same or less from chunks of 4 KiB on; with 1 KiB the plan of the decoder adds up to 9 %. Making a schedule by itself is up to 31 % cheaper or 14 % dearer than before: rows are packed into 64-bit words first, which pays for the lazy decoder, the schedule cache and
the smart schedule of a larger matrix; for the others it depends on the compiler. `jerasure_do_parity` and the multiplications by 2 ask in every call whether there is a kernel for many regions, a few dozen instructions.

### T5 Native x86-64 wall-clock (same library, SSSE3 vs scalar)
<!-- BEGIN T5 -->
| benchmark (native x86-64, one pinned thread) | scalar MB/s (min–max) | SSSE3 MB/s (min–max) | time ratio | instruction ratio (T4) |
| --- | ---: | ---: | ---: | ---: |
| region multiply-xor w=8 1 MiB | 1110 (790.0-1232.9) | 13430 (5830.0-15733.7) | 12.1x | 7.5× |
| region multiply-xor w=16 1 MiB | 2384 (2036.5-2522.6) | 6023 (4914.4-7681.6) | 2.5x | 3.1× |
| region multiply-xor w=32 1 MiB | 2296 (1527.8-2543.1) | 3979 (2930.1-4518.7) | 1.7x | 1.7× |
| region XOR 1 MiB | 20698 (12732.8-25008.1) | 18214 (12239.2-25174.4) | 0.9x | 1.0× |
| jerasure reed_sol_van 7+3 1 MiB chunks encode | 524 (389.1-679.0) | 3323 (3042.9-3887.2) | 6.3x | 6.3× |
| jerasure reed_sol_van 7+3 1 MiB chunks decode | 531 (323.6-590.7) | 3700 (1958.7-4255.6) | 7.0x | 6.6× |
| jerasure cauchy_good 7+3 1 MiB chunks encode | 3641 (2673.4-4038.9) | 3802 (2616.9-4630.3) | 1.0x | 1.0× |
| jerasure cauchy_good 7+3 1 MiB chunks decode | 2587 (1567.8-2784.7) | 2639 (1604.1-2729.9) | 1.0x | 1.0× |

Host: Intel(R) Xeon(R) Processor @ 2.10GHz; median of 9 interleaved runs per build.
<!-- END T5 -->

This is the only wall-clock evidence available here for what a split-table kernel buys over gf-complete's scalar code. Where the SIMD kernel replaces table look-ups (w = 8), the ratio of the times matches or exceeds the
ratio of the instructions, because the scalar loop is a chain of dependent loads. For w = 16 and 32 it is somewhat below. Region XOR and the Cauchy codes show 1.0× in both columns: SSE2 is part of the x86-64 baseline, so the compiler
vectorizes the scalar XOR loop anyway. It is a shared cloud machine; read the time ratios as ±25 %.

## 7. What did not get faster, and what was tried and left out

* **One region at a time**, w = 8: between 17 % more cycles (P870) and 11 % fewer (C920v2) than in the second round (E3).
* **Half registers for the look-ups.** On the X60 `vrgather.vv` on half a register takes 1 cycle instead of 4. With it, the arithmetic of a 7+3 encoder drops by 25 %, the overhead of the loop doubles, and the
  estimate says 4 % faster if nothing overlaps and 33 % if everything does. The X100, with the same VLEN, would be 1.5 times slower. It would take a list of CPU models to choose, and hardware to decide.
* **LMUL 1 or 2 for the loads.** Products of many regions would cost 3 to 4 % more on the C920v2, 1 to 2 % more on the X60, nothing on the X100, and 6 to 12 % less on the P870; one region up to 21 % more or 17 % less. LMUL 4 stays.
* **One kernel for all w = 16 and 32 products** instead of a separate loop for a single destination: up to 22 % slower.
* **Without the register copies** that GCC 14 makes around segment loads (clang does not): 0 to 2 % faster, for less readable code.
* **A smarter XOR schedule** (fewer XORs through common subexpressions) would change the order of operations in schedules that applications create and keep. Not touched.

## 8. Expectations and measurements (PLAN.md, section 8)

| Plan | Measured |
|---|---|
| region w=8: 8.0 → 0.875 / 0.437 / 0.218 instructions per byte (VLEN 128/256/512) | scalar 10.0 (multiply), 12.0 (multiply-XOR) with GCC 14; RVV: table T1 |
| jerasure 4+2, encode and decode together: ≈ 22 → ≈ 2.5–3.5 at VLEN 256 | 22.2 → table T2 |
| Cauchy: ~0.6 → ~0.03 instructions per byte of XOR | 0.875 → table T1 |
| hardware: 4–8× encode throughput on cores with cheap LMUL-1 `vrgather` | not measurable here; the estimate says for Reed-Solomon 4 to 15× for w = 8 from 4 KiB on, 1.0 to 3.6× for w = 16 and 32 (E1) |

## 9. Reproduce

```bash
scripts/fetch_upstream.sh && scripts/build.sh all r2-rv-rvv-gcc up-x86-sse up-a64-neon && plugins/build.sh
```

```bash
bench/run_isal_compare.sh
```

```bash
python3 bench/cycles.py
```

```bash
python3 bench/counts.py all
```

```bash
bench/run_native_x86.sh
```

```bash
python3 docs/gen_tables.py
```

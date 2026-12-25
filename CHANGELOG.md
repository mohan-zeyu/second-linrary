# Changelog

What programs with gf-complete and jerasure notice. The interface of upstream, the sonames and the
format of the coded data are the same in all versions.

## 2.0 (not released yet)

jerasure computes several regions in one pass over the memory, which makes encoding and decoding
faster. The [performance report](docs/performance-report.md) has the estimates for four RISC-V cores,
also for the few calls that take longer.

* New functions of gf-complete, on every architecture: `gf_multiply_regions`, `gf_xor_regions` and
  `gf_raid6_regions`. This jerasure needs a gf-complete that has them; an older jerasure works with
  the new gf-complete.
* `jerasure_matrix_decode` and `jerasure_bitmatrix_decode` leave out an erased device whose pointer
  is `NULL`.
* `--disable-sse` leaves the RVV kernels alone. A compiler that is too old for them, or flags for one
  vector length, do no harm.

Fixed:

* wrong parity with several threads: the first use of a field by two threads at once, and w = 32
  without SIMD kernels
* wrong data without an error if a schedule cannot repair the lost devices
* scalar code instead of SIMD in the first call of a process
* crashes with `r2 = NULL` in `galois_w08_region_multiply` and its twins, and in the decoders with
  schedules if nothing is lost
* an illegal instruction if vectors are switched off for the process, or if the processor has the
  draft 0.7.1 of the vector extension and the kernel reports V (versions 1.0 and 1.1)

## 1.1 (2026-11-28)

The libraries are those of version 1.0. New are the comparison with ISA-L, the checks with Ubuntu's
packages for OpenStack Swift, and checks on every push.

## 1.0 (2026-11-08)

* RVV kernels for one region at a time: products in GF(2^4), GF(2^8), GF(2^16) and GF(2^32), and XOR.
  The library chooses them at run time.
* A patch for Ceph's build, which compiles only the kernels for the vector extension.
* Fixed: access outside of regions that are shorter than their alignment, on all architectures, and
  a heap overflow in jerasure's example `decoder.c`.

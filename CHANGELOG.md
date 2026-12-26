# Changelog

This is what programs with gf-complete and jerasure notice. They work unchanged with every version;
the sonames and the format of the coded data stay. The versions are those of this repository. The
libraries still call themselves gf-complete 1.0 and jerasure 2.0, like upstream's.

## 2.0 (not released yet)

jerasure calculates several regions in one pass over the memory. Its encoders, decoders and
schedules are new code, also on x86 and ARM ([docs/integration.md](docs/integration.md), section 1).

* **Speed.** The table has the estimated cycles of version 1.1 divided by those of version 2.0, as
  geometric means over the calls in [bench/ec_shapes.c](bench/ec_shapes.c). Where the number is
  below 1, version 2.0 is slower.

<!-- gen:releases -->
| calls | X60 | C920v2 | X100 | P870 |
| :--- | ---: | ---: | ---: | ---: |
| Reed-Solomon, w = 8, regions from 4 KiB on: encode | 1.5 | 1.7 | 1.6 | 1.6 |
| the same: decode, several devices lost | 1.4 | 1.6 | 1.5 | 1.5 |
| RAID-6: encode | 4.1 | 4.3 | 3.9 | 3.7 |
| Cauchy codes: encode, decode | 3.0 | 3.0 | 3.1 | 2.9 |
| Reed-Solomon, w = 16 and 32: encode | 1.2 | 1.2 | 1.2 | 1.1 |
| one of several lost devices wanted | 10.6 | 9.2 | 10.2 | 7.1 |
| decode with k = 2, regions of up to 512 bytes | 0.8 | 0.8 | 0.8 | 0.8 |
<!-- /gen -->

* **New functions of gf-complete:** `gf_multiply_regions`, `gf_xor_regions`, `gf_raid6_regions` and
  `gf_regions_in_one_pass`. `gf_multby_one` is public.
* **`libJerasure.so.2.1.0` needs `libgf_complete.so.1.1.0` or later.** jerasure's `configure` tests
  for it. An older jerasure works with the new gf-complete.
* **Devices that nobody needs:** `jerasure_matrix_decode` and `jerasure_bitmatrix_decode` leave out
  an erased device whose pointer is `NULL`.
* **Decoding with a schedule** makes the schedule several times faster.
* **Builds:** `--disable-sse` leaves the RVV kernels alone. A compiler that is too old for them, or
  flags for one vector length, do no harm.

Fixed ([correctness report](docs/correctness-report.md), section 7):

* wrong parity with several threads, for two reasons;
* wrong data without an error if a schedule cannot restore the lost devices: the decoders return -1;
* wrong data without an error if a device is named twice in the list of
  `jerasure_schedule_decode_lazy`;
* a wrong second parity of RAID-6 after `galois_change_technique`, because `reed_sol_r6_encode` kept
  the polynomial of its first call. The parity of such a program changes;
* too little memory for the first field of a process, or scalar code in its first call;
* crashes with `r2 = NULL` in `galois_w08_region_multiply` and its twins, and in two decoders if
  nothing is lost;
* an illegal instruction if vectors are switched off for the process, or on processors with the
  draft V 0.7.1 (mistakes of versions 1.0 and 1.1).

## 1.1 (2026-11-28)

The libraries are the same as in version 1.0. New are a comparison with ISA-L, checks with Ubuntu's
packages for OpenStack Swift, and checks on every push.

## 1.0 (2026-11-08)

* Vector kernels for one region at a time: products in GF(2^4), GF(2^8), GF(2^16) and GF(2^32), and
  XOR. The library chooses them at run time.
* A patch for Ceph's build.
* Fixed: access outside of regions that are shorter than their alignment, and a heap overflow in
  jerasure's example `decoder.c`.

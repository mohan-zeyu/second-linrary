# Design

This document explains how the RISC-V Vector kernels of gf-complete and jerasure work and why they
are built this way. [performance-report.md](performance-report.md) has the numbers,
[correctness-report.md](correctness-report.md) the checks, and [integration.md](integration.md) says
how to use the libraries.

## 1. Goals

* **Fast for whole calls.** What counts is encoding or decoding a stripe, with the memory traffic
  that belongs to it, not the multiplication of one region alone.
* **One library for every processor.** Vectors of any length from 128 bits on, and processors
  without vectors.
* **Existing calls work unchanged.** Ceph's plugins and liberasurecode need no change in their code.
  All results are the same bytes as upstream's, except where those are wrong.
* **Maintainable.** Intrinsics, no assembly, no tricks for a single core.

## 2. Words

| word | meaning |
|:---|:---|
| device | one of the places that a stripe is spread over; Ceph says chunk or shard, Swift says fragment |
| region | a stretch of memory that is processed as one: what one device has of a stripe |
| k, m | number of data devices and of coding devices |
| w | number of bits of a field element: 8, 16 or 32 in matrix codes; in bit-matrix codes also the number of packets that belong together |
| matrix code | every coding region is a sum of products: matrix element times data region (Reed-Solomon codes) |
| bit-matrix code | the same with a matrix of zeros and ones over packets, so that only XOR is needed (Cauchy, Liberation, Blaum-Roth and Liber8tion codes) |
| schedule | a list of XOR operations that calculates a bit-matrix code and reuses intermediate results |
| kernel | a function that is compiled with the vector extension |

## 3. Structure

| file | content |
|:---|:---|
| `gf-complete/src/rvv/` | the kernels: one file per field width, and `gf_rvv.c` for XOR, RAID-6 and what the wider fields share |
| `gf-complete/src/gf_regions.c` | the functions for several regions: they choose a kernel, or go region by region where there is none |
| `gf-complete/src/gf_cpu.c` | finds out, once per process, whether vectors can be used |
| `gf-complete/src/gf_w{4,8,16,32}.c` | upstream's methods; where they look for SSSE3 or NEON, they also look for RVV |
| `jerasure/src/jerasure.c` | codes as products of a matrix and a list of regions; decoding; schedules |
| `jerasure/src/galois.c` | the fields that all threads of a process share |

`gf_complete.h` declares four functions that upstream does not have:

| function | what it does |
|:---|:---|
| `gf_multiply_regions` | products of a matrix and a list of regions |
| `gf_xor_regions` | a list of XOR operations with any number of sources each |
| `gf_raid6_regions` | both coding regions of RAID-6 |
| `gf_regions_in_one_pass` | tells whether a field has a kernel for the first one |

They work on every architecture. jerasure is written with them, so each code exists once.
`gf_multby_one`, upstream's XOR of one region, is public as well, because jerasure calls it.

## 4. One region

**Split tables.** A multiplication by a constant `a` in GF(2^8) is linear: `a*x = low[x & 15] ^
high[x >> 4]`. The two tables have 16 entries of one byte. `vrgather.vv` looks up all bytes of a
register at once. It is the counterpart of `pshufb` on x86 and `tbl` on ARM.

**Wider fields.** For w = 16 and 32 a segment load separates the bytes of every word into registers
of their own. A product then takes 8 or 32 look-ups per word. The tables of a multiplier are made in
every call, so this is done with vectors, too.

**Register groups.** Data is loaded in groups of four registers: with 128-bit registers this is a
cache line. The look-ups take one register at a time, because on most cores the cost of
`vrgather.vv` grows with the square of the group size. XOR and RAID-6 need no look-ups and use
groups of eight.

**Any alignment.** For w = 8, 16 and 32, upstream's scalar loops accept every address that is a
multiple of the word size, so the kernels do, too. The SSE and NEON kernels need source and
destination to be congruent modulo 16.

## 5. Several regions

Upstream works region by region: it reads each data region once per coding device, and reads and
writes each coding region once per data device. With vectorized arithmetic, 40 to 55 % of the
estimated cost of such an encoder is loads and stores, and cache misses come on top. One pass avoids
nearly all of it:

| operation with k data and m coding devices | region by region | one pass |
|:---|---:|---:|
| encoding: loads of each data region | m | 1 |
| encoding: loads and stores of each coding region | k-1 and k | 0 and 1 |
| RAID-6, region Q: loads and stores | 2k-2 and 2k-1 | 0 and 1 |
| XOR schedule: loads and stores of a packet with s sources | s-1 and s | 0 and 1 |

**Products.** For each piece of four registers, the kernel goes through all sources and splits every
byte into its digits once. It keeps up to four sums in registers and stores them at the end. Four
sums are what 32 registers have room for; codes with more coding devices take several passes.
Coefficients 0 and 1, which every code has, cost nothing or one XOR. `gf_multiply_regions` looks at
the matrix first and chooses:

* an XOR for each row, if the rows consist of zeros and ones and share no source, such as a parity;
* the kernel for w = 8 for other matrices of zeros and ones, because 0 and 1 mean the same in every
  field;
* one pass for up to four rows that share sources;
* one row at a time for w = 32, and for w = 16 if there are few products. Here loading the tables
  costs more than loading the data again.

If there are several passes, each of them works on 16 KiB before the next piece begins, so the
sources stay in the L2 cache.

**XOR.** The input is a list of groups, each with a destination and its sources. Each group is one
loop with one store at the end. A schedule is a list of many groups that use each other's results.
They are processed in slices of 4 KiB, so a packet is still in the cache when the next group reads
it.

**RAID-6.** P is the sum of the data regions, Q the sum of 2^j times region j. Horner's rule needs
one doubling per region and no table: a shift, and an XOR with the polynomial where the top bit was
set.

## 6. jerasure

**Decoding.** A row of the coding matrix says C = x D + rest. If D is lost, the same row says D =
C/x + rest/x. So each lost data device changes places with a coding row, and the result is put into
the other rows. This is Gauss-Jordan elimination for the lost columns only. Upstream inverts the
whole matrix of k rows, or k·w for bit matrices. One function serves matrices, bit matrices and
schedules.

**Pieces.** Decoding has up to three steps, and later ones read what earlier ones wrote. For matrix
codes with vector kernels, all steps work on one piece of the regions (8 or 16 KiB) before the next
piece begins. So the results are still in the cache.

**Devices that nobody needs.** `jerasure_matrix_decode` and `jerasure_bitmatrix_decode` do not
reconstruct an erased device whose pointer is `NULL`. An application that needs one lost block saves
the work for the others. Upstream crashes in this case. The decoders with a schedule need a buffer
for every erased device.

**Shared buffers.** Ceph passes one buffer of zeros for all devices that are absent or not wanted. A
region that is written is then also read as data, and the result of the wanted regions depends on
the order. The functions recognize this and give what upstream's order gives, byte for byte.

**Schedules.** Ceph makes a new schedule for every decoding call. The rows of the bit matrix are
compared 64 columns at a time, and a schedule that never leaves the library is one block of memory.
The schedules are the same as upstream's, operation by operation.

**Small regions.** Erasure codes are also used for packets of a few hundred bytes. There the set-up
counts, so the lists and matrices of small codes are on the stack and need no `malloc`.

## 7. Which code runs

**At run time.** `gf_cpu_identify` decides once per process:

1. If `GF_COMPLETE_DISABLE_RVV` is in the environment, with any value, the library stays scalar.
2. `AT_HWCAP` must report V. It says whether *this process* may use vectors: Linux clears the bit if
   vector use is switched off.
3. `riscv_hwprobe`, where it exists, must not contradict.
4. One `vsetvli` must accept settings of V 1.0. On some boards, Linux also reports V for processors
   with the draft 0.7.1, whose instructions mean something else.
5. A register must have at least 128 bits, because a table of 16 bytes has to fit into one.

A field that was made with `GF_REGION_NOSIMD`, with ALTMAP or with functions of the application
keeps its behaviour. `gf_multiply_regions()` uses the kernels for several regions only if the
`multiply_region` of the field is one of the RVV kernels, and `gf_raid6_regions()` only for a field
that multiplies by two in the default way.

**At build time.** Only the files in `src/rvv/` are compiled with V. Everything else keeps the flags
of the distribution, so the library runs on processors without vectors. It also makes its choice in
files that are compiled without V: in the others, the compiler may use vector instructions from the
first line of a function on. The kernels are kept out of link-time optimization, since GCC would
compile them again without V. They need GCC 14 or clang 18; with an older compiler the library is
built without them.

**Adding a kernel.** gf-complete asks for the processor twice: when it calculates the size of a
field, and when it fills the field. Both places must come to the same answer, or the field is larger
than its memory. So a new kernel has to be named in both. And every public function that can be the
first call of a process finds out about the processor itself.

**Compatibility.** This jerasure needs this gf-complete, and its `configure` tests for that. An
older jerasure works with it, too ([integration.md](integration.md), section 5).

## 8. Threads, memory and errors

* Any function may be the first one that a process calls, from any number of threads. Processor
  flags, fields and tables are published when they are complete.
* A multiplication does not change the default fields of jerasure, so threads can share them.
  Upstream keeps the tables of the last multiplier in the default field for w = 32; here they are on
  the stack. Fields of a few other methods have such tables, too ([integration.md](integration.md),
  section 6).
* If memory runs out, a function does without it or returns an error. Two cases end in a message and
  `assert` instead. One is a field, as in upstream. The other is a list of more than 256 devices in
  `jerasure_schedule_encode` and the two `dotprod` functions, which cannot return an error.

## 9. How decisions are made

No RISC-V board was available. A QEMU plugin adds up the published cost of each vector instruction
on four cores and simulates their caches ([plugins/](../plugins)). The model has no latencies, and
its main number assumes that instructions do not overlap.
[performance-report.md](performance-report.md), section 1, says how far to trust these estimates,
and [hardware-run-guide.md](hardware-run-guide.md) how to check them on a board.

Counting instructions instead is misleading. It does not show memory traffic, and it does not show
that `vrgather.vv` costs 0.5 cycles on one core and 4 on another.

Two choices cost something on one of the cores, because one library has to serve all of them:

* Groups of four registers for data, and of eight for XOR and RAID-6, are the best choice, or
  nearly, on three cores. On the fourth one, the P870, such loads take 3.3 to 3.7 times as long as
  loads of the same registers in pairs. This is the main reason why XOR gains so little there. With
  pairs, the X60 and the C920v2 would lose: their loads take 1.1 to 1.2 times as long in pairs, and
  the loops have more instructions.
* On the SpacemiT X60, a look-up in half a register takes a quarter of the time of one in a full
  register, so loops over half registers would be faster there. On the X100, which has the same
  vector length, they would be slower, because they consist of twice as many instructions.

On cores with registers of 512 bits and more, `vrgather.vv` can be slow, because it pays for 64
table entries although 16 are used. The kernels are correct there. Whether they are fast is a
question for a board.

## 10. What was left out

| idea | reason |
|:---|:---|
| carry-less multiplication | needs the Zvbc extension; no advantage over split tables |
| several destinations in one pass for w = 32 | no faster than one after the other: a product needs all 32 tables again |
| better XOR schedules | jerasure hands its schedules to the application, so they are a part of the interface |
| w = 64 and 128 | no caller: jerasure, Ceph and liberasurecode stop at 32 |
| ALTMAP | no caller |
| single products (`multiply.w32`) | one table look-up in scalar code |
| prefetching, non-temporal hints, assembly | tied to one core |

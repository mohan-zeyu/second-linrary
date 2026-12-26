# Correctness report

With the vector kernels, gf-complete and jerasure produce the same bytes as without them. They also
agree with four references: a multiplication bit by bit, upstream's jerasure, Intel ISA-L, and the
arithmetic of liberasurecode. This holds for vector registers of 128 to 1,024 bits, with GCC 14 and
clang 18, on processors without vectors, and with several threads. Ten defects that existed before
were found on the way and are fixed (section 7).

## 1. What counts as correct

Arithmetic in GF(2^w) is exact, so there is no tolerance: every byte has to be the same as
upstream's. That includes the bytes around a region, which must not change, and the return values,
decoding matrices and schedules.

There are two exceptions. Where upstream crashes or returns wrong data, this version differs on
purpose; section 7 lists these cases. And an erased device whose pointer is `NULL` is not
reconstructed. Then the other devices must be the same as after a complete decode.

## 2. What is compared with what

`tests/run.py --list` explains the checks, and `tests/run.py <check>` runs one of them. All of them
pass.

<!-- gen:checks -->
| check | what it calculates | compared with | amount | situations |
| :--- | :--- | :--- | ---: | ---: |
| `region-kernels` | all region methods, w = 4 to 32 | bit by bit | 71.4 GB | 11 |
| `region-kernels-exhaustive` | all multipliers for w = 16, 65,536 for w = 32 | bit by bit | 20.7 GB | 10 |
| `region-functions` | the functions for several regions | bit by bit | 3.2 million comparisons | 23 |
| `jerasure-upstream` | all functions of jerasure that work on regions | upstream's jerasure | 3.0 million comparisons | 23 |
| `isal-oracle` | products, encoding and decoding, w = 8 | ISA-L | 0.6 GB | 5 |
| `liberasurecode-oracle` | products, w = 16 | liberasurecode | 187.7 million products | 5 |
| `gf-unit` | gf-complete's unit test, w = 4 to 128 | its own references | 461 runs | 5 |
| `jerasure-examples` | the output of jerasure's examples | scalar code | 192 runs | 6 |
| `encoder-decoder` | files, encoded and repaired | the original files | 80 files | 4 |
| `kernel-choice` | which function a method uses | the expected one | 54 methods | 3 |
| `threads` | first calls of four threads at once | one thread | 749 processes | 5 |
| `robustness` | see section 4 |  | 22 runs | 13 |
<!-- /gen -->

* **Bit by bit** means shift and add. This multiplication uses no table and no vector instruction.
  The checks compare it with every region method of gf-complete, also with those that have no vector
  kernel. In addition, each method must give the same output in all situations.
* **Upstream's jerasure** is linked into the same program, on scalar code and with other names for
  its symbols. Random codes, sizes, addresses and erasures go through both versions. Among them are
  the calls that a new order of operations could break: one buffer for several devices, as Ceph
  passes it, and destinations that are also sources. Others are only unusual: matrices that cannot
  be inverted, incomplete stripes, no data, 300 devices, fields with other polynomials.
* **ISA-L** uses the same field for w = 8. It gets jerasure's matrix, and its C code, its RVV
  assembly and jerasure must encode the same bytes. jerasure then decodes what ISA-L has encoded.
* **liberasurecode** has its own arithmetic for w = 16, with logarithms.

## 3. In which situations

GCC 14 and clang 18 compile the programs. They run in QEMU's user mode, those for x86-64 directly.
The checks with random cases, `region-functions` and `jerasure-upstream`, run in all of these
situations except the one with the draft V 0.7.1. The others run in a part of them:

| situation | which mistakes it shows |
|:---|:---|
| registers of 128, 256, 512 and 1,024 bits | code for one vector length |
| instructions fill elements that they may overwrite with ones | results that rely on the rest of a register |
| `vsetvl` returns half of the remaining length where the standard allows it | loops that expect full registers |
| no vector extension, or `GF_COMPLETE_DISABLE_RVV` is set | vector instructions outside of the kernels, the wrong choice |
| a simulated processor with the draft V 0.7.1 | a wrong decision about the processor |
| compiled with `-fsanitize=undefined` | undefined behaviour, reading behind the end of a table |
| compiled without the kernels; x86-64 with SSE and without; AArch64 with NEON | changes for RISC-V that harm the others |

The CI runs a shorter form of all this, `make check`, on every push.

## 4. Robustness

* **Memory outside of the regions.** Regions lie between guard bytes, or at the edge of an
  inaccessible page. So writing before or behind a region is found, and with the page also reading.
* **Threads.** Four threads make their first calls at the same moment, each time in a new process.
  Each one compares its results with those of a single thread. As a control, the test also runs with
  upstream's jerasure, where 98 % of the processes for RISC-V and 78 % of those for x86-64 calculate
  wrong parity. The threads wait for each other before these calls, so this shows that the defect
  exists, not how often a program meets it. ThreadSanitizer finds nothing in this version.
* **No memory.** One allocation of a call fails: each of the first 40, then a sample of the later
  ones. The call reports an error or gives the right result, and nothing leaks.
* **First calls.** Every function that can be the first one of a process is the first one in a
  process of its own.
* **Vector instructions.** A disassembler looks through all objects. Only those of `src/rvv/`
  contain vector instructions, and these run only after the choice at run time.

## 5. Builds and callers

* **Build systems.** `make check-build-systems` configures, builds and installs both libraries as
  distributions do, with the tests of the libraries themselves. It also builds gf-complete for
  RISC-V with other options and with a compiler that is too old for the kernels, and runs its unit
  test with and without vectors.
* **Old and new versions.** The check `mixed-versions` runs upstream's `libJerasure.so.2` on this
  `libgf_complete.so.1`. The coding regions are the same.
* **Ceph.** The library is built by Ceph's own CMake files ([integration.md](integration.md),
  section 2).
* **OpenStack Swift.** The whole chain of libraries was tried from source and with Ubuntu's
  packages, including the tests of liberasurecode and PyECLib
  ([openstack-swift.md](openstack-swift.md), section 4).

## 6. Do the checks see mistakes?

`make check-mistakes` plants 81 mistakes in copies of the sources, one at a time: a wrong row, a step
in the wrong order, an array that is too short, a processor that nobody asks, a flag that the
compiler does not get. After each one it runs the check that has to notice it. The checks notice all
of them. `tests/mistakes.toml` is the list, `results/mistakes.csv` the result. It has only mistakes
that a caller of the libraries can see. Those that passed at first led to new cases in the checks.

## 7. Defects of upstream that are fixed

Ten defects existed before this project, nine in gf-complete and jerasure and one in the way Ceph
builds them.

1. **Access outside of a region**, on all architectures. If a region is shorter than the distance to
   the next aligned address, `gf_set_region_data` puts the start of the aligned part behind the end
   of the region. `gf_multby_one(src, dest, 1, 1)` writes until the program crashes. jerasure is not
   affected.
2. **Wrong parity with several threads and w = 32 without SIMD.** The default method keeps the
   tables of the last multiplier in the field, and jerasure uses one field for all threads. x86 and
   ARM do not show it as long as their SIMD kernels are in use, because these do not need the
   tables. The tables are on the stack here.
3. **Wrong parity if two threads use a field for the first time together**, on all architectures.
   jerasure published fields and tables before they were complete.
4. **Wrong data without an error.** The decoders with an XOR schedule returned 0 if the bit matrix
   cannot be inverted for the erased devices. This happens with Blaum-Roth codes when w + 1 is not a
   prime. Ceph still accepts w = 7 for old pools, and there some losses of two devices cannot be
   repaired. The decoders return -1 here.
5. **RAID-6 after a change of the field.** `reed_sol_r6_encode` kept the polynomial of its first
   call. If a program then changed the field with `galois_change_technique`, the second parity no
   longer fitted the coding matrix, and decoding gave wrong data. The encoder follows the field here.
6. **The first call of a process.** `gf_error_check` and `gf_multby_one` did not ask for the
   processor. If `galois_init_field` made a field for w = 8 before anything else had asked, the
   field was 8 KiB larger than its memory. `gf_multby_one` took the scalar path.
7. **A crash with `r2 = NULL`** in `galois_w08_region_multiply` and its twins for w = 16 and 32,
   although `galois.h` allows it.
8. **Unusual lists of erased devices.** With an empty list, `jerasure_schedule_decode_lazy` with
   `smart` = 1 and `jerasure_schedule_decode_cache` used memory that is not theirs. They crashed,
   did not return or reported an error. With a device named twice, `jerasure_schedule_decode_lazy`
   returned 0 and wrong data. Here the lists work as in the other decoders.
9. **A heap overflow by one byte** in jerasure's example `decoder.c`.
10. **Ceph compiles all of gf-complete with V** on riscv64. The compiler then uses vector
    instructions everywhere, and the plugin crashes on processors without them. The patch in
    [ceph/](../ceph) compiles only the kernels with V.

One thing is known and stays as it is: on x86-64, upstream compiles the whole library with the flags
for SSSE3, SSE4 and PCLMUL if the machine that builds it has them. Such a library does not run on
much older processors.

## 8. What was not checked

* **A RISC-V processor.** QEMU executes the instructions as the standard describes them. It does not
  show mistakes of a processor, nor what its weaker order of memory accesses does to threads.
* **A running cluster.** Neither a Ceph OSD nor a Swift proxy was started, and Ceph's plugin was not
  compiled, only the libraries in it.
* **Other compilers.** clang 19, 20 and 23 compile the libraries, and the quick checks pass. The
  complete checks ran with GCC 14 and clang 18 only, and no newer GCC was tried.
* **Other systems** than Linux, and 32-bit RISC-V, which gets scalar code.

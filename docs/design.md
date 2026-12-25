# Design: a RISC-V Vector backend for gf-complete / jerasure

What was changed in gf-complete and jerasure and why, how the RVV code is selected at run time, how the kernels work, and the rules they
follow. Measurements are in [performance-report.md](performance-report.md), verification in
[correctness-report.md](correctness-report.md), the Ceph and OpenStack Swift wiring in [integration.md](integration.md). What the
third round found and changed is summarized in [round3.md](round3.md); the plan of the first round is [development/PLAN.md](development/PLAN.md).

## 1. Problem

`gf-complete` (Galois-field arithmetic) and `jerasure` (Reed-Solomon and XOR erasure codes built on it) sit underneath Ceph's `jerasure`,
`shec` and `clay` erasure-code plugins and OpenStack Swift's `jerasure_rs_vand` / `jerasure_rs_cauchy` backends (via liberasurecode). Upstream
has hand-written SIMD for x86 (SSSE3, SSE2, PCLMUL) and ARM (NEON) and **nothing for RISC-V**, where the scalar loops do ten to twelve
instructions per byte for w = 8 and 5.5 to 9 for the other widths.

The first two rounds closed that gap where upstream has its SIMD code, in the two functions that combine **one** source region with **one**
destination region: `multiply_region` and `gf_multby_one` (XOR). That made one pass over a region fast. It left the number of passes alone:

| operation, k data and m coding devices | region by region | one pass (third round) |
|---|---|---|
| encode: loads of a data region | m | 1 |
| encode: loads and stores of a coding region | k-1 and k | 0 and 1 |
| RAID-6 Q: loads and stores of the coding region | 2k-2 and 2k-1 | 0 and 1 |
| bit matrix, XOR schedule: loads and stores of a destination packet with s sources | s-1 and s | 0 and 1 |

Once the arithmetic is vectorized, this memory traffic is 40 to 55 % of the estimated cost of a 7+3 encoder and more for the XOR codes, and the time of cache misses comes on top. So the third round added
kernels that take all sources and destinations of an operation at once, and changed jerasure to use them.

## 2. What changed

| File | Change |
|---|---|
| **gf-complete** `src/rvv/gf_rvv_common.h` (new) | macro layer over the RVV intrinsics, interface of the one-pass kernels |
| `src/rvv/gf_rvv.c` (new) | VLEN probe, region XOR, XOR of many regions, RAID-6 P+Q, tables of a multiplier, the part of the one-pass product that all widths share |
| `src/rvv/gf_w8_rvv.c` (new) | GF(2^8): region multiply (split 8,4), one-pass product, BYTWO_b region multiply |
| `src/rvv/gf_w16_rvv.c`, `gf_w32_rvv.c` (new) | GF(2^16), GF(2^32): region multiply (split 4,w), one-pass product |
| `src/rvv/gf_w4_rvv.c` (new) | GF(2^4) region multiply |
| `include/gf_complete.h`, `src/gf.c` | three functions: `gf_multiply_regions`, `gf_xor_regions`, `gf_raid6_regions`; `gf_error_check()`: RVV counts as split-table SIMD, but not for ALTMAP; every entry point that depends on the CPU identifies it first |
| `src/gf_cpu.c`, `include/gf_cpu.h` | riscv64 branch of `gf_cpu_identify()`; the flag that says "identified" is published after the answers |
| `src/gf_w4.c`, `gf_w8.c`, `gf_w16.c`, `gf_w32.c`, `include/gf_w*.h` | every place that consults the SSSE3/NEON flags also consults the RVV flag; w = 32 without SIMD keeps its tables on the stack (section 8) |
| `src/gf.c` `gf_set_region_data()` | fix for an out-of-bounds access on all architectures (section 8) |
| `m4/ax_ext.m4`, `configure.ac`, `src/Makefile.am` | `RVV_FLAGS` probe, `--disable-rvv`, compile test of the intrinsics, build rules for `src/rvv/*.c`; library version 2:0:1 (functions added, same soname) |
| **jerasure** `src/jerasure.c` | matrix, bit-matrix and schedule operations as products of a matrix with lists of regions, in one pass where gf-complete has a kernel; decoding inverts only the block of the lost devices (section 6) |
| `src/galois.c`, `include/galois.h` | `galois_multiply_regions`, `galois_xor_regions`, `galois_raid6_regions`; fields are created once, whatever the number of threads |
| `src/reed_sol.c`, `src/cauchy.c` | RAID-6 encoding in one pass; no tables or fields that two threads could build at the same time |

Everything builds with GCC 14 and clang 18 or later (RVV intrinsics v0.12, `__riscv_` prefix). On other architectures the new functions of
gf-complete return 0 ("no kernel"), and jerasure then works region by region as before, with the same kernels.

## 3. How gf-complete picks a kernel, and where RVV plugs in

```
jerasure: galois_init_default_field(w)  ──►  gf_init_easy(gf, w)
                                              └─► gf_init_hard(gf, w, GF_MULT_DEFAULT, GF_REGION_DEFAULT, ...)
                                                    ├─ gf_cpu_identify()            sets gf_cpu_supports_* (once)
                                                    ├─ gf_error_check()             is the method legal on this CPU?
                                                    ├─ gf_scratch_size()            ── gf_w8_scratch_size(): DEFAULT + SIMD
                                                    │                                   ⇒ hybrid gf_w8_default_data
                                                    └─ gf_w8_init()
                                                         └─ gf_w8_table_init()      DEFAULT + SIMD ⇒ hybrid tables
                                                              └─ SET_FUNCTION(gf, multiply_region, w32, …)
                                                                   SSSE3: gf_w8_split_multiply_region_sse
                                                                   NEON : gf_w8_neon_split_init
                                                                   RVV  : gf_w8_rvv_split_init        ◄── new
```

The DEFAULT path is the one Ceph, Swift and jerasure use, because `galois_init_default_field()` is
`gf_init_easy()`. The rule applied at every selection site (the RVV flag is now consulted in 19 places across
`gf.c` and `gf_w{4,8,16,32}.c`): wherever the code tests
`gf_cpu_supports_intel_ssse3 || gf_cpu_supports_arm_neon`, it now also tests `|| gf_cpu_supports_riscv_rvv`;
wherever it has `#elif defined(ARM_NEON)` it gains `#elif defined(RISCV_RVV)` installing the RVV kernel. The
same condition must hold in `gf_w*_scratch_size()` and `gf_w*_init()`. Otherwise the hybrid
`gf_w8_default_data` (8 KiB more than the single table: 139,264 vs 131,072 bytes) would be written into a scratch buffer sized for the
single table. `GF_REGION_NOSIMD` still selects the scalar kernels, and an explicit `GF_REGION_SIMD` request on
a CPU without V still fails `gf_init_hard()`, exactly as on x86 without SSSE3.

| w | method → RVV kernel | scalar kernel it replaces (DEFAULT) | site |
|---|---|---|---|
| 4 | DEFAULT, TABLE → `gf_w4_single_table_multiply_region_rvv` | double table (`gf_w4_double_table_multiply_region`) | `gf_w4_single_table_init`, `gf_w4_table_init`, `gf_w4_scratch_size` |
| 8 | DEFAULT, SPLIT 8 4 → `gf_w8_split_multiply_region_rvv` | single table (`gf_w8_table_multiply_region`) | `gf_w8_table_init` (hybrid), `gf_w8_split_init`, `gf_w8_scratch_size` |
| 16 | DEFAULT, SPLIT 16 4 → `gf_w16_split_4_16_lazy_multiply_region_rvv` | `gf_w16_split_8_16_lazy_multiply_region` | `gf_w16_split_init` |
| 32 | DEFAULT, SPLIT 32 4 → `gf_w32_split_4_32_lazy_multiply_region_rvv` | `gf_w32_split_8_32_lazy_multiply_region` | `gf_w32_split_init`, `gf_w32_scratch_size` |
| 8 | BYTWO_b → `gf_w8_bytwo_b_multiply_region_rvv` | `gf_w8_bytwo_b_nosse_multiply_region` | `gf_w8_bytwo_init` (SSE2 site) |
| – | region XOR → `gf_rvv_region_xor` (from `gf_multby_one`) | 64-bit word loop | `gf_multby_one` |

The functions for many regions at once (section 5) are not methods of a field. `gf_multiply_regions()` looks which `multiply_region` the
field has, and uses the one-pass kernels only if that is the RVV one for w = 8, 16 or 32. So a field that was created with
`GF_REGION_NOSIMD`, with ALTMAP or with any other method keeps its behaviour, and so does one whose functions belong to the application.

`results/c1_dispatch.csv` records the function each method installs (with RVV, with
`GF_COMPLETE_DISABLE_RVV=1`, and on a CPU without V), read from a `DEBUG_FUNCTIONS` build.

## 4. Detection, dispatch and build

**Run time (`gf_cpu_identify`, riscv64 branch).**

1. `GF_COMPLETE_DISABLE_RVV` present in the environment, **with any value including `0`** (a presence test, like upstream's
   `GF_COMPLETE_DISABLE_NEON`): stay scalar. This is the A/B switch used by every test and benchmark here, and the one to use on hardware, in
   Ceph OSDs and in Swift object servers.
2. The 'V' bit of `AT_HWCAP` must be set. It says whether *this process* may use vector instructions: Linux clears it when vector use is switched off
   (`PR_RISCV_V_SET_CONTROL`, `abi.riscv_v_default_allow = 0`), and then the first vector instruction is a SIGILL.
3. `riscv_hwprobe` (Linux 6.4 and later) must not contradict. It describes the CPU and does not know about that switch, but it reports only the ratified
   V 1.0, never the incompatible "V 0.7.1" of some older vendor kernels.
4. Only then is a vector instruction executed, `vsetvli` with `ta, ma`. These two bits are reserved in V 0.7.1. If a kernel is too old for `riscv_hwprobe` and reports V
   for a processor with that draft (SG2042, TH1520, D1), `vtype` becomes negative ("illegal"), and the library stays scalar. dav1d and OpenBLAS use the same test. `tests/v071_check.c`
   simulates such a processor.
5. `vlenb >= 16` (VLEN >= 128) is required, because a 16-byte table has to fit one register. The V
   extension guarantees that; the test only guards against misreported Zve\* parts.

**Build time.** `RISCV_RVV` enables the hooks. **Only `src/rvv/*.c` are compiled with a V-enabled `-march`**; every other object keeps the baseline
(`rv64gc...`), so the library loads and runs on cores without V. `results/c8_robustness.csv` has the check with objdump: no vector instruction
outside these five objects. The check of the CPU is always made in a caller that is compiled without V, because inside `src/rvv/` the compiler may use vector
instructions from the first line of a function on. Upstream compiles the whole library with `$(SIMD_FLAGS)`. That is harmless on x86, where SSE is part of the
baseline, but it would be wrong for V. Ceph makes this mistake today (section 8).

* autotools: `m4/ax_ext.m4` probes `-march=rv64gcv` into `RVV_FLAGS`; `configure.ac` adds `--disable-rvv` and a compile test that includes the
  tuple types, which came later than the rest of the intrinsics (GCC 14, clang 17). `src/Makefile.am` builds the five files with explicit rules that place
  `RVV_FLAGS` **after** the user's `CFLAGS` (with a per-target `_CFLAGS`, a user's `-march=rv64gc_zba_zbb` would silently override it) and adds `-fno-lto`,
  because GCC would otherwise compile them again at link time, without V. `-mrvv-vector-bits=scalable` in `RVV_FLAGS` keeps the kernels independent of a fixed register length
  that the user's `CFLAGS` may ask for. `scripts/check_autotools.sh` tests this, `--disable-sse` and an older compiler.
* Ceph CMake: `set_source_files_properties(<rvv sources> COMPILE_OPTIONS -march=rv64gcv ... -fno-lto)` after a test of the compiler with the same flags (`ceph/0001-*.patch`; see
  [integration.md](integration.md)).
* This repository's own direct-compile build: `scripts/build.sh` (no autotools needed).

`riscv_vector.h` is included only by `src/rvv/gf_rvv_common.h`, not by the public `gf_complete.h` (the NEON port includes `arm_neon.h` there). Including
it in every translation unit would require V for all of them.

**An older gf-complete under the new jerasure, and the other way round.** The two libraries are often packaged separately. `galois.c` declares the three new functions
as weak symbols: if gf-complete does not have them, jerasure works region by region. An old jerasure does not call them. All combinations are
tested ([correctness-report.md](correctness-report.md)).

## 5. Kernels

### 5.1 Region multiply, w = 8 (`gf_rvv_split_region`)

A multiplication by a constant `a` in GF(2^8) is linear over GF(2), so it splits over the two digits of a byte:
`a*x = low[a][x & 15] ^ high[a][x >> 4]`. gf-complete already has these tables with 16 entries of one byte. `vrgather.vv` looks up all bytes of
a register at once; it is the RVV counterpart of `pshufb` and `tbl`.

Data is loaded in groups of four registers and looked up one register at a time. Section 7 gives the reasons. GF(2^4) uses the same function
with `mult[a]` and `mult[a] << 4` as its tables.

### 5.2 One-pass product (`gf_multiply_regions`, `sum_of_products`)

`dest[i] = sum over s of matrix[i][s] * src[s]`, for up to four destinations at a time. For each piece of four registers of data the kernel goes through all
sources (at most 32 for w = 8 and 16 for the wider words; if there are more, the next group adds to what the previous one stored), keeps the m sums in registers, and stores them at the end:

```
for each piece:
  for each source s:   load 4 registers, split them into digits once
    for each destination i:   load the two tables, 4 x 2 look-ups, add to sum i
  store the sums
```

* Four sums of four registers, eight registers of digits and two tables with their look-ups are what 32 registers hold. That sets the limit of four destinations; more
  destinations take several passes.
* Coefficients 0 and 1 occur in every systematic code (`how` in the code): 0 is skipped, 1 is added without a look-up.
* The four numbers of destinations are four functions, generated from one source, in which the compiler resolves all tests of `i < M`.
* A source whose column is zero is not read and may be `NULL`.

For **w = 16 and 32** a segment load with two or four fields separates the bytes of every word (NEON does the same with `vld2q_u8`, `vld4q_u8`), and a product
takes 8 or 32 look-ups per word. Segment accesses are the dearest memory instructions of the vector extension on most cores. For a single destination the loop runs
the other way round, one product after the other over pieces of 4 KiB, because then the
tables of a multiplier stay in registers (`gf_rvv_one_destination`): all 8 of them for w = 16, 16 of the 32 for w = 32. For w = 16 there are kernels for two to four destinations as well. For w = 32 there are none: a product costs so much that
loading the sources once gains nothing.

The tables of a multiplier of these widths are calculated with vector instructions as well (`gf_rvv_digit_tables`): they are needed for every call.

**The driver**, `gf_multiply_regions()` in `gf.c`, looks at the matrix and chooses:

* rows of zeros and ones that share no source (a parity, local parities, copies): an XOR for each row (section 5.3);
* any other matrix of zeros and ones: the kernels for w = 8, whatever w is, because 0 and 1 mean the same in every field;
* several rows in one pass if they share sources, except for w = 32, and for w = 16 if there are not more products than sources. That is the case with two coding regions, whose first one is
  the parity. The reason is that the kernels for several destinations have to load the tables for every vector again;
* pieces of 16 KiB if a matrix takes more than one pass, so that the next one finds the sources in the L2 cache.

It is compiled without V, like the rest of `gf.c`. In files that are compiled with V, GCC uses vector instructions for such small loops, too, and finds variables on the stack with the help of `vlenb`.

### 5.3 XOR of many regions (`gf_xor_regions`)

The input is a list of groups: a destination and its sources. One group is what `memcpy` followed by several `gf_multby_one` did, with one store at the end. A bit
matrix or an XOR schedule is a list of many such groups, which refer to each other's results. The list is worked off in slices of 4 KiB, so a packet that
one operation writes and the next ones read is still in the cache, however long the packets are. XOR needs no look-ups; the loop uses LMUL 8. `jerasure_do_parity()` is a single group.

### 5.4 RAID-6 (`gf_raid6_regions`)

P is the sum of the data regions, Q the sum of 2^j times region j. Horner's rule from the last region down, `q = 2q ^ d`, needs one doubling per region and no table: a shift, a
comparison with zero for the top bit, and an XOR with the polynomial under that mask. Upstream doubles the whole Q region in memory between two sources.

### 5.5 BYTWO_b, w = 8

jerasure exports `reed_sol_galois_w08_region_multby_2()`, which uses a field with this method. It has an SSE2 kernel on x86, none for NEON. The RVV kernel is shift
and add. RAID-6 encoding used to depend on it and does not any more.

## 6. jerasure

**One function for all products.** `jerasure_matrix_encode`, `_decode` and `_dotprod` build a matrix and two lists of regions and call `matrix_products()`. This asks
gf-complete for one pass and otherwise goes region by region in upstream's order. `bitmatrix_products()` and `run_schedule()` do the same for the bit-matrix codes.

**When upstream's order matters.** Ceph passes one buffer of zeros for *all* devices that are absent or not wanted; a coding region that nobody needs is then
written to a buffer that is also read as data. The result of the wanted regions depends on the order in which that happens. `shared_regions()` finds a
destination that is also a source, and then the old order is kept.

**Decoding.** A row of the coding matrix says C = x D + rest. If D is lost, the same row says D = 1/x C + 1/x rest. `replace_lost()` lets the lost columns change places with
coding rows in this way, one after the other, and puts each result into all other rows that contain D. That is Gauss-Jordan elimination in place, for the e lost columns only; upstream inverts the
whole k by k matrix, and for a bit matrix one with k·w rows. One loop serves matrices and bit matrices, `jerasure_make_decoding_matrix()`, the decoders and the schedules, and it also takes the lost
data devices out of the rows of lost coding devices.

Lost data devices, the one that a row of ones can restore, and coding devices are up to three steps. The later ones read what the first ones wrote, so
`jerasure_matrix_decode()` processes the regions in pieces (8 KiB for w = 8, 16 KiB for the wider words) that stay in the L1 or L2 cache between the steps. `jerasure_bitmatrix_decode()` does one step after the other over the
whole regions.

**Unwanted devices.** `jerasure_matrix_decode()` and `jerasure_bitmatrix_decode()` do not reconstruct an erased device whose pointer is `NULL`. (The decoders with a schedule, `jerasure_schedule_decode_lazy()` and `_cache()`, still need a buffer for every
erased device.) An application that needs one block of several lost ones saves the others. This is an extension: upstream
crashes in this case. A coding device that depends on an unwanted data device is calculated from the survivors directly.

**Schedules.** Operations on the same packet that follow each other become one group for `gf_xor_regions`. `jerasure_schedule_decode_lazy()`, which Ceph uses, makes a new schedule in every call. For chunks of
16 KiB that took about two thirds of the time with one lost device and 50 to 60 % with two (on the P870 44 and 31 %). Now rows are compared 64 columns at a time, and the schedule that never leaves the library is one block of memory, not one per operation. The schedules are the
same as upstream's, operation by operation; those that the public functions return still have a block for each.

**Small regions.** Erasure codes are also used for messages and network packets of a few hundred bytes. There the set-up counts: lists and small matrices are on the stack,
the statistics are added up once per call, and the polynomial of a field, which RAID-6 needs, is looked up only after the field has changed. A single stripe with packets of 8 bytes goes
region by region, because making the lists for `gf_xor_regions()` would take longer than the XORs.

## 7. Vector length, LMUL and other choices

* **Any VLEN from 128 on.** Every loop uses `vsetvl`; the only fixed length is that of the tables, 16 bytes. Lanes of a table past the sixteenth are never
  indexed. The same binary is checked at VLEN 128, 256, 512 and 1024 (C1).
* **Look-ups at LMUL 1.** `vrgather.vv` can move any byte of a group to any place of it. On most cores its cost grows with the square of LMUL: 4 cycles for
  one register on the X60, 16 for two, 64 for four (rvv-bench). Where it does not, LMUL 1 is as fast.
* **Loads at LMUL 4.** A single register of 128 bits is a quarter of a cache line. With loads of four registers the kernels visit a cache line once, and the overhead of the loop is spread over
  more data. On X60, C920v2 and X100 this is the best choice or within 4 % of it. P870 is the exception: its load of four registers of bytes takes nearly twice as long as
  four single ones (5.97 against 4 x 0.82 cycles), and LMUL 1 would make the kernels for many regions 6 to 12 % and those for one region up to 17 % faster there. One binary has to serve all of them.
* **Half registers for the look-ups** (LMUL 1/2) are something that the measurements suggest: on the X60 `vrgather.vv` on half a register takes 1 cycle instead of 4, half the time per byte. With
  half registers the vector instructions of a (7,3) encoder take a quarter less time there, but the loop has twice as many instructions. Depending on how many of them the
  core can overlap, that gives between 4 and 33 % on the X60, and it costs 50 % on the X100, which has the same VLEN. A choice between them would need a list of CPU models. It is left to
  measurements on hardware.
* **VLEN 512 and more.** The look-ups use only 16 entries, but `vrgather.vv` pays for the length of its registers on some cores: rvv-bench reports 64 cycles per register for the
  1024-bit A100 and 68 for the 512-bit X280. On such cores the code is correct, but **the instruction counts for VLEN 512 and 1024 say nothing about its speed**. Kernels for them would set
  VL to 16 bytes, or use the bit-sliced methods. No server with such cores is known to run this software; see
  [hardware-run-guide.md](hardware-run-guide.md).
* **No assembly, prefetching or non-temporal hints**, nothing that is tuned to one core.

## 8. Contract decisions and problems found on the way

| Topic | Decision | Reason |
|---|---|---|
| Alignment | RVV kernels accept any pointers where the *scalar* kernel they replace does, and process the whole region in the vector loop | NEON/SSE require source and destination to be congruent modulo 16 and assert otherwise. The scalar w=8 table path accepts any pointers, so requiring congruence on RISC-V would turn working callers into assertion failures |
| `multiply.w32` (single products) | unchanged, scalar | only region operations are vectorized |
| ALTMAP | not offered on RVV | no caller uses it (jerasure, Ceph, liberasurecode request the standard layout) |
| w=64, w=128 | scalar | no consumer can reach them: jerasure rejects w > 32, its matrix code accepts only 8, 16 and 32, as do Ceph and liberasurecode |
| Carry-less multiply | not ported | needs Zvbc; no advantage over split tables |
| Threads | any function may be the first one of a process, from any number of threads. Fields, the polynomials of the Cauchy matrices and the CPU flags are published only when complete; tables are on the stack | see 4 and 5 below |
| Errors | an allocation that fails makes jerasure fall back to region by region or return an error (-1 or `NULL`). Exceptions, which end in a message and `assert`: no memory for a field, as in upstream; and with more than 256 devices, no memory for the list of regions in `jerasure_matrix_dotprod`, `jerasure_bitmatrix_dotprod` and `jerasure_schedule_encode`, which cannot return an error | |

Problems that existed before and are fixed here:

1. **gf-complete `gf_set_region_data()`: out-of-bounds access for short regions (all architectures).** When a
   region is shorter than its alignment gap, `s_start` lands beyond `src + bytes`. The callers' head loops then
   write past the end of `dest`; for example, `gf_multby_one(src, dest, 1, 1)` with `dest % 8 == 1` loops until
   it segfaults. Reproduced on the pristine upstream sources (build variant `up-rv-scalar-gcc`) and fixed by
   clamping the head to the region length (commit "gf-complete: fix out-of-bounds access…"). jerasure is not
   affected, because it byte-loops regions under 16 bytes; direct gf-complete users are. Found by the
   guard-byte checks of `tests/gf_region_check.c`.
2. **jerasure `Examples/decoder.c`: off-by-one heap overflow** (`malloc(strlen(s))` + `strcpy`). glibc's
   `_FORTIFY_SOURCE=3`, the default of Ubuntu's GCC, aborts the decoder. Example program only; fixed.
3. **Ceph builds gf-complete with `-march=rv64gcv_zbc_zvbc` for all files on riscv64.** `SIMDExt.cmake` puts
   that flag into `SIMD_COMPILE_FLAGS`, which `src/erasure-code/jerasure/CMakeLists.txt` applies to the whole
   library. The compiler auto-vectorizes 9 of 11 gf-complete objects, and `gf_unit` faults with SIGILL on a
   riscv64 core without V (`results/ceph_cmake_emulation.csv`). So today's Ceph riscv64 jerasure plugin
   requires V without using it for the GF kernels. The Ceph patch here applies the V `-march` only to
   `src/rvv/*.c` (section 4).
4. **Fields and Cauchy tables that several threads create at once.** jerasure creates a field when it is used first. Two threads whose first calls coincide could use a half-initialized field and calculate
   wrong parity: `results/c11_threads.csv` has the failing processes of the second round and none now.
5. **w = 32 without SIMD and with threads: wrong parity.** gf-complete's default method for this width stores the look-up tables of the last multiplier in the `gf_t`. Its manual
   says so (section 8: for w = 32, 64 and 128 `region_multiply()` of all SPLIT implementations is unsafe, also as the default), but jerasure uses one `gf_t` for all threads. x86 and NEON never
   showed it, because their SIMD kernels do not use these tables. A RISC-V CPU without V does. The tables are on the stack now and made in every call, for regions of less than 1.5 KiB with digits of 4 bits instead of 8 (128 entries
   instead of 1,024). Only a program that multiplies many short regions by the same number loses by that. For w = 64 and 128, which jerasure does not offer, the statement of the manual still holds.
6. **`AT_HWCAP` before `riscv_hwprobe`** (section 4): with vector use switched off for the process the former order ended in a SIGILL.
7. **`gf_error_check()`, `gf_multby_one()` as the first function of a process** did not know the CPU yet and took the scalar path or sized a field for it.

## 9. Limitations

* No RISC-V hardware was available. Speed is estimated from the published costs of the instructions on four cores, with simulated caches, and from instruction counts under
  QEMU. Hardware timing is a documented procedure ([hardware-run-guide.md](hardware-run-guide.md)), not a result.
* Instruction counts across architectures compare work, not time.
* A single multiply-XOR of one region with w = 8 (parity delta writes) is hardly faster than in the second round (1 to 13 % from 4 KiB on), and on the P870 it takes 16 to 17 % longer.
* `jerasure_schedule_decode_lazy` makes the decoding matrix and its schedule in every call. For chunks of 4 KiB that still takes longer than the XORs. `jerasure_schedule_decode_cache` avoids it.

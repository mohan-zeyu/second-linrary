# Framework integration: Ceph and OpenStack Swift call the RVV code unchanged

The RVV backend changes no existing function and no soname. `gf_init_easy()` / `galois_init_default_field()` pick it at run time,
so every caller of the existing symbols gets it. This document shows the two call chains, what each framework
needs to build it, and the evidence that they reach it.

```
Ceph OSD ── ec_jerasure plugin (ErasureCodeJerasure.cc) ─┐   also: ec_shec, and ec_clay with its default
                                                         │         "jerasure" sub-plugin
OpenStack Swift ─ pyeclib ─ liberasurecode.so.1          │
      jerasure_rs_vand / jerasure_rs_cauchy backends     │
      └─ dlopen("libJerasure.so.2") ─────────────────────┤
                                                         ▼
          jerasure: jerasure_matrix_encode/decode/dotprod, bitmatrix_encode/decode, schedule_encode/decode_lazy,
                    reed_sol_r6_encode                             galois_wNN_region_multiply, galois_region_xor
                                    │ all regions in one pass                      │ one source, one destination
                                    ▼                                              ▼
          gf-complete: gf_multiply_regions, gf_xor_regions,        gf->multiply_region.w32, gf_multby_one
                       gf_raid6_regions
                                    └──────────── src/rvv/*.c ─────────────────────┘
```

**Which of the two libraries has to be replaced?** The kernels are in gf-complete. With only `libgf_complete.so.1` replaced, an existing jerasure gets the
kernels for single regions (the gain of the second round). The one-pass kernels need the new `libJerasure.so.2` as well. The new jerasure also works on
an old gf-complete, region by region. All four combinations give the same bytes.

## 1. Ceph

### What Ceph executes

| Ceph technique / plugin | jerasure call | gf-complete work |
|---|---|---|
| `jerasure` `reed_sol_van` (k=7, m=3, w=8 plugin defaults; w ∈ {8,16,32}) | `jerasure_matrix_encode`, `jerasure_matrix_decode` | one-pass product, w=8/16/32 |
| `jerasure` `reed_sol_r6_op` | `reed_sol_r6_encode`, `jerasure_matrix_decode` | RAID-6 kernel, one-pass product |
| `jerasure` `cauchy_orig`, `cauchy_good`, `liberation`, `blaum_roth`, `liber8tion` | `jerasure_schedule_encode`, `jerasure_schedule_decode_lazy` | XOR of many regions |
| parity-delta writes (`ErasureCodeJerasure.cc`) | `galois_region_xor`, `galois_w08_region_multiply` | single regions |
| `shec` | `jerasure_matrix_encode`, `jerasure_matrix_dotprod`, `galois_region_xor` | both |
| `clay` | instantiates the `jerasure` plugin as its default sub-plugin | as above |

Ceph `main` now defaults new pools to `plugin=isa` (ISA-L has RVV), and so do the layers of `lrc`. jerasure remains the plugin of every pool
created before that change (a pool's plugin cannot be changed), of `shec`, and the default of `clay`. The schedule techniques (`cauchy_*`, `liberation`, …) are
deprecated in Ceph.

**One buffer for several devices.** Ceph's `encode_chunks` and `decode_chunks` pass one buffer of zeros in the place of all absent shards. jerasure notices when a region is written and also read, and
then works in the order of the original code, region by region ([design.md](design.md), section 6).

### The patch: `ceph/0001-erasure-code-jerasure-build-gf-complete-RVV-on-riscv64.patch`

Against `src/erasure-code/jerasure/CMakeLists.txt` of ceph/ceph `main` @ 08f4d0f (`ceph/upstream-files/`), it
applies with `patch -p1` from a Ceph checkout:

1. `HAVE_RISCV_RVV` is already set by Ceph's `cmake/modules/SIMDExt.cmake` when the compiler accepts `-march=rv64gcv`. That is
   also true of compilers without the segment intrinsics that the kernels use (before GCC 14 and clang 17). The patch therefore compiles a small
   test, and only then adds `RISCV_RVV` to `GF_COMPILE_FLAGS`. With an older compiler the plugin is built without the kernels, as scalar code; because of item 3 it does not need V then either.
2. Adds `gf-complete/src/rvv/{gf_rvv,gf_w4_rvv,gf_w8_rvv,gf_w16_rvv,gf_w32_rvv}.c` and gives *only these* the
   V flags (`set_source_files_properties(... COMPILE_OPTIONS "-march=rv64gcv;-mrvv-vector-bits=scalable;-fno-lto")`). The second flag
   keeps them independent of the vector length, whatever the flags for the rest of Ceph say. The third one matters if Ceph is built with
   link-time optimization: GCC would compile the kernels again when it links, without V, and stop with an error.
3. On riscv64, stops applying `SIMD_COMPILE_FLAGS` (`-march=rv64gcv[_zbc_zvbc]`) to all of gf-complete. Without
   this the compiler auto-vectorizes the scalar code, and the plugin faults on cores without V (verified below).
4. The `src/erasure-code/jerasure/gf-complete` submodule must be bumped to a commit that contains `src/rvv/`
   (this repository's `gf-complete/`, or the patches in `dist/`).

No new plugin "flavor" is needed: Ceph's legacy `ec_jerasure_{generic,neon,sse3,sse4}` libraries are aliases of
one build, and selection happens inside gf-complete at run time. Nothing changes in the plugin C++ code.
`jerasure_init()` → `galois_init_default_field()` → `gf_cpu_identify()` selects RVV.

### Verification without building Ceph: `ceph/run_emulation.sh`

`ceph/cmake-emulation/` evaluates **Ceph's own CMake code**, not a re-implementation of it: `SIMDExt.cmake` and
the vendored-library block of `src/erasure-code/jerasure/CMakeLists.txt` (patched or unpatched), extracted
verbatim at configure time, with `gf-complete/` and `jerasure/` pointing at this repository. It is built for
riscv64 with clang 18 and links `reed_sol_test_gf`, `gf_unit`, `jerasure_bench` and `gf_region_check` against
the resulting `jerasure_vendored`:

<!-- BEGIN T10 -->
| Ceph CMakeLists.txt | RVV objects | other gf-complete objects with V instructions | runs | notes |
| --- | ---: | ---: | --- | --- |
| patched | 5 | 0 | 37 pass / 0 fail | – |
| unpatched | 0 | 9 | 2 pass / 0 fail | gf_unit 8 A on CPU without V (current Ceph main): SIGILL-preexisting |
| patched-debug | 5 | 0 | 1 pass / 0 fail | detected SIMD (v=true: vlen=256); detected SIMD (v=true: vlen=128) |
<!-- END T10 -->

* patched: 5 RVV objects, no V instructions elsewhere. All runs pass at VLEN 128/256/512, with
  `GF_COMPLETE_DISABLE_RVV=1` and on a no-V CPU; `DEBUG_CPU_DETECTION` reports RVV at VLEN 128/256 and nothing
  without V. The coding-chunk hash of `jerasure_bench` is identical in every run.
* patched, with link-time optimization and GCC 14, switched on in CMake (`patched-lto`) or in the C flags (`patched-cflags-lto`): the kernels are built and used.
* unpatched Ceph `main`: no RVV code, 9 of 11 gf-complete objects auto-vectorized by the global V `-march`, and
  `gf_unit` gets SIGILL on a no-V CPU, i.e. today's riscv64 jerasure plugin needs V without using it for the GF
  kernels.

### Running Ceph with and without RVV

`GF_COMPLETE_DISABLE_RVV=1` in the environment of `ceph-osd`, or of `ceph_erasure_code_benchmark`, forces the
scalar paths: the A/B switch on hardware ([hardware-run-guide.md](hardware-run-guide.md)).

## 2. OpenStack Swift (pyeclib → liberasurecode)

Swift's EC storage policies (`ec_type = jerasure_rs_vand` or `jerasure_rs_cauchy`) go through pyeclib into
liberasurecode, which `dlopen()`s `libJerasure.so.2` and `dlsym()`s `jerasure_matrix_encode/decode/dotprod`,
`jerasure_make_decoding_matrix`, `jerasure_erasures_to_erased` (`src/backends/jerasure/jerasure_rs_vand.c`).
`libJerasure.so.2` links `libgf_complete.so.1`. In liberasurecode, `jerasure_rs_vand` defaults to **w=16**, so
a Swift policy of this type runs the RVV w=16 kernels. `jerasure_rs_cauchy` calls `jerasure_bitmatrix_encode` and `_decode` (w=4), i.e. the XOR of many
regions. (It also builds an XOR schedule and never uses it.)

**The word size.** w=8 would do for up to 256 fragments. For 10+4 it costs less than half as much as w=16 (performance report, E1). Programs that call liberasurecode directly can set
`ec_args.w = 8`. PyECLib has no parameter for it, so Swift cannot. Fragments do not record the word size, so an existing policy has to keep it in any case.

**Packaging (verified on Ubuntu 24.04).** `python3-swift` 2.33.0 depends on `libjerasure2` and `python3-pyeclib`;
`python3-pyeclib` depends on `liberasurecode1` 1.6.2. `libjerasure2` is
`2.0.0+2017.04.10.git.de1739cc84`, built from the same jerasure commit (de1739c) vendored here, and depends
on `libgf-complete1` (package `libgf-complete1t64`, `1.0.2+2017.04.10.git.ea75cdf`, upstream gf-complete of the
same date as the Ceph fork commit a6862d1 used here). Rebuilding the gf-complete package with these patches
(`dist/`) delivers the RVV kernels to Swift with no change to Swift, pyeclib, liberasurecode or jerasure. The one-pass kernels need a new `libjerasure2` too.

**Distribution binaries (C9).** [sections/c9-distro-swift.md](sections/c9-distro-swift.md) repeats the
drop-in claim with the riscv64 packages Ubuntu 25.04 ships: PyECLib, liberasurecode and libJerasure untouched,
`libgf_complete.so.1` replaced through `LD_LIBRARY_PATH`. Same fragments, PyECLib's own tests pass, and the
`driver.encode()` call of a `jerasure_rs_vand` 10+4 policy drops from 24.6 to 2.32 instructions per data byte
at VLEN 256. Two facts found there matter for packaging: Ubuntu builds gf-complete at `-O1` (Debian bug
1012935), so 1.33x of that 10.6x is the optimisation level and 7.98x is RVV; and Swift's documented 10+4
example policy uses `liberasurecode_rs_vand`, which does not call gf-complete at all, so only policies with
`ec_type = jerasure_rs_vand` or `jerasure_rs_cauchy` gain.

**End-to-end evidence (C7).** See [sections/c7-integration.md](sections/c7-integration.md):
`liberasurecode/build.sh` builds the exact shared-library chain for riscv64, and
`tests/run_c7_liberasurecode.sh` runs liberasurecode's unmodified test suite and Swift-shaped policies through
it under QEMU, with RVV on, RVV disabled and on a no-V CPU.

## 3. Other users of the same libraries

Anything that links gf-complete or jerasure and uses region operations gets the same speed-up without change:
Debian/Ubuntu's `libjerasure2` reverse dependencies (Swift, `chiaki`), Quantcast QFS (Jerasure RS), and research
storage systems built on jerasure.

QFS has its own copy of jerasure, in which an erased device with a `NULL` pointer is left out. It relies on that. Upstream's library crashes in this case; since the third round this one has the same rule.

## 4. What callers can do themselves

* **Reconstruct only what is needed.** `jerasure_matrix_decode` calculates every device in the list of erasures. Ceph, liberasurecode and chiaki list all absent devices, also coding devices that nobody asked for.
  Reading one lost block of a 7+3 stripe of which only 7 blocks were fetched costs 4.6 to 7 times as much as necessary (performance report, E2: 7+3, D0, C1, C2 lost, against "only the first one wanted"). Two ways out:
  pass `NULL` for the devices that are not needed (this version and QFS's copy; other versions crash), or pass a smaller `m`: with the highest coding device in use at index c, `m = c + 1`, and leave the devices behind it out of the list. The
  second way works with every version.
* **Create the coding matrix once.** `reed_sol_vandermonde_coding_matrix` and the Cauchy functions are not made for being called per stripe.
* **Keep schedules.** `jerasure_schedule_decode_lazy` builds a decoding schedule in every call. With chunks of 16 KiB that is still 17 to 38 % of the call, depending on the core (performance report, E2: Cauchy schedule 7+3, D0 and D1, 16 KiB against
  1 MiB), with smaller ones most of it. `jerasure_generate_schedule_cache` and `jerasure_schedule_decode_cache` keep them (m = 2 only).
* **Threads.** Any number of threads may call jerasure with the default fields, also as the first call. A field of another method may keep the tables of its last multiplier, and then it must
  not be used by two threads at once. According to gf-complete's manual, section 8, these are: `GROUP`; `SPLIT` for w = 32, 64 and 128 (for 64 and 128 also where it is the default); `TABLE` for w = 16; the `LAZY` tables for w = 4 and 8;
  and `COMPOSITE` over such a field.

## 5. Switches

| Switch | Effect |
|---|---|
| `GF_COMPLETE_DISABLE_RVV` (environment; **any value, even `0`, disables**: unset it to enable) | scalar paths, same binary (A/B on hardware; workaround if a core misbehaves) |
| `--disable-rvv` (gf-complete configure) | build without the RVV objects |
| `--disable-sse` (upstream's switch) | has no influence on the RVV objects |
| `-DDEBUG_CPU_DETECTION` | `gf_cpu_identify()` prints `#gf_cpu_supports_riscv_rvv (VLEN=…)` |

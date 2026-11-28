# Framework integration: Ceph and OpenStack Swift call the RVV code unchanged

The RVV backend changes no API and no ABI. `gf_init_easy()` / `galois_init_default_field()` pick it at run time,
so every caller of the existing symbols gets it. This document shows the two call chains, what each framework
needs to build it, and the evidence that they reach it.

```
Ceph OSD ── ec_jerasure plugin (ErasureCodeJerasure.cc) ─┐   also: ec_shec, and ec_lrc / ec_clay with their
                                                         │         default "jerasure" sub-plugin
OpenStack Swift ─ pyeclib ─ liberasurecode.so.1          │
      jerasure_rs_vand / jerasure_rs_cauchy backends     │
      └─ dlopen("libJerasure.so.2") ─────────────────────┤
                                                         ▼
          jerasure: jerasure_matrix_encode/decode/dotprod, schedule_encode/decode_lazy, reed_sol_r6_encode
                    galois_w08/16/32_region_multiply, galois_region_xor
                                                         ▼
          gf-complete: gf->multiply_region.w32  ──►  gf_w{4,8,16,32}_*_rvv   (vrgather split tables)
                       gf_multby_one            ──►  gf_rvv_region_xor       (region XOR)
                       BYTWO_b field (RAID-6)   ──►  gf_w8_bytwo_b_multiply_region_rvv
```

## 1. Ceph

### What Ceph executes

| Ceph technique / plugin | jerasure call | gf-complete work |
|---|---|---|
| `jerasure` `reed_sol_van` (k=7, m=3, w=8 plugin defaults; w ∈ {8,16,32}) | `jerasure_matrix_encode`, `jerasure_matrix_decode` | w=8/16/32 split-table kernel |
| `jerasure` `reed_sol_r6_op` | `reed_sol_r6_encode`, `jerasure_matrix_decode` | region XOR, BYTWO_b ×2, split table |
| `jerasure` `cauchy_orig`, `cauchy_good`, `liberation`, `blaum_roth`, `liber8tion` | `jerasure_schedule_encode`, `jerasure_schedule_decode_lazy` | region XOR |
| parity-delta writes (`ErasureCodeJerasure.cc`) | `galois_region_xor`, `galois_w08_region_multiply` | both |
| `shec` | `jerasure_matrix_encode`, `jerasure_matrix_dotprod`, `galois_region_xor` | both |
| `lrc`, `clay` | instantiate the `jerasure` plugin as the default sub-plugin | as above |

Ceph `main` now defaults new pools to `plugin=isa` (ISA-L has RVV). jerasure remains the plugin of every pool
created before that change (a pool's plugin cannot be changed), of `shec`, and of the `lrc`/`clay` defaults.

### The patch: `ceph/0001-erasure-code-jerasure-build-gf-complete-RVV-on-riscv64.patch`

Against `src/erasure-code/jerasure/CMakeLists.txt` of ceph/ceph `main` @ 08f4d0f (`ceph/upstream-files/`), it
applies with `patch -p1` from a Ceph checkout:

1. `if(HAVE_RISCV_RVV) list(APPEND GF_COMPILE_FLAGS RISCV_RVV)`. `HAVE_RISCV_RVV` is already set by Ceph's
   `cmake/modules/SIMDExt.cmake` when the compiler accepts `-march=rv64gcv`.
2. Adds `gf-complete/src/rvv/{gf_rvv,gf_w4_rvv,gf_w8_rvv,gf_w16_rvv,gf_w32_rvv}.c` and gives *only these* the
   V `-march` (`set_source_files_properties(... COMPILE_OPTIONS "-march=rv64gcv")`).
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
Swift's usual policy runs the RVV w=16 kernel. `jerasure_rs_cauchy` runs bit-matrix schedules, i.e. the RVV XOR.

**Packaging (verified on Ubuntu 24.04).** `python3-swift` 2.33.0 depends on `libjerasure2` and `python3-pyeclib`;
`python3-pyeclib` depends on `liberasurecode1` 1.6.2. `libjerasure2` is
`2.0.0+2017.04.10.git.de1739cc84`, built from the same jerasure commit (de1739c) vendored here, and depends
on `libgf-complete1` (package `libgf-complete1t64`, `1.0.2+2017.04.10.git.ea75cdf`, upstream gf-complete of the
same date as the Ceph fork commit a6862d1 used here). Rebuilding the gf-complete package with these patches
(`dist/`) delivers the RVV kernels to Swift with no change to Swift, pyeclib, liberasurecode or jerasure.

**Distribution binaries (C9).** [sections/c9-distro-swift.md](sections/c9-distro-swift.md) repeats the
drop-in claim with the riscv64 packages Ubuntu 25.04 ships: PyECLib, liberasurecode and libJerasure untouched,
`libgf_complete.so.1` replaced through `LD_LIBRARY_PATH`. Same fragments, PyECLib's own tests pass, and the
`driver.encode()` call of a `jerasure_rs_vand` 10+4 policy drops from 24.6 to 2.36 instructions per data byte
at VLEN 256. Two facts found there matter for packaging: Ubuntu builds gf-complete at `-O1` (Debian bug
1012935), so 1.33x of that 10.4x is the optimisation level and 7.85x is RVV; and Swift's documented 10+4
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

## 4. Switches

| Switch | Effect |
|---|---|
| `GF_COMPLETE_DISABLE_RVV` (environment; **any value, even `0`, disables**: unset it to enable) | scalar paths, same binary (A/B on hardware; workaround if a core misbehaves) |
| `--disable-rvv` (gf-complete configure) | build without the RVV objects |
| `-DDEBUG_CPU_DETECTION` | `gf_cpu_identify()` prints `#gf_cpu_supports_riscv_rvv (VLEN=…)` |
| `-DGF_RVV_LMUL=1/2/4`, `-DGF_RVV_UNROLL=1/2` (only for `src/rvv/*.c`) | kernel shape (default LMUL 1, unroll 2) |

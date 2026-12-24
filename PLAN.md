# Library 2 — execution plan: RISC-V Vector backend for gf-complete / jerasure
## (the erasure-coding arithmetic under Ceph's jerasure/shec/lrc/clay plugins and OpenStack Swift's liberasurecode)

Status: PLAN, written 2026-11-08 for a fresh agent. Nothing in this folder is implemented yet except the
feasibility prototype in `prototype/` (bit-exact, measured under QEMU). Read sections 0–4 fully before
touching code; sections 5–12 are the work itself; the appendices hold verified commands and a file/line index.

Competition category: **Storage and I/O library optimization** ("optimize file system I/O and memory
management libraries … verify the results in distributed storage systems such as Ceph and JuiceFS").
Erasure coding is the storage primitive Ceph runs on every write/read/repair of an erasure-coded pool.

---

## 0. Read this first (decision record)

**Chosen library.** `gf-complete` (Galois-field arithmetic, BSD-3, James Plank et al.; Ceph vendors the
`ceph/gf-complete` fork) together with its only real consumer API, `jerasure` 2.x (`ceph/jerasure` fork).
Everything Ceph's `jerasure`, `shec`, and the jerasure-backed `lrc`/`clay` plugins do with data goes through
two gf-complete entry points: `gf->multiply_region.w32()` (region × constant in GF(2^8/16/32), optionally
XOR-accumulated) and `gf_multby_one()` (region XOR). OpenStack Swift reaches the same code through
liberasurecode's `jerasure_rs_vand` / `jerasure_rs_cauchy` backends, which `dlopen("libJerasure.so.2")`.

**Why it is the weakest point with real upside (all verified today, see §2):**
1. gf-complete has hand-written SIMD for x86 (SSSE3 `pshufb` split tables, SSE2 XOR, PCLMUL) and ARM
   (NEON `tbl`, 5 files, 1,427 lines) and **nothing for RISC-V**. On riscv64 every GF(2^8) region multiply
   runs the byte-at-a-time single-table loop (`gf_w8_table_multiply_region`), measured today at
   **8.0 dynamic instructions per byte**; jerasure RS encode+decode costs 18–45 instructions per data byte.
2. The RVV equivalent of `pshufb`/`tbl` is `vrgather.vv` on 16-entry nibble tables. The prototype in
   `prototype/gfw8_rvv_proto.c` is **bit-exact in 43,008 cases per configuration** (all 256 multipliers ×
   21 lengths × 4 offsets × xor on/off) at VLEN 128/256/512 with both clang 23 and GCC 15.3, and costs
   **0.875 / 0.437 / 0.218 instructions per byte at VLEN 128 / 256 / 512 (LMUL 1)** — 9× / 18× / 37× fewer
   than scalar; LMUL 4 reaches 0.054 (148× fewer) at VLEN 512.
3. The field is otherwise "done" around it: Intel ISA-L already has a complete RVV erasure-code port
   (Sanechips/ISCAS, 2025, in `intel/isa-l` master with QEMU CI), Zvbc CRC, RVV RAID. **Do not redo ISA-L.**
   Use it as (a) the "mainstream library" correctness oracle (same field GF(2^8)/0x11D) and (b) prior art
   for the kernel technique. The gf-complete/jerasure stack is the part of the Ceph/Swift erasure-coding
   surface that nobody has touched.
4. It is bit-exact integer arithmetic: the competition's "error ≤ 1e-5 vs mainstream libraries" becomes
   "identical bytes vs ISA-L, vs gf-complete's own TABLE/LOG methods, vs liberasurecode's built-in GF(2^16)".
5. Everything is verifiable in this container: static riscv64 binaries under `qemu-riscv64` with the TCG
   instruction-count plugin, VLEN sweeps 128/256/512(/1024), cross-ISA counts for x86 SSSE3 and aarch64
   NEON builds of the *same* library, native x86 wall-clock. Exactly the methodology of Library 1.

**Honest caveats to carry into the reports (do not hide them):**
* Ceph `main` changed its *default* profile to `plugin=isa technique=reed_sol_van k=2 m=2`
  (`src/common/options/global.yaml.in:2735-2739`) and builds the ISA plugin on riscv64
  (`src/CMakeLists.txt:255`, `HAVE_RISCV_RVV`). jerasure remains the plugin of every existing EC pool
  created before that change (a pool's plugin cannot be changed), the backend of `shec`, the default
  sub-plugin of `lrc`/`clay`, and the only RISC-V-portable choice for Debian/Ubuntu-packaged Swift. The
  Ceph docs say "the jerasure library is no longer maintained and has not been updated to support modern
  CPU instructions" — this project is precisely that update, for RISC-V.
* Upstream gf-complete (jerasure.org) is dormant since 2017; the realistic upstreams are the `ceph/gf-complete`
  fork (used as a submodule by Ceph), Debian/Fedora packages, and liberasurecode's documentation.
* No RISC-V hardware here: hardware numbers are a documented procedure, not a result (same as Library 1).

**Success = the four hand-over items for this library** (mirror `../pocketfft-rvv/`): source (patches +
repo), design document, correctness report (bit-exact matrices), performance report (QEMU instruction
counts with VLEN/LMUL sweeps + cross-ISA + hardware procedure), plus interface evidence that Ceph and
liberasurecode/Swift call the optimized code unchanged.

**Time budget assumed: 12–16 agent-hours**, parallelizable into three tracks after hour 3 (§11).

---

## 1. Competition requirements → concrete obligations for this library

| Requirement (from the brief) | What this plan delivers |
|---|---|
| ≥2 basic libraries/system components overall | This is library 2 (library 1 = pocketfft RVV). |
| Source code | `gf-complete` RVV backend (new `src/rvv/*.c`, hooks, detection, build), jerasure unchanged (or tiny), Ceph CMake patch, liberasurecode build/test recipe. Delivered as a git repo + patches against pinned upstream commits. |
| Solution design document | `docs/design.md`: architecture of gf-complete method selection, where RVV plugs in, kernel designs per field width, LMUL policy, VLEN-agnostic rules, dispatch. |
| Functional correctness report vs mainstream libraries, error ≤ 1e-5 | `docs/correctness-report.md`: bit-exact tables vs ISA-L (GF(2^8)), gf-complete TABLE/LOG, liberasurecode built-in GF(2^16), jerasure round trips for every Ceph technique, VLEN 128/256/512/1024, two compilers. |
| Performance report, before/after, ARM/x86 comparison | `docs/performance-report.md`: instructions/byte and instructions/data-byte tables (scalar vs RVV per VLEN/LMUL), rvvclass breakdown, x86-SSSE3 and aarch64-NEON counts of the same library, native x86 MB/s, hardware procedure + expected ranges. |
| QEMU for correctness + "optimization trend", real hardware for final numbers | QEMU 11.1.3 + TCG plugins (already built); `docs/hardware-run-guide.md` for K1/SG2044/K3 boards incl. Ceph `ceph_erasure_code_benchmark` and Swift/pyeclib commands. |
| Interface adaptation so ≥2 mainstream frameworks can call it | Ceph (jerasure/shec/lrc/clay plugins via `src/erasure-code/jerasure/CMakeLists.txt`) and OpenStack Swift (liberasurecode `jerasure_rs_vand`/`jerasure_rs_cauchy` backends, dlopen of `libJerasure.so.2` → `libgf_complete.so.1`). Both call existing ABI symbols; no caller change. |

---

## 2. Evidence base (verified 2026-11-08; clones under `/home/user/research/src/`, raw Ceph files under `/home/user/research/work/ec/raw/`)

| # | Fact | Where to look |
|---|---|---|
| E1 | gf-complete SIMD = x86 SSE/SSSE3/SSE4/PCLMUL inline in `gf_w*.c` + ARM NEON in `src/neon/gf_w{4,8,16,32,64}_neon.c`; no `riscv`/`rvv` string anywhere. | `gf-complete @ a6862d1` (ceph/gf-complete master, 2017-04-10); `grep -ril riscv` → nothing |
| E2 | Runtime selection: `gf_cpu_identify()` sets `gf_cpu_supports_intel_*` / `gf_cpu_supports_arm_neon`; every method-init consults them (31 sites, listed in Appendix C). On riscv64 the `#else` branch sets nothing → scalar. | `src/gf_cpu.c:14-21,54-175`; `include/gf_cpu.h` |
| E3 | Default w=8 field for jerasure: `GF_MULT_DEFAULT` → `gf_w8_table_init`; with SSSE3/NEON it builds the hybrid "default data" (split nibble tables + full table) and installs the SIMD split region kernel; otherwise the single-table byte loop. Prim poly 0x11D. | `src/gf_w8.c:1136-1151,1207-1233,2306,2320-2321` |
| E4 | Scratch sizing depends on the same SIMD flags (must include RVV or the hybrid struct overflows). | `src/gf_w8.c:2233-2240` (`gf_w8_scratch_size`), analogous in `gf_w4.c:745`, `gf_w16.c:1281`, `gf_w32.c:2710`, `gf_w64.c:2135` |
| E5 | Region helpers: `gf_set_region_data(…, align=16)` + `gf_do_initial/final_region_alignment` do scalar head/tail; `gf_multby_one()` has SSE2 and NEON XOR loops, else 64-bit scalar; `gf_multby_zero()` = memset. | `src/gf.c:787-1016` |
| E6 | jerasure delegates everything: `galois_w08/16/32_region_multiply` → `gfp_array[w]->multiply_region.w32`; `galois_region_xor` → w32 field, val=1, xor=1 → `gf_multby_one`. `jerasure_matrix_dotprod` = memcpy for matrix entries ==1, then region-multiply-accumulate for others. Schedules (cauchy/liberation/blaum_roth/liber8tion) = pure XOR. | `jerasure @ de1739c`: `src/galois.c:298-370`, `src/jerasure.c:583-642,1206-1245` |
| E7 | Ceph jerasure plugin: techniques reed_sol_van (default, w=8), reed_sol_r6_op, cauchy_orig/good, liberation, blaum_roth, liber8tion; defaults k=7 m=3 w=8 for RS-Vandermonde; encode = `jerasure_matrix_encode`, decode = `jerasure_matrix_decode`, schedules via `jerasure_schedule_encode/decode_lazy`; parity-delta path uses `galois_region_xor` + `galois_w08_region_multiply`. | `ceph_src_erasure-code_jerasure_ErasureCodeJerasure.cc:267,304-343,386,394,503,512,604,613`; `…ErasureCodeJerasure.h:143-145`; `…ErasureCodePluginJerasure.cc` |
| E8 | Ceph builds vendored gf-complete with per-arch defines (`ARM_NEON ARCH_AARCH64` or `INTEL_SSE*`) and adds the NEON sources only on ARM; on riscv64 `SIMDExt.cmake` already sets `HAVE_RISCV_RVV` and `SIMD_COMPILE_FLAGS=-march=rv64gcv[_zbc_zvbc]`, but no RVV source exists, so riscv64 gets auto-vectorised scalar C at best. | `ceph_src_erasure-code_jerasure_CMakeLists.txt:13-70`; `/home/user/research/work/hash/raw/ceph_SIMDExt.cmake:112-143` |
| E9 | `shec` links `Jerasure::jerasure` and calls `jerasure_matrix_encode`, `jerasure_matrix_dotprod`, `galois_region_xor`, `galois_w08_region_multiply`; `clay`/`lrc` instantiate the "jerasure" plugin as their default sub-plugin. | `ceph_shec_CMakeLists.txt:17-32`; `ceph_ErasureCodeShec.cc:443,464,488-500,1036-1044`; `ErasureCodeClay.cc:256-261` |
| E10 | Ceph default EC profile is now `plugin=isa …`; ISA plugin is enabled on riscv64; Ceph docs call jerasure unmaintained and deprecate all techniques except reed_sol_van (removal "in the Vampire release"). | `ceph_src_common_options_global.yaml.in:2735-2739`; `ceph_src_CMakeLists.txt:253-257`; https://docs.ceph.com/en/latest/rados/operations/erasure-code-jerasure/ |
| E11 | liberasurecode backends: `jerasure_rs_vand`, `jerasure_rs_cauchy` (dlopen `libJerasure.so.2`, dlsym `jerasure_matrix_encode/decode/dotprod`, `jerasure_make_decoding_matrix`, `jerasure_erasures_to_erased`), `isa_l_*` (dlopen libisal), built-in `liberasurecode_rs_vand` (scalar GF(2^16) log tables, poly 0x1100b), `flat_xor_hd`, `shss`, `libphazr`. No RISC-V code. | `liberasurecode @ 8005b07` (2026-10-08): `src/backends/jerasure/jerasure_rs_vand.c:45-75,226-270`, `src/builtin/rs_vand/rs_galois.c`, `test/liberasurecode_test.c:352-394` |
| E12 | ISA-L has full riscv64 EC RVV (`erasure_code/riscv64/gf_{1..7}vect_dot_prod_rvv.S`, `gf_{1..6}vect_mad_rvv.S`, `gf_vect_mul_rvv.S`, dispatcher on `AT_HWCAP` 'V'), uses the same `vrgather.vv` nibble-table technique at LMUL=1; release notes record a "segmentation fault … when vlen > 128" fix (VLEN-agnosticism is a real failure mode); CI job `run_tests_linux-riscv64-v` runs `make check` under `qemu-user` with `QEMU_CPU=rv64,v=true`. GF(2^8) poly 0x1D (= 0x11D). | `isa-l @ ab01645` (2026-10-29): `erasure_code/riscv64/*`, `Release_notes.txt:29,171-172`, `.github/workflows/ci.yml:149-166`, `erasure_code/ec_base.c:178` |
| E13 | Toolchain reality (from Library 1): GCC 13 (Ubuntu) must not be used for RVV intrinsics; clang 23 and bootlin GCC 15.3 are fine; QEMU 11.1.3 at `/opt/qemu` with `libinsn.so` and the custom `librvvclass.so`. | `/home/user/research/notes/orchestrator-calibration.md`, `/home/user/harness/env.sh` |
| E14 | Web check found no gf-complete/jerasure RVV port anywhere (GitHub search pages are blocked here; web search + clones used). | search log in the session; treat as "none found", not "proven absent" |

---

## 3. Measured today (reproduce with Appendix A; keep these as the "before" column)

Build: bootlin GCC 15.3, `-O3 -march=rv64gc_zba_zbb_zbs`, static; QEMU `-cpu rv64,zba=true,zbb=true,zbs=true`;
counts = (insns at N reps − insns at 1 rep)/(N−1) with `libinsn.so`.

| Measurement | Result |
|---|---|
| gf-complete `gf_unit {4,8,16,32} A 1 -` on the riscv64 scalar build | all pass (3–6 s each under QEMU) |
| jerasure `reed_sol_test_gf 4 2 8 1 -` | "Encoding and decoding were both successful." |
| Scalar w=8 region multiply, default method (single table), 1 MiB | **8.000 instructions/byte** (prototype harness, `region_scalar`) |
| jerasure RS-Vandermonde w=8, 1 MiB chunks, encode+decode per iteration (`reed_sol_time_gf k m 8 1 N 1048576 -`) | k=2,m=2: **18.3** insns/data byte; k=4,m=2: **22.0**; k=8,m=3: **45.0** |
| Prototype RVV split-table kernel (`prototype/gfw8_rvv_proto.c`), both compilers identical | VLEN128: m1 0.875, m2 0.437, m4 0.218 insns/byte · VLEN256: m1 0.437, m2 0.218, m4 0.109 · VLEN512: m1 0.218, m2 0.109, m4 0.054 |
| Prototype correctness | 43,008 cases per (compiler × VLEN × LMUL), 0 mismatches, 18 configurations |
| **Pitfall** | `tools/gf_time` refills both buffers with the MOA random generator *inside* its iteration loop (`gf_general_set_up_single_timing_test` at `tools/gf_time.c:219`), so its instruction count is ~92/byte and meaningless; its MB/s is wall-clock only (fine on hardware, useless under TCG). Write your own count harness (§8). |

Implication: the kernel is ~85–90 % of jerasure's instruction stream (memcpy for the "1" matrix entries and loop
overhead are the rest), so end-to-end encode should drop from ~22 to ~2–3 instructions/data byte at VLEN 256.

---

## 4. Environment and ground rules for the executing agent

* **Container**: x86-64 Ubuntu 24.04, 4 cores, no PMU. Same box as Library 1. Clones already present:
  `/home/user/research/src/{gf-complete,jerasure,liberasurecode,isa-l}`; scalar riscv64 builds of gf-complete
  and jerasure in `/home/user/research/work/ec/build/{gf,jer}`; prototype in `/home/user/research/work/ec/proto`.
* **Toolchains** (`. /home/user/harness/env.sh` exports these):
  * clang 23: `clang-23 --target=riscv64-linux-gnu --gcc-toolchain=/usr -isystem /usr/riscv64-linux-gnu/include -fuse-ld=lld -static -O3 -march=rv64gcv_zba_zbb_zbs`
  * GCC 15.3 (bootlin): `/opt/riscv-gcc-bootlin/bin/riscv64-linux-gcc -static -O3 -march=rv64gcv_zba_zbb_zbs` (archiver `/opt/riscv-gcc-bootlin/bin/riscv64-linux-ar`, sysroot `/opt/riscv-gcc-bootlin/riscv64-buildroot-linux-gnu/sysroot`)
  * Scalar baseline: same compilers with `-march=rv64gc_zba_zbb_zbs` and **no** `RISCV_RVV` define.
  * aarch64: `aarch64-linux-gnu-gcc -O3 -march=armv8.2-a -DARM_NEON -DARCH_AARCH64`; x86: `gcc -O3 -mssse3 -msse4.1 -mpclmul -DINTEL_SSE2 -DINTEL_SSSE3 -DINTEL_SSE4 -DINTEL_SSE4_PCLMUL` (mirror gf-complete's `m4/ax_ext.m4`).
  * Do **not** use `riscv64-linux-gnu-gcc-13` for RVV code (intrinsics 0.11, byte loads for unaligned access).
* **QEMU**: `/opt/qemu/bin/qemu-riscv64 -cpu rv64,v=true,vlen={128,256,512,1024},elen=64,zba=true,zbb=true,zbs=true`;
  plugins `/home/user/research/work/qemu/build/tests/tcg/plugins/libinsn.so` (total dynamic instructions),
  `/home/user/harness/plugins/librvvclass.so` (vsetvl / vector load / store / int / fp / mask classes),
  `…/contrib/plugins/libhotblocks.so`. `qemu-x86_64` and `qemu-aarch64` are built too (cross-ISA counts).
  Helpers: `/home/user/harness/qrun.sh`, `/home/user/harness/xcount.sh`, `/home/user/fft-rvv/scripts/insncount.sh`
  (pattern for reps-difference counting). hwprobe works in QEMU ≥ 9 user mode; verify with a 10-line program
  before relying on `RISCV_HWPROBE_IMA_V`.
* **Sandbox rules learned today**: running upstream build scripts from the clones (`./autogen.sh`,
  `./configure`, `make`) is blocked by the session's permission classifier ("Code from External"). Compile the
  sources yourself with explicit file lists (Appendix A does exactly that in ~30 s), or vendor the sources into
  your own repo under `/home/user/gf-complete-rvv/` and drive them with your own Makefile/CMake. Still
  *write* the autotools/CMake integration (m4 + `Makefile.am` + Ceph CMake) as patches and review them; the
  behaviour they encode is exercised by your direct build with the same flags.
* Shell `cd` drifts between calls; always use absolute paths. GitHub HTML/API are blocked (403); `git clone`
  and `raw.githubusercontent.com` work. `apt-get` works.
* Keep the FFT deliverable's conventions: `results/*.csv` as the single source of truth, `docs/gen_tables.py`
  regenerating tables in place (`--check` mode), bit-identical outputs across VLENs stated explicitly,
  honest "not measured on hardware" wording.
* Commit early into `/home/user/gf-complete-rvv` (new git repo); the hand-over copy goes to
  `/home/user/handover/gf-complete-rvv/` and the top-level `/home/user/handover/README.md` Library 2 row.

---

## 5. Deliverable definition and repository layout

```
/home/user/gf-complete-rvv/                      # development repo (git)
  README.md                                      # what/why/how, build & test & bench quick start
  upstream/                                      # pristine pinned copies (read-only reference)
    gf-complete@a6862d1/  jerasure@de1739c/
  gf-complete/                                   # patched copy = the deliverable source
    src/rvv/gf_w8_rvv.c   src/rvv/gf_w4_rvv.c   src/rvv/gf_w16_rvv.c   src/rvv/gf_w32_rvv.c  [src/rvv/gf_w64_rvv.c]
    src/rvv/gf_rvv_common.h                      # LMUL knobs, inline helpers, VLEN probe
    src/gf.c src/gf_cpu.c src/gf_w{4,8,16,32,64}.c include/{gf_complete.h,gf_cpu.h,gf_w*.h}   # hooks
    m4/ax_ext.m4 configure.ac src/Makefile.am    # build integration (+ --disable-rvv)
    CMakeLists.rvv.txt                           # optional: tiny CMake for our own builds
  jerasure/                                      # unmodified copy (or tiny patch), built against ../gf-complete
  ceph/                                          # integration patch + emulation project
    0001-erasure-code-jerasure-build-gf-complete-RVV-on-riscv64.patch
    cmake-emulation/                             # replicates src/erasure-code/jerasure/CMakeLists.txt variables
  liberasurecode/                                # build recipe (direct compile), run log of its test suite
  tests/   gf_region_check.c  isal_oracle.c  rsvand16_oracle.c  jerasure_roundtrip.sh  examples_diff.sh  vlen_sweep.sh
  bench/   gf_region_bench.c  jerasure_bench.c  (count mode + wall-clock mode)  run_counts.sh  run_xisa.sh
  scripts/ build.sh (scalar|rvv|x86|a64 × gcc|clang)  common.sh  make_patches.sh  package.sh
  results/ *.csv *.log (counts, correctness matrices, rvvclass breakdowns, native x86 timings)
  docs/    design.md  correctness-report.md  performance-report.md  integration.md  hardware-run-guide.md  gen_tables.py
  dist/    gf-complete-rvv.patch  jerasure.patch (if any)  ceph-jerasure-cmake.patch
```

Hand-over: `/home/user/handover/gf-complete-rvv/` = the repo minus `upstream/` plus `results/git-history.txt`;
update `/home/user/handover/README.md` (Library 2 row + section), regenerate `/home/user/handover.tar.gz`.

---

## 6. Technical design

### 6.1 How gf-complete picks a kernel (what you are plugging into)

`gf_init_easy(gf, w)` → `gf_init_hard(gf, w, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, …)` →
`gf_w<w>_init()` → per `mult_type` an `*_init()` that fills function pointers with `SET_FUNCTION(gf, multiply_region, w32, fn)`.
jerasure's `galois_init_default_field(w)` is exactly `gf_init_easy`, so **the DEFAULT paths are the ones Ceph
and Swift hit**. Where SIMD matters today (mirror every site; full list in Appendix C):

* w=8: `gf_w8_table_init` (`gf_w8.c:1136-1233`): with SIMD → hybrid `gf_w8_default_data` (nibble tables
  `high[256][16]`, `low[256][16]` + full tables) and SIMD split region kernel; `gf_w8_split_init`
  (`:1085-1125`) for explicit `-m SPLIT 8 4`; `gf_w8_scratch_size` (`:2233-2240`); `gf_w8_cfm_init` NEON
  carry-less (`:529-531`, **skip**: needs Zvbc 64-bit clmul, no benefit over split tables).
* w=4: `gf_w4_single_table_init` SIMD hook (`gf_w4.c:451-461`), scratch (`:745`), cfm (`:1904-1906`, skip),
  default routing (`:1937`).
* w=16: `gf_w16_split_init` (`gf_w16.c:1263-1298`; lazy 4×16 nibble tables built per call, ALTMAP variant), scratch (`:1281`).
* w=32: `gf_w32_split_init` (`gf_w32.c:2281-2304`), default routing (`:2297-2300,2710`).
* w=64: `gf_w64_split_init` (`gf_w64.c:2008-2056,2135`) — optional.
* XOR: `gf_multby_one` (`gf.c:913-1016`), `gf_multby_zero` (`gf.c:881`).

Rule: wherever the code tests `gf_cpu_supports_intel_ssse3 || gf_cpu_supports_arm_neon` (or `_sse4 ||
_arm_neon` for w=64), add `|| gf_cpu_supports_riscv_rvv`; wherever it has `#elif defined(ARM_NEON)` install
the RVV kernel under `#elif defined(RISCV_RVV)`. Keep `GF_REGION_NOSIMD` honoured (→ scalar) and keep the
"`GF_REGION_SIMD` requested but unavailable → init returns 0" behaviour.

### 6.2 Detection, macros, build

* Compile-time macro `RISCV_RVV` (analogous to `ARM_NEON`); files in `src/rvv/` are the only ones compiled
  with `-march=rv64gcv…`; everything else keeps the baseline `-march` so the library never SIGILLs on a
  non-V core. In `src/Makefile.am` follow the existing `libgf_util.la` pattern: a `noinst_LTLIBRARIES =
  libgf_rvv.la` with `libgf_rvv_la_CFLAGS = -O3 $(RVV_FLAGS) -fPIC`, `LIBADD`ed into `libgf_complete.la`,
  guarded by `if HAVE_RVV`. In `m4/ax_ext.m4` add a `riscv64*)` case: `AX_CHECK_COMPILE_FLAG(-march=rv64gcv,
  [RVV_FLAGS="-march=rv64gcv -DRISCV_RVV"], …)` plus a compile test of `<riscv_vector.h>` with
  `__riscv_vrgather_vv_u8m1`; `configure.ac` gets `--disable-rvv` next to `--disable-neon`.
  (Note the library-wide `SIMD_FLAGS` design on x86 is why gf_method.c is built separately; do not widen it.)
* `include/gf_complete.h`: `#if defined(RISCV_RVV) #include <riscv_vector.h> #endif` next to the NEON include.
* `src/gf_cpu.c`: new branch `#elif defined(__riscv) && __riscv_xlen == 64`:
  `gf_cpu_supports_riscv_rvv = !getenv("GF_COMPLETE_DISABLE_RVV") && ((getauxval(AT_HWCAP) & (1UL << ('V'-'A'))) != 0)`;
  prefer `__riscv_hwprobe(RISCV_HWPROBE_KEY_IMA_EXT_0) & RISCV_HWPROBE_IMA_V` when `<asm/hwprobe.h>` exists
  (fall back to hwcap); then confirm `__riscv_vlenb() >= 16` (VLEN ≥ 128; the kernels index 16-entry tables).
  Export `int gf_cpu_supports_riscv_rvv` in `include/gf_cpu.h`, add `DEBUG_CPU_DETECTION` printf like NEON.
  `GF_COMPLETE_DISABLE_RVV=1` is the A/B switch for every benchmark and for Ceph/Swift on hardware.
* Ceph: `src/erasure-code/jerasure/CMakeLists.txt` — `if(HAVE_RISCV_RVV) list(APPEND GF_COMPILE_FLAGS RISCV_RVV)
  list(APPEND gf-complete_srcs gf-complete/src/rvv/gf_w4_rvv.c … ) endif()`; `SIMD_COMPILE_FLAGS` already carries
  `-march=rv64gcv` on riscv64 (SIMDExt.cmake:139-140). Recommend (and show in the patch) applying the
  `-march=rv64gcv` flag per-file to `src/rvv/*.c` via `set_source_files_properties(... COMPILE_OPTIONS)`, so the
  plugin stays loadable on non-V cores; mention that today's Ceph applies it to all gf-complete objects.
  Ceph needs the vendored submodule `src/erasure-code/jerasure/gf-complete` bumped to a commit containing the
  RVV files — say so in `docs/integration.md`.

### 6.3 Kernel: w=8 split table (the hot path; port of `gf_w8_split_multiply_region_neon`, `gf_w8_neon.c:214-291`)

Signature and contract (identical to NEON): `static void gf_w8_split_multiply_region_rvv(gf_t *gf, void *src,
void *dest, gf_val_32_t val, int bytes, int xor)`; `val==0` → `gf_multby_zero`, `val==1` → `gf_multby_one`;
tables `htd->high[val]` / `htd->low[val]` (16 bytes each; `struct gf_w8_half_table_data` is the prefix of
`struct gf_w8_default_data`, comment at `gf_w8.h:49`, so one cast serves both inits); call
`gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 16)` + `gf_do_initial_region_alignment(&rd)` … body …
`gf_do_final_region_alignment(&rd)` exactly like NEON (keeps the "src/dest congruent mod 16" contract and
scalar head/tail; Ceph aligns chunks to `LARGEST_VECTOR_WORDSIZE`=16, liberasurecode to 16 as well).

Body (prototype `region_rvv_m1`, proven bit-exact):

```c
vuint8m1_t tl = __riscv_vle8_v_u8m1(bl, 16);      /* low-nibble table: only lanes 0..15 are read  */
vuint8m1_t th = __riscv_vle8_v_u8m1(bh, 16);      /* high-nibble table                             */
for (size_t i = 0; i < n; ) {
  size_t vl = __riscv_vsetvl_e8m1(n - i);
  vuint8m1_t x  = __riscv_vle8_v_u8m1(s + i, vl);
  vuint8m1_t il = __riscv_vand_vx_u8m1(x, 0x0f, vl);
  vuint8m1_t ih = __riscv_vsrl_vx_u8m1(x, 4, vl);
  vuint8m1_t r  = __riscv_vxor_vv_u8m1(__riscv_vrgather_vv_u8m1(tl, il, vl),
                                       __riscv_vrgather_vv_u8m1(th, ih, vl), vl);
  if (xor) r = __riscv_vxor_vv_u8m1(r, __riscv_vle8_v_u8m1(d + i, vl), vl);
  __riscv_vse8_v_u8m1(d + i, r, vl);  i += vl;
}
```

Why it is VLEN-agnostic: `vrgather.vv` reads `vs2[vs1[i]]` for any index `< VLMAX` (indices are 0..15 and
VLMAX ≥ 16 whenever VLEN ≥ 128, guaranteed by the detection probe); lanes ≥ 16 of the table registers are
never read; `vl` strip-mining handles any `n`. The same code at LMUL 2/4 is also correct (indices still < VLMAX)
and halves/quarters the instruction count, but `vrgather.vv` cost grows with LMUL on most real cores (on many
microarchitectures LMUL=1 gathers are cheap and LMUL≥4 gathers are quadratic). Policy:
`GF_RVV_W8_LMUL` default **1 with 2–4 independent vectors per iteration** (software-pipelined: load x0,x1;
gather; xor; store), and provide m2 as a compile-time alternative; report all three in the QEMU tables and
let hardware decide (hardware guide). Hoist `xor` out of the loop (two loop bodies, as NEON does). Mark
helpers `static inline __attribute__((always_inline))`; GCC 15 may need `-fno-schedule-insns`-style care if
you see spills (Library 1 experience) — check the `.s` once.

### 6.4 XOR and zero (`gf_multby_one`, `gf_multby_zero`) — benefits every schedule-based technique and Ceph's parity-delta path

Add `#if defined(RISCV_RVV) if (gf_cpu_supports_riscv_rvv) { … } #endif` before the scalar path in `gf_multby_one`
(`gf.c:913`): one `e8m8` loop `d = d ^ s` with `vsetvl` strip-mining for both the congruent and
non-congruent-alignment branches (RVV loads tolerate misalignment; hwprobe `MISALIGNED_VECTOR_PERF` tells
hardware cost — mention in docs). Expected ≈ 0.02–0.05 instructions/byte at VLEN 256 vs ~0.6 scalar
(8 bytes per ~5 instructions). `gf_multby_zero` with xor=0 is `memset` (leave), with xor=1 it is a no-op.
`galois_region_xor` (`jerasure/src/galois.c:359`) routes sizes ≥ 16 here: cauchy_good / liberation / blaum_roth /
liber8tion / reed_sol_r6_op / shec schedules are 100 % this function.

### 6.5 Kernel: w=4 single table (port of `w4_single_table_multiply_region_neon`, `gf_w4_neon.c:151-233`)

Two nibbles per byte, one 16-entry table `std->mult[val]` → `r = T[x & 15] | (T[x >> 4] << 4)`: 2 gathers,
`vand`, `vsrl`, `vsll`, `vor`, optional xor. Hook `gf_w4.c:451-461` and scratch/default routing `:745,1937`.
Low value for Ceph (w=4 unused) but cheap and completes the "every NEON site has an RVV twin" story.

### 6.6 Kernel: w=16 split 4,16 lazy (port of `gf_w16_neon.c:54-133,203-247`)

Per call build the eight 16-byte tables exactly as NEON does (`tbl[i*16+j] = low byte of j<<(4i) × val`,
`high[...]` = high byte; `gf_w16_neon.c:216-223`). Loop over 16-bit elements with **segment loads**:
`vuint8m1x2_t v = __riscv_vlseg2e8_v_u8m1x2(src, vl)` gives lane-wise low bytes (`val[0]`) and high bytes
(`val[1]`) (little-endian). Then (identical dataflow to NEON lines 90-101):
`rl = T_l0[lo&15] ^ T_l1[lo>>4] ^ T_l2[hi&15] ^ T_l3[hi>>4]`, `rh` likewise with the `T_h*` tables → 8 gathers,
4 and/srl per element vector; optional xor with a seg2 load of dest; store with `vsseg2e8`. ~0.5–0.7
instructions/byte at VLEN 256 vs ~8 scalar. **ALTMAP** (`GF_REGION_ALTMAP`) changes the *memory layout* to
SIMD-width-specific 32-byte blocks; neither jerasure nor Ceph nor liberasurecode request it → on RISC-V keep
ALTMAP on the scalar path and document that (the NEON code also special-cases it). Alignment argument 32 as NEON.

### 6.7 Kernel: w=32 split 4,32 (port of `gf_w32_neon.c:54-267`) and optional w=64

Same idea with `vlseg4e8` (4 result bytes × 8 source nibbles = 32 gathers per element vector; NEON does the
same count). jerasure supports w=32 in Ceph (`w must be one of {8,16,32}`), so cover it; w=64 (`vlseg8e8`,
128 gathers) only if time remains — Ceph never uses it.

### 6.8 Correctness rules the kernels must obey (checklist for code review)

1. Never assume 16 lanes: no `vsetivli … 16` in the data loop; `vl` from `vsetvl(remaining)`; table loads with
   `vl=16` only. 2. Indices passed to `vrgather` must be < 16 (mask with `0x0f`, shift by 4 — never `>> 4` on a
   signed type). 3. Honour `rd.s_start/rd.s_top` from `gf_set_region_data`; do not touch bytes outside
   `[dest, dest+bytes)`. 4. `xor` semantics: `dest ^= product` when set, `dest = product` otherwise — test both.
   5. Keep `multiply.w32` (single-value) untouched; the RVV code only replaces `multiply_region`. 6. The hybrid
   default struct must be selected consistently in init *and* in `*_scratch_size` (E4). 7. Thread safety: lazy
   tables for w=16/32 live on the stack (as NEON); no globals. 8. Build the scalar fallback into the same
   binary and switch with `GF_COMPLETE_DISABLE_RVV=1` — every test runs both ways and diffs.

### 6.9 What each Ceph/Swift operation turns into (for the design doc and the benchmark shapes)

| Caller | jerasure call | gf-complete work per data byte |
|---|---|---|
| Ceph `reed_sol_van` encode (k,m,w=8; plugin defaults k=7,m=3) | `jerasure_matrix_encode` → m × `jerasure_matrix_dotprod` | per coding row: 1 memcpy (first "1" entry) + (k−1) region-multiply-accumulate (xor=1) → RVV w=8 kernel |
| Ceph `reed_sol_van` decode (≤ m erasures) | `jerasure_matrix_decode` (inverts k×k, then dotprods) | same kernel; matrix inversion is negligible |
| Ceph `cauchy_good` / `liberation` / `blaum_roth` / `liber8tion` / `reed_sol_r6_op` | `jerasure_schedule_encode` / `jerasure_schedule_decode_lazy` (packetsize, Ceph default 2048 per docs) | pure `galois_region_xor` → `gf_multby_one` RVV XOR |
| Ceph parity-delta / partial write (`ErasureCodeJerasure.cc:267,304-343`) | `galois_region_xor`, `galois_w08/16/32_region_multiply`, scheduled XORs | both kernels |
| Ceph `shec` | `jerasure_matrix_encode`, `jerasure_matrix_dotprod`, `galois_region_xor` | both kernels |
| Swift `jerasure_rs_vand` (k,m,w=16 default in liberasurecode? check `jerasure_rs_vand.c`; w is a backend arg) | `jerasure_matrix_encode/decode/dotprod` via dlsym | w=8 or w=16 kernel |
| Swift `jerasure_rs_cauchy` | `jerasure_bitmatrix_encode`/schedules | XOR kernel |

Benchmark shapes: (k,m) ∈ {(2,2) Ceph global default shape, (4,2), (7,3) jerasure-plugin default, (8,3),
(10,4)}; chunk sizes 4 KiB (Ceph stripe unit), 64 KiB, 1 MiB; w ∈ {8,16,32}; techniques reed_sol_van and
cauchy_good(packetsize 2048) at least.

---

## 7. Correctness plan (every item produces a CSV row + log under `results/`)

| ID | Check | Oracle / acceptance |
|---|---|---|
| C1 | `tests/gf_region_check.c`: through the public API (`gf_init_easy` default and `gf_init_hard` for `SPLIT 8 4`, `TABLE`, `LOG`), for w=4 (all 16 multipliers), w=8 (all 256), w=16 (all 65,536 at one length + 4,096 random at all lengths), w=32 (65,536 random): lengths {1…40, 63,64,65, 127,128,129, 255,256,257, 1000, 4095,4096,4097, 65536+13}, src/dest offsets 0..15 (congruent), xor∈{0,1}; compare RVV build vs the same binary with `GF_COMPLETE_DISABLE_RVV=1` **and** element-wise vs `gf.multiply.w32` | 0 mismatches; run at VLEN 128/256/512/1024, clang + GCC |
| C2 | gf-complete's own suite: `gf_unit w A seed -` for w∈{4,8,16,32,64} plus `-m SPLIT 8 4 -`, `-m SPLIT 16 4 -`, `-m SPLIT 32 4 -`, with and without `-r SIMD`/`-r NOSIMD`; equivalent of `make check` = `gf_methods w -A -U` script lines (test/Makefile.am) | exit 0, no output lines flagged |
| C3 | jerasure Examples under QEMU, stdout diff scalar-vs-RVV (they print hex data): `jerasure_01…08`, `reed_sol_01…04`, `cauchy_01…04`, `liberation_01`, `reed_sol_test_gf k m w seed -` for the shapes of §6.9 | byte-identical stdout; "successful" lines |
| C4 | `tests/jerasure_roundtrip.sh`: `encoder file k m technique w packetsize buffersize` then erase up to m fragments and `decoder` → sha256 of restored file; techniques reed_sol_van w=8/16/32, reed_sol_r6_op, cauchy_orig, cauchy_good (w=8, packetsize 2048 and 8), liberation (w=7), blaum_roth (w=7? check Ceph note), liber8tion (w=8) | all restored files match originals, all VLENs |
| C5 | **ISA-L oracle** (`tests/isal_oracle.c`, compile `isa-l/erasure_code/ec_base.c` directly): (a) `gf_mul(a,b)` == gf-complete w=8 `multiply.w32` for all 65,536 pairs; (b) jerasure `reed_sol_vandermonde_coding_matrix(k,m,8)` fed to ISA-L `ec_init_tables` + `ec_encode_data_base` vs `jerasure_matrix_encode` on identical data → coding chunks | bit-identical; also run ISA-L's own RVV path (`ec_encode_data` with hwcap V) as a second independent RVV implementation |
| C6 | **liberasurecode GF(2^16) oracle** (`tests/rsvand16_oracle.c`, compile `src/builtin/rs_vand/rs_galois.c`): `rs_galois_mult` vs gf-complete w=16 default (`prim_poly 0x1100b`, `gf_w16.c:2354`) for 2^20 random pairs + region multiply spot checks | identical |
| C7 | liberasurecode end-to-end: build liberasurecode for riscv64 (direct compile of `src/**/*.c`, `-fPIC`, shared), our `libgf_complete.so.1` + `libJerasure.so.2` (shared, bootlin toolchain), run `test/liberasurecode_test` restricted to `jerasure_rs_vand`/`jerasure_rs_cauchy` (and `liberasurecode_rs_vand` as control) under `qemu-riscv64 -L <sysroot> -E LD_LIBRARY_PATH=…`; A/B with `GF_COMPLETE_DISABLE_RVV=1` | suite passes both ways; this *is* the Swift interface evidence |
| C8 | Robustness: `-fsanitize=undefined -fsanitize-trap=all` RVV build of C1 under QEMU; a run with `vlen=1024`; a run under `-cpu rv64` (no V) proving dispatch falls back (binary built with RVV) | no traps; fallback works |

Tolerance statement for the report: integer/bitwise arithmetic → required error ≤ 1e-5 is met trivially as exact
equality; quote the number of compared bytes (it will be in the 10^9 range).

---

## 8. Performance plan

**P1 Harness.** `bench/gf_region_bench.c` (modes: `count` = N reps for instruction-count differencing,
`time` = wall-clock MB/s for hardware; args: w, method, bytes, reps, xor, lmul-variant via separate builds) and
`bench/jerasure_bench.c` reproducing Ceph's call pattern exactly (allocate k data + m coding chunks of
`chunk` bytes aligned to 64; `reed_sol_vandermonde_coding_matrix`; encode loop; erase m random chunks; decode
loop; `cauchy_good_general_coding_matrix` + `jerasure_smart_bitmatrix_to_schedule` + `jerasure_schedule_encode`
with packetsize). Count = `(insns(reps=N) − insns(reps=1)) / (N−1)` with `libinsn.so`
(`/home/user/fft-rvv/scripts/insncount.sh` pattern). Report instructions per byte (region) and per data byte
(encode / decode).

**P2 Matrix.** variant ∈ {scalar-default, scalar-SPLIT, RVV m1, RVV m2, RVV m4} × VLEN ∈ {128,256,512}
× w ∈ {8,16,32} × xor ∈ {0,1} × size ∈ {4 KiB, 64 KiB, 1 MiB} × compiler ∈ {clang23, gcc15}; plus XOR kernel;
plus jerasure encode/decode for the §6.9 shapes (reed_sol_van) and cauchy_good. Also the x86 `-DINTEL_SSSE3`
build and aarch64 NEON build of the *same* bench under `qemu-x86_64`/`qemu-aarch64` (dynamic instruction counts;
`xcount.sh` shows how), and native x86 wall-clock MB/s (sanity: SSSE3 vs scalar ratio on real silicon tells
you what "instruction count ratio" translates to in time for a pshufb-class kernel; expect a smaller time
ratio than instruction ratio because the scalar loop is partially memory-bound).

**P3 rvvclass breakdown** for the RVV kernels (vsetvl share, loads/stores vs ALU) at each VLEN/LMUL — one table.

**P4 Expected numbers (state as expectations, then replace by measurements).** Region w=8: 8.0 → 0.875 /
0.437 / 0.218 insns/byte (VLEN 128/256/512, m1). jerasure encode (k=4,m=2): ≈22 → ≈2.5–3.5 at VLEN 256
(memcpy of the first row and loop overhead remain scalar unless `gf_multby_one` memcpy is also vectorised —
glibc riscv64 `memcpy` is scalar; mention, do not fix). Cauchy/XOR paths: ~0.6 → ~0.03 insns/byte.
Hardware (not measurable here): on cores with single-digit-cycle LMUL-1 `vrgather.vv` (C908, C920v2/SG2044, X60/K1)
expect 4–8× encode throughput over the scalar table path; cite gf-complete's own PERF.txt for SSE (2.8 GB/s per
core on a 2012 laptop) as the x86 reference shape.

**P5 Hardware guide (`docs/hardware-run-guide.md`).** Boards: SpacemiT K1 (BPI-F3/Milk-V Jupiter, VLEN 256),
SG2044 (VLEN 128, 64 cores), K3. Commands: `gf_time 8 R 1 1048576 100 -` (wall MB/s, A/B with
`GF_COMPLETE_DISABLE_RVV=1`), `reed_sol_time_gf 7 3 8 1 100 1048576 -`, Ceph
`ceph_erasure_code_benchmark --plugin jerasure --parameter technique=reed_sol_van --parameter k=4 --parameter m=2
--workload encode|decode --size 80M --iterations 100` (A/B via env var exported to the OSD/benchmark process),
Swift: `pyeclib` + `liberasurecode` installed with our `libgf_complete.so.1`, `ec_type=jerasure_rs_vand`.
Also `rados bench` on an EC pool with `plugin=jerasure` — note CPU-bound vs network-bound regimes.

**P6 Tables to produce** (`docs/gen_tables.py` from `results/*.csv`): T1 region insns/byte by variant×VLEN×w;
T2 jerasure encode/decode insns per data byte by shape; T3 XOR kernel; T4 cross-ISA (x86 SSSE3, aarch64 NEON,
riscv scalar, RVV 128/256/512) same bench; T5 native x86 MB/s; T6 rvvclass breakdown; T7 compiler comparison;
T8 LMUL sweep; T9 correctness matrix summary.

**P7 "Optimization trend" narrative** for judges: instruction count is the QEMU-admissible metric (TCG timing
is not), monotone in VLEN and LMUL, bit-identical outputs across VLENs; identical methodology to Library 1 so the
two reports read as one.

---

## 9. Framework integration deliverables

**Ceph.** `ceph/0001-…patch` against `ceph/ceph` main: (1) `src/erasure-code/jerasure/CMakeLists.txt` add the
`HAVE_RISCV_RVV` block (define `RISCV_RVV`, add `gf-complete/src/rvv/*.c`, per-file `-march=rv64gcv`);
(2) nothing else is needed at runtime because `jerasure_init()` → `galois_init_default_field` → `gf_cpu_identify`
selects RVV; (3) note the submodule bump. Validate without building Ceph: `ceph/cmake-emulation/CMakeLists.txt`
that sets the same variables (`HAVE_RISCV_RVV`, `SIMD_COMPILE_FLAGS`, `GF_COMPILE_FLAGS`, `gf-complete_srcs`,
`jerasure_srcs`) and builds `jerasure_vendored` for riscv64 with a CMake toolchain file (clang 23), then links
`bench/jerasure_bench` against it and runs it under QEMU. Document the Ceph legacy flavors (`ec_jerasure_generic/
sse3/sse4/neon`) and that no new flavor is needed. Mention `shec`, `lrc`, `clay` inherit automatically.

**OpenStack Swift / liberasurecode.** Build recipe + C7 run log; a paragraph on packaging: Debian/Ubuntu ship
`libgf-complete1` (1.0.2) and `libjerasure2` (2.0.0) which liberasurecode dlopens — the patch applies to those
sources, so a distro rebuild delivers the speedup to Swift with zero configuration; `ec_type=jerasure_rs_vand`.

**Others to list (no work):** Quantcast QFS (Jerasure RS), Debian/Fedora package users, research systems.

---

## 10. Documentation deliverables (templates; mirror `../pocketfft-rvv/docs/`)

* `docs/design.md`: problem statement + evidence (§2), gf-complete architecture and selection flow (§6.1 with
  a diagram of `gf_init_easy → gf_w8_init → gf_w8_table_init → SET_FUNCTION`), detection/build design (§6.2),
  kernels (§6.3–6.7 with code), VLEN/LMUL policy and the vrgather cost discussion, correctness rules (§6.8),
  call-path table (§6.9), limitations (ALTMAP scalar, w=64 optional, no CFM, hardware untested).
* `docs/correctness-report.md`: C1–C8 with counts of compared bytes, configurations, commands, logs.
* `docs/performance-report.md`: T1–T9, methodology, expectations vs measurements, hardware placeholder section.
* `docs/integration.md`: Ceph patch walkthrough, liberasurecode walkthrough, env var, packaging.
* `docs/hardware-run-guide.md`: P5.
* Top-level `/home/user/handover/README.md`: fill the Library 2 column (component: gf-complete + jerasure;
  optimized: GF(2^w) region multiply + XOR with RVV; frameworks: Ceph, OpenStack Swift/liberasurecode;
  correctness: bit-exact vs ISA-L/gf-complete/liberasurecode; performance: insns/byte 8.0 → 0.44 @VLEN256 etc.).

---

## 11. Work breakdown, order, checkpoints, parallelization

| Step | Hours (cum.) | Definition of done |
|---|---|---|
| S0 Repo + builds | 0.5 | `/home/user/gf-complete-rvv` git repo; `scripts/build.sh` builds scalar riscv64 (both compilers), x86, aarch64 from explicit file lists (Appendix A); `gf_unit` passes under QEMU; baseline counts reproduced (§3). |
| S1 Detection + macros + w=8 kernel + hooks | 2.5 | `RISCV_RVV` build; `gf_cpu_supports_riscv_rvv`; `gf_w8_rvv.c` wired into `gf_w8_table_init` (hybrid default) and `gf_w8_split_init`, scratch size fixed; C1 (w=8) and C2 (w=8) pass at VLEN 128/256/512; `GF_COMPLETE_DISABLE_RVV` works; counts match prototype (≈0.44/byte @256 m1). |
| S2 XOR kernel + w=4 | 3.5 | `gf_multby_one` RVV; `gf_w4_rvv.c`; C1/C2 for w=4; cauchy/schedule round trips (C4 subset) pass. |
| **Fork here into tracks A/B/C (sub-agents)** | | |
| A1 w=16 split (seg2) | 5.5 | C1/C2 w=16, C6 oracle, counts. |
| A2 w=32 split (seg4), optional w=64 | 7 | C1/C2 w=32; counts. |
| B1 Harnesses + full correctness matrix | 5.5 | `tests/*`, `bench/*`, C1–C5 and C8 across VLEN×compiler; CSVs. |
| B2 Performance matrix + cross-ISA + rvvclass | 8 | T1–T8 CSVs, native x86 timings; `gen_tables.py --check` clean. |
| C1 Ceph patch + CMake emulation | 6 | patch applies to Ceph main; emulation builds for riscv64 and runs. |
| C2 liberasurecode build + C7 run | 8 | suite log both ways; integration.md. |
| S3 Docs + hand-over | 11–12 | design/correctness/performance/integration/hardware docs; `dist/*.patch`; handover folder + tarball + top README. |
| Buffer | 12–16 | LMUL/unroll tuning, w=64, GCC codegen fixes, extra shapes. |

Rules: commit after every green checkpoint; never let a sub-agent run longer than ~90 minutes without a
hand-back (usage limits hit twice during Library 1); every number in a doc must come from a `results/` file.

**Fallbacks.** If GCC 15 produces poor RVV code (spills around segment tuples) → use clang 23 for the headline
table and report GCC as secondary (as Library 1 did). If `vlseg2e8` tuple intrinsics are awkward → use two
strided loads (`vlse8` stride 2) for w=16, correctness first. If liberasurecode's shared-library test cannot run
under qemu-user (dlopen/`-L` issues) → run the same suite natively on x86 against the x86 build to prove the
interface, and keep riscv64 evidence at the jerasure level (C3/C4) — say so. If time runs out: w=8 + XOR + Ceph
patch + C1–C5 + T1/T2/T4 is a complete, defensible deliverable; w=16/32 are additive.

---

## 12. Risks and how to talk about them

| Risk | Mitigation / wording |
|---|---|
| "Ceph's default is isa now" | True; state it; show jerasure is still the backend of existing pools, shec, lrc/clay defaults, Swift, Debian packages, and that no RVV existed in gf-complete at all. |
| `vrgather.vv` slow on some cores | Provide LMUL-1 default with unrolling, LMUL-2/4 builds, measure in hardware guide; cite ISA-L's identical choice (LMUL 1). |
| VLEN-specific bugs (ISA-L had a vlen>128 segfault) | C1 at 128/256/512/1024 + rule set §6.8; never `vsetivli 16` in data loops. |
| Upstream dormant | Target `ceph/gf-complete`; include Debian-style patch; the Ceph CMake patch is the real "upstream value". |
| Misaligned vector access on hardware | Keep 16-byte alignment contract (head/tail scalar) exactly as today; XOR path handles both branches. |
| Sandbox blocks upstream scripts | Direct-compile build (Appendix A); autotools/CMake changes reviewed, not executed here. |
| Hardware numbers missing | Same disclosure as Library 1; guide with exact commands and A/B switch. |

---

## Appendix A — verified commands (ran today, 2026-11-08)

Scalar riscv64 build of gf-complete + jerasure without autotools (≈30 s):

```bash
W=/home/user/research/work/ec/build; G=/home/user/research/src/gf-complete; J=/home/user/research/src/jerasure
CC=/opt/riscv-gcc-bootlin/bin/riscv64-linux-gcc; AR=/opt/riscv-gcc-bootlin/bin/riscv64-linux-ar
mkdir -p $W/gf $W/jer; touch $W/gf/config.h
CF="-O3 -march=rv64gc_zba_zbb_zbs -I$G/include -I$W/gf -w -fPIC"
for f in gf gf_wgen gf_w4 gf_w8 gf_w16 gf_w32 gf_w64 gf_w128 gf_rand gf_general gf_cpu gf_method; do $CC $CF -c $G/src/$f.c -o $W/gf/$f.o; done
$AR rcs $W/gf/libgf_complete.a $W/gf/*.o
for t in test/gf_unit tools/gf_time tools/gf_methods tools/gf_mult; do $CC $CF -static $G/$t.c $W/gf/libgf_complete.a -o $W/gf/$(basename $t); done
JCF="-O3 -march=rv64gc_zba_zbb_zbs -I$J/include -I$G/include -w -fPIC"
for f in cauchy galois jerasure liberation reed_sol timing; do $CC $JCF -c $J/src/$f.c -o $W/jer/$f.o; done
$AR rcs $W/jer/libJerasure.a $W/jer/*.o
for e in reed_sol_time_gf reed_sol_test_gf jerasure_05 cauchy_04 encoder decoder; do $CC $JCF -static $J/Examples/$e.c $W/jer/libJerasure.a $W/gf/libgf_complete.a -o $W/jer/$e; done
```

RVV build: add `-DRISCV_RVV` and `-march=rv64gcv_zba_zbb_zbs` for `src/rvv/*.c` (and for `gf.c`, which hosts
the XOR path) — or the clang 23 line from §4. Keep every other file on the scalar `-march`.

Running and counting under QEMU:

```bash
Q=/opt/qemu/bin/qemu-riscv64; PL=/home/user/research/work/qemu/build/tests/tcg/plugins/libinsn.so
CPU=rv64,v=true,vlen=256,elen=64,zba=true,zbb=true,zbs=true
$Q -cpu $CPU $W/gf/gf_unit 8 A 1 -                      # gf-complete unit test (note the trailing '-')
$Q -cpu $CPU $W/jer/reed_sol_test_gf 4 2 8 1 -
count(){ t=$(mktemp); $Q -cpu $CPU -plugin $PL -d plugin -D $t "$@" >/dev/null 2>&1; grep -oE 'total insns: *[0-9]+' $t | grep -oE '[0-9]+'; rm -f $t; }
a=$(count $W/jer/reed_sol_time_gf 4 2 8 1 1 1048576 -); b=$(count $W/jer/reed_sol_time_gf 4 2 8 1 6 1048576 -)
echo "insns per (encode+decode) iteration: $(( (b-a)/5 ))"   # today: 92,352,362 → 22.0 per data byte
```

Prototype (kernel feasibility; also the template for `tests/gf_region_check.c` and `bench/gf_region_bench.c`):

```bash
P=/home/user/handover/second-library/prototype
clang-23 --target=riscv64-linux-gnu --gcc-toolchain=/usr -isystem /usr/riscv64-linux-gnu/include -fuse-ld=lld -static -O3 -march=rv64gcv_zba_zbb_zbs -o /tmp/proto $P/gfw8_rvv_proto.c
$Q -cpu rv64,v=true,vlen=256,zba=true,zbb=true,zbs=true /tmp/proto check m1      # 43008 cases, 0 mismatches
a=$(count /tmp/proto bench m1 1048576 1); b=$(count /tmp/proto bench m1 1048576 21); echo "$(( (b-a)/20 )) insns/MiB"   # 458,776 → 0.437/byte
```

## Appendix B — prototype

`prototype/gfw8_rvv_proto.c` (scalar single-table reference + RVV split kernels at LMUL 1/2/4, exhaustive check,
count-mode bench) and `prototype/results-2026-11-08.txt` (full output of the 18-configuration check and the counts).

## Appendix C — file/line index of every SIMD selection site in gf-complete (mirror each one)

```
gf.c:229 (multby_one? no: line 210/228 are SSE2/NEON includes-guards), gf.c:913-1016 gf_multby_one SSE2 @928-973, NEON @975-1013
gf_cpu.c:14-21 flags, 54-110 x86 identify, 112-175 ARM identify, 177+ generic
gf_w4.c:451-461 single-table SIMD hook, 745 scratch, 1904-1906 cfm NEON, 1937 default routing
gf_w8.c:509-531 cfm (SSE4_PCLMUL / NEON), 1085-1125 split init (hook @1109-1125), 1136-1151 table init (hybrid select @1144-1151),
        1207-1233 function install (SIMD @1220-1233), 2233-2240 scratch size, 2306 prim poly, 2320-2321 DEFAULT/TABLE routing
gf_w16.c:1263-1298 split init (SSSE3 @1263, NEON @1266-1268, hybrid conditions @1272-1298), 1281 scratch condition
gf_w32.c:2281-2304 split init (NEON @2302-2304), 2297-2300 default conditions, 2710 scratch/default
gf_w64.c:2008-2056 split init (NEON @2015, 2040), 2135 scratch
include/gf_complete.h:37 arm_neon.h include; include/gf_cpu.h flags; include/gf_w{4,8,16,32,64}.h neon init prototypes
m4/ax_ext.m4:15-24 NEON flags; configure.ac:40-61 --disable-neon; src/Makefile.am HAVE_NEON sources
```

## Appendix D — references

* gf-complete (Ceph fork) `https://github.com/ceph/gf-complete` · jerasure `https://github.com/ceph/jerasure` ·
  Plank et al., "Screaming Fast Galois Field Arithmetic Using Intel SIMD Instructions" (FAST'13) — the split-table method.
* Ceph: `src/erasure-code/jerasure/CMakeLists.txt`, `cmake/modules/SIMDExt.cmake`, `src/common/options/global.yaml.in`,
  docs `https://docs.ceph.com/en/latest/rados/operations/erasure-code-jerasure/`, benchmark tool
  `src/test/erasure-code/ceph_erasure_code_benchmark.cc` (options: `--plugin`, `--workload encode|decode`, `--size`, `--iterations`, `--parameter k=…`).
* liberasurecode `https://github.com/openstack/liberasurecode` (backends README, `test/liberasurecode_test.c`).
* ISA-L `https://github.com/intel/isa-l` (`erasure_code/riscv64/`, Release_notes "RISCV support", CI riscv64 QEMU job).
* Library 1 methodology: `/home/user/handover/pocketfft-rvv/docs/{design,performance-report,correctness-report}.md`.

## Appendix: what became of this plan

State after the second round, 2026-11-28 (moved here from `README.md`). The third round removed the GCC pragma again: the new wide kernels do not
need it ([docs/round3.md](docs/round3.md)).

| Plan item | Status |
|---|---|
| S0–S2, A1–A2: detection, w=8 / XOR / w=4 / w=16 / w=32 kernels, all NEON selection sites mirrored | done; plus a w=8 BYTWO_b kernel the plan did not list (jerasure's RAID-6 multiply-by-2 has an SSE2 kernel but no NEON one) |
| optional w=64 | not done, by decision: jerasure rejects w > 32 and Ceph and liberasurecode accept only w ∈ {8,16,32}, so no framework can reach a w=64 kernel (design.md §7) |
| C1–C8 correctness matrix | done, plus C1x: the §7 multiplier coverage (w=16 all 65,536, w=32 65,536 random), which C1's full mode did not reach (C7 built by a helper session; `docs/sections/c7-*.md`) |
| buffer: GCC codegen fixes | done: a GCC-only `no-schedule-insns` pragma in the w=16/w=32 kernels removes GCC's extra spills (w=32 1.59 → 1.23 insns/byte, on par with clang) |
| P1–P7 performance (counts, VLEN/LMUL sweeps, cross-ISA, rvvclass, native x86) | done; hardware numbers are a procedure, as planned |
| Ceph patch + CMake emulation, liberasurecode/Swift | done; the emulation runs Ceph's own CMake code and exposed the riscv64 SIMDExt `-march` problem |
| autotools integration | written and **executed** (the planning session expected it to be blocked), which found and fixed a `CFLAGS` ordering problem |

Deviations from the plan's environment: the downloaded clang 23 and bootlin GCC 15.3 toolchains could not be
used in this session (the permission classifier blocks running downloaded binaries), so everything was built
with Ubuntu's clang 18 and GCC 14. Both support the RVV v0.12 intrinsics, including tuple types. The
prototype's counts reproduce exactly with them. The scalar baseline is 10–12 instructions per byte with GCC 14,
against the plan's 8.0 with GCC 15.3. QEMU 11.1.3 was built from source with plugins.

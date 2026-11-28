# Design: a RISC-V Vector backend for gf-complete / jerasure

This document covers what was changed in gf-complete and why, how the RVV code is selected at run time,
how each kernel works, and the rules the kernels follow. Measurements are in
[performance-report.md](performance-report.md), verification in [correctness-report.md](correctness-report.md),
and the Ceph and OpenStack Swift wiring in [integration.md](integration.md). The planning document this
work executed is [../PLAN.md](../PLAN.md).

## 1. Problem

`gf-complete` (Galois-field arithmetic) and `jerasure` (Reed-Solomon and XOR erasure codes built on it) sit
underneath Ceph's `jerasure`, `shec`, `lrc` and `clay` erasure-code plugins and OpenStack Swift's
`jerasure_rs_vand` / `jerasure_rs_cauchy` backends (via liberasurecode). Every write, degraded read and repair
of an erasure-coded pool runs through two gf-complete entry points:

* `gf->multiply_region.w32(gf, src, dest, val, bytes, xor)`: multiply a buffer by a constant in GF(2^w),
  optionally XOR-accumulating into `dest`. This is the inner loop of every Reed-Solomon encode and decode.
* `gf_multby_one(src, dest, bytes, 1)`: region XOR. This is all that the bit-matrix techniques (Cauchy,
  Liberation, Blaum-Roth, Liber8tion, RAID-6) do.

gf-complete has hand-written SIMD for both on x86 (SSSE3 `pshufb`, SSE2, PCLMUL) and ARM (NEON `tbl`, 5 files,
1,427 lines), and **nothing for RISC-V**. Without SIMD, riscv64 runs the byte-at-a-time single-table loop:
10 instructions per byte (multiply) and 12 (multiply-XOR) with GCC 14. It is the slowest of the three
architectures on the same source code ([T4](performance-report.md#t4-cross-isa)).

## 2. What changed (20 files, 834 lines added, 19 removed, in gf-complete; the jerasure library unchanged)

| File | Change |
|---|---|
| `src/rvv/gf_rvv_common.h` (new) | LMUL / unroll knobs, macro layer over the RVV intrinsics, design rules |
| `src/rvv/gf_rvv.c` (new) | `gf_rvv_vlenb()` (VLEN probe), `gf_rvv_region_xor()` (region XOR, LMUL 8) |
| `src/rvv/gf_w4_rvv.c` (new) | GF(2^4) single-table region multiply |
| `src/rvv/gf_w8_rvv.c` (new) | GF(2^8) split 8,4 region multiply: the hot path of jerasure, Ceph and Swift; GF(2^8) BYTWO_b region multiply (jerasure's RAID-6 multiply-by-2) |
| `src/rvv/gf_w16_rvv.c` (new) | GF(2^16) split 4,16 lazy region multiply (2-field segment loads) |
| `src/rvv/gf_w32_rvv.c` (new) | GF(2^32) split 4,32 lazy region multiply (4-field segment loads) |
| `src/gf_cpu.c`, `include/gf_cpu.h` | riscv64 branch of `gf_cpu_identify()`: sets `gf_cpu_supports_riscv_rvv` |
| `src/gf.c` | `gf_error_check()`: RVV counts as split-table SIMD (`sse3`), but not for ALTMAP; `gf_multby_one()`: RVV XOR path |
| `src/gf_w4.c`, `gf_w8.c`, `gf_w16.c`, `gf_w32.c` | every method-init site that consults the SSSE3/NEON flags now also consults the RVV flag, including the `*_scratch_size` functions; the w=8 BYTWO_b site that consults SSE2 |
| `include/gf_w{4,8,16,32}.h` | prototypes of the four `gf_w*_rvv_*_init` functions |
| `m4/ax_ext.m4`, `configure.ac`, `src/Makefile.am` | `RVV_FLAGS` probe, `--disable-rvv`, intrinsics compile test, explicit build rules for `src/rvv/*.c` |
| `src/gf.c` `gf_set_region_data()` | separate commit: fix for an out-of-bounds bug on all architectures (section 8) |

All five kernels and the XOR path build with clang 18 and GCC 14 (RVV intrinsics v0.12, `__riscv_` prefix).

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
`gf_init_easy()`. The rule applied at every selection site (the RVV flag is now consulted in 16 places across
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

`results/c1_dispatch.csv` records the function each method installs (with RVV, with
`GF_COMPLETE_DISABLE_RVV=1`, and on a CPU without V), read from a `DEBUG_FUNCTIONS` build.

## 4. Detection, dispatch and build

**Run time (`gf_cpu_identify`, riscv64 branch).**

1. `GF_COMPLETE_DISABLE_RVV` present in the environment, **with any value including `0`** (a presence test, like upstream's `GF_COMPLETE_DISABLE_NEON`): stay scalar. This is the A/B switch used by every test and
   benchmark here, and the one to use on hardware, in Ceph OSDs and in Swift object servers.
2. Ask the kernel whether user space may use V. `riscv_hwprobe(RISCV_HWPROBE_KEY_IMA_EXT_0) & RISCV_HWPROBE_IMA_V`
   is preferred (Linux ≥ 6.4): it only ever reports the ratified V 1.0, never the incompatible
   pre-ratification "V 0.7.1" of some older vendor kernels. The fallback is the `AT_HWCAP` 'V' bit, which is
   what ISA-L uses.
3. Only then execute a vector instruction: `vlenb ≥ 16` (VLEN ≥ 128) is required, because the kernels keep each
   16-entry table in one register. The V extension mandates VLEN ≥ 128 (Zvl128b), so this only guards against
   mis-reported Zve\* parts.

**Build time.** `RISCV_RVV` enables the hooks. **Only `src/rvv/*.c` are compiled with a V-enabled `-march`**;
every other object keeps the baseline (`rv64gc…`), so the library loads and runs on cores without V. The
compiler cannot auto-vectorize the scalar fallback into code that faults. C8 checks this with objdump: 0 vector
instructions outside the 5 RVV objects, against 434 inside them (`results/c8_robustness.csv`). Upstream gf-complete compiles the whole
library with `$(SIMD_FLAGS)` on x86. That is harmless there, because the SIMD baseline is universal, but it
would be wrong for V. The same mistake exists in Ceph today (section 8).

* autotools: `m4/ax_ext.m4` probes `-march=rv64gcv` into `RVV_FLAGS`; `configure.ac` adds `--disable-rvv` and a
  compile test of the v0.12 intrinsics. `src/Makefile.am` builds the five files with explicit rules that place
  `RVV_FLAGS` **after** the user's `CFLAGS`, because with a per-target `_CFLAGS` a user `-march=rv64gc_zba_zbb`
  would silently override the V `-march`. This was found and fixed by `scripts/check_autotools.sh`.
* Ceph CMake: `set_source_files_properties(<rvv sources> COMPILE_OPTIONS -march=rv64gcv)`
  (`ceph/0001-*.patch`; see [integration.md](integration.md)).
* This repository's own direct-compile build: `scripts/build.sh` (no autotools needed).

`riscv_vector.h` is included only by `src/rvv/gf_rvv_common.h`, not by the public `gf_complete.h` (the NEON
port includes `arm_neon.h` there). Including it in every translation unit would require V for all of them.

## 5. Kernels

### 5.1 w=8 split 8,4 (`gf_w8_rvv.c`), the hot path

A GF(2^8) multiply by a constant `a` is linear over GF(2), so it splits over the two nibbles of `x`:
`a·x = a·(x & 0x0f) ⊕ a·(x & 0xf0) = low[a][x & 15] ⊕ high[a][x >> 4]`. Both 16-entry rows come from the
tables gf-complete already builds: `struct gf_w8_half_table_data` is the prefix of the hybrid
`gf_w8_default_data`, so one cast serves DEFAULT and SPLIT 8 4. `vrgather.vv` performs a 16-way table lookup
for every lane of a register group at once. It is the RVV counterpart of `pshufb` and `tbl`:

```c
gf_rvv_u8n_t tl = gf_rvv_le_n(low, 16);           /* lanes >= 16 are never indexed            */
gf_rvv_u8n_t th = gf_rvv_le_n(high, 16);
while (n >= 2 * vlmax) {                          /* 2 independent register groups/iteration */
  x0 = le(s, vlmax);  x1 = le(s + vlmax, vlmax);
  r0 = gather(tl, x0 & 15) ^ gather(th, x0 >> 4);  r1 = ...;
  if (xor) { r0 ^= le(d, vlmax); r1 ^= le(d + vlmax, vlmax); }
  se(d, r0); se(d + vlmax, r1);  s += 2*vlmax; d += 2*vlmax; n -= 2*vlmax;
}
while (n > 0) { vl = vsetvl(n); ... }             /* strip-mined tail, any length            */
```

The `xor` flag is a compile-time constant inside the always-inline body (two instantiations), so the loop
carries no branch. Per register group the cost is 1 load, `vand`, `vsrl`, 2 `vrgather`, `vxor`, (1 load and
1 `vxor` for xor), and 1 store. That is 0.625 instructions/byte at VLEN 128 for multiply and 0.750 for
multiply-XOR, halving with every doubling of VLEN (T1).

### 5.2 w=4 single table (`gf_w4_rvv.c`)

Each byte holds two GF(16) elements. With `T = mult[val]` (16 values < 16), the result is
`T[x & 15] ⊕ (T << 4)[x >> 4]`: the same dataflow as w=8, with the second table derived by one `vsll` at setup.
This is the twin of `w4_single_table_multiply_region_neon`. Unused by Ceph and Swift; it completes the
"every NEON site has an RVV twin" mapping at the cost of 87 lines.

### 5.3 w=16 split 4,16 lazy (`gf_w16_rvv.c`)

Per call, eight 16-byte tables are built, exactly as NEON does: `tl[i][j]` / `th[i][j]` = low / high byte of
`(j << 4i)·val`, i = 0..3. A 2-field **segment load** `vlseg2e8` splits the little-endian 16-bit words into a
low-byte vector and a high-byte vector, so each lane holds one whole word, with no shuffles (NEON uses
`vld2q_u8` the same way). Then `lo' = tl0[lo&15] ⊕ tl1[lo>>4] ⊕ tl2[hi&15] ⊕ tl3[hi>>4]` and `hi'` likewise
with `th*`: 8 gathers per word vector. `vsseg2e8` re-interleaves. Register groups are LMUL 1, or LMUL 2 in the
LMUL ≥ 2 builds: eight resident tables at LMUL 4 would need 32 registers. This path serves Swift's
`jerasure_rs_vand`, which defaults to w=16 in liberasurecode.

### 5.4 w=32 split 4,32 lazy (`gf_w32_rvv.c`)

Same idea with a 4-field segment load (byte k of every word in vector `b[k]`). Output byte j is
`p[j] = ⊕_i btable[i][j][nibble_i]` over the eight nibbles: 32 gathers per word vector, the same count as
NEON. The table construction is copied from NEON. Thirty-two tables do not fit beside the data in 32 vector
registers, so the compilers keep part of them on the stack and reload them with whole-register loads. This is
why w=32 costs about 1.2 instructions/byte at VLEN 256. Each reload also needs scalar address arithmetic,
because RVV loads take no immediate offset and the spill slots are sized in multiples of `vlenb`. GCC's first
(pre-register-allocation) scheduling pass hoists the independent gathers and roughly doubles the reloads. The
file therefore disables that pass for GCC only (`#pragma GCC optimize ("no-schedule-insns")`), which takes GCC 14
from 1.59 to 1.23 instructions/byte, on par with clang 18's 1.20, with bit-identical output. The w=16 file carries
the same pragma, which matters for its LMUL-2 build (0.299 → 0.228). Arrays of RVV
types are not allowed in GCC, so tables and steps are spelled out with macros.

### 5.5 w=8 BYTWO_b (`gf_w8_rvv.c`): jerasure's RAID-6 encoder

`reed_sol_r6_encode()` computes the Q parity by repeated multiplication by 2 through a field created with
`GF_MULT_BYTWO_b` (`reed_sol_galois_w08_region_multby_2`). That region path has an SSE2 kernel on x86 but none
on NEON, so a port that only mirrors NEON leaves Ceph's `reed_sol_r6_op` encode at 1.7×. The RVV kernel is a
shift-and-add multiply on the source, `prod = ⊕_{bit b of val} x·2^b`, where the doubling is
`x·2 = (x << 1) ⊕ (poly & (x >>arith 7))`: four vector instructions, no masks, no branches. It is hooked
where SSE2 is, for the default region type with `GF_REGION_NOSIMD` honoured.

### 5.6 Region XOR (`gf_rvv.c`)

`dest ^= src` in an LMUL-8 strip-mined loop: 0.035 instructions/byte at VLEN 256, against 0.875 for the
scalar 64-bit loop. Byte (e8) accesses are always element-aligned, so one loop handles congruent and
non-congruent `src`/`dest` alike, where the SSE2 and NEON versions need two code paths.

## 6. Vector-length agnosticism, LMUL and unrolling

* **VLEN-agnostic by construction.** Every data loop strip-mines with `vsetvl(remaining)`. The only fixed-length
  operations are the 16-byte table loads (`vl = 16`), which are legal because RVV is only enabled when
  VLMAX(e8, m1) ≥ 16. `vrgather` indices are `x & 0x0f` or `x >> 4` on unsigned bytes, always 0..15, so always
  < VLMAX. Table lanes ≥ 16 are tail-agnostic garbage that is never read. The same binary was verified at VLEN
  128, 256, 512 and 1024, with bit-identical output hashes (C1). ISA-L's riscv64 port needed a fix for a
  segmentation fault "when vlen > 128", so this is a real failure mode and is tested explicitly.
* **LMUL.** QEMU counts instructions, and instruction count falls linearly with LMUL (T8: w=8 multiply-XOR
  0.875 → 0.438 → 0.219 instructions/byte for LMUL 1 → 2 → 4 at VLEN 128). Real cores are different:
  `vrgather.vv` cost grows with LMUL, quadratically on many microarchitectures, because any destination
  element may come from any source register of the group. LMUL 1 gathers are cheap; LMUL ≥ 4 gathers are
  often slower per byte than LMUL 1. ISA-L's RVV erasure code also uses LMUL 1. The default is therefore
  **LMUL 1 with two independent register groups per iteration** (`GF_RVV_UNROLL=2`). The unrolling recovers
  part of the instruction-count gap (0.875 → 0.750 instructions/byte at VLEN 128) and hides gather latency
  without wider gathers. LMUL 2 and 4 remain compile-time options (`-DGF_RVV_LMUL=2|4`, build variants
  `rv-rvv-*-m2|-m4`) to be chosen per core on hardware: [hardware-run-guide.md](hardware-run-guide.md).
* **XOR** has no gathers, so it always uses LMUL 8.

## 7. Contract decisions

| Topic | Decision | Reason |
|---|---|---|
| Alignment | RVV kernels call `gf_set_region_data(…, align = w/8 or 1)`, i.e. the checks of the *scalar* kernels they replace, and process the whole region in the vector loop | NEON/SSE require src ≡ dest (mod 16) and assert otherwise. The scalar w=8 table path accepts any pointers, so requiring congruence on RISC-V would turn working callers into assertion failures. RVV loads need no alignment, and there are no scalar head/tail loops |
| `multiply.w32` (single products) | unchanged, scalar | only region operations are vectorized |
| ALTMAP (SIMD-shaped memory layouts of w=16/32/64) | not offered on RVV: `gf_error_check()` treats RVV as non-SIMD for ALTMAP; the w=16 ALTMAP layout keeps its scalar implementation | no caller uses it (jerasure, Ceph, liberasurecode request the standard layout); its 16/32-byte block layout is SSE-shaped |
| w=64, w=128 | scalar (not ported, by decision) | no consumer can reach them: jerasure's field setup rejects w > 32 (`galois.c:80,132,199,248`) and its matrix code accepts only w ∈ {8,16,32} (`jerasure.c:175,313,591`), as do Ceph (`ErasureCodeJerasure.cc:421,482`) and liberasurecode (`jerasure_rs_vand.c:215`). NEON w=64 exists only for AArch64 |
| Carry-less multiply (`GF_MULT_CARRY_FREE`) | not ported | would need Zvbc 64-bit clmul; no advantage over split tables |
| Thread safety | per-call tables (w=16/32) live on the stack; no globals; the CPU flag is set once in `gf_cpu_identify()` (same pattern as SSE/NEON) | |

## 8. Problems found on the way (pre-existing, outside the RVV code)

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

## 9. Limitations

* No RISC-V hardware was available, so all performance numbers are QEMU dynamic instruction counts. Hardware
  timing is a documented procedure ([hardware-run-guide.md](hardware-run-guide.md)), not a result.
* Instruction counts across ISAs (T4) compare work, not time. x86 instructions are not RISC-V instructions,
  and SSE/NEON registers are 128-bit while RVV here runs at 128–1024.
* LMUL/unroll defaults are argued from public microarchitecture behaviour of `vrgather`; they should be
  confirmed on K1/X60 and SG2044/C920 silicon with the `-m1u1/-m2/-m4` builds.
* jerasure's own non-GF overhead stays scalar: `memcpy` of the first "1" matrix entry (glibc riscv64 `memcpy`),
  matrix inversion and the lazy schedule construction per decode in `jerasure_schedule_decode_lazy`. The last
  dominates Cauchy decodes of 4 KiB chunks (T2b).

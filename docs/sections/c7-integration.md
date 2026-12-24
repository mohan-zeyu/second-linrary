## OpenStack Swift (liberasurecode / pyeclib): interface adaptation

*Section for `docs/integration.md`. Tables between `BEGIN`/`END` markers are generated from `results/c7_*.csv`
by `liberasurecode/gen_c7_tables.py`; don't edit them by hand.*

### How Swift reaches gf-complete

```
Swift proxy (ECStoragePolicy, ec_type = jerasure_rs_vand | jerasure_rs_cauchy)
  └─ pyeclib  (Python C extension)
       └─ liberasurecode.so.1          liberasurecode_encode / _decode / _reconstruct_fragment
            └─ dlopen("libJerasure.so.2")      backends/jerasure/jerasure_rs_{vand,cauchy}.c, via dlsym
                 └─ libJerasure.so.2   jerasure_matrix_encode/_decode/_dotprod, bitmatrix schedules
                      └─ libgf_complete.so.1   (DT_NEEDED)   ← the RVV kernels live here
```

liberasurecode finds jerasure only through `dlopen` of the SONAME `libJerasure.so.2`. jerasure finds
gf-complete through an ordinary `DT_NEEDED` on `libgf_complete.so.1`, and selects its kernels at
`galois_init_default_field()` → `gf_init_easy()` → `gf_cpu_identify()`. **No caller changes anything**:
pyeclib, liberasurecode and Swift are byte-for-byte upstream. The optimisation reaches Swift as soon as the
two libraries are replaced: by a distribution rebuild of the `gf-complete` and `jerasure` source packages
with this patch (Debian/Ubuntu binary packages `libgf-complete1`, `libjerasure2`), or by `LD_LIBRARY_PATH`
for an A/B test.

Swift-relevant defaults in liberasurecode @ 8005b07: `jerasure_rs_vand` uses w=16 unless the policy sets w
(`src/backends/jerasure/jerasure_rs_vand.c:193`, `DEFAULT_W 16`), so Swift exercises the **w=16 RVV
split-table kernel** (`gf-complete/src/rvv/gf_w16_rvv.c`). `jerasure_rs_cauchy` defaults to w=4 bit-matrix
schedules, so it exercises the **RVV region XOR** (`gf_multby_one`). The upstream test suite also covers w=8
for Cauchy (`test/liberasurecode_test.c:124-160`).

### Build recipe (riscv64, as a distribution would install it)

`liberasurecode/build.sh <variant>` compiles everything from explicit file lists (no autotools run):

| Library | Sources | Notes |
|---|---|---|
| `libgf_complete.so.1` | `gf-complete/src/*.c`, plus `src/rvv/*.c` for RVV variants | only `src/rvv/*.c` get `-march=rv64gcv_zba_zbb_zbs`; all other objects stay on `rv64gc_zba_zbb_zbs`, so the library loads on cores without V |
| `libJerasure.so.2` | `jerasure/src/*.c` | `DT_NEEDED libgf_complete.so.1` |
| `liberasurecode.so.1` (+ `libXorcode.so.1`, `liberasurecode_rs_vand.so.1`, `libnullcode.so.1`) | upstream liberasurecode @ 8005b07, unmodified | `config_liberasurecode.h` written with the values configure produces on glibc; zlib v1.3.1 compiled in for `crc32` (the cross sysroot has no zlib) |
| test programs | upstream `test/liberasurecode_test.c`, `liberasurecode_threaded_test.c`, builtin tests; `liberasurecode/lec_interop.c` | linked exactly as upstream `test/Makefile.am` does |

Variants: `rv-rvv-{gcc,clang}` (GCC 14 / clang 18, RVV), `rv-scalar-{gcc,clang}`, `up-rv-scalar-gcc` (pristine
upstream gf-complete + jerasure: the "before" library a riscv64 distro ships today), `x86-sse`, `x86-scalar`.

### ABI: drop-in replacement

`liberasurecode/abi_check.sh` compares the RVV build's shared libraries with the pristine upstream build's
(SONAME, `DT_NEEDED`, exported dynamic symbols). No symbol is removed. The only additions are RVV entry points: the init functions of the five RVV kernels, the
`gf_cpu_supports_riscv_rvv` flag and the two helpers `gf_rvv_region_xor` / `gf_rvv_vlenb` (8 symbols, listed below).

<!-- BEGIN c7:abi -->
| library | SONAME | exported symbols (RVV / upstream) | removed | added | status |
|---|---|---|---|---|---|
| libgf_complete.so.1 | libgf_complete.so.1 | 106 / 87 | 0 | 19 (gf_cpu_supports_riscv_rvv gf_w16_rvv_kernels gf_w32_rvv_kernels gf_w8_rvv_kernels gf_multiply_regions gf_raid6_regions gf_rvv_digit_tables gf_rvv_one_destination gf_rvv_raid6_regions gf_rvv_region_xor gf_rvv_split_region gf_rvv_vlenb gf_rvv_xor_regions gf_w16_rvv_split_init gf_w32_rvv_split_init gf_w4_rvv_single_table_init gf_w8_rvv_bytwo_b_init gf_w8_rvv_split_init gf_xor_regions) | PASS |
| libJerasure.so.2 | libJerasure.so.2 | 70 / 67 | 0 | 3 (galois_multiply_regions galois_raid6_regions galois_xor_regions) | PASS |
| liberasurecode.so.1 | liberasurecode.so.1 | 39 / 39 | 0 | 0 | PASS |
| libXorcode.so.1 | libXorcode.so.1 | 5 / 5 | 0 | 0 | PASS |
| liberasurecode_rs_vand.so.1 | liberasurecode_rs_vand.so.1 | 13 / 13 | 0 | 0 | PASS |
| libnullcode.so.1 | libnullcode.so.1 | 5 / 5 | 0 | 0 | PASS |
<!-- END c7:abi -->

### Runtime switch and fallback

* The RVV kernels are used when the kernel reports ratified V (riscv_hwprobe `IMA_V`, AT_HWCAP fallback) and
  VLEN ≥ 128. On a CPU without V, the same `libgf_complete.so.1` runs the scalar code: the `nov` rows in the
  C7 correctness tables run the RVV build on `-cpu rv64,v=false` with no SIGILL.
* `GF_COMPLETE_DISABLE_RVV` set to any value (including `0`) forces the scalar paths. Swift and Ceph
  operators can A/B a running proxy or OSD by setting it in the service environment and restarting.

### What this demonstrates, and what it does not

Demonstrated under qemu-riscv64 (see the C7 correctness section): Swift's exact library chain loads the RVV
code through `dlopen`; the unmodified upstream liberasurecode test suite passes for both jerasure backends;
fragments are bit-identical to the pristine library and to x86 SSE; and fragments written by any build
decode and reconstruct on any other, which is the property a mixed x86/RISC-V Swift cluster needs.

Not demonstrated here: the Python layer (pyeclib) and a running Swift proxy were not executed under
qemu-user. The C API they call is the one exercised above, and `docs/hardware-run-guide.md` §7 gives the
pyeclib and `swift.conf` steps for a board. The ISA-L backends of liberasurecode are reported as "not
available" because `libisal.so.2` was not built for this run; they don't use gf-complete.

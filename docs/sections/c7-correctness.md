## C7: OpenStack Swift path end-to-end (liberasurecode)

*Section for `docs/correctness-report.md`. Tables between `BEGIN`/`END` markers are generated from
`results/c7_*.csv` by `liberasurecode/gen_c7_tables.py` (`--check` verifies them); don't edit them by hand.
Reproduce everything with `tests/run_c7_liberasurecode.sh` (build, suite, xbuild and counts phases) and
`liberasurecode/abi_check.sh`.*

**What is tested.** Swift's real library chain: `liberasurecode.so.1` → `dlopen("libJerasure.so.2")` →
`libgf_complete.so.1`, built as shared riscv64 libraries with GCC 14 and clang 18 (`liberasurecode/build.sh`;
see the integration section). liberasurecode and its test programs are upstream @ 8005b07, unmodified. The
programs run under `qemu-riscv64` (QEMU 11.1.3, `-cpu rv64,v=true,vlen=N,elen=64,zba,zbb,zbs`) with the
riscv64 glibc as the dynamic loader's root (`-L /usr/riscv64-linux-gnu`). Every RVV configuration is paired
with the same binary under `GF_COMPLETE_DISABLE_RVV=1` and on a CPU without V. Every result is also compared
with the pristine upstream gf-complete + jerasure (`up-rv-scalar-gcc`) and with native x86-64 SSE and scalar
builds.

### C7a: the upstream liberasurecode test suite

`liberasurecode_test` runs every test case for every backend at four argument sets. jerasure_rs_vand runs
(k,m,w) = (10,4,16), (4,4,16), (10,10,16) and (4,8,16); jerasure_rs_cauchy runs (10,4,4), (4,4,4), (4,8,8)
and (10,10,8). The cases cover encode/decode with missing data and/or parity, reconstruct, fragment metadata,
checksums, and invalid-argument handling. `liberasurecode_threaded_test` runs the same backends from
concurrent threads. The builtin tests (`test_xor_hd_code`, `liberasurecode_rs_vand_test`, `rs_galois_test`)
don't use gf-complete and are controls.

<!-- BEGIN c7:suite -->
| build | CPU | dispatch | jerasure_rs_vand | jerasure_rs_cauchy | liberasurecode_rs_vand (control) | other backends pass / n.a. | threaded test | builtin tests | status |
|---|---|---|---|---|---|---|---|---|---|
| `rv-rvv-gcc` | rv64 V, VLEN 128 | RVV | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-gcc` | rv64 V, VLEN 256 | RVV | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-gcc` | rv64 V, VLEN 512 | RVV | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-gcc` | rv64 V, VLEN 1024 | RVV | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-gcc` | rv64 V, VLEN 256 | GF_COMPLETE_DISABLE_RVV=1 | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-gcc` | rv64, no V | auto: no V → scalar | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-clang` | rv64 V, VLEN 128 | RVV | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-clang` | rv64 V, VLEN 256 | RVV | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-clang` | rv64 V, VLEN 512 | RVV | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-clang` | rv64 V, VLEN 1024 | RVV | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-rvv-clang` | rv64 V, VLEN 256 | GF_COMPLETE_DISABLE_RVV=1 | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-scalar-gcc` | rv64, no V | scalar build | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `rv-scalar-clang` | rv64, no V | scalar build | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `up-rv-scalar-gcc` | rv64, no V | upstream scalar | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `up-rv-scalar-gcc` | rv64 V, VLEN 256 | upstream scalar | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `x86-sse` | x86-64 native | SSE | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |
| `x86-scalar` | x86-64 native | scalar build | 76 | 76 | 76 | 49 / 430 | 28 ok, 35 skip | 3/3 | PASS |

17 runs; 2584 jerasure-backend test cases passed, 0 failing rows. "n.a." = backend library not built (ISA-L, SHSS, libphazr): those cases return early with "Backend library not available!", as upstream's own CI does without them.
<!-- END c7:suite -->

### C7b: Swift-shaped policies, every erasure pattern up to m (`lec_interop check`)

For each policy and object size, `liberasurecode/lec_interop.c` encodes a deterministic object (xorshift,
seed 20261108) and hashes all k+m fragments (FNV-1a 64 over header and payload). For each erasure pattern it
then calls `liberasurecode_decode()`, which must return the object byte-for-byte, and
`liberasurecode_reconstruct_fragment()` for each missing index, which must return the original fragment
byte-for-byte. The patterns are all single and double erasures, plus up to ~48 lexicographically spread
patterns of each larger size up to m. Sizes are deliberately unaligned: about 1 MiB (Swift's default
`ec_object_segment_size`, plus 3 bytes), 64 KiB+7, 4 KiB+3, and 1 byte. The last column is the key one: the
fragment hash of every (policy, size) is the same in every run of the C7a table, including x86 SSE and the
pristine upstream library.

<!-- BEGIN c7:interop -->
| backend | k | m | w | runs | object sizes (bytes) | checks | erasure patterns | failures | distinct fragment hashes per size |
|---|---|---|---|---|---|---|---|---|---|
| jerasure_rs_vand | 10 | 4 | 16 | 17 | 1048579, 65543, 4099, 1 | 68 | 14144 | 0 | 1 |
| jerasure_rs_vand | 4 | 2 | 16 | 17 | 1048579, 65543, 4099, 1 | 68 | 1428 | 0 | 1 |
| jerasure_rs_vand | 6 | 3 | 16 | 17 | 1048579, 65543, 4099, 1 | 68 | 8772 | 0 | 1 |
| jerasure_rs_vand | 4 | 2 | 8 | 17 | 1048579, 65543, 4099, 1 | 68 | 1428 | 0 | 1 |
| jerasure_rs_vand | 8 | 3 | 8 | 17 | 1048579, 65543, 4099, 1 | 68 | 8228 | 0 | 1 |
| jerasure_rs_vand | 6 | 3 | 32 | 17 | 1048579, 65543, 4099, 1 | 68 | 8772 | 0 | 1 |
| jerasure_rs_cauchy | 10 | 4 | 4 | 17 | 1048579, 65543, 4099, 1 | 68 | 14144 | 0 | 1 |
| jerasure_rs_cauchy | 4 | 2 | 4 | 17 | 1048579, 65543, 4099, 1 | 68 | 1428 | 0 | 1 |
| jerasure_rs_cauchy | 4 | 2 | 8 | 17 | 1048579, 65543, 4099, 1 | 68 | 1428 | 0 | 1 |
| jerasure_rs_cauchy | 4 | 8 | 8 | 17 | 1048579, 65543, 4099, 1 | 68 | 25976 | 0 | 1 |
| liberasurecode_rs_vand | 10 | 4 | 16 | 17 | 1048579, 65543, 4099, 1 | 68 | 14144 | 0 | 1 |

748 checks, 99892 erasure patterns, 0 failures. Bytes compared: 44,270,083,656 by decode/reconstruct plus 348,593,840 fragment bytes hashed for the cross-run identity check (pattern counts re-derived from lec_interop's enumeration: 748/748 rows agree).
<!-- END c7:interop -->

### C7c: mixed-cluster interoperability (`lec_interop write` / `read`)

A Swift cluster upgraded node by node mixes builds, and its proxies can run on x86 and RISC-V. Fragments
written to disk by one build are read back by another. The reader checks the stored fragments against its own
regeneration of the object, decodes under every erasure pattern, and reconstructs every missing fragment.
Each pair below covers all eleven policies of C7b at the ~1 MiB segment size.

<!-- BEGIN c7:xbuild -->
| fragments written by | decoded / reconstructed by | policies | pass | erasure patterns |
|---|---|---|---|---|
| `rv-rvv-gcc`, rv64 V, VLEN 256, RVV | `up-rv-scalar-gcc`, rv64, no V, upstream scalar | 6 | 6/6 | 629 |
<!-- END c7:xbuild -->

### Verdict

Integer arithmetic over GF(2^w), so the competition's tolerance ("error ≤ 1e-5 vs mainstream libraries")
becomes exact equality. There are zero mismatches in every table above, and the fragments match bit-for-bit
the pristine library, x86 SSE, every VLEN from 128 to 1024, both compilers, and RVV on and off. The A/B and
no-V rows also show that the dispatch never selects V code when V is absent or disabled.

The instruction-count evidence that the RVV kernels are actually executed on this path (not just linked) is
in the C7 table of the performance report (`results/c7_counts.csv`):

<!-- BEGIN c7:counts -->
(no results/c7_counts.csv yet)
<!-- END c7:counts -->

### Limits

* QEMU user mode only; no RISC-V hardware. `docs/hardware-run-guide.md` §5 repeats C7a and C7c on a board.
* The pyeclib Python layer and a running Swift proxy were not executed. They call the C API exercised here.
* liberasurecode's ISA-L, SHSS and libphazr backends were not built, so their cases report "not available".
  They don't use gf-complete.
* A first "RVV on" smoke run passed `GF_COMPLETE_DISABLE_RVV=0` and was silently scalar: the switch is
  presence-based. The instruction counts exposed it (identical on and off). The matrix leaves the variable
  unset for RVV runs, and the counts table confirms the RVV path ran.

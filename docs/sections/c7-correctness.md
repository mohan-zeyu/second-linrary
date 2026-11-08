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
| `rv-rvv-gcc`, rv64 V, VLEN 256, RVV | `up-rv-scalar-gcc`, rv64, no V, upstream scalar | 11 | 11/11 | 1469 |
| `up-rv-scalar-gcc`, rv64, no V, upstream scalar | `rv-rvv-clang`, rv64 V, VLEN 128, RVV | 11 | 11/11 | 1469 |
| `x86-sse`, x86-64 native, SSE | `rv-rvv-gcc`, rv64 V, VLEN 512, RVV | 11 | 11/11 | 1469 |
| `rv-rvv-gcc`, rv64 V, VLEN 1024, RVV | `x86-scalar`, x86-64 native, scalar build | 11 | 11/11 | 1469 |
| `rv-rvv-clang`, rv64 V, VLEN 256, RVV | `rv-rvv-gcc`, rv64 V, VLEN 256, GF_COMPLETE_DISABLE_RVV=1 | 11 | 11/11 | 1469 |
| `x86-scalar`, x86-64 native, scalar build | `rv-rvv-clang`, rv64 V, VLEN 1024, RVV | 11 | 11/11 | 1469 |
<!-- END c7:xbuild -->

### Verdict

Integer arithmetic over GF(2^w), so the competition's tolerance ("error ≤ 1e-5 vs mainstream libraries")
becomes exact equality. There are zero mismatches in every table above, and the fragments match bit-for-bit
the pristine library, x86 SSE, every VLEN from 128 to 1024, both compilers, and RVV on and off. The A/B and
no-V rows also show that the dispatch never selects V code when V is absent or disabled.

The instruction-count evidence that the RVV kernels are actually executed on this path (not just linked) is
in the C7 table of the performance report (`results/c7_counts.csv`):

<!-- BEGIN c7:counts -->
| op | backend | k | m | w | upstream scalar | GCC, RVV disabled | GCC V128 | GCC V256 | GCC V512 | clang, RVV disabled | clang V128 | clang V256 | clang V512 | upstream / GCC V256 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| enc | jerasure_rs_vand | 10 | 4 | 16 | 17.644 | 17.643 | 3.687 | 2.474 | 1.867 | 17.957 | 3.681 | 2.469 | 1.862 | 7.1× |
| dec | jerasure_rs_vand | 10 | 4 | 16 | 19.703 | 19.703 | 4.322 | 2.993 | 2.328 | 20.058 | 4.324 | 2.994 | 2.329 | 6.6× |
| enc | jerasure_rs_vand | 4 | 2 | 16 | 5.915 | 5.915 | 1.647 | 1.293 | 1.116 | 6.005 | 1.646 | 1.292 | 1.114 | 4.6× |
| dec | jerasure_rs_vand | 4 | 2 | 16 | 7.709 | 7.709 | 2.259 | 1.807 | 1.581 | 7.832 | 2.260 | 1.808 | 1.582 | 4.3× |
| enc | jerasure_rs_vand | 4 | 2 | 8 | 10.590 | 10.590 | 1.549 | 1.241 | 1.087 | 10.589 | 1.548 | 1.240 | 1.086 | 8.5× |
| dec | jerasure_rs_vand | 4 | 2 | 8 | 13.505 | 13.505 | 2.120 | 1.734 | 1.542 | 13.506 | 2.121 | 1.736 | 1.543 | 7.8× |
| enc | jerasure_rs_vand | 8 | 3 | 8 | 22.638 | 22.638 | 2.247 | 1.560 | 1.217 | 22.636 | 2.245 | 1.558 | 1.215 | 14.5× |
| dec | jerasure_rs_vand | 8 | 3 | 8 | 25.552 | 25.552 | 2.818 | 2.053 | 1.671 | 25.555 | 2.821 | 2.055 | 1.673 | 12.4× |
| enc | jerasure_rs_vand | 6 | 3 | 32 | 14.894 | 14.894 | 6.530 | 3.858 | 2.521 | 19.037 | 5.251 | 3.217 | 2.199 | 3.9× |
| dec | jerasure_rs_vand | 6 | 3 | 32 | 17.800 | 17.800 | 7.903 | 4.741 | 3.159 | 22.857 | 6.453 | 4.016 | 2.796 | 3.8× |
| enc | jerasure_rs_cauchy | 10 | 4 | 4 | 10.231 | 10.265 | 3.032 | 2.725 | 2.572 | 10.086 | 2.614 | 2.307 | 2.153 | 3.8× |
| dec | jerasure_rs_cauchy | 10 | 4 | 4 | 9.253 | 9.281 | 3.352 | 3.100 | 2.974 | 9.207 | 3.082 | 2.830 | 2.704 | 3.0× |
| enc | jerasure_rs_cauchy | 4 | 2 | 8 | 7.308 | 7.331 | 2.414 | 2.205 | 2.101 | 7.213 | 2.134 | 1.925 | 1.821 | 3.3× |
| dec | jerasure_rs_cauchy | 4 | 2 | 8 | 7.733 | 7.756 | 2.994 | 2.792 | 2.691 | 7.683 | 2.764 | 2.562 | 2.461 | 2.8× |
| enc | liberasurecode_rs_vand | 10 | 4 | 16 | 42.094 | 42.093 | 42.093 | 42.093 | 42.093 | 40.341 | 40.341 | 40.341 | 40.341 | 1.0× |
| dec | liberasurecode_rs_vand | 10 | 4 | 16 | 53.641 | 53.641 | 53.641 | 53.641 | 53.641 | 51.640 | 51.640 | 51.640 | 51.640 | 1.0× |

Dynamic instructions per byte of object data for one `liberasurecode_encode` (enc) or one `liberasurecode_decode` with the first m data fragments missing (dec), 1 MiB object, (I(4 reps) − I(1 rep)) / 3 with QEMU's libinsn plugin. Includes all liberasurecode overhead (fragment headers, memcpy into fragments, checksums off). liberasurecode_rs_vand does not use gf-complete (control row). liberasurecode calls getenv() once per fragment (src/erasurecode_helpers.c:481, src/erasurecode_postprocessing.c:61), so its per-call overhead grows with the number of environment variables. These rows were taken in the driver's environment; results/logs/c7_env_sensitivity.log measures the same row (enc jerasure_rs_vand 10 4 16, GCC V256) at 2.4598 in a minimal environment versus 2.4738 here (-0.6%). The effect is liberasurecode's, the same for scalar and RVV builds, and below 1%.
<!-- END c7:counts -->

### Limits

* QEMU user mode only; no RISC-V hardware. `docs/hardware-run-guide.md` §5 repeats C7a and C7c on a board.
* The pyeclib Python layer and a running Swift proxy were not executed. They call the C API exercised here.
* liberasurecode's ISA-L, SHSS and libphazr backends were not built, so their cases report "not available".
  They don't use gf-complete.
* A first "RVV on" smoke run passed `GF_COMPLETE_DISABLE_RVV=0` and was silently scalar: the switch is
  presence-based. The instruction counts exposed it (identical on and off). The matrix leaves the variable
  unset for RVV runs, and the counts table confirms the RVV path ran.

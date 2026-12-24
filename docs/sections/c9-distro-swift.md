## C9: drop-in replacement under a real distribution's Swift stack (Ubuntu 25.04 riscv64 binaries)

*Section for `docs/correctness-report.md` / `docs/integration.md`. Everything between `BEGIN`/`END` markers is
generated from `results/c9_*.csv` by `liberasurecode/distro/gen_c9_tables.py` (`--check` verifies it); don't
edit those blocks by hand. Outside the blocks there are no measured numbers.*

C7 built the whole Swift erasure-coding chain from source. C9 removes that degree of freedom: it takes the
binaries a RISC-V user of Ubuntu already has, changes exactly one file, and compares.

### What was run

**The distribution side.** `liberasurecode/distro/fetch_sysroot.sh` downloads the Ubuntu 25.04 ("plucky",
release pocket) riscv64 packages listed in the script, checks each `.deb` against its pinned SHA-256 and unpacks
it with `dpkg-deb -x` into a sysroot outside the repository. Nothing is installed on the host and no maintainer
script runs. With `--verify-index` the script also checks the chain `InRelease` (gpgv, Ubuntu archive key) →
`main/binary-riscv64/Packages.xz` → every pinned version, path and SHA-256; that check passed for all pins.
The packages that carry the erasure-coding stack:

<!-- BEGIN c9:packages -->
| package | version | SHA256 of the .deb |
|---|---|---|
| libgf-complete1t64 | 1.0.2+2017.04.10.git.ea75cdf-9.1build1 | `29c8a721b396bc95e35a7af97db8cacc1dfafde6bb7b3e9004ed9ff8ba9d708b` |
| libjerasure2 | 2.0.0+2017.04.10.git.de1739cc84-2build4 | `4f88849723fb2f708deaef10cc0680fa4938881fcbf488a2c2e1a6e3cfc89560` |
| liberasurecode1 | 1.6.3-1 | `b3062d8f0a1799dae01c17c4dbbf26455cda928fa3102f7f0d6cf21ab4cf068a` |
| python3-pyeclib | 1.6.1-2build1 | `b4165707fbb8e2192e0aa4b4a2d0544777fe195e4af18a8043801132d0eeb7f5` |
| python3-swift | 2.35.0-0ubuntu1 | `4c0e623c8b5cbd8d19d7013ff39912d392d474e7b499058586269bacc75b6572` |
| python3.13-minimal | 3.13.3-1 | `4f7bc4c6c608a5d11b8b5591594bcb5b2a5db3fd6fe1a9ef7dd1ebfcbf9bc319` |
| libpython3.13-stdlib | 3.13.3-1 | `81f7be9d3bc203ed5a640cfd83408b442507eca7afb337569b496d2032ac7376` |
| libc6 | 2.41-6ubuntu1 | `cb9e6d59a6cbbccdd037ac28a4dd39d697a662ee1c970873d2017e2ed524220c` |

42 packages are unpacked in all (the rest: Python's and Swift's dependencies); every name, version and SHA256 is in `results/c9_distro_packages.csv`.
<!-- END c9:packages -->

Ubuntu's `libgf_complete.so.1` is built from the source tree this work started from: the `src/` and `include/`
directories of the package's `orig` tarball (jerasure.org `ea75cdf`) are byte-identical to the pinned
`upstream/gf-complete` (ceph/gf-complete `a6862d1`), and the package has no patches. Two properties of the
package build matter for reading the numbers below. It targets plain `rv64gc`. And its `debian/rules` appends
`-O1` to `CFLAGS`, which overrides the `-O3` of gf-complete's own `Makefile.am`; the changelog gives the reason
(Debian bug 1012935: keep the compiler from emitting SSE in code that is supposed to dispatch at run time).

**The one replaced file.** `liberasurecode/distro/build_dropin.sh` compiles this repository's `gf-complete/`
into `libgf_complete.so.1` with the file list and defines of `liberasurecode/build.sh`, for the distribution's
baseline: every object for `rv64gc`, only `src/rvv/*.c` for `rv64gcv`. Three variants are used: `-O3` (this
repository's flags; the main one), `-O1` plus the usual dpkg hardening flags (the optimisation level of the
package; an approximation of a package rebuild, not a reproduction of one), and the C7 library
`build/lec/rv-rvv-gcc` whose hooks assume Zba/Zbb/Zbs. Each sits alone in its own directory, and that
directory is given to the guest as `LD_LIBRARY_PATH`. `libJerasure.so.2`, `liberasurecode.so.1`, `pyeclib_c`,
Python and glibc remain the distribution's files; the run aborts unless the sysroot copies are bit-identical
to the contents of the verified `.deb` files:

<!-- BEGIN c9:files -->
| file | from | SHA256 |
|---|---|---|
| `usr/lib/riscv64-linux-gnu/libgf_complete.so.1.0.0` | libgf-complete1t64 1.0.2+2017.04.10.git.ea75cdf-9.1build1 | `263250265ebaf33636d2d578350fc487e05b97ae7a3b6cc4f91c6b06d1681713` |
| `usr/lib/riscv64-linux-gnu/libJerasure.so.2.0.0` | libjerasure2 2.0.0+2017.04.10.git.de1739cc84-2build4 | `91bdfb839e4c1c927af5ee3be2397d0e4e75432a278523faeadb1e2680240ad8` |
| `usr/lib/riscv64-linux-gnu/liberasurecode.so.1.6.3` | liberasurecode1 1.6.3-1 | `6ac5fee45841587cb7da8572c318cfa6c04f2e1dc9c66d1036eb2e14a07ccbc4` |
| `usr/lib/python3/dist-packages/pyeclib_c.abi3.so` | python3-pyeclib 1.6.1-2build1 | `1b9688c593bf724022ddf41fa5291a5e002800ed7f673635febf69c94e3c0aa1` |
| `usr/lib/python3/dist-packages/pyeclib/ec_iface.py` | python3-pyeclib 1.6.1-2build1 | `1945eced90296bfe81024fd102875a26aba0543c050e81ba7ce19848420ab8d6` |
| `usr/bin/python3.13` | python3.13-minimal 3.13.3-1 | `9df11e61818f4a341c09d499369c8aedf6291f9e1f18c0c62b98e584ff68ab2a` |
| `usr/lib/riscv64-linux-gnu/libc.so.6` | libc6 2.41-6ubuntu1 | `a258323b2a31d51b389c26a45e5ef2616bc0b2b27f239066f6e9a47607f3a76c` |
| `usr/lib/riscv64-linux-gnu/ld-linux-riscv64-lp64d.so.1` | libc6 2.41-6ubuntu1 | `bb2c0f84bad3d00cd79331ff5e5348c38216bbd60fe7727d60f4031788c1e672` |
| `usr/lib/python3/dist-packages/swift/proxy/controllers/obj.py` | python3-swift 2.35.0-0ubuntu1 | `6061ee00350b1270fb2313a267e43e3de34af1cfaab0e28e424029989fc9c489` |
| `usr/lib/python3/dist-packages/swift/obj/reconstructor.py` | python3-swift 2.35.0-0ubuntu1 | `e0304136616e2919c54e55f81fe128e47cb6fd9d00f06506102176b6e1bb8263` |
| `usr/lib/python3/dist-packages/swift/common/storage_policy.py` | python3-swift 2.35.0-0ubuntu1 | `5a563662dd22d75a07d182d1371de17cd43eff3e2434be395252d987a9d72a3d` |
| `build/distro/dropin-rv64gc/libgf_complete.so.1` | this repository, `dropin-rv64gc` | `b398fb9bc715149c32df6fdd6782dce6c2a2aeb0050213de784c8ab9c0e06068` |
| `build/distro/dropin-debO1/libgf_complete.so.1` | this repository, `dropin-debO1` | `bd3826fd6a5d6208d220ea84ec6bc225fcf0eb5bc88c941b3f5ed6637e048f7c` |
| `build/distro/dropin-zb/libgf_complete.so.1` | this repository, `dropin-zb` | `141f0d1ebb14684806efc0d8074ad0e83cd69791f0c8fb19fd181c57e3ebcb73` |
<!-- END c9:files -->

**ABI.** Exported dynamic symbols, SONAME, `DT_NEEDED` and glibc symbol versions of our library against
Ubuntu's (`run_distro_swift.sh abi` → `results/c9_distro_abi.csv`). Our library was linked against the glibc
2.39 cross sysroot and is loaded here by Ubuntu's glibc 2.41 loader.

<!-- BEGIN c9:abi -->
| our build | SONAME (ours / Ubuntu) | highest glibc symbol version (ours / Ubuntu) | exported symbols (ours / Ubuntu) | removed | added | symbols Ubuntu's libJerasure.so.2 imports / missing in ours | status |
|---|---|---|---|---|---|---|---|
| `dropin-rv64gc` | libgf_complete.so.1 / libgf_complete.so.1 | GLIBC_2.27 / GLIBC_2.27 | 106 / 87 | 0 | 19 | 4 / 0 | PASS |
| `dropin-debO1` | libgf_complete.so.1 / libgf_complete.so.1 | GLIBC_2.27 / GLIBC_2.27 | 106 / 87 | 0 | 19 | 4 / 0 | PASS |
| `dropin-zb` | libgf_complete.so.1 / libgf_complete.so.1 | GLIBC_2.27 / GLIBC_2.27 | 106 / 87 | 0 | 19 | 4 / 0 | PASS |

Added symbols: `gf_cpu_supports_riscv_rvv`, `gf_w16_rvv_kernels`, `gf_w32_rvv_kernels`, `gf_w8_rvv_kernels`, `gf_multiply_regions`, `gf_raid6_regions`, `gf_rvv_digit_tables`, `gf_rvv_one_destination`, `gf_rvv_raid6_regions`, `gf_rvv_region_xor`, `gf_rvv_split_region`, `gf_rvv_vlenb`, `gf_rvv_xor_regions`, `gf_w16_rvv_split_init`, `gf_w32_rvv_split_init`, `gf_w4_rvv_single_table_init`, `gf_w8_rvv_bytwo_b_init`, `gf_w8_rvv_split_init`, `gf_xor_regions`. Imported by Ubuntu's `libJerasure.so.2`: `gf_free`, `gf_init_easy`, `gf_init_hard`, `gf_scratch_size`.
<!-- END c9:abi -->

**The workload.** `liberasurecode/distro/pyeclib_dropin.py` runs inside Ubuntu's `python3.13` under
`qemu-riscv64` (QEMU 11.1.3, `-L <sysroot>`) and makes the three PyECLib calls Swift makes
(`ECDriver(k, m, ec_type)`, `encode`, `decode`, `reconstruct`) for `jerasure_rs_vand` 10+4, 4+2, 8+4 and
`jerasure_rs_cauchy` 10+4, 4+2, on deterministic pseudo-random objects (SHAKE-256 stream) of 1 MiB (Swift's
default segment size), 65,543 bytes, 4 KiB and 1 byte. PyECLib passes no word size, so liberasurecode 1.6.3
uses its defaults: w=16 for `jerasure_rs_vand` (the RVV split 4,16 kernel) and w=4 bit-matrix schedules for
`jerasure_rs_cauchy` (the RVV region XOR). For every case it hashes all k+m fragments (SHA-256, headers
included), then for every pattern of 1 and 2 missing fragments and about 48 patterns of each larger size up
to m (always including "the first m data fragments" and "all parities") it decodes from all survivors, decodes
from exactly k survivors, and reconstructs every missing fragment, comparing with the original byte for byte.

Which library is in the process is not inferred from the environment: the script reads `/proc/self/maps`
after the first encode, hashes the mapped files, and reads gf-complete's `gf_cpu_supports_riscv_rvv` flag out
of the loaded library with `ctypes`. The log also has the dynamic loader's own `LD_DEBUG=libs` lines for the
stock and the swapped case.

### Result: same bytes, same decodes, on every CPU

<!-- BEGIN c9:results -->
| situation | CPU | `libgf_complete.so.1` | mapped from | rest of the stack is Ubuntu's | gf-complete dispatch | SHA-256 over all fragments | equal to stock | cases / erasure patterns | decode / reconstruct failures | status |
|---|---|---|---|---|---|---|---|---|---|---|
| `ubuntu-nov` | no V | Ubuntu package | `<sysroot>/usr/lib/riscv64-linux-gnu/libgf_complete.so.1.0.0` | yes | no RVV code | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `ubuntu-v256` | V, VLEN 256 | Ubuntu package | `<sysroot>/usr/lib/riscv64-linux-gnu/libgf_complete.so.1.0.0` | yes | no RVV code | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvv-v128` | V, VLEN 128 | ours, `-O3` | `build/distro/dropin-rv64gc/libgf_complete.so.1` | yes | RVV, VLEN 128 | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvv-v256` | V, VLEN 256 | ours, `-O3` | `build/distro/dropin-rv64gc/libgf_complete.so.1` | yes | RVV, VLEN 256 | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvv-v512` | V, VLEN 512 | ours, `-O3` | `build/distro/dropin-rv64gc/libgf_complete.so.1` | yes | RVV, VLEN 512 | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvv-v1024` | V, VLEN 1024 | ours, `-O3` | `build/distro/dropin-rv64gc/libgf_complete.so.1` | yes | RVV, VLEN 1024 | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvv-nov` | no V | ours, `-O3` | `build/distro/dropin-rv64gc/libgf_complete.so.1` | yes | scalar | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvv-nov-nozb` | no V, no Zba/Zbb/Zbs | ours, `-O3` | `build/distro/dropin-rv64gc/libgf_complete.so.1` | yes | scalar | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvv-v256-disabled` | V, VLEN 256, `GF_COMPLETE_DISABLE_RVV=1` | ours, `-O3` | `build/distro/dropin-rv64gc/libgf_complete.so.1` | yes | scalar | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvvO1-v256` | V, VLEN 256 | ours, `-O1` (package level) | `build/distro/dropin-debO1/libgf_complete.so.1` | yes | RVV, VLEN 256 | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvvO1-nov` | no V | ours, `-O1` (package level) | `build/distro/dropin-debO1/libgf_complete.so.1` | yes | scalar | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |
| `rvvzb-v256` | V, VLEN 256 | ours, C7 build (Zb* hooks) | `build/distro/dropin-zb/libgf_complete.so.1` | yes | RVV, VLEN 256 | `a9f2bb355b6618dc…` | yes | 20 / 2580 | 0 / 0 | PASS |

12 situations, 1 distinct fragment digest (`a9f2bb355b6618dc6dd717980029ab5f795d5af7fb258c2d38068a50ab339c7d`); 2580 erasure patterns of up to 4 missing fragments per situation, 5591080 object bytes encoded per situation.
<!-- END c9:results -->

### Instruction counts through the whole PyECLib call

Dynamic instruction counts from QEMU's `insn` plugin. One measurement is three runs of the same script with
different repetition counts of `driver.encode(segment)` (or `driver.decode()` with the first four data
fragments missing) on a 1 MiB segment; the cost of one call is the difference between the largest and the
smallest run divided by the difference in repetitions, so interpreter start-up cancels. The figure is
instructions per data byte for the complete call as Swift issues it: Python, `pyeclib_c`, liberasurecode's
fragment headers and copies, jerasure and gf-complete together, not the kernel alone.

<!-- BEGIN c9:counts -->
| situation | CPU | library | RS-Vand 10+4 encode | RS-Vand 10+4 decode | RS-Vand 4+2 encode | RS-Vand 8+4 encode | Cauchy 10+4 encode | Cauchy 10+4 decode | fewer than Ubuntu: Vand 10+4 enc / dec, Cauchy enc | fewer than our own scalar path: Vand 10+4 enc |
|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|
| `ubuntu-nov` | no V | Ubuntu package | 24.5790 | 27.4618 | 8.0352 | 23.9595 | 10.5247 | 9.6134 | 1.00× / 1.00× / 1.00× | 0.75× |
| `ubuntu-v256` | V, VLEN 256 | Ubuntu package | 24.5790 | 27.4618 | 8.0364 | 23.9595 | 10.5235 | 9.6134 | 1.00× / 1.00× / 1.00× | 0.75× |
| `rvv-v128` | V, VLEN 128 | ours, `-O3` | 3.5705 | 4.2444 | 1.8173 | 3.5587 | 3.2087 | 3.6139 | 6.88× / 6.47× / 3.28× | 5.18× |
| `rvv-v256` | V, VLEN 256 | ours, `-O3` | 2.3172 | 2.8664 | 1.4501 | 2.3385 | 2.9017 | 3.3622 | 10.61× / 9.58× / 3.63× | 7.98× |
| `rvv-v512` | V, VLEN 512 | ours, `-O3` | 1.6883 | 2.1795 | 1.2684 | 1.7288 | 2.7466 | 3.2364 | 14.56× / 12.60× / 3.83× | 10.96× |
| `rvv-v1024` | V, VLEN 1024 | ours, `-O3` | 1.3742 | 1.8365 | 1.1764 | 1.4238 | 2.6698 | 3.1734 | 17.89× / 14.95× / 3.94× | 13.46× |
| `rvv-nov` | no V | ours, `-O3` | 18.5020 | 20.7091 | 6.3479 | 18.0522 | 10.3209 | 9.4456 | 1.33× / 1.33× / 1.02× | 1.00× |
| `rvv-nov-nozb` | no V, no Zba/Zbb/Zbs | ours, `-O3` | 18.5034 | 20.7091 | 6.3479 | 18.0531 | 10.3209 | 9.4456 | 1.33× / 1.33× / 1.02× | 1.00× |
| `rvv-v256-disabled` | V, VLEN 256, `GF_COMPLETE_DISABLE_RVV=1` | ours, `-O3` | 18.5048 | 20.7099 | 6.3469 | 18.0529 | 10.3217 | 9.4464 | 1.33× / 1.33× / 1.02× | 1.00× |
| `rvvO1-v256` | V, VLEN 256 | ours, `-O1` (package level) | 2.4891 | 3.0542 | 1.4997 | 2.5049 | 3.0707 | 3.5036 | 9.87× / 8.99× / 3.43× | 7.43× |
| `rvvO1-nov` | no V | ours, `-O1` (package level) | 24.5794 | 27.4602 | 8.0346 | 23.9601 | 10.8001 | 9.8371 | 1.00× / 1.00× / 0.97× | 0.75× |
| `rvvzb-v256` | V, VLEN 256 | ours, C7 build (Zb* hooks) | 2.2734 | 2.8200 | 1.4393 | 2.2974 | 2.9001 | 3.3622 | 10.81× / 9.74× / 3.63× | 8.14× |

72 measurements, each from runs with 1, 17 and 33 repetitions; 0 failed. Repeatability: the cost per call from the first half of the repetitions and from the second half differ by at most 0.00600 instructions per data byte (`halves_differ_insns_per_data_byte` in `results/c9_distro_counts.csv`).
<!-- END c9:counts -->

<!-- BEGIN c9:headline -->
* Stock Ubuntu stack, `jerasure_rs_vand` 10+4, one 1 MiB segment: **24.5790** instructions per data byte to encode, 27.4618 to decode with four data fragments missing.
* Same stack with only `libgf_complete.so.1` replaced, VLEN 128: **3.5705** to encode (6.88× fewer), 4.2444 to decode (6.47× fewer); fragments identical: yes.
* Same stack with only `libgf_complete.so.1` replaced, VLEN 256: **2.3172** to encode (10.61× fewer), 2.8664 to decode (9.58× fewer); fragments identical: yes.
* Same stack with only `libgf_complete.so.1` replaced, VLEN 512: **1.6883** to encode (14.56× fewer), 2.1795 to decode (12.60× fewer); fragments identical: yes.
* Same stack with only `libgf_complete.so.1` replaced, VLEN 1024: **1.3742** to encode (17.89× fewer), 1.8365 to decode (14.95× fewer); fragments identical: yes.
* Replaced library on a CPU without V: dispatch scalar, 18.5020 to encode, fragments identical: yes, status PASS.
* Replaced library with `GF_COMPLETE_DISABLE_RVV=1`: dispatch scalar, 18.5048 to encode, fragments identical: yes, status PASS.
* Replaced library compiled at the package's `-O1`: 2.4891 to encode at VLEN 256 (9.87× fewer than Ubuntu), 24.5794 on a CPU without V (Ubuntu's own library: 24.5790).
* 12 of 12 situations PASS.
<!-- END c9:headline -->

How to read the two ratio columns. "Fewer than Ubuntu" is what the title claims: the same binaries, one file
swapped. It contains two effects, the RVV kernels and the compiler flags (`-O3` here against the package's
`-O1`). "Fewer than our own scalar path" isolates the first: the same library file with RVV not selected. The
`rvvO1` rows isolate it the other way, by compiling our library at the package's `-O1`: on a CPU without V it
then costs what Ubuntu's library costs (compare `rvvO1-nov` with `ubuntu-nov`), and with V the kernels, which
are intrinsics and leave little to the optimiser, cost practically the same as at `-O3` (compare `rvvO1-v256` with
`rvv-v256`).

### Swift's own code on the same swap

`liberasurecode/distro/swift_ec_path.py` imports Ubuntu's `python3-swift` and drives the three places where
Swift handles fragments, with in-memory data and the calling sequence of their callers: the proxy's PUT
transform (`swift.proxy.controllers.obj.chunk_transformer`, fed 64 KiB client chunks as in
`ECObjectController._transfer_data`), the proxy's GET decode (`ECAppIter`, fed k fragment archives as
response-part iterators, decoding on eventlet green threads), and the reconstructor's rebuild
(`ObjectReconstructor.make_rebuilt_fragment_iter`). The policy object is a
`swift.common.storage_policy.ECStoragePolicy`, which builds its PyECLib driver the way a policy in
`swift.conf` does. Checked: the hash over all fragment archives; GETs from several sets of k nodes including
"the first m data nodes are down"; every node's archive rebuilt from k others, byte for byte.

<!-- BEGIN c9:swift -->
| situation | CPU | library | dispatch | Swift | SHA-256 over all fragment archives | equal to stock | GETs / failed | rebuilds / failed | PUT, RS-Vand 10+4 | GET, RS-Vand 10+4 | PUT, Cauchy 10+4 | GET, Cauchy 10+4 | fewer than Ubuntu: Vand PUT / GET | status |
|---|---|---|---|---|---|---|---|---|---:|---:|---:|---:|---|---|
| `ubuntu-nov` | no V | Ubuntu package | no RVV code | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 25.6416 | 29.1063 | 11.5699 | 11.2866 | 1.00× / 1.00× | PASS |
| `ubuntu-v256` | V, VLEN 256 | Ubuntu package | no RVV code | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 25.6523 | 29.1398 | 11.5828 | 11.2852 | 1.00× / 1.00× | PASS |
| `rvv-v128` | V, VLEN 128 | ours, `-O3` | RVV, VLEN 128 | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 4.6444 | 5.9114 | 4.2758 | 5.2834 | 5.52× / 4.92× | PASS |
| `rvv-v256` | V, VLEN 256 | ours, `-O3` | RVV, VLEN 256 | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 3.3693 | 4.5455 | 3.9687 | 5.0331 | 7.61× / 6.40× | PASS |
| `rvv-v512` | V, VLEN 512 | ours, `-O3` | RVV, VLEN 512 | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 2.7517 | 3.8515 | 3.8149 | 4.9065 | 9.32× / 7.56× | PASS |
| `rvv-v1024` | V, VLEN 1024 | ours, `-O3` | RVV, VLEN 1024 | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 2.4370 | 3.4917 | 3.7384 | 4.8437 | 10.52× / 8.34× | PASS |
| `rvv-nov` | no V | ours, `-O3` | scalar | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 19.5663 | 22.3763 | 11.3896 | 11.1175 | 1.31× / 1.30× | PASS |
| `rvv-nov-nozb` | no V, no Zba/Zbb/Zbs | ours, `-O3` | scalar | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 19.5663 | 22.3762 | 11.3892 | 11.1017 | 1.31× / 1.30× | PASS |
| `rvv-v256-disabled` | V, VLEN 256, `GF_COMPLETE_DISABLE_RVV=1` | ours, `-O3` | scalar | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 19.5718 | 22.3762 | 11.3895 | 11.1123 | 1.31× / 1.30× | PASS |
| `rvvO1-v256` | V, VLEN 256 | ours, `-O1` (package level) | RVV, VLEN 256 | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 3.5406 | 4.7313 | 4.1394 | 5.1718 | 7.24× / 6.15× | PASS |
| `rvvO1-nov` | no V | ours, `-O1` (package level) | scalar | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 25.6422 | 29.1160 | 11.8673 | 11.5097 | 1.00× / 1.00× | PASS |
| `rvvzb-v256` | V, VLEN 256 | ours, C7 build (Zb* hooks) | RVV, VLEN 256 | 2.35.0, from the package: yes | `09ded33b9942fef6…` | yes | 59 / 0 | 68 / 0 | 3.3363 | 4.4875 | 3.9689 | 5.0323 | 7.69× / 6.49× | PASS |

Object of 2621443 bytes for the checks (3 policies); the counts use an object of 4194304 bytes, in instructions per object byte for the whole PUT transform or GET decode. 48 count measurements, 0 failed; the two halves of the repetitions differ by at most 0.10059 instructions per byte.
<!-- END c9:swift -->

### PyECLib's own unit tests

`liberasurecode/distro/run_pyeclib_tests.sh` takes `test/test_pyeclib_api.py` and `test/test_pyeclib_c.py`
from the PyPI sdist of pyeclib 1.6.1 (only the `test/` directory is extracted, so `import pyeclib` resolves
to the Ubuntu package) and runs them, unmodified, in Ubuntu's Python against Ubuntu's PyECLib, liberasurecode
and jerasure. The test module imports `distutils.version`, which Python 3.13 no longer ships; it is provided
by Ubuntu's `python3-setuptools` (`fetch_sysroot.sh --with-tests`). The tests draw their data from the global
`random` generator without seeding it. Each situation is therefore run twice: once exactly as upstream, and
once with the runner seeding that generator before the tests are loaded, so that the three situations see the
same inputs. The throughput figures the tests print are meaningless under QEMU and are not recorded.

<!-- BEGIN c9:tests -->
| situation | CPU | library | dispatch | `random` seed | test module | ran | passed | failures | errors | skipped | result |
|---|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| `ubuntu-v256` | V, VLEN 256 | Ubuntu package | no RVV code | unseeded (as upstream) | `test.test_pyeclib_api` | 31 | 27 | 0 | 0 | 4 | OK |
| `ubuntu-v256` | V, VLEN 256 | Ubuntu package | no RVV code | unseeded (as upstream) | `test.test_pyeclib_c` | 4 | 2 | 0 | 0 | 2 | OK |
| `rvv-v256` | V, VLEN 256 | ours, `-O3` | RVV, VLEN 256 | unseeded (as upstream) | `test.test_pyeclib_api` | 31 | 27 | 0 | 0 | 4 | OK |
| `rvv-v256` | V, VLEN 256 | ours, `-O3` | RVV, VLEN 256 | unseeded (as upstream) | `test.test_pyeclib_c` | 4 | 2 | 0 | 0 | 2 | OK |
| `rvv-nov` | no V | ours, `-O3` | scalar | unseeded (as upstream) | `test.test_pyeclib_api` | 31 | 27 | 0 | 0 | 4 | OK |
| `rvv-nov` | no V | ours, `-O3` | scalar | unseeded (as upstream) | `test.test_pyeclib_c` | 4 | 2 | 0 | 0 | 2 | OK |
| `ubuntu-v256` | V, VLEN 256 | Ubuntu package | no RVV code | 7 | `test.test_pyeclib_api` | 31 | 27 | 0 | 0 | 4 | OK |
| `ubuntu-v256` | V, VLEN 256 | Ubuntu package | no RVV code | 7 | `test.test_pyeclib_c` | 4 | 2 | 0 | 0 | 2 | OK |
| `rvv-v256` | V, VLEN 256 | ours, `-O3` | RVV, VLEN 256 | 7 | `test.test_pyeclib_api` | 31 | 27 | 0 | 0 | 4 | OK |
| `rvv-v256` | V, VLEN 256 | ours, `-O3` | RVV, VLEN 256 | 7 | `test.test_pyeclib_c` | 4 | 2 | 0 | 0 | 2 | OK |
| `rvv-nov` | no V | ours, `-O3` | scalar | 7 | `test.test_pyeclib_api` | 31 | 27 | 0 | 0 | 4 | OK |
| `rvv-nov` | no V | ours, `-O3` | scalar | 7 | `test.test_pyeclib_c` | 4 | 2 | 0 | 0 | 2 | OK |

Totals over the 12 module runs: 210 tests run, 174 passed, 0 failures, 0 errors, 36 skipped. PyECLib imported from the Ubuntu package in every run: yes.
<!-- END c9:tests -->

The skipped tests are the same in every run: backends for which Ubuntu ships no library (`isa_l_*`, `shss`,
`libphazr`).

One earlier, unseeded execution of these tests (kept as `results/logs/c9_pyeclib_tests_first_run.log`; it was
made while the replaced library file was being relinked, so its own record of the mapped library is
incomplete) ended with an error in `test_pyeclib_c.test_codes` for our library on the CPU without V:
`pyeclib_c_decode invalid range`. `pyeclib_c` raises that message in exactly one situation, a requested byte
range that ends beyond the object, and the test asks for one whenever its inclusive `randint(begin, len)`
draws `len`. The `rangeprobe` lines at the top of `results/logs/c9_pyeclib_tests.log` show the unmodified
Ubuntu stack raising the same error for such a range, and both libraries decoding the range that ends at the
last byte. It is a property of the test's random input, not of gf-complete; it is reported here because it
happened.

### What this proves, and what it does not

Proved, under qemu-user:

* The library built from this repository is a drop-in replacement for the `libgf_complete.so.1` of a shipping
  distribution: nothing else was rebuilt, relinked or reconfigured, and the distribution's loader, jerasure,
  liberasurecode, PyECLib and Swift code accept it.
* Fragments are bit-identical to those of the stock library for every policy and size tried, at every VLEN,
  on a CPU without V, and with `GF_COMPLETE_DISABLE_RVV` set; decode and reconstruct succeed for every erasure
  pattern tried, up to m missing fragments.
* The same file runs on a CPU without V and without Zba/Zbb/Zbs (no illegal instruction; scalar dispatch), so
  it meets the distribution's `rv64gc` baseline.
* On a CPU with V the whole PyECLib call executes several times fewer instructions; the table gives the factor
  per VLEN.

Not proved:

* **Time.** These are instruction counts under an emulator, not seconds. A vector instruction is not one
  cycle, and table-lookup kernels are bounded by memory and `vrgather` latency on real cores. No RISC-V
  hardware was available; `docs/hardware-run-guide.md` has the procedure.
* **A Swift cluster.** No proxy server, object server, ring or disk was involved. The Swift section calls
  functions of the installed package with in-memory data; it does not exercise the WSGI pipeline, the object
  server's fragment storage, or the network.
* **Swift's unit tests** were not run: `python3-swift` does not ship them, and the tests in Swift's source
  distribution pick `liberasurecode_rs_vand` as their EC type whenever PyECLib offers it (it does here), which
  does not call gf-complete.
* **An Ubuntu package.** The replaced file is a hand-compiled shared object, not a rebuilt
  `libgf-complete1t64` `.deb`; the `rvvO1` rows approximate the package's flags and are not a `dpkg-buildpackage`
  run. Only the `plucky` release pocket was used.

Scope notes that affect how much this matters to Swift users:

* The example policy in Swift's documentation and `swift.conf-sample` is 10+4 with 1 MiB segments, but with
  `ec_type = liberasurecode_rs_vand`, liberasurecode's built-in backend, which does not use gf-complete. The
  kernels here are reached only by policies that set `ec_type = jerasure_rs_vand` or `jerasure_rs_cauchy`.
* PyECLib 1.6.1, the version Ubuntu ships, emits `FutureWarning: Jerasure support is deprecated and may be
  removed in a future release` when either type is selected. The warning is visible in the logs of every run.
* The sysroot directory is shared with another experiment of this project (NumPy packages of the same
  release were unpacked into it by a different script). The run does not rely on its being minimal: the files
  of the stack are compared with the package contents before every run, and the mapped libraries are hashed
  inside the process.

### Reproduce

```bash
liberasurecode/distro/fetch_sysroot.sh --with-swift --verify-index   # download, verify, unpack
liberasurecode/distro/build_dropin.sh                                # the one replaced file, three variants
liberasurecode/distro/run_distro_swift.sh                            # results/c9_distro_{swift,counts,abi,packages}.csv
liberasurecode/distro/run_swift_layer.sh                             # results/c9_swift_layer{,_counts}.csv
liberasurecode/distro/run_pyeclib_tests.sh                           # results/c9_pyeclib_tests.csv
liberasurecode/distro/gen_c9_tables.py                               # the tables above
```

Logs: `results/logs/c9_distro_swift.log` (integrity, ABI, `LD_DEBUG` excerpt, every per-situation output, raw
counts), `results/logs/c9_swift_layer.log`, `results/logs/c9_pyeclib_tests.log`.

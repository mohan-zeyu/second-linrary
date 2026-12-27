# Results

Every number in the documents comes from a file here. `docs/gen_tables.py` writes the tables and
checks the numbers in the text. The programs below write to `build/results/`. With `--update` they
also copy a file here, but only if it is complete and nothing failed, and they note in
[environment.txt](environment.txt) which commit and which compilers and emulator made it. Each
program has a `--help`.

`build` is a variant of `scripts/build.sh`: architecture, kernels, compiler. `vlen` is the length of
a vector register in bits, `cpu` the same or `nov`, a processor without the V extension.

## Correctness

| File | What it shows | Made by |
|:---|:---|:---|
| `region_kernels.csv` | every region method of gf-complete against a multiplication bit by bit | `tests/run.py region-kernels` |
| `region_kernels_exhaustive.csv` | the default methods for w = 16 and 32 with 65,536 multipliers | `tests/run.py region-kernels-exhaustive` |
| `region_functions.csv` | gf-complete's functions for many regions, with random arguments | `tests/run.py region-functions` |
| `kernel_choice.csv` | which function gf-complete chooses for each method | `tests/run.py kernel-choice` |
| `gf_unit.csv` | gf-complete's own unit test, for every method | `tests/run.py gf-unit` |
| `jerasure_upstream.csv` | jerasure against upstream's jerasure on scalar code, with random arguments | `tests/run.py jerasure-upstream` |
| `jerasure_examples.csv` | jerasure's example programs: the same output as with scalar code | `tests/run.py jerasure-examples` |
| `encoder_decoder.csv` | files that are encoded, damaged and restored with jerasure's programs | `tests/run.py encoder-decoder` |
| `mixed_versions.csv` | upstream's libJerasure with this libgf_complete | `tests/run.py mixed-versions` |
| `isal_oracle.csv` | products, encoding and decoding against Intel ISA-L | `tests/run.py isal-oracle` |
| `isal_instruction_classes.csv` | that ISA-L used vector instructions in that comparison | `bench/counts.py isal-classes` |
| `liberasurecode_oracle.csv` | GF(2^16) against the arithmetic that is built into liberasurecode | `tests/run.py liberasurecode-oracle` |
| `robustness.csv` | undefined behaviour, no memory, no V, a draft of V, any function as the first call | `tests/run.py robustness` |
| `threads.csv` | four threads whose first calls coincide, with this jerasure and with upstream's | `tests/run.py threads` |
| `mistakes.csv` | mistakes planted in copies of the sources, one at a time, and the check that noticed each | `tests/mistakes.py` |

## Builds

| File | What it shows | Made by |
|:---|:---|:---|
| `autotools.csv` | the build of upstream in seven configurations: kernels with V, tests | `scripts/check_autotools.sh` |
| `ceph_build.csv` | Ceph's CMake files with the patch and without: where V is used, whether programs run | `ceph/check_build.py` |

## OpenStack Swift

| File | What it shows | Made by |
|:---|:---|:---|
| `swift_liberasurecode_suite.csv` | liberasurecode's own tests | `liberasurecode/check_stack.py suite` |
| `swift_interoperability.csv` | Swift's policies: the same fragments everywhere, lost ones rebuilt | `… check_stack.py interoperability` |
| `swift_cross_builds.csv` | one build or architecture reads what another one has written | `… check_stack.py cross-builds` |
| `swift_abi.csv` | both libraries have the interface of upstream's | `… check_stack.py abi` |
| `swift_instructions.csv` | instructions per byte of an object | `… check_stack.py instructions` |
| `swift_environment_size.txt` | why the size of the environment changes these counts a little | by hand |
| `ubuntu_packages.csv` | the packages of Ubuntu 25.04 that were used | `liberasurecode/ubuntu/check_packages.py packages` |
| `ubuntu_abi.csv` | this libgf_complete has the interface of Ubuntu's | `… check_packages.py abi` |
| `ubuntu_liberasurecode.csv`, `ubuntu_instructions.csv` | encode, decode and rebuild through Ubuntu's PyECLib | `… check_packages.py pyeclib` |
| `ubuntu_swift_layer.csv`, `ubuntu_swift_layer_instructions.csv` | the code of Swift for PUT, GET and rebuilding | `… check_packages.py swift` |
| `ubuntu_pyeclib_tests.csv` | PyECLib's own tests | `… check_packages.py tests` |
| `ubuntu_pyeclib_byte_range.txt` | why these tests can fail, with every libgf_complete | by hand |

## Speed

| File | What it shows | Made by |
|:---|:---|:---|
| `cycles.csv` | estimated cycles of whole calls on four RISC-V cores, by version of the code | `bench/cycles.py` |
| `instructions_regions.csv` | instructions per byte of every region kernel | `bench/counts.py regions` |
| `instructions_jerasure.csv` | instructions per byte of encoding and decoding | `bench/counts.py jerasure` |
| `instructions_regions_other_isa.csv`, `instructions_jerasure_other_isa.csv` | the same on x86-64 and AArch64 | `bench/counts.py architectures` |
| `instructions_upstream.csv` | calls without the RVV kernels, on three architectures: these libraries and upstream's | `bench/counts.py upstream` |
| `instruction_classes.csv` | loads, stores, look-ups and other instructions of the kernels | `bench/counts.py classes` |
| `isal_compare.csv` | Reed-Solomon encoding: ISA-L's RVV assembly and this gf-complete | `bench/counts.py isal` |
| `native_x86.csv` | time on an x86-64 machine: SSE kernels and scalar code | `bench/native_x86.py` |

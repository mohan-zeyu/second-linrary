# RISC-V Vector acceleration of two foundation libraries

This folder is the complete submission. It holds two independent codebases, each a RISC-V Vector (RVV 1.0)
backend for a library that mainstream frameworks depend on, and one demo video that presents both.

| | Library 1: [`pocketfft-rvv/`](pocketfft-rvv) | Library 2: [`gf-complete-rvv/`](gf-complete-rvv) |
|---|---|---|
| Component | pocketfft, the header-only C++ FFT | gf-complete (Galois-field arithmetic) with jerasure (erasure codes) |
| Frameworks that call it, unchanged | NumPy (`numpy.fft`), PyTorch on CPU (`torch.fft`), ITK | Ceph (`jerasure`, `shec`, `lrc`, `clay` plugins), OpenStack Swift (liberasurecode) |
| State on RISC-V before | every single 1-D transform ran scalar code | no RISC-V code at all: a byte-at-a-time table loop |
| What was added | every pass of a 1-D transform: complex radix 2/3/4/5/7/8/11 and generic, real radix 2/3/4/5 and generic, Bluestein's multiplications; twiddle generation, buffer copies, half-complex pack/unpack | region multiply in GF(2^4), GF(2^8), GF(2^16), GF(2^32), jerasure's RAID-6 multiply-by-2, region XOR |
| Technique | segment loads split real and imaginary parts; butterflies vectorised across lanes; no gathers | `vrgather.vv` split tables on 16-entry nibble tables; segment loads for the wide fields |
| Fewer instructions at VLEN 128 / 256 / 512 | kernel, double c2c, n = 65,536: **2.4x / 4.8x / 9.6x**; lengths with other factors at VLEN 256: 44,100 **4.3x**, 7^4 4.1x, 11^3 5.0x, 13 17 19 13.0x, prime 4099 3.9x (clang 19.1) | GF(2^8) multiply-XOR: **16x / 32x / 64x**; Ceph's default Reed-Solomon 7+3 encode: **14x / 25x / 41x** |
| Against x86 and ARM builds of the same library | about 3.9x fewer instructions than the x86-64 AVX2 build at VLEN 256 (their 1-D path is scalar too) | Reed-Solomon 7+3 encode: 1.54 (VLEN 128) and 0.87 (VLEN 256) instructions per data byte, against 2.24 for x86 SSSE3 and 1.66 for ARM NEON |
| Correctness | max relative error 1.5e-16 (double) against NumPy 2.5.3 and 1.3e-15 against FFTW 3.3.11; 1,080 cases per configuration | bit-exact: more than 1.3e11 bytes compared with zero mismatches, including Intel ISA-L and its own RVV assembly |
| Start reading at | [`pocketfft-rvv/README.md`](pocketfft-rvv/README.md) | [`gf-complete-rvv/README.md`](gf-complete-rvv/README.md) |

Both backends follow the same rules: vector-length agnostic (one binary for every VLEN; 128, 256, 512 and 1024
tested for both), selected at run time so that the same binary also runs on a CPU without the vector extension,
no API or ABI change, and results checked against mainstream libraries.

### What changed in the second round (2026-11-28)

| | pocketfft-rvv | gf-complete-rvv |
|---|---|---|
| Code | RVV kernels for the passes that were still scalar (complex radix 7, 11, generic; real generic; Bluestein); a build mode in which an `rv64gc` binary carries the kernels and selects them at run time; batched (2-D) calls routed through the kernels. Before, the RVV binary crashed on a CPU without V, lengths with a factor 7, 11 or more gained little or nothing, and in a build with V everywhere batches bypassed the kernels. | unchanged (a test-harness fix and a build-script fix only) |
| New evidence | 15,136 transforms against NumPy over 86 lengths, both build modes, VLEN 128 to 1024, a CPU without V, and runs with inaccessible pages around every heap block; Ubuntu 25.04's riscv64 NumPy with only its FFT module rebuilt on the header: NumPy's own 156 FFT tests pass, whole `numpy.fft` calls need 2.4x fewer instructions at VLEN 256 (geometric mean of 19 calls; `docs/numpy-distro.md`) | comparison with ISA-L's RVV assembly (performance report T11); Ubuntu 25.04's riscv64 PyECLib / liberasurecode / libJerasure with only `libgf_complete.so.1` replaced (`docs/sections/c9-distro-swift.md`) |
| CI | `.github/workflows/ci.yml` in each codebase: correctness under QEMU on every push, with distribution packages only | same |
| Documents | `docs/performance-report.md` section 11, `docs/correctness-report.md` section 4.6, `docs/design.md` sections 2.2 and 2.10 | performance report T11, correctness report C9, technical report sections 5.8 and 6.5; four stale statements corrected |

The demo video was made before the second round. What it says is still true, but it does not mention the items
above, and it describes the pocketfft backend as covering radix 2, 3, 4, 5 and 8 only.

## Read this first: what the numbers are

**No RISC-V hardware was available.** Every RISC-V performance number in this submission is a dynamic
instruction count under QEMU 11.1.3 user mode. Such counts are exact and repeatable, and they show the
optimisation trend, but they are not times. Each codebase contains a step-by-step procedure for measuring on a
board (`docs/hardware-run-guide.md` in both). The only wall-clock evidence is on the x86 build host: there, the
SSSE3 twin of the gf-complete kernel is about 12 times faster in time for 7.5 times fewer instructions (shared
VM, +/- 25 %).

The two codebases were measured with different compilers, so their numbers should not be compared with each
other: pocketfft-rvv with clang 23 and GCC 15.3 in the first round and clang 19.1 and GCC 14.2 in the second
(clang 19 reproduces the clang 23 kernel counts of the unchanged code to 0.1 %), gf-complete-rvv with clang 18
and GCC 14.

## Contents

```
README.md                 this file
demo.mp4                  demo video for the judges: 1920x1080, 6 min 39 s, English narration with captions
pocketfft-rvv/            Library 1 (commit @FFT_COMMIT@)
gf-complete-rvv/          Library 2 (commit @EC_COMMIT@)
```

### Required items and where they are

| Required item | pocketfft-rvv | gf-complete-rvv |
|---|---|---|
| Source code | `pocketfft_hdronly.h` (upstream + dispatch hooks), `pocketfft_rvv.h`, `pocketfft_rvv_real.h`; single-file header and patch in `dist/` | `gf-complete/src/rvv/` plus the hook sites, `jerasure/`; patches against the pinned upstream commits in `dist/` (gf-complete, jerasure, Ceph) |
| Design document | `docs/design.md` | `docs/design.md`; the consolidated report `docs/technical-report/main.pdf` (41 pages, 42 figures) |
| Functional correctness report | `docs/correctness-report.md` | `docs/correctness-report.md`, `docs/sections/c7-correctness.md` |
| Performance report | `docs/performance-report.md` | `docs/performance-report.md` |
| Framework integration | `docs/integration.md` (NumPy, PyTorch, ITK) | `docs/integration.md`, `docs/sections/c7-integration.md` (Ceph, OpenStack Swift); Ceph CMake patch in `ceph/` |
| Hardware procedure | `docs/hardware-run-guide.md` | `docs/hardware-run-guide.md` |
| Raw measurements | `results/` | `results/` |
| Tests and benchmarks | `tests/`, `bench/`, `scripts/` | `tests/`, `bench/`, `plugins/`, `scripts/`, `liberasurecode/` |

### Demo video

`demo.mp4` covers both libraries: the starting point, what was added, a live run of each library under QEMU,
results, verification and integration, and what is not shown. The terminal scenes show commands that were
actually executed, with their real output and only the waiting time cut. The charts are filled from the result
files of the two codebases. The narration is synthesized speech, not a human recording. Script, subtitles and
the complete video sources are in `gf-complete-rvv/demo-video/` (`script.md`, `demo.srt`, `make_video.sh`).

## Reproducing

Each codebase is self-contained and has its own instructions; the common requirements are an x86-64 Linux host
(Ubuntu 24.04 was used), RISC-V cross compilers, and QEMU user mode built with TCG plugins.

**gf-complete-rvv** (clang 18, GCC 14, QEMU 11.1.3; paths in `scripts/env.sh`):

```bash
cd gf-complete-rvv
```

```bash
scripts/fetch_upstream.sh
```

```bash
scripts/run_all.sh
```

`fetch_upstream.sh` downloads the pinned upstream sources used as oracles (ISA-L, liberasurecode and others);
`run_all.sh` rebuilds everything and regenerates every result file, in about 1.5 to 2.5 hours on four cores.
A single check takes seconds:

```bash
scripts/build.sh rv-rvv-gcc && /opt/qemu/bin/qemu-riscv64 -cpu rv64,v=true,vlen=256 build/rv-rvv-gcc/bin/gf_region_check 8 quick
```

The quick tier that CI runs needs only Ubuntu 24.04 packages
(`gcc-14-riscv64-linux-gnu libc6-dev-riscv64-cross clang-18 lld-18 qemu-user`) and a few minutes:

```bash
QEMU_PREFIX=/usr scripts/build.sh rv-rvv-gcc rv-rvv-clang rv-scalar-gcc rv-rvv-gcc-dbg && QEMU_PREFIX=/usr scripts/ci_check.sh
```

**pocketfft-rvv** (Ubuntu 24.04 packages `g++-14-riscv64-linux-gnu clang-19 qemu-user python3-numpy`; its
first-round scripts expect clang 23 and GCC 15.3, see its README):

```bash
cd pocketfft-rvv
```

```bash
python3 scripts/check_numpy.py --quick
```

That builds the test program in both build modes with both compilers and compares 2,240 transforms with NumPy,
at VLEN 128 to 1024 and on a CPU without V. By hand, one `rv64gc` binary on both kinds of CPU:

```bash
clang++-19 --target=riscv64-linux-gnu -O3 -std=c++17 -static -march=rv64gc -I. tests/fftdump.cpp -o fftdump
```

```bash
qemu-riscv64 -cpu rv64,v=true,vlen=256 ./fftdump c2c double 44100 1 /tmp/x && python3 tests/compare_numpy.py c2c double 44100 1 /tmp/x
```

```bash
qemu-riscv64 -cpu rv64,v=false ./fftdump c2c double 44100 1 /tmp/y && python3 tests/compare_numpy.py c2c double 44100 1 /tmp/y
```

## Versions and licences

| | pocketfft-rvv | gf-complete-rvv |
|---|---|---|
| Upstream base | pocketfft `cpp` branch at `4d865cb` | ceph/gf-complete at `a6862d1`, ceph/jerasure at `de1739c` |
| Also pinned | NumPy 2.5.3 and FFTW 3.3.11 as oracles | Ceph main at `08f4d0f`, liberasurecode at `8005b07`, Intel ISA-L at `ab01645` |
| Licence | BSD-3-Clause, as upstream | BSD-3-Clause, as upstream |

Paths inside the documents such as `/home/user/fft-rvv` or `/home/user/second-linrary` are the directories the
work was done in; they correspond to `pocketfft-rvv/` and `gf-complete-rvv/` here.

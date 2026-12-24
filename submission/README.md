# RISC-V Vector acceleration of two foundation libraries

This folder holds two independent codebases. Each makes a library that mainstream frameworks depend on fast on RISC-V processors with vectors (RVV 1.0). One demo video presents both.

| | Library 1: [`pocketfft-rvv/`](pocketfft-rvv) | Library 2: [`gf-complete-rvv/`](gf-complete-rvv) |
|---|---|---|
| Component | pocketfft, a C++ FFT in one header | gf-complete (Galois-field arithmetic) and jerasure (erasure codes) |
| Frameworks that call it, unchanged | NumPy, SciPy up to 1.17, PyTorch on CPUs without MKL (an installed one through an extension, without building it), ITK | Ceph (`jerasure`, `shec`, `clay` plugins), OpenStack Swift (through liberasurecode) |
| State on RISC-V before | scalar code; only ITK's newest copy can use vectors, if the whole program is compiled for them | scalar code, one table look-up per byte |
| Now | an engine that transforms lines in lock step, long lines as matrices, and single lines with separate arrays for real and imaginary parts; real, cosine and sine transforms; all lengths | kernels that calculate up to four coding regions in one pass over the data; XOR schedules and RAID-6 in one pass |
| Estimated speed against scalar code, four cores | in the mean 1.5 to 2.1 times faster for the calls of `numpy.fft`, 2.8 to 4.8 times for `torch.fft`, 1.9 to 3 times for `scipy.fft` | encoding 4 to 15 times faster with Ceph's Reed-Solomon codes and chunks of 4 KiB or more, 2.5 to 8 times for RAID-6, 1.7 to 5.7 times with Cauchy codes, 1.9 to 3.2 times in Swift's 16-bit field |
| Correctness | 126,576 checks against NumPy, FFTW and upstream's code, none failed; relative rms errors of at most 9.7e-16 for `double` and 3.4e-7 for `float`; the FFT tests of NumPy and PyTorch pass, those of SciPy except two that allow less than rounding errors | bit-exact: 9.2e10 bytes compared with an independent oracle and Intel ISA-L, and 6.1 million comparisons with upstream's jerasure and a bit-serial reference, without a difference |
| Start reading at | [`pocketfft-rvv/README.md`](pocketfft-rvv/README.md) | [`gf-complete-rvv/README.md`](gf-complete-rvv/README.md) |

Both follow the same rules: any vector length with one binary (128 to 1024 bits tested); vectors are chosen at run time, so the same binary runs on processors without them; no change of the interface; other
architectures keep their code; results are checked against mainstream libraries.

## Read this first: what the numbers are

**No RISC-V hardware was available.** Speeds are estimates: a QEMU plugin charges every executed vector instruction the cost that was measured for it on four real cores, and simulates the caches. The first two rounds counted instructions instead,
which hides what an instruction costs and how often data moves through memory; both libraries looked finished by that measure and were not. The reports state what the estimates leave out. Each codebase has a procedure for a board
(`docs/hardware-run-guide.md`), for pocketfft one command. That one compares with the second round only in a clone with git history, not in this folder.

## The three rounds

| | pocketfft-rvv | gf-complete-rvv |
|---|---|---|
| 1 (November 2026) | vector code for single lines with factors 2, 3, 4, 5, 8 | kernels for GF(2^4) to GF(2^32), XOR; choice at run time |
| 2 (November 2026) | all other factors; choice at run time; tests with Ubuntu's NumPy | comparison with ISA-L; tests with Ubuntu's Swift packages; CI |
| 3 (December 2026) | a new engine, designed for the calls that NumPy, PyTorch and SciPy make: `docs/design.md`, section 2 | jerasure uses one pass over the memory; two races of upstream that gave wrong parity fixed: `docs/round3.md` |

The demo video and the LaTeX report (`gf-complete-rvv/docs/technical-report/main.pdf`) describe the second round. Where they differ from the Markdown documents, those are right.

## Contents

```
README.md                 this file
demo.mp4                  demo video of the second round: 1920x1080, 8 min 17 s, English narration with captions
pocketfft-rvv/            Library 1 (commit @FFT_COMMIT@)
gf-complete-rvv/          Library 2 (commit @EC_COMMIT@)
```

| Required item | pocketfft-rvv | gf-complete-rvv |
|---|---|---|
| Source code | `pocketfft_rvv.h`, `pocketfft_hdronly.h`; both in one file, and as a patch, in `dist/` | `gf-complete/src/rvv/`, `jerasure/src/`; patches against the versions that Ceph uses in `dist/` |
| Design document | `docs/design.md` | `docs/design.md` |
| Functional correctness report | `docs/correctness-report.md` | `docs/correctness-report.md` |
| Performance report | `docs/performance-report.md` | `docs/performance-report.md` |
| Framework integration | `docs/integration.md`, `docs/numpy-distro.md` | `docs/integration.md`, `docs/sections/`; Ceph's build in `ceph/` |
| Hardware procedure | `docs/hardware-run-guide.md` | `docs/hardware-run-guide.md` |
| Raw measurements | `results/` | `results/` |
| Tests and benchmarks | `tests/`, `scripts/`, `bench/`, `plugins/` | `tests/`, `scripts/`, `bench/`, `plugins/`, `liberasurecode/` |

## Reproducing

Each README has the commands of its CI, which need packages of Ubuntu 24.04 and a few minutes. This folder has no git history, so run `gf-complete-rvv/scripts/fetch_upstream.sh` first: it downloads the pinned sources of upstream's jerasure, with which
one test compares.

Complete results take hours and need clones of the two repositories with their history, because the second round is built from it for comparison, and QEMU 11 with plugins. `scripts/run_all.sh` then makes the results of gf-complete-rvv, except `mistakes.csv`
and those with Ubuntu's packages (`scripts/run_all.sh c9`). For pocketfft-rvv each report names its commands.

## Versions and licences

| | pocketfft-rvv | gf-complete-rvv |
|---|---|---|
| Upstream base | pocketfft `cpp` branch at `4d865cb` | ceph/gf-complete at `a6862d1`, ceph/jerasure at `de1739c` |
| References | NumPy 2.5.3, FFTW 3.3.10 | Ceph main at `08f4d0f`, liberasurecode at `8005b07`, Intel ISA-L at `ab01645` |
| Licence | BSD-3-Clause, as upstream | BSD-3-Clause, as upstream |

Paths in the documents such as `/home/user/second-linrary` are the directories in which the work was done.

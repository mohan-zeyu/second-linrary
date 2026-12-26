# Two basic libraries, fast on RISC-V processors with vectors

This folder holds the entry for the competition: two libraries that do the arithmetic below large
open-source projects, each with new code for the RISC-V Vector extension (RVV 1.0).

| | [`pocketfft-rvv/`](pocketfft-rvv) | [`gf-complete-rvv/`](gf-complete-rvv) |
|:---|:---|:---|
| library | pocketfft, fast Fourier transforms | gf-complete and jerasure, erasure codes |
| projects that call it | NumPy, SciPy up to 1.17, PyTorch, ITK | Ceph, OpenStack Swift |
| commit | @FFT_COMMIT@ | @EC_COMMIT@ |
| start here | [README](pocketfft-rvv/README.md) | [README](gf-complete-rvv/README.md) |

`demo.mp4` shows both.

## What was asked for, and where it is

The names are the same in both directories.

| requirement | where it is met |
|:---|:---|
| two or more basic libraries | the two directories |
| source code | `pocketfft_rvv.h`, `pocketfft_rvv/`; `gf-complete/`, `jerasure/`. As patches for upstream in `dist/` |
| design document | `docs/design.md` |
| correct results, compared with mainstream libraries, error of at most 1e-5 | `docs/correctness-report.md`. The FFT agrees with NumPy and FFTW to rounding, far below this limit. Erasure codes are exact: every byte is the same as from upstream and Intel ISA-L |
| performance before and after, also against x86 and ARM | `docs/performance-report.md` |
| QEMU for correctness and trends, hardware for final numbers | everything here was made with QEMU, because no RISC-V board was available. `docs/hardware-run-guide.md` has the one command for a board |
| interfaces to two or more mainstream frameworks | `docs/integration.md`; for Swift also `docs/openstack-swift.md`. The frameworks call the libraries without a change in their own code |
| the whole work in one report | `docs/technical-report/main.pdf` |

**All speeds are estimates.** They add up what each vector instruction costs on four real cores.
Section 1 of both performance reports says how far to trust them.

## How to check it

In each of the two directories, on an x86-64 computer with Ubuntu 24.04 and a network:

```bash
make check
```

The READMEs name the packages that this needs, and say how to build and use the libraries.

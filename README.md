# gf-complete and jerasure for RISC-V vectors

[gf-complete](gf-complete) and [jerasure](jerasure) calculate the erasure codes with which Ceph and
OpenStack Swift protect data against lost disks. Upstream has vector code for x86 and ARM; this
repository adds it for RISC-V, with intrinsics of the vector extension RVV 1.0. One library serves
all RISC-V processors, with vector registers of 128 bits or more and without vectors.

Programs that use the libraries need no change. They get the same bytes as from upstream's, except
where upstream's are wrong. This holds on x86 and ARM, too. There gf-complete keeps upstream's
vector code, but jerasure's encoders and decoders are new code on every processor.
[docs/integration.md](docs/integration.md) says in section 1 what is different.

## Speed

How many times as fast as scalar code, estimated for four cores:

<!-- gen:speed -->
| operation | X60 | C920v2 | X100 | P870 |
| :--- | ---: | ---: | ---: | ---: |
| Ceph, `reed_sol_van` 7+3, chunks of 4 KiB: encode | 12.9 | 12.5 | 12.5 | 7.8 |
| the same: decode, three data chunks lost | 12.0 | 11.5 | 11.5 | 6.7 |
| the same: decode, one data chunk lost | 4.0 | 3.0 | 3.7 | 1.4 |
| Ceph, `reed_sol_r6_op` 4+2, chunks of 4 KiB: encode | 7.0 | 5.1 | 5.8 | 2.4 |
| Ceph, `cauchy_good` 7+3, chunks of 16 KiB: encode | 4.8 | 3.7 | 4.4 | 1.7 |
| Swift, `jerasure_rs_vand` 10+4, segments of 1 MiB: encode | 3.4 | 3.5 | 3.3 | 2.0 |
<!-- /gen -->

7+3 stands for seven data chunks and three coding chunks. SpacemiT X60 and X100 have vector
registers of 256 bits, XuanTie C920v2 and SiFive P870 of 128 bits; the X60 works in order.

**These numbers are estimates**: no RISC-V board was available. They add up the published cost of
each vector instruction. The time of waiting for main memory is not in them, so for data beyond the
caches the real gain is smaller. The [performance report](docs/performance-report.md) says how far
to trust them and what is not faster, and the [hardware guide](docs/hardware-run-guide.md) how to
measure on a board.

## Build and install

The kernels need GCC 14 or clang 18; an older compiler builds the libraries without them. On a
RISC-V machine with `gcc-14`, `make`, `autoconf`, `automake` and `libtool`:

```bash
(cd gf-complete && ./autogen.sh && ./configure CC=gcc-14 && make && sudo make install)
(cd jerasure && autoreconf --force --install -I m4 && ./configure CC=gcc-14 && make &&
 sudo make install)
sudo ldconfig
```

On another computer, with the cross compiler of Ubuntu 24.04 (`gcc-14-riscv64-linux-gnu` and
`libc6-dev-riscv64-cross`):

```bash
P=$PWD/build/install
CROSS="--host=riscv64-linux-gnu CC=riscv64-linux-gnu-gcc-14 --prefix=$P"
(cd gf-complete && ./autogen.sh && ./configure $CROSS && make && make install)
(cd jerasure && autoreconf --force --install -I m4 &&
 ./configure $CROSS CPPFLAGS=-I$P/include LDFLAGS=-L$P/lib && make && make install)
```

`configure` reports `checking for RVV 1.0 intrinsics ... yes` if the kernels are built.

## Use

* **Ceph** compiles both libraries into its plugin and needs a small [patch](ceph):
  [docs/integration.md](docs/integration.md).
* **OpenStack Swift** needs only the two shared libraries:
  [docs/openstack-swift.md](docs/openstack-swift.md).
* **Other programs** that use jerasure or gf-complete gain without a change.
  [docs/integration.md](docs/integration.md) lists all switches and what callers can do themselves.

The library uses vectors if Linux allows them for the process. `GF_COMPLETE_DISABLE_RVV=1` in the
environment switches them off.

## Check

The checks run in an emulator, on an x86-64 computer with Ubuntu 24.04:

```bash
sudo apt-get install make gcc autoconf automake libtool cmake ninja-build patch qemu-user \
  gcc-14-riscv64-linux-gnu libc6-dev-riscv64-cross clang-18 lld-18 \
  gcc-14-aarch64-linux-gnu libc6-dev-arm64-cross
make check
```

`make check` compares with upstream's library and with a multiplication bit by bit, for several
vector lengths and without vectors. It takes minutes. `make check-riscv64` is the part for RISC-V,
and `make` alone lists the other targets. The [correctness report](docs/correctness-report.md) says
what is checked and what is not.

## What is where

| | |
|:---|:---|
| [`gf-complete/`](gf-complete), [`jerasure/`](jerasure) | the two libraries; the kernels are in `gf-complete/src/rvv/` |
| [`dist/`](dist) | the changes as patches for the versions that Ceph uses |
| [`ceph/`](ceph), [`liberasurecode/`](liberasurecode) | the patch for Ceph's build; Swift's libraries, to check with them |
| [`tests/`](tests), [`bench/`](bench), [`plugins/`](plugins) | checks; estimates and measurements; the cost model |
| [`scripts/`](scripts) | builds and tools |
| [`results/`](results) | every measured number; the tables in the documents are made from them |
| [`submission/`](submission) | puts both libraries into one directory, with a README made from the one here |
| [`docs/design.md`](docs/design.md) | how the kernels work and why |
| [`docs/performance-report.md`](docs/performance-report.md) | how fast they are, and how far to trust the estimates |
| [`docs/correctness-report.md`](docs/correctness-report.md) | what was checked and how; defects of upstream that are fixed |
| [`docs/integration.md`](docs/integration.md) | how to use the libraries in Ceph and other projects; all switches |
| [`docs/openstack-swift.md`](docs/openstack-swift.md) | the way from Swift to the kernels, and what Swift gains |
| [`docs/hardware-run-guide.md`](docs/hardware-run-guide.md) | how to measure on a board |
| [`docs/technical-report/main.pdf`](docs/technical-report/main.pdf) | the whole work in one report, with figures |
| [`demo-video/demo.mp4`](demo-video/demo.mp4) | a film of six minutes about both libraries; `demo-video/` makes it |
| [`docs/development/`](docs/development) | notes of the makers |

[CHANGELOG.md](CHANGELOG.md) has the versions, [CONTRIBUTING.md](CONTRIBUTING.md) the rules for
changes.

## Status and limits

* The code is complete and checked in emulators. It has not run on a RISC-V processor, and it has
  not been offered to the upstream projects.
* By the estimate, a product of 16 bytes is slower than with scalar code on all four cores, by up to
  1.7 times, and the XOR of one region is slower on one of them. w = 32 gains little.
* There are no RISC-V kernels for w = 64 and 128, for the ALTMAP layouts and for single
  multiplications.
* The kernels work with registers of 512 bits and more, but nobody knows whether they are fast
  there.

## Licence

BSD-3-Clause, like upstream: [LICENSE](LICENSE), and `COPYING` in each library.
[THIRD_PARTY.md](THIRD_PARTY.md) lists what comes from other projects.

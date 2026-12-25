# OpenStack Swift

Swift's policies of the types `jerasure_rs_vand` and `jerasure_rs_cauchy` calculate their fragments
with jerasure. With this gf-complete and jerasure, that takes an estimated 1.5 to 5.7 times fewer
cycles on RISC-V cores with vectors. Swift, PyECLib and liberasurecode stay as they are, and the
fragments on the disks stay the same, byte for byte. Policies of other types do not gain.

## 1. The way of a call

```
Swift: proxy server and object reconstructor
  PyECLib                 ECDriver.encode, decode, reconstruct
    liberasurecode.so.1   opens the next library with dlopen()
      libJerasure.so.2
        libgf_complete.so.1   the kernels
```

| `ec_type` of the policy | word size | functions of jerasure | kernels |
|:---|:---|:---|:---|
| `jerasure_rs_vand` | w = 16 | `jerasure_matrix_encode`, `jerasure_matrix_decode`, `jerasure_matrix_dotprod` | products for words of 16 bits |
| `jerasure_rs_cauchy` | w = 4 | `jerasure_bitmatrix_encode`, `jerasure_bitmatrix_decode`, `jerasure_bitmatrix_dotprod` | XOR of several regions |

liberasurecode chooses these word sizes, and PyECLib has no parameter for them. A program that calls
liberasurecode directly can set w = 8. That takes less than half of the cycles for 10+4, ten data
fragments and four coding fragments. An existing policy has to keep its word size, because the
fragments do not record it.

Swift's sample configuration shows a policy with `ec_type = liberasurecode_rs_vand`. That is
liberasurecode's own code. It does not use gf-complete and does not gain.

## 2. What to replace

Two shared libraries: `libgf_complete.so.1` and `libJerasure.so.2`. In Debian and Ubuntu they belong
to the packages `libgf-complete1t64` and `libjerasure2`. [README.md](../README.md) says how to build
them. The sonames are the same and no symbol is missing, so nothing else has to be compiled again.
Then restart Swift's services, because running processes keep the old libraries.

To try the libraries without installing them, set `LD_LIBRARY_PATH` to their directory in the
environment of the service. `GF_COMPLETE_DISABLE_RVV=1` in the same place switches the kernels off,
so both runs of a comparison use the same files.

An older `libJerasure.so.2` works with this `libgf_complete.so.1`, but a part of the gain is lost.
Writing reaches about four fifths of the speed with `jerasure_rs_vand` and about a third with
`jerasure_rs_cauchy`. On the X60, that is 2.5 and 2.0 times as fast as scalar code instead of 3.2
and 5.7 times. The other way round, this jerasure on an older gf-complete, is not possible.

## 3. What Swift gains

The work of jerasure for one segment, estimated for four cores: how many times as fast as scalar
code, and in brackets the cycles per byte of data.

<!-- gen:swift-speed -->
| policy 10+4, segments of 1 MiB | X60 | C920v2 | X100 | P870 |
| :--- | ---: | ---: | ---: | ---: |
| `jerasure_rs_vand`: write a segment | 3.2 (3.34) | 3.1 (2.09) | 3.0 (1.84) | 1.9 (1.94) |
| `jerasure_rs_vand`: read with two data fragments lost | 2.8 (1.56) | 2.9 (0.92) | 2.4 (0.95) | 1.7 (0.87) |
| `jerasure_rs_vand`: rebuild one fragment | 4.5 (0.15) | 3.3 (0.13) | 4.1 (0.09) | 1.5 (0.16) |
| `jerasure_rs_cauchy`: write a segment | 5.7 (1.27) | 4.4 (1.07) | 5.4 (0.81) | 2.0 (1.37) |
| `jerasure_rs_cauchy`: read with two data fragments lost | 5.6 (0.63) | 4.3 (0.53) | 5.3 (0.40) | 2.0 (0.67) |
<!-- /gen -->

PyECLib, liberasurecode and Swift add work of their own to every call: copies, headers, checksums,
Python. The second table contains all of this. It counts instructions per byte with the packages of
Ubuntu 25.04, where only `libgf_complete.so.1` was replaced. The first columns are calls of PyECLib,
the last two are Swift's own functions for writing and reading an object. Reading means decoding
with four data fragments missing.

<!-- gen:swift-ubuntu -->
| `libgf_complete.so.1` | PyECLib `jerasure_rs_vand`: encode | decode | `jerasure_rs_cauchy`: encode | Swift `jerasure_rs_vand`: write | read |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Ubuntu's | 24.6 | 27.5 | 10.5 | 25.7 | 29.1 |
| this one, processor without vectors | 18.5 | 20.7 | 10.3 | 19.6 | 22.4 |
| this one, 128 bits | 3.6 | 4.2 | 3.2 | 4.6 | 5.9 |
| this one, 256 bits | 2.3 | 2.9 | 2.9 | 3.4 | 4.5 |
| this one, 512 bits | 1.7 | 2.2 | 2.7 | 2.8 | 3.9 |
<!-- /gen -->

Instructions compare work, not time. Ubuntu compiles gf-complete with `-O1`, so this library needs
fewer instructions even without vectors.

## 4. How it was checked

**From source.** `liberasurecode/build.sh` compiles the chain of shared libraries for riscv64 and
x86-64, with liberasurecode's sources unchanged (commit `8005b07`).

* liberasurecode's own tests pass, with one thread and with several.
* Ten policies with jerasure encode objects of 1 byte to 1 MiB. For each policy, sets of up to m
  fragments are lost: all sets of one or two, and a selection of the larger ones. The object is
  decoded, and every lost fragment is rebuilt.
* All 17 combinations of build and processor write the same fragments. Among them are upstream's
  libraries, x86-64 with and without SSE, and vectors of 128 to 1,024 bits.
* Clusters with different machines work: what one build has written, another one reads and repairs.
  This was tried in both directions between RISC-V with vectors and upstream's scalar code, and
  between RISC-V and x86-64.

**Ubuntu's packages.** The riscv64 packages of Ubuntu 25.04 run in QEMU as they are: Python 3.13,
PyECLib 1.6.1, liberasurecode 1.6.3, libJerasure and Swift 2.35.0. Only `libgf_complete.so.1` comes
from this repository.

* The fragments are the same as with Ubuntu's own library, with vectors of 128 to 1,024 bits,
  without vectors, and with the kernels switched off.
* The process itself shows that it has loaded the right file: the scripts read `/proc/self/maps` and
  compare checksums.
* PyECLib's own tests pass. They choose byte ranges at random, and once in a while a range ends one
  byte behind the object. Then a test fails, also with Ubuntu's library
  (`results/ubuntu_pyeclib_byte_range.txt`).
* Swift's functions for writing, reading and rebuilding (`chunk_transformer`, `ECAppIter` and the
  reconstructor's `make_rebuilt_fragment_iter`) give the same fragments and objects.

## 5. Limits

* No Swift server was started. The checks call Swift's functions with data in memory, without rings,
  disks and network.
* Swift's unit tests did not run. Ubuntu's package does not contain them, and they prefer
  `liberasurecode_rs_vand`, which does not use gf-complete.
* With Ubuntu's packages, only gf-complete was replaced. A new `.deb` package was not built.
* PyECLib 1.6.1 warns that its support for jerasure is deprecated and may be removed.
* There are no times from a RISC-V machine. [hardware-run-guide.md](hardware-run-guide.md) has a
  small program that measures PyECLib on a board.

## 6. How to repeat the checks

```bash
make upstream       # downloads the sources of liberasurecode and of the other references
make check-swift    # everything from source, half an hour on four cores
make check-ubuntu   # downloads Ubuntu's packages, and compares each file with a checksum
```

The last two also count instructions. That needs QEMU with plugins
([plugins/README.md](../plugins/README.md)).

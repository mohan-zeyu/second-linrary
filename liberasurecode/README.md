# Checks for OpenStack Swift

Swift stores objects with erasure codes through PyECLib and liberasurecode. The backends
`jerasure_rs_vand` and `jerasure_rs_cauchy` of liberasurecode load these libraries:

```
Swift -> PyECLib -> liberasurecode.so.1 -> dlopen("libJerasure.so.2") -> libgf_complete.so.1
```

There are two groups of checks. The first one builds liberasurecode, unchanged, with both libraries
of this repository. The second one takes Ubuntu's riscv64 packages, Python and Swift among them, and
replaces nothing but `libgf_complete.so.1`.

| File | Purpose |
|:---|:---|
| `build.sh`, `build.mk` | build liberasurecode with a variant of these libraries, in `build/liberasurecode/<variant>` |
| `lec_interop.c` | encodes, loses fragments, decodes and rebuilds, with the public interface that PyECLib uses |
| `check_stack.py` | runs liberasurecode's tests and `lec_interop` with all builds and processors |
| `abi.py` | compares the interfaces of two shared libraries, for both groups |
| `ubuntu/fetch_sysroot.sh` | downloads and unpacks the packages that `ubuntu/packages.csv` lists |
| `ubuntu/check_packages.py` | runs PyECLib and Swift's own code from the packages, with this libgf_complete and with Ubuntu's |
| `ubuntu/guest_pyeclib.py`, `ubuntu/guest_swift.py` | the parts that run in Ubuntu's Python, in QEMU |

```bash
make upstream       # once: the sources of liberasurecode
make check-swift    # the first group
make check-ubuntu   # the second group; downloads 15 MB of packages
```

`make check-swift UPDATE=1` writes the results to `results/swift_*.csv`, `make check-ubuntu UPDATE=1`
to `results/ubuntu_*.csv`.

If you run the programs by hand:

* Give variables to the program in the emulator with `qemu-riscv64 -E NAME=value`. `LD_LIBRARY_PATH`
  in the environment of the host would also change what the emulator itself loads.
* `GF_COMPLETE_DISABLE_RVV` switches the RVV kernels off if it is set at all, also with the value 0.
* Upstream's test programs link liberasurecode's own codes statically, and so does `build.mk`.

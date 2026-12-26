# Integration

This document is for projects that use gf-complete or jerasure, and for distributions. A program
gets the vector kernels when both libraries are replaced. Its code stays as it is.

## 1. What to replace, and what a caller gets

```
Ceph, Swift and others  ->  jerasure (libJerasure.so.2)  ->  gf-complete (libgf_complete.so.1)
```

The kernels are in gf-complete, and jerasure calls them for several regions at once. Take both
libraries from this repository ([README.md](../README.md) says how to build them), or apply the
patches in [dist/](../dist) to the versions that Ceph uses: gf-complete `a6862d1` and jerasure
`de1739c`. One binary serves all processors; it decides at run time ([design.md](design.md), section
7).

**Existing calls work unchanged and give the same bytes**, on every architecture, except where
upstream's are wrong ([correctness-report.md](correctness-report.md), section 7). The sonames and
the format of the coded data stay. So upstream's libraries and these can read each other's data.

**What is different, also on x86 and ARM:**

* jerasure's encoders, decoders and schedules are largely new code. They use upstream's SSE and NEON
  kernels in gf-complete. Most calls need about as many instructions as in upstream's library, and
  `jerasure_schedule_decode_lazy` 0.45 to 0.96 times as many
  ([performance-report.md](performance-report.md), section 5).
* The decoders with an XOR schedule return -1 if the lost devices cannot be restored. Upstream's
  return 0 and wrong data.
* `jerasure_matrix_decode` and `jerasure_bitmatrix_decode` accept `NULL` for an erased device that
  nobody needs (section 6).
* gf-complete has new public functions for several regions ([design.md](design.md), section 3).
* Other defects are fixed, too. One of them changes a parity: that of RAID-6 after
  `galois_change_technique`.

## 2. Ceph

**What gains.** The plugins `jerasure`, `shec` and `clay` do their work with these functions:

| technique, plugin | functions of jerasure | kernels |
|:---|:---|:---|
| `reed_sol_van` (by default 7+3, w = 8) | `jerasure_matrix_encode`, `jerasure_matrix_decode` | products in one pass |
| `reed_sol_r6_op` | `reed_sol_r6_encode`, `jerasure_matrix_decode` | RAID-6, products |
| `cauchy_orig`, `cauchy_good`, `liberation`, `blaum_roth`, `liber8tion` | `jerasure_schedule_encode`, `jerasure_schedule_decode_lazy` | XOR of several regions |
| `shec` | `jerasure_matrix_encode`, `jerasure_matrix_dotprod`, `galois_region_xor` | products, XOR |
| `clay` | those of the `jerasure` plugin, in many small calls | the same |
| updates of a part of a stripe | `galois_region_xor`, `galois_w08_region_multiply` | one region |

New pools use ISA-L by default, which has kernels of its own. But the plugin of a pool cannot be
changed, so jerasure stays in use for every pool that was created with it.

**The patch.** Ceph compiles both libraries into its plugin. So they come as submodules, and Ceph's
list of files has to know the new ones. The
[patch](../ceph/0001-erasure-code-jerasure-build-gf-complete-RVV-on-riscv64.patch) is for Ceph's
main branch at `08f4d0f` and changes only `src/erasure-code/jerasure/CMakeLists.txt`:

1. It adds `gf_regions.c` to the sources, on every architecture.
2. On riscv64 it tests whether the compiler has the intrinsics for the kernels. If so, it adds the
   files of `src/rvv/` and compiles them with V.
3. It stops compiling the rest of gf-complete with V, so the plugin runs on processors without
   vectors.

Both submodules have to move to these versions together. The plugin's own code does not change.

**How it was checked.** `ceph/check_build.py` builds this repository for riscv64 with this part of
Ceph's own CMake code, and links test programs with the result. With the patch, only the five kernel
files contain vector instructions. The programs work on processors with and without vectors, also
with link-time optimization. With clang 17, which lacks some of the intrinsics, the same build gives
scalar code. Without the patch, 9 of 11 files contain vector instructions, and the programs stop
with an illegal instruction on a processor without V. A complete Ceph was not built.

## 3. OpenStack Swift

Swift reaches jerasure through PyECLib and liberasurecode. Replacing the two shared libraries is
enough. [openstack-swift.md](openstack-swift.md) says which policies gain and how this was checked.

## 4. Other users

Every program that links jerasure gains without a change, such as the game-streaming client
`chiaki`. The Quantcast File System has a copy of jerasure, which would have to be replaced.

A program that uses gf-complete directly gets the kernels for one region through `multiply_region`.
For several regions it can call the functions that jerasure uses; `gf_complete.h` describes them.

## 5. Old and new libraries together

An older `libJerasure.so.2` works with this `libgf_complete.so.1`, but it only uses the kernels for
one region. [openstack-swift.md](openstack-swift.md), section 2, says how much of the speed remains.

`libJerasure.so.2.1.0` needs `libgf_complete.so.1.1.0` or later, and jerasure's `configure` tests
for that. The soname does not tell the two apart, nor does the version in `configure.ac`, which is
upstream's. So a package of jerasure has to depend on a package that has this gf-complete, or
programs stop because a symbol is missing.

## 6. What callers can do themselves

* **Ask only for what is needed.** `jerasure_matrix_decode` calculates every device in the list of
  erasures. Ceph, liberasurecode and chiaki list all absent devices, also those that nobody wants.
  To read one lost block, there are two ways out:
  * Pass `NULL` for the devices that are not needed. This works from `libJerasure.so.2.1.0` on.
    Older libraries crash, and they have the same soname, `libJerasure.so.2`.
  * Pass a smaller m. If c is the highest coding device that is read, take m = c + 1 and leave the
    devices behind it out of the list. This works with every version.
* **Take w = 8** if there is a choice. It is enough for 256 devices. By the estimates, w = 16 takes
  about twice the cycles and w = 32 more than four times the cycles
  ([performance-report.md](performance-report.md), section 2).
* **Make matrices once.** `reed_sol_vandermonde_coding_matrix` and the Cauchy functions are slow.
* **Keep schedules.** `jerasure_schedule_decode_lazy` makes a new one in every call. For m = 2,
  `jerasure_generate_schedule_cache` and `jerasure_schedule_decode_cache` avoid that.
* **Threads.** Any number of threads may use jerasure with its default fields, from the first call
  on. But the four functions that change a field, which `galois.h` names, must not run together with
  other calls. Some other methods of gf-complete keep the tables of the last multiplier in the field. Then
  two threads must not use it at the same time; section 8 of gf-complete's manual lists these
  methods.

## 7. Switches

| switch | where | effect |
|:---|:---|:---|
| `GF_COMPLETE_DISABLE_RVV` | environment | scalar code from the same library, for comparisons or if a processor makes mistakes. Any value switches the kernels off, also `0` |
| `--disable-rvv` | `configure` of gf-complete | a library without the kernels |
| `--enable-debug-cpu` | `configure` of gf-complete | prints `#gf_cpu_supports_riscv_rvv` and the vector length if the kernels are used |
| `--enable-debug-func` | `configure` of gf-complete | prints the functions that a field uses |
| `RISCV_RVV` | macro, for builds without `configure` | makes gf-complete use the kernels; the files in `src/rvv/` also need `-march=rv64gcv -fno-lto` |
| `GF_REGION_NOSIMD` | region type in `gf_init_hard` | scalar code for this field |

Upstream's switches for x86 and ARM stay, such as `GF_COMPLETE_DISABLE_SSSE3` in the environment and
`--disable-sse` for `configure`. They have no influence on the RVV kernels.

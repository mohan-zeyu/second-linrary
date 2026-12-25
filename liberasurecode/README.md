# liberasurecode / OpenStack Swift integration (C7)

OpenStack Swift erasure-codes objects through pyeclib → **liberasurecode**, whose `jerasure_rs_vand` and
`jerasure_rs_cauchy` backends `dlopen("libJerasure.so.2")`, which links `libgf_complete.so.1`. This
directory builds that exact shared-library chain for riscv64 (and x86 controls) from our `gf-complete/` and
`jerasure/`, plus the pinned upstream liberasurecode (unmodified), and checks it end to end.

| File | Purpose |
|---|---|
| `build.sh` | builds `build/lec/<variant>/{lib,bin}`: `libgf_complete.so.1`, `libJerasure.so.2`, `liberasurecode.so.1` (+ builtin backend libs), upstream test programs, `lec_interop` |
| `lec_interop.c` | pyeclib-style public-API driver: `check` (fragment hash + every erasure pattern up to m), `write`/`read` (cross-build fragment interop), `enc`/`dec` (instruction counts; wall-clock MB/s on hardware) |
| `abi_check.sh` | SONAME / DT_NEEDED / exported-symbol comparison against the pristine upstream build → `results/swift_abi.csv` |
| `gen_c7_tables.py` | fills the tables in `docs/sections/c7-{correctness,integration}.md` from `results/c7_*.csv` (`--check`) |
| `../tests/run_c7_liberasurecode.sh` | the full matrix → `results/c7_{suite,interop,xbuild,counts}.csv`, `results/c7_summary.txt` |

Quick start (container with `scripts/env.sh` toolchains; `scripts/fetch_upstream.sh` run once):

```bash
liberasurecode/build.sh rv-rvv-gcc up-rv-scalar-gcc
. scripts/env.sh; L=build/lec/rv-rvv-gcc
$Q_RV -L /usr/riscv64-linux-gnu -E LD_LIBRARY_PATH=$PWD/$L/lib -cpu $(rv_cpu 256) \
      $L/bin/lec_interop check jerasure_rs_vand 10 4 16 1048579 7       # RESULT ...,0,0 = all patterns OK
tests/run_c7_liberasurecode.sh                                         # full matrix (~26 min on 4 cores)
liberasurecode/abi_check.sh && liberasurecode/gen_c7_tables.py
```

Gotchas found on the way:

* `GF_COMPLETE_DISABLE_RVV` is presence-based: `=0` also disables RVV. Leave it unset for RVV runs.
* Pass guest environment variables with `qemu-riscv64 -E VAR=...`. A host `LD_LIBRARY_PATH` would also
  steer the x86 QEMU binary's own loader.
* GCC 14 rejects zlib's gz* file-I/O sources (implicit `close`/`write`). liberasurecode needs only `crc32`,
  so those files are not built.
* The builtin-code unit tests link their library statically upstream (`-static-libtool-libs`); so do we.

# QEMU plugins

`rvvcost` estimates what an RVV program costs on four real cores. An instruction count cannot tell
`vle8.v` from `vlseg4e8.v`, nor a loop that reads its data once from one that reads it four times.
This plugin charges every executed vector instruction the reciprocal throughput that
[rvv-bench](https://camel-cdr.github.io/rvv-bench-results/) measured for it, and simulates the data
caches. The numbers are for comparing two versions of a program; they do not predict time.

| File | Purpose |
|---|---|
| `rvvcost.c` | the plugin; its options and its output are described at the top |
| `rvvcost.py` | runs a program under it, from the command line or from another Python program |
| `costs/*.tsv` | cycles of each instruction by element width and LMUL, for each core |
| `make_costs.py` | makes these tables from saved pages of rvv-bench |
| `build.sh` | builds all plugins of this directory |

```bash
plugins/build.sh
plugins/rvvcost.py --syms 10 x60 ./program
```

QEMU has to be configured with `--enable-plugins`; tested with 11.1.3. If it is not in `PATH`, set
`QEMU_PREFIX` to its installation.

## Two repositories, the same files

The files above, this one and `.clang-format` are the same in the repositories pocketfft-rvv and
gf-complete-rvv. `SHA256SUMS` lists them. `sha256sum --check SHA256SUMS`, a part of `make check`, finds
a file that was changed in only one place. To change one, write `SHA256SUMS` anew and copy all files
that it lists to the other repository:

```bash
cd plugins && sha256sum $(cut -c67- SHA256SUMS) > new && mv new SHA256SUMS
```

gf-complete-rvv also has `instruction_classes.c`, which counts the executed instructions of a
program, for RISC-V by class.

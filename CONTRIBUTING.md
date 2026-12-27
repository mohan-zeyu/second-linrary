# Contributing

## Tools

[README.md](README.md#check) names the packages for `make check`. Programs are looked for in `PATH`.
For an emulator elsewhere, set `QEMU_PREFIX` to its installation, for example
`QEMU_PREFIX=/opt/qemu make check`. The counts and estimates in `results/` come from QEMU 11.1.3,
which has to be configured with `--enable-plugins`. `make lint` needs clang-format 18, shellcheck and
ruff 0.16.9.

## Build and test

`make` lists the commands. These are the most important ones:

```bash
make check            # what the CI runs, in minutes
make lint             # the style of all files of this project
make check-mistakes   # do the checks notice mistakes in the code? in minutes
make check-all        # the complete matrix, in hours; needs `make upstream` once
```

One check, one build or one failed run is faster:

```bash
scripts/build.sh rv-rvv-gcc                             # one variant, in build/rv-rvv-gcc
tests/run.py --list                                     # the names of the checks
tests/run.py --quick region-kernels --builds rv-rvv-gcc
tests/run.py --quick --build region-kernels --only 'rv-rvv-gcc [vlen=128]'   # builds what it needs
```

A check that fails prints the command which repeats the failed run, and keeps its output in
`build/logs/`. A program that is missing, does not start or compares nothing is a failure too.

## A change

* `gf-complete/` and `jerasure/` keep the style of upstream, so that the patches stay small. The
  files that this project has added are formatted by `make format`; so are the test programs, the
  benchmarks and the scripts.
* The coded data must stay the same, bit by bit. `tests/run.py region-kernels jerasure-upstream
  isal-oracle` compares with a multiplication bit by bit, with upstream's code and with ISA-L; the
  last one needs `make upstream` once.
* A new function or a new path through a kernel needs a test that reaches it. Show that the test
  works: add a mistake in the new code to `tests/mistakes.toml` and run `tests/mistakes.py` with its
  name. If this program says that the list does not fit the code any more, change the list, too.
* If a change is made for speed, show it with `bench/cycles.py`, for small regions as well.
* Say in [CHANGELOG.md](CHANGELOG.md) what a user of the libraries will notice.

## Results, tables and patches

The numbers in `results/` come from programs. `results/README.md` names the program for each file,
and `--update` (or `UPDATE=1` with `make`) puts a new one there. Then:

```bash
make tables   # the tables in docs/, from results/; `make check` compares them
```

`dist/` has the changes to both libraries as patches by topic, for their maintainers. They have to
give exactly the files in `gf-complete/` and `jerasure/`; `make upstream dist` checks that. After a
change in `jerasure/`, for example:

1. `scripts/make_patches.sh --open jerasure` makes a clone, `build/patches/jerasure`, with a commit
   for each patch and the change staged.
2. Commit it there: with `git commit --fixup=<commit>` if it belongs to one of the patches,
   otherwise as a new one, with a message that upstream can read.
3. `scripts/make_patches.sh --save jerasure` writes `dist/jerasure/`. Commit that together with the
   change.

The files that `plugins/SHA256SUMS` lists are the same in pocketfft-rvv; `plugins/README.md` says
how to change them.

# Technical report (LaTeX)

`main.pdf` is the consolidated technical report of the gf-complete / jerasure RISC-V Vector backend: design,
kernels, verification (C1-C8, C1x, Ceph emulation, autotools), performance (QEMU instruction counts, cross-ISA,
native x86 timing, the Swift path), Ceph and Swift integration, and the hardware procedure. It draws on every
document in `docs/`, on `PLAN.md` and on every result file in `results/`.

**It is the record of the second round** (commit `dcfccda`): the generators read `results/` as of that commit. What changed
afterwards is in the Markdown documents, first of all [`../round3.md`](../round3.md).

Build from this directory:

```bash
python3 tools/make_figures.py      # results/*.csv -> figures/*.pdf (matplotlib; PREVIEW=<dir> also writes PNGs)
python3 tools/make_tables.py       # results/*.csv -> tables/*.tex
latexmk -xelatex main.tex          # needs TeX Live with XeLaTeX, TeX Gyre Pagella, Inter, Inconsolata
```

Layout: `main.tex` + `style.tex`; `sections/` (text); `diagrams/` (TikZ, drawn from the code and documents);
`figures/` (generated plots); `tables/` (generated tables); `tools/` (generators; `data.py` is the CSV access layer).
All data are read with `git show` (the "before" bars of the GCC scheduling-pragma figures from commit a845e81), so the generators
need the git history.

It replaces the earlier, shorter report and unfinished draft that lived in `docs/report/` (removed; still in the git
history, e.g. at commit 413f69b).

# Technical report

[main.pdf](main.pdf) explains the RISC-V Vector kernels for gf-complete and the jerasure that uses
them: what erasure coding in Ceph and OpenStack Swift needs, how the libraries work, how they were
checked, how fast they are by estimate, how to use them, and what is not known. It is for readers
who know programming, but neither erasure codes nor RISC-V vectors in depth.

## Build

`make` in this directory writes `tables/`, `figures/` and `main.pdf`. It needs XeLaTeX, latexmk,
four fonts, and Python 3.12 with matplotlib and fontTools (tried with versions 3.11 and 4.69). The
packages of Ubuntu 24.04:

```bash
sudo apt-get install latexmk texlive-xetex texlive-latex-extra texlive-pictures fonts-inter \
  fonts-inconsolata fonts-texgyre fonts-texgyre-math python3-matplotlib python3-fonttools
```

## Where the numbers come from

No measured number is typed into the text. After new measurements, build the report, look at its
pages, and commit all that has changed.

* `tools/make_tables.py` reads `results/`, `plugins/` and the source of the libraries. It writes the
  tables and `tables/numbers.tex`, which has a macro for every number in the text. It also checks
  what the text says in words, such as "on all four cores", and stops if the results do not support
  it.
* `make check` fails if `tables/` is out of date, if no text uses a macro, or if the text names a
  file that does not exist. It needs nothing but Python.
* `tools/make_figures.py` draws the plots. The diagrams are TikZ code in `diagrams/`.
* `tools/results.py` alone knows the names and columns of the result files.

`style.tex` and `tools/style.py` have the fonts and colours. The report of pocketfft-rvv looks the
same.

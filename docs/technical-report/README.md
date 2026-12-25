# Technical report

`main.pdf` is the technical report of gf-complete-rvv: what erasure coding in Ceph and OpenStack Swift
needs, how the vector kernels and the new jerasure work, how they were checked, how fast they are by
estimate, and how to use them. It is written for readers who do not know the project.

To build it from the results in this repository, in this directory:

```bash
python3 tools/make_tables.py     # the numbers and tables in tables/
python3 tools/make_figures.py    # the plots in figures/
latexmk -xelatex main.tex
```

This needs Python 3.12 with matplotlib and fontTools, XeLaTeX with latexmk (in Ubuntu: `latexmk`,
`texlive-xetex`, `texlive-latex-extra`, `texlive-science`), and the fonts TeX Gyre Pagella, Inter and
Inconsolata (`fonts-texgyre`, `fonts-texgyre-math`, `fonts-inter`, `fonts-inconsolata`).

| directory | content |
|:---|:---|
| `sections/` | the text, a file for each chapter |
| `diagrams/` | diagrams in TikZ, drawn by hand |
| `tools/` | the programs that make `tables/` and `figures/` |

**Where the numbers come from.** No measured number is typed into the text. `tools/make_tables.py`
defines a LaTeX macro for each of them from `results/`, `plugins/costs/` and the code; only
`tools/results.py` knows the names of files and columns. The program also tests what the text says in
words, such as "on all four cores", and stops with the statement that does not hold any more. After
new measurements, this shows what is left to do:

```bash
python3 tools/make_tables.py --check
```

It fails if a table is out of date, if the text does not use a number, or if the text names a file
that does not exist. The style is that of the report of pocketfft-rvv.

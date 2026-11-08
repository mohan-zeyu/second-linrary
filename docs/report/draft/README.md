# Draft: expanded report (work in progress, not part of the shipped PDF)

The shipped report is `../main.tex` / `../main.pdf`. This folder holds the unfinished restructuring that mirrors
the 49-figure pocketfft-RVV report. It was stopped at the report deadline; see the section
"Estimated results (not measured)" of the shipped report for what it would add.

State when stopped:
- `style.tex`: shared preamble (Libertinus fonts, colours, boxes, TikZ styles). Done.
- `gen_tables_tex.py`: results/*.csv -> `tables/*.tex` and `tables/numbers.tex` (every quoted number as `\val{key}`;
  includes the per-iteration kernel model and the encode model with the fitted memcpy constant). Done.
- `make_figures.py` -> `figures/fig_*.pdf`: 19 data figures written; native-x86 and C1 figures wait for their CSVs.
  Not visually reviewed.
- `diagrams/*.tex`: 13 of 16 TikZ diagrams written (missing: init_graph, detection, upstream_path). Not all were
  compile-checked.
- `sections/`: 00 front, 01 introduction, 02 background, 03 architecture written; 04 kernels to 11 appendix missing,
  so `main.tex` does not compile yet.

To continue: write sections 04-11, then
`python3 gen_tables_tex.py && python3 make_figures.py && latexmk -xelatex main.tex` in this folder.

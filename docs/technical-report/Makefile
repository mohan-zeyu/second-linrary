# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
#   make         tables/, figures/ and main.pdf from the result files of the working tree
#   make check   whether tables/ is up to date and the results support what the text says
#   make clean   removes what a build leaves apart from these
#
# README.md names the tools. PYTHON: another interpreter, for example one with matplotlib

PYTHON ?= python3

.PHONY: report check clean

report:
	$(PYTHON) tools/make_tables.py
	$(PYTHON) tools/make_figures.py
	latexmk -xelatex -interaction=nonstopmode -halt-on-error -outdir=build main.tex
	cp build/main.pdf main.pdf

check:
	$(PYTHON) tools/make_tables.py --check

clean:
	rm -rf build tools/.fontcache tools/__pycache__

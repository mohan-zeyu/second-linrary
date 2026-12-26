# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# The commands of this repository; `make` alone lists them.  The work is done by the scripts that
# they call, which have a --help of their own.  gf-complete/ and jerasure/ have the build system of
# upstream, see README.md.
#
#   JOBS=n      processes at a time, one for each processor if it is not set
#   UPDATE=1    copy complete and successful results from build/results/ to results/

JOBS ?= $(shell nproc)
UPDATE ?=
UPDATE_OPTION := $(if $(UPDATE),--update)

RUN := tests/run.py -j $(JOBS)
BUILD := scripts/build.sh -j $(JOBS)
RISCV := --builds 'rv-*'
OTHERS := --builds 'x86-*,a64-*'

.DEFAULT_GOAL := help
.NOTPARALLEL:
.PHONY: help build check check-riscv64 check-other-architectures check-build-systems check-files \
  check-mistakes check-all check-swift check-ubuntu bench tables report dist upstream lint format \
  clean

help: ## this list
	@echo "make <target> [JOBS=n] [UPDATE=1]"
	@awk -F ':.*## ' '/^[a-z0-9-]+:.*## / { printf "  %-26s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

build: ## both libraries and the test programs, for all three architectures
	$(BUILD) $$(tests/run.py --quick --list-builds)

check: build check-files check-build-systems ## what the CI runs (ten minutes)
	$(RUN) --quick
	tests/mistakes.py -j $(JOBS) --sample

check-riscv64: ## the part of `make check` for riscv64
	$(BUILD) $$(tests/run.py --quick $(RISCV) --list-builds)
	$(RUN) --quick $(RISCV)

check-other-architectures: ## the part of `make check` for x86-64 and AArch64
	$(BUILD) $$(tests/run.py --quick $(OTHERS) --list-builds)
	$(RUN) --quick $(OTHERS)

check-build-systems: ## autotools with `make check` of both libraries, and Ceph's CMake files
	scripts/check_autotools.sh -j $(JOBS) --quick
	ceph/check_build.py -j $(JOBS) --quick

check-files: ## the driver of the checks, the numbers in the documents, shared files
	tests/test_driver.py
	tests/test_mistakes.py
	docs/gen_tables.py --check
	$(MAKE) --no-print-directory -C docs/technical-report check
	cd plugins && sha256sum --check --quiet SHA256SUMS

check-mistakes: ## plant mistakes in copies of the sources, which the checks have to notice
	tests/mistakes.py -j $(JOBS) $(UPDATE_OPTION)

check-all: check check-mistakes check-swift ## the complete matrix (hours; needs `make upstream`)
	scripts/check_autotools.sh -j $(JOBS) $(UPDATE_OPTION)
	ceph/check_build.py -j $(JOBS) $(UPDATE_OPTION)
	$(BUILD) $$(tests/run.py --list-builds)
	$(RUN) $(UPDATE_OPTION)

check-swift: ## liberasurecode with Swift's policies (half an hour; needs `make upstream`)
	plugins/build.sh
	liberasurecode/build.sh -j $(JOBS) $$(liberasurecode/check_stack.py --list-builds)
	liberasurecode/check_stack.py -j $(JOBS) $(UPDATE_OPTION)

check-ubuntu: ## Ubuntu's packages of Swift with this libgf_complete (downloads them)
	plugins/build.sh
	liberasurecode/ubuntu/fetch_sysroot.sh --with-swift
	liberasurecode/ubuntu/check_packages.py -j $(JOBS) $(UPDATE_OPTION)

bench: ## instructions, estimated cycles, time on x86-64 (hours; needs `make upstream`)
	plugins/build.sh
	$(BUILD) v1.1-rv-rvv-gcc $$(bench/counts.py --list-builds)
	bench/counts.py -j $(JOBS) $(UPDATE_OPTION)
	bench/cycles.py -j $(JOBS) $(UPDATE_OPTION)
	bench/native_x86.py $(UPDATE_OPTION)

tables: ## write the tables in the documents from results/
	docs/gen_tables.py

report: ## the technical report (needs LaTeX, see docs/technical-report/README.md)
	$(MAKE) --no-print-directory -C docs/technical-report

dist: ## check that the patches in dist/ give both libraries (needs `make upstream`)
	scripts/make_patches.sh

upstream: ## download the sources that serve as references into upstream/
	scripts/fetch_upstream.sh

lint: ## check the style of all files of this project
	scripts/lint.sh

format: ## format the C and Python files of this project
	scripts/lint.sh --format

clean: ## remove build/
	rm -rf build

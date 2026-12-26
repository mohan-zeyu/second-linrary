# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Compiles both libraries and the test programs for one variant.  scripts/build.sh runs it at the
# top of the repository with OUT=build/<variant>, after writing $(OUT)/settings.mk:
#
#   VARIANT      its name
#   LIBRARIES    directory with the sources, gf-complete/ and jerasure/
#   REFERENCE    directory with upstream's jerasure
#   CC, LINKER   compiler; flags when it links
#   TOOLS        prefix of ar, ld, nm and objcopy
#   ARCH         flags for the architecture
#   EXTRA        flags for a special variant, such as a sanitizer
#   SIMD         rvv, neon, sse or nothing: the vector kernels
#   SIMD_FLAGS   flags for all files of gf-complete
#   KERNEL_ARCH  architecture of the files in src/rvv
#   STATIC       -static, or nothing
#   PROGRAMS     the programs to build; empty: all
#
# Targets: programs (the default), and libraries, static and shared.

SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c
.DELETE_ON_ERROR:
.SECONDEXPANSION:
.PHONY: programs libraries

include $(OUT)/settings.mk

GF := $(LIBRARIES)/gf-complete
JERASURE := $(LIBRARIES)/jerasure
ISAL := upstream/isa-l
LIBERASURECODE := upstream/liberasurecode

# ---- the libraries: sources ------------------------------------------------------------------

GF_SOURCES := $(notdir $(basename $(wildcard $(GF)/src/*.c)))
JERASURE_SOURCES := cauchy galois jerasure liberation reed_sol timing
ifneq ($(filter rvv neon,$(SIMD)),)
KERNELS := $(notdir $(basename $(wildcard $(GF)/src/$(SIMD)/*.c)))
endif

# ---- the programs: sources -------------------------------------------------------------------

# Those of this project, each from <name>.c in tests/ or bench/, or from what <name>_SOURCES says.
# <name>_FLAGS and <name>_OBJECTS are added to the command that builds it.
OWN := gf_region_check gf_regions_test jerasure_check alloc_check first_call \
  jerasure_threads jerasure_threads_upstream \
  ec_shapes ec_setup gf_region_bench jerasure_bench jerasure_bench_shared

gf_regions_test_SOURCES := $(GF)/test/gf_regions_test.c
jerasure_check_SOURCES := $(wildcard tests/jerasure/*.c) tests/common.c
jerasure_check_OBJECTS = $(OUT)/obj/reference.o
alloc_check_SOURCES := tests/alloc_check.c tests/common.c
alloc_check_FLAGS := -Wl,--wrap=malloc,--wrap=calloc,--wrap=free
jerasure_threads_FLAGS := -Wl,--wrap=getenv
jerasure_threads_upstream_SOURCES := tests/jerasure_threads.c
jerasure_threads_upstream_FLAGS := -Wl,--wrap=getenv
jerasure_threads_upstream_OBJECTS = $(UPSTREAM_JERASURE)
jerasure_bench_shared_SOURCES := bench/jerasure_bench.c

ifeq ($(SIMD),rvv)
OWN += cpu_check v071_check
cpu_check_FLAGS := -Wl,--wrap=getauxval,--wrap=syscall,--wrap=gf_rvv_vlenb
v071_check_FLAGS := -Wl,--wrap=getauxval,--wrap=syscall
endif

# Programs that compare with other projects need their sources: scripts/fetch_upstream.sh.
ifneq ($(and $(filter rv-%-gcc,$(VARIANT)),$(wildcard $(ISAL)/erasure_code)),)
OWN += isal_oracle isal_bench
isal_oracle_SOURCES := tests/isal_oracle.c tests/common.c
isal_oracle_FLAGS := -I$(ISAL)/include
isal_oracle_OBJECTS = $(ISAL_OBJECTS)
isal_bench_FLAGS := -I$(ISAL)/include
isal_bench_OBJECTS = $(ISAL_OBJECTS)
endif
ifneq ($(and $(filter rv-%-gcc,$(VARIANT)),$(wildcard $(LIBERASURECODE)/src)),)
OWN += rsvand16_oracle
rsvand16_oracle_SOURCES := tests/rsvand16_oracle.c tests/common.c
rsvand16_oracle_FLAGS := -I$(LIBERASURECODE)/include/rs_vand
rsvand16_oracle_OBJECTS = $(OUT)/obj/rs_galois.o
endif

sources = $(or $($(1)_SOURCES),$(wildcard tests/$(1).c bench/$(1).c))

# Upstream's: everything that comes with the two libraries.
UPSTREAM_SOURCES := $(filter-out $(foreach p,$(OWN),$(call sources,$(p))),\
  $(wildcard $(GF)/test/*.c $(GF)/tools/*.c $(JERASURE)/Examples/*.c))
UPSTREAM := $(notdir $(basename $(UPSTREAM_SOURCES)))
upstream_source = $(filter %/$(1).c,$(UPSTREAM_SOURCES))

PROGRAMS := $(or $(PROGRAMS),$(OWN) $(UPSTREAM))

# ---- flags -----------------------------------------------------------------------------------

COMMON := -O3 -fPIC $(ARCH) $(EXTRA)
# WERROR= in the environment lets warnings pass, for the changed sources of tests/mistakes.py
WERROR ?= -Werror
WARNINGS_OWN := -Wall -Wextra $(WERROR)
WARNINGS_UPSTREAM := -w
INCLUDES := -I$(JERASURE)/include -I$(GF)/include -I$(OUT)/include

# What every object depends on, besides its source.
HEADERS := $(OUT)/settings.mk scripts/build.mk $(wildcard tests/*.h tests/*/*.h bench/*.h \
  $(GF)/include/*.h $(GF)/src/rvv/*.h $(JERASURE)/include/*.h $(JERASURE)/src/*.h)

# ---- the libraries ---------------------------------------------------------------------------

LIBGF := $(OUT)/lib/libgf_complete.a
LIBJERASURE := $(OUT)/lib/libJerasure.a
SHARED_LIBGF := $(OUT)/lib/libgf_complete.so.1
SHARED_LIBJERASURE := $(OUT)/lib/libJerasure.so.2

programs: $(PROGRAMS:%=$(OUT)/bin/%)
libraries: $(LIBGF) $(LIBJERASURE) $(SHARED_LIBGF) $(SHARED_LIBJERASURE)

GF_OBJECTS := $(GF_SOURCES:%=$(OUT)/obj/gf/%.o) $(KERNELS:%=$(OUT)/obj/gf/$(SIMD)/%.o)
JERASURE_OBJECTS := $(JERASURE_SOURCES:%=$(OUT)/obj/jerasure/%.o)

# These files of the two libraries are new, or for the most part.
ifeq ($(LIBRARIES),.)
NEW := gf/gf_regions gf/gf_cpu jerasure/jerasure jerasure/galois jerasure/reed_sol jerasure/cauchy
$(NEW:%=$(OUT)/obj/%.o): WARNINGS_UPSTREAM := $(WARNINGS_OWN)
endif
# Upstream compiles gf_method.c without the flags for SIMD.
$(OUT)/obj/gf/gf_method.o: SIMD_FLAGS :=
# gf_w32_euclid() and gf_wgen_euclid() of upstream shift a signed 1 into the sign bit.
ifneq ($(findstring sanitize=undefined,$(EXTRA)),)
$(OUT)/obj/gf/gf_w32.o $(OUT)/obj/gf/gf_wgen.o: SIMD_FLAGS += -fno-sanitize=shift
endif

$(OUT)/obj/gf/%.o: $(GF)/src/%.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(COMMON) $(WARNINGS_UPSTREAM) $(SIMD_FLAGS) $(INCLUDES) -c $< -o $@

$(OUT)/obj/gf/neon/%.o: $(GF)/src/neon/%.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(COMMON) $(WARNINGS_UPSTREAM) $(SIMD_FLAGS) $(INCLUDES) -c $< -o $@

$(OUT)/obj/gf/rvv/%.o: $(GF)/src/rvv/%.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(COMMON) $(WARNINGS_OWN) $(SIMD_FLAGS) $(KERNEL_ARCH) $(INCLUDES) -c $< -o $@

$(OUT)/obj/jerasure/%.o: $(JERASURE)/src/%.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(COMMON) $(WARNINGS_UPSTREAM) $(INCLUDES) -c $< -o $@

$(LIBGF): $(GF_OBJECTS)
$(LIBJERASURE): $(JERASURE_OBJECTS)
$(LIBGF) $(LIBJERASURE):
	mkdir -p $(@D)
	rm -f $@
	$(TOOLS)ar rcs $@ $^

link_shared = $(CC) $(LINKER) $(ARCH) $(EXTRA) -shared -Wl,-soname,$(@F) -o $@
$(SHARED_LIBGF): $(GF_OBJECTS)
	mkdir -p $(@D)
	$(link_shared) $^
	ln -sf $(@F) $(OUT)/lib/libgf_complete.so

$(SHARED_LIBJERASURE): $(JERASURE_OBJECTS) $(SHARED_LIBGF)
	$(link_shared) $(JERASURE_OBJECTS) -L$(OUT)/lib -lgf_complete -lm
	ln -sf $(@F) $(OUT)/lib/libJerasure.so

# ---- upstream's jerasure on this gf-complete ---------------------------------------------------

UPSTREAM_JERASURE := $(JERASURE_SOURCES:%=$(OUT)/obj/upstream/%.o)
$(OUT)/obj/upstream/%.o: $(REFERENCE)/src/%.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(COMMON) $(WARNINGS_UPSTREAM) -I$(REFERENCE)/include $(INCLUDES) -c $< -o $@

$(OUT)/lib/upstream/libJerasure.so.2: $(UPSTREAM_JERASURE) $(SHARED_LIBGF)
	mkdir -p $(@D)
	$(link_shared) $(UPSTREAM_JERASURE) -L$(OUT)/lib -lgf_complete -lm

# The same on scalar code, as one object whose symbols begin with ref_: so jerasure_check can call
# both libraries.
REFERENCE_OBJECTS := $(GF_SOURCES:%=$(OUT)/obj/reference/gf/%.o) \
  $(JERASURE_SOURCES:%=$(OUT)/obj/reference/jerasure/%.o)
$(OUT)/obj/reference/gf/%.o: $(GF)/src/%.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) -O2 $(ARCH) $(WARNINGS_UPSTREAM) $(INCLUDES) -c $< -o $@

$(OUT)/obj/reference/jerasure/%.o: $(REFERENCE)/src/%.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) -O2 $(ARCH) $(WARNINGS_UPSTREAM) -I$(REFERENCE)/include $(INCLUDES) -c $< -o $@

$(OUT)/obj/reference.o: $(REFERENCE_OBJECTS)
	$(TOOLS)ld -r -o $@.plain $^
	$(TOOLS)nm --defined-only $@.plain | awk '$$2 ~ /[A-Z]/ { print $$3, "ref_" $$3 }' \
	  | sort -u > $@.names
	$(TOOLS)objcopy --redefine-syms=$@.names $@.plain $@

# ---- code of other projects --------------------------------------------------------------------

# ISA-L decides at run time as well: only its assembly is compiled for V.
ISAL_OBJECTS := $(patsubst $(ISAL)/erasure_code/%,$(OUT)/obj/isal/%.o,\
  $(ISAL)/erasure_code/ec_base.c $(wildcard $(ISAL)/erasure_code/riscv64/ec_*.[cS] \
  $(ISAL)/erasure_code/riscv64/gf_*_rvv.S))
ISAL_FLAGS := -O2 $(WARNINGS_UPSTREAM) -DHAVE_RVV=1 -DHAVE_ASM_HWPROBE_H=1 -I$(ISAL)/include \
  -I$(ISAL)/erasure_code
$(OUT)/obj/isal/%.c.o: $(ISAL)/erasure_code/%.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(ARCH) $(ISAL_FLAGS) -c $< -o $@

$(OUT)/obj/isal/%.S.o: $(ISAL)/erasure_code/%.S $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(KERNEL_ARCH) $(ISAL_FLAGS) -D__ASSEMBLY__ -c $< -o $@

$(OUT)/obj/rs_galois.o: $(LIBERASURECODE)/src/builtin/rs_vand/rs_galois.c $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(COMMON) $(WARNINGS_UPSTREAM) -I$(LIBERASURECODE)/include/rs_vand -c $< -o $@

# ---- the programs ------------------------------------------------------------------------------

$(filter-out %_shared,$(OWN:%=$(OUT)/bin/%)): $(OUT)/bin/%: $$(call sources,$$*) \
  $$($$*_OBJECTS) $(LIBJERASURE) $(LIBGF) $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(LINKER) $(STATIC) $(COMMON) $(WARNINGS_OWN) $(INCLUDES) -Itests $($*_FLAGS) \
	  $(call sources,$*) $($*_OBJECTS) $(LIBJERASURE) $(LIBGF) -lm -o $@

# With shared libraries; LD_LIBRARY_PATH says which ones when it runs.
$(OUT)/bin/%_shared: $$(call sources,$$*_shared) $(SHARED_LIBJERASURE) \
  $(OUT)/lib/upstream/libJerasure.so.2 $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(LINKER) $(COMMON) $(WARNINGS_OWN) $(INCLUDES) $(call sources,$*_shared) \
	  -L$(OUT)/lib -lJerasure -lgf_complete -lm -o $@

$(UPSTREAM:%=$(OUT)/bin/%): $(OUT)/bin/%: $$(call upstream_source,$$*) \
  $(LIBJERASURE) $(LIBGF) $(HEADERS)
	mkdir -p $(@D)
	$(CC) $(LINKER) $(STATIC) $(COMMON) $(WARNINGS_UPSTREAM) $(INCLUDES) $< \
	  $(LIBJERASURE) $(LIBGF) -lm -o $@

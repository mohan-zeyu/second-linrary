# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
#
# Compiles liberasurecode for one variant, with the shared libraries that scripts/build.sh has
# put into $(LIBRARIES).  liberasurecode/build.sh runs it at the top of the repository with
# VARIANT=<variant>; the compiler is the one of that variant.
#
# Results, in build/liberasurecode/<variant>: lib/*.so.1, bin/<program>

.DELETE_ON_ERROR:

LIBRARIES := build/$(VARIANT)/lib
include build/$(VARIANT)/settings.mk

OUT := build/liberasurecode/$(VARIANT)
LEC := upstream/liberasurecode
ZLIB := upstream/zlib

# liberasurecode's own flags; its sources are compiled as they are
FLAGS := -O2 -fPIC -D_GNU_SOURCE=1 -std=c99 -DARCH_64 $(ARCH) -I$(OUT)/include -I$(ZLIB) \
  $(patsubst %,-I$(LEC)/include%,/ /erasurecode /xor_codes /rs_vand /isa_l /shss)

objects = $(patsubst %.c,$(OUT)/obj/%.o,$(1))
LEC_OBJECTS := $(call objects,$(wildcard $(LEC)/src/*.c $(LEC)/src/utils/chksum/*.c \
  $(LEC)/src/backends/*/*.c))
XOR_OBJECTS := $(call objects,$(wildcard $(LEC)/src/builtin/xor_codes/*.c))
RS_VAND_OBJECTS := $(call objects,$(wildcard $(LEC)/src/builtin/rs_vand/*.c))
NULL_OBJECTS := $(call objects,$(wildcard $(LEC)/src/builtin/null_code/*.c))
# of zlib only crc32() is needed; the functions for files do not compile with GCC 14
ZLIB_OBJECTS := $(call objects,$(filter-out $(wildcard $(ZLIB)/gz*.c),$(wildcard $(ZLIB)/*.c)))

SHARED := $(addprefix $(OUT)/lib/,libXorcode.so.1 liberasurecode_rs_vand.so.1 libnullcode.so.1 \
  liberasurecode.so.1)
TESTS := liberasurecode_test liberasurecode_threaded_test test_xor_hd_code \
  liberasurecode_rs_vand_test rs_galois_test
PROGRAMS := $(TESTS:%=$(OUT)/bin/%) $(OUT)/bin/lec_interop

.PHONY: all
all: $(SHARED) $(PROGRAMS)

# What liberasurecode's configure finds on Linux with glibc.
HAVE := CALLOC CTYPE_H DLFCN_H ERRNO_H FREE INTTYPES_H LIMITS_H MALLOC MALLOC_H MEMORY_H OPENLOG \
  PTHREAD_H REALLOC SIGNAL_H STDARG_H STDDEF_H STDINT_H STDIO_H STDLIB_H STRINGS_H STRING_H \
  SYSLOG_H SYS_STAT_H SYS_TYPES_H UNISTD_H
CONFIG := $(OUT)/include/config_liberasurecode.h
$(CONFIG): liberasurecode/build.mk
	mkdir -p $(@D)
	{ printf '#define HAVE_%s 1\n' $(HAVE); echo '#define STDC_HEADERS 1'; \
	  echo '#define PACKAGE "liberasurecode"'; } > $@

$(OUT)/obj/%.o: %.c $(CONFIG) build/$(VARIANT)/settings.mk
	mkdir -p $(@D)
	$(CC) $(FLAGS) -w -c $< -o $@

# an archive, so that the linker takes nothing else of it
$(OUT)/libz.a: $(ZLIB_OBJECTS)
	$(TOOLS)ar rcs $@ $^

$(OUT)/lib/libXorcode.so.1: $(XOR_OBJECTS)
$(OUT)/lib/liberasurecode_rs_vand.so.1: $(RS_VAND_OBJECTS)
$(OUT)/lib/libnullcode.so.1: $(NULL_OBJECTS)
$(OUT)/lib/liberasurecode.so.1: $(LEC_OBJECTS) $(OUT)/libz.a \
  $(filter-out %/liberasurecode.so.1,$(SHARED))
$(SHARED):
	mkdir -p $(@D)
	$(CC) $(LINKER) $(ARCH) -shared -Wl,-soname,$(@F) -o $@ $^ -ldl -lpthread -lm
	ln -sf $(@F) $(@:.so.1=.so)

# The unit tests of the codes that are built in contain these codes, as in upstream's build.
$(OUT)/bin/test_xor_hd_code: $(LEC)/test/builtin/xor_codes/test_xor_hd_code.c $(XOR_OBJECTS)
$(OUT)/bin/liberasurecode_rs_vand_test: $(LEC)/test/builtin/rs_vand/liberasurecode_rs_vand_test.c \
  $(RS_VAND_OBJECTS)
$(OUT)/bin/rs_galois_test: $(LEC)/test/builtin/rs_vand/rs_galois_test.c $(RS_VAND_OBJECTS)
$(OUT)/bin/liberasurecode_test: $(LEC)/test/liberasurecode_test.c
$(OUT)/bin/liberasurecode_threaded_test: $(LEC)/test/liberasurecode_threaded_test.c
$(OUT)/bin/lec_interop: liberasurecode/lec_interop.c
$(OUT)/bin/lec_interop: WARNINGS := -Wall -Wextra -Werror
$(PROGRAMS): WARNINGS ?= -w
$(PROGRAMS): $(SHARED) $(OUT)/libz.a
	mkdir -p $(@D)
	$(CC) $(LINKER) $(FLAGS) $(WARNINGS) -I$(LEC)/test \
	  $(filter liberasurecode/%.c $(LEC)/test/%.c $(OUT)/obj/$(LEC)/src/builtin/%,$^) $(OUT)/libz.a \
	  -L$(OUT)/lib -lerasurecode -Wl,-rpath-link,$(OUT)/lib -ldl -lpthread -lm -o $@

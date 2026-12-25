# GF-Complete 'core' AM file
# Creates the library

AUTOMAKE_OPTIONS = subdir-objects

AM_CPPFLAGS = -I$(top_builddir)/include -I$(top_srcdir)/include

# avoid using SIMD_FLAGS for code that calls strcmp as new gcc
# versions will use SIMD for the strcmp implementation. Instead
# we create a static library just for gf_method that is not compiled
# with SIMD_FLAGS, this static library will get linked into gf_complete.so
noinst_LTLIBRARIES = libgf_util.la
libgf_util_la_SOURCES = gf_method.c
libgf_util_la_CFLAGS = -O3 -fPIC -Wsign-compare

# we narrowly use SIMD_FLAGS for code that needs it
lib_LTLIBRARIES = libgf_complete.la
libgf_complete_la_SOURCES = gf.c gf_regions.c gf_wgen.c gf_w4.c gf_w8.c gf_w16.c gf_w32.c \
          gf_w64.c gf_w128.c gf_rand.c gf_general.c gf_cpu.c
libgf_complete_la_CFLAGS = -O3 $(SIMD_FLAGS) -fPIC -Wsign-compare
libgf_complete_la_LIBADD = libgf_util.la

if HAVE_NEON
libgf_complete_la_SOURCES += neon/gf_w4_neon.c  \
                             neon/gf_w8_neon.c  \
                             neon/gf_w16_neon.c \
                             neon/gf_w32_neon.c \
                             neon/gf_w64_neon.c
endif

# RISC-V Vector kernels.  These are the only objects that are compiled for V (RVV_FLAGS), and
# the library calls them only if the CPU has it, see gf_cpu.c.
# The rule is written by hand because of the order of the flags: automake would put the -march
# of the user's CFLAGS behind RVV_FLAGS, and the last one counts.  -fno-lto because GCC would
# compile these files a second time when it links, without V.
RVV_SOURCES = rvv/gf_rvv.c rvv/gf_w4_rvv.c rvv/gf_w8_rvv.c rvv/gf_w16_rvv.c rvv/gf_w32_rvv.c
EXTRA_DIST = $(RVV_SOURCES) rvv/gf_rvv_common.h
if HAVE_RVV
RVV_OBJECTS = $(RVV_SOURCES:.c=.lo)
libgf_complete_la_LIBADD += $(RVV_OBJECTS)
EXTRA_libgf_complete_la_DEPENDENCIES = $(RVV_OBJECTS)
RVV_COMPILE = $(LIBTOOL) $(AM_V_lt) --tag=CC $(AM_LIBTOOLFLAGS) $(LIBTOOLFLAGS) --mode=compile \
	$(CC) $(DEFS) $(DEFAULT_INCLUDES) $(INCLUDES) $(AM_CPPFLAGS) $(CPPFLAGS) \
	-O3 $(SIMD_FLAGS) -fPIC -Wsign-compare $(CFLAGS) $(RVV_FLAGS) -fno-lto
$(RVV_OBJECTS): rvv/%.lo: $(srcdir)/rvv/%.c $(srcdir)/rvv/gf_rvv_common.h $(top_srcdir)/include/gf_rvv.h
	@$(MKDIR_P) rvv
	$(AM_V_CC)$(RVV_COMPILE) -c -o $@ $<
clean-local:
	-rm -rf rvv/*.lo rvv/*.o rvv/.libs
endif

libgf_complete_la_LDFLAGS = -version-info 2:0:1


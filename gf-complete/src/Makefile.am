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
libgf_complete_la_SOURCES = gf.c gf_wgen.c gf_w4.c gf_w8.c gf_w16.c gf_w32.c \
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

# RISC-V Vector kernels: the only objects built with the V -march (RVV_FLAGS); they are reached through
# run-time dispatch (gf_cpu_identify), so the library still runs on riscv64 cores without V.
# Explicit rules instead of a per-target _CFLAGS: automake puts the user's CFLAGS last, so a user
# -march (e.g. -march=rv64gc_zba_zbb) would override the V -march; here RVV_FLAGS comes after CFLAGS.
# No link-time optimization of these objects: GCC would compile them again at link time, without V.
EXTRA_DIST = rvv/gf_rvv_common.h rvv/gf_rvv.c rvv/gf_w4_rvv.c rvv/gf_w8_rvv.c rvv/gf_w16_rvv.c rvv/gf_w32_rvv.c
if HAVE_RVV
RVV_LOBJS = rvv/gf_rvv.lo rvv/gf_w4_rvv.lo rvv/gf_w8_rvv.lo rvv/gf_w16_rvv.lo rvv/gf_w32_rvv.lo
libgf_complete_la_LIBADD += $(RVV_LOBJS)
EXTRA_libgf_complete_la_DEPENDENCIES = $(RVV_LOBJS)
RVV_COMPILE = $(LIBTOOL) $(AM_V_lt) --tag=CC $(AM_LIBTOOLFLAGS) $(LIBTOOLFLAGS) --mode=compile \
	$(CC) $(DEFS) $(DEFAULT_INCLUDES) $(INCLUDES) $(AM_CPPFLAGS) $(CPPFLAGS) \
	-O3 $(SIMD_FLAGS) -fPIC -Wsign-compare $(CFLAGS) $(RVV_FLAGS) -fno-lto
rvv/gf_rvv.lo: $(srcdir)/rvv/gf_rvv.c $(srcdir)/rvv/gf_rvv_common.h
	@$(MKDIR_P) rvv
	$(AM_V_CC)$(RVV_COMPILE) -c -o $@ $(srcdir)/rvv/gf_rvv.c
rvv/gf_w4_rvv.lo: $(srcdir)/rvv/gf_w4_rvv.c $(srcdir)/rvv/gf_rvv_common.h
	@$(MKDIR_P) rvv
	$(AM_V_CC)$(RVV_COMPILE) -c -o $@ $(srcdir)/rvv/gf_w4_rvv.c
rvv/gf_w8_rvv.lo: $(srcdir)/rvv/gf_w8_rvv.c $(srcdir)/rvv/gf_rvv_common.h
	@$(MKDIR_P) rvv
	$(AM_V_CC)$(RVV_COMPILE) -c -o $@ $(srcdir)/rvv/gf_w8_rvv.c
rvv/gf_w16_rvv.lo: $(srcdir)/rvv/gf_w16_rvv.c $(srcdir)/rvv/gf_rvv_common.h
	@$(MKDIR_P) rvv
	$(AM_V_CC)$(RVV_COMPILE) -c -o $@ $(srcdir)/rvv/gf_w16_rvv.c
rvv/gf_w32_rvv.lo: $(srcdir)/rvv/gf_w32_rvv.c $(srcdir)/rvv/gf_rvv_common.h
	@$(MKDIR_P) rvv
	$(AM_V_CC)$(RVV_COMPILE) -c -o $@ $(srcdir)/rvv/gf_w32_rvv.c
clean-local:
	-rm -rf rvv/*.lo rvv/*.o rvv/.libs
endif

libgf_complete_la_LDFLAGS = -version-info 2:0:1


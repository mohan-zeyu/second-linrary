/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * What the source files of jerasure share.  This header is not installed.
 */

#ifndef JERASURE_GALOIS_PRIVATE_H
#define JERASURE_GALOIS_PRIVATE_H

#include <gf_complete.h>
#include <stdint.h>

/* The macros and small functions below use what GCC and clang offer beyond C99, with a way out for
   other compilers.  Without these compilers the library gives the same results, but the first calls
   must not come from several threads at the same time, see galois.h. */

/* A function that is rarely called does not become part of its callers */
#if defined(__GNUC__)
#  define JERASURE_COLD __attribute__((cold))
#else
#  define JERASURE_COLD
#endif

/* A function that the shared library does not export */
#if defined(__GNUC__) && defined(__ELF__)
#  define JERASURE_HIDDEN __attribute__((visibility("hidden")))
#else
#  define JERASURE_HIDDEN
#endif

/* For variables that several threads read and store at the same time, when it does not matter whose
   value stays.  They are ordinary variables where atomic access to 64 bits would need a library. */
#if defined(__GCC_ATOMIC_LLONG_LOCK_FREE) && __GCC_ATOMIC_LLONG_LOCK_FREE == 2
#  define JERASURE_LOAD(variable) __atomic_load_n(&(variable), __ATOMIC_RELAXED)
#  define JERASURE_STORE(variable, value) __atomic_store_n(&(variable), value, __ATOMIC_RELAXED)
#else
#  define JERASURE_LOAD(variable) (variable)
#  define JERASURE_STORE(variable, value) ((variable) = (value))
#endif

/* The number of ones in x */
static inline int count_ones(uint64_t x)
{
#if defined(__GNUC__)
  return __builtin_popcountll(x);
#else
  int n;

  for (n = 0; x != 0; n++)
    x &= x - 1;
  return n;
#endif
}

/* The place of the lowest one in x, which is not 0 */
static inline int lowest_one(uint64_t x)
{
#if defined(__GNUC__)
  return __builtin_ctzll(x);
#else
  return count_ones(~x & (x - 1));
#endif
}

/* The field GF(2^w) in use, made on the first call */
JERASURE_HIDDEN gf_t *galois_field(int w);

/* A field with the same polynomial that is good at multiplying regions by two, for w = 8, 16 and
   32, see gf_raid6_regions().  Made on the first call, too. */
JERASURE_HIDDEN gf_t *galois_times_two_field(int w);

#endif /* JERASURE_GALOIS_PRIVATE_H */

/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * What the test programs share: random numbers, checks that can be repeated, and regions with
 * guards around them.
 */

#ifndef TESTS_COMMON_H
#define TESTS_COMMON_H

#include <stddef.h>
#include <stdint.h>

/* ---- random numbers ---- */

/* The same seed gives the same numbers on every machine */
void start_random(uint64_t seed);
uint32_t random_word(void);
int below(int n);  /* 0 to n-1 */
int one_in(int n); /* 1 once in n times, otherwise 0 */
void random_bytes(void *to, size_t bytes);

/* ---- checks ---- */

/* The situation that the next checks are about, for their messages */
void describe(const char *format, ...) __attribute__((format(printf, 1, 2)));

/* Counts a comparison.  If it is wrong, prints the text, the situation and the command that repeats
   this test. */
void check(int is_right, const char *format, ...) __attribute__((format(printf, 2, 3)));

/* ---- programs with random cases ---- */

typedef struct {
  const char *name;
  void (*run)(int number);
  int times; /* 0: as often as the command line says */
} test_t;

/* The main() of these programs, which returns their exit status.  tests ends with a name of NULL.
   Every run of a test begins with random numbers of its own, so it can be repeated alone. */
int run_tests(int argc, char **argv, const char *program, int cases, const test_t *tests);

/* ---- regions with guards ---- */

#define MAX_REGIONS 120

/* n regions of the same size.  On both sides of each one are random bytes that must not change, or
   on one side a page that cannot be accessed. */
typedef struct {
  int n, size;
  int before, after; /* bytes of the guards */
  size_t mapped;     /* bytes of each area of memory if it is made of pages, otherwise 0 */
  char *memory[MAX_REGIONS];
  char *region[MAX_REGIONS];
} regions_t;

/* Regions with random contents, at random addresses that are multiples of align.  If align is 16 or
   more, all of them are the same modulo 16. */
void make_regions(regions_t *r, int n, int size, int align);

/* The same contents and guards, but every region begins at a multiple of 64 */
void copy_regions(regions_t *to, const regions_t *from);

void free_regions(regions_t *r);

/* The first region that differs, with its guards; -1 if there is none */
int different_region(const regions_t *a, const regions_t *b);

#endif /* TESTS_COMMON_H */

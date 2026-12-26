/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * gf_region_check <w> [quick|full|exhaustive] [seed]
 *
 * multiply_region() of gf-complete against a multiplication bit by bit, for w = 4, 8, 16 or 32: the
 * default method, which jerasure uses, and those that have vector kernels.  For each one many
 * multipliers, lengths and addresses, with and without addition to the destination.  Bytes in front
 * of and behind the destination must not change, nor those behind the memory of the field, whose
 * size gf_scratch_size() says.
 *
 *   quick, full   all multipliers for w = 4 and 8, otherwise the special ones and random ones
 *   exhaustive    the default method for w = 16 and 32 with 65,536 multipliers
 *
 * Writes a table to standard output: w,method,region_fn,multipliers,cases,bytes_compared,
 * mismatches,hash.  region_fn is the function that gf-complete has chosen, if it was compiled with
 * DEBUG_FUNCTIONS.  hash belongs to all products: it is the same with every kernel and without.
 * Exit status 1 if there are mismatches.
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gf_complete.h"
#include "gf_cpu.h"
#include "gf_int.h"

/* Weak, because this program is also linked with upstream's gf-complete, which does not have it */
#pragma weak gf_cpu_supports_riscv_rvv

static uint32_t mask_of(int w)
{
  return (w == 32) ? 0xffffffff : (1u << w) - 1;
}

/* The hashes in results/ belong to the numbers of this generator */
static uint32_t random_state = 12345;

static uint32_t random_word(void)
{
  random_state ^= random_state << 13;
  random_state ^= random_state >> 17;
  random_state ^= random_state << 5;
  return random_state;
}

/* ---- the reference: GF_MULT_SHIFT, which shifts and adds ---- */

static gf_t shift;
static int width;      /* w */
static int word_bytes; /* 1 for w = 4: then a byte holds two words */

/* The present multiplier times the word whose byte i is v and whose other bytes are 0 */
static uint32_t product[4][256];

static void make_reference(int w)
{
  width = w;
  word_bytes = (w == 4) ? 1 : w / 8;
  if (!gf_init_hard(&shift, w, GF_MULT_SHIFT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, 0, 0, NULL,
                    NULL)) {
    gf_error();
    exit(2);
  }
}

/* The products of the bytes are sums of the products of their bits */
static void set_factor(uint32_t factor)
{
  int i, bit, place, v;

  for (i = 0; i < word_bytes; i++) {
    for (bit = 0; bit < 8; bit++) {
      place = (8 * i + bit) % width;
      product[i][1 << bit] = shift.multiply.w32(&shift, factor, 1u << place) << (bit - place % 8);
    }
    for (v = 1; v < 256; v++) {
      product[i][v] = product[i][v & (v - 1)] ^ product[i][v & -v];
    }
  }
}

/* dest = the multiplier times src (+ dest if add) */
static void multiply_region(const uint8_t *src, uint8_t *dest, int bytes, int add)
{
  uint32_t sum;
  int at, i;

  if (word_bytes == 1) { /* most of the time goes into these words */
    for (at = 0; at < bytes; at++) {
      dest[at] = (add ? dest[at] : 0) ^ product[0][src[at]];
    }
    return;
  }
  for (at = 0; at < bytes; at += word_bytes) {
    sum = 0;
    for (i = 0; i < word_bytes; i++) {
      sum ^= product[i][src[at + i]];
    }
    for (i = 0; i < word_bytes; i++) {
      dest[at + i] = (add ? dest[at + i] : 0) ^ (sum >> (8 * i));
    }
  }
}

/* ---- methods, multipliers and lengths ---- */

typedef struct {
  const char *name;
  int w, mult, region, arg1, arg2;
} method_t;

static const method_t methods[] = {
    {"DEFAULT", 4, GF_MULT_DEFAULT, 0, 0, 0},
    {"TABLE", 4, GF_MULT_TABLE, 0, 0, 0},
    {"TABLE-NOSIMD", 4, GF_MULT_TABLE, GF_REGION_NOSIMD, 0, 0},
    {"DEFAULT", 8, GF_MULT_DEFAULT, 0, 0, 0},
    {"SPLIT-8-4", 8, GF_MULT_SPLIT_TABLE, 0, 8, 4},
    {"SPLIT-8-4-NOSIMD", 8, GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, 8, 4},
    {"TABLE", 8, GF_MULT_TABLE, 0, 0, 0},
    {"LOG", 8, GF_MULT_LOG_TABLE, 0, 0, 0},
    {"BYTWO_b", 8, GF_MULT_BYTWO_b, 0, 0, 0},
    {"BYTWO_b-NOSIMD", 8, GF_MULT_BYTWO_b, GF_REGION_NOSIMD, 0, 0},
    {"DEFAULT", 16, GF_MULT_DEFAULT, 0, 0, 0},
    {"SPLIT-16-4", 16, GF_MULT_SPLIT_TABLE, 0, 16, 4},
    {"SPLIT-16-4-NOSIMD", 16, GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, 16, 4},
    {"SPLIT-16-8", 16, GF_MULT_SPLIT_TABLE, 0, 16, 8},
    {"DEFAULT", 32, GF_MULT_DEFAULT, 0, 0, 0},
    {"SPLIT-32-4", 32, GF_MULT_SPLIT_TABLE, 0, 32, 4},
    {"SPLIT-32-4-NOSIMD", 32, GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, 32, 4},
    {"SPLIT-32-8", 32, GF_MULT_SPLIT_TABLE, 0, 32, 8},
};
#define METHODS ((int) (sizeof(methods) / sizeof(methods[0])))

typedef struct {
  const int *length;
  int n;
} lengths_t;

#define LONGEST (65536 + 13)
/* clang-format off */
static const int full_lengths[] = {
  1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
  21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40,
  63, 64, 65, 127, 128, 129, 255, 256, 257, 1000, 4095, 4096, 4097, LONGEST,
};
static const int quick_lengths[] = {
  1, 2, 3, 4, 7, 8, 15, 16, 17, 31, 32, 33,
  63, 64, 65, 127, 128, 129, 255, 256, 257, 1000, 4096, 4097,
};
/* clang-format on */
static const int one_length[] = {1000};

static const lengths_t full = {full_lengths, sizeof(full_lengths) / sizeof(full_lengths[0])};
static const lengths_t quick = {quick_lengths, sizeof(quick_lengths) / sizeof(quick_lengths[0])};
static const lengths_t one = {one_length, 1};

typedef struct {
  uint32_t *factor;
  int n;
} factors_t;

/* The special ones and n random ones */
static factors_t random_factors(int w, int n)
{
  const uint32_t mask = mask_of(w);
  const uint32_t special[] = {0, 1, 2, 3, mask, mask - 1, mask / 2 + 1, 0x5a5a5a5a & mask};
  factors_t f = {malloc(sizeof(uint32_t) * (8 + n)), 8 + n};
  int i;

  for (i = 0; i < f.n; i++) {
    f.factor[i] = (i < 8) ? special[i] : random_word() & mask;
  }
  return f;
}

static factors_t all_factors(int w)
{
  factors_t f = {malloc(sizeof(uint32_t) << w), 1 << w};
  int i;

  for (i = 0; i < f.n; i++) {
    f.factor[i] = i;
  }
  return f;
}

/* ---- the comparison ---- */

#define GUARD 64 /* bytes in front of and behind the destination */
#define SPACE (LONGEST + 16 + 2 * GUARD + 64)

static uint8_t source[SPACE] __attribute__((aligned(64)));
static uint8_t dest[SPACE] __attribute__((aligned(64)));
static uint8_t expected[SPACE] __attribute__((aligned(64)));

typedef struct {
  long cases, mismatches;
  double bytes;
  uint64_t hash; /* FNV-1a */
} result_t;

static void compare(gf_t *gf, uint32_t factor, int bytes, int src_at, int dest_at, int add,
                    result_t *r)
{
  const size_t span = (size_t) bytes + 2 * GUARD + 16;
  size_t i;

  for (i = 0; i < span; i++) {
    dest[i] = expected[i] = i * 131 + factor + add;
  }
  gf->multiply_region.w32(gf, source + GUARD + src_at, dest + GUARD + dest_at, factor, bytes, add);
  multiply_region(source + GUARD + src_at, expected + GUARD + dest_at, bytes, add);
  r->cases++;
  r->bytes += span;
  if (memcmp(dest, expected, span) != 0) {
    r->mismatches++;
    if (r->mismatches <= 5) {
      fprintf(stderr, "MISMATCH w=%d factor=%#x bytes=%d addresses %d and %d, add=%d\n", width,
              factor, bytes, src_at, dest_at, add);
    }
  }
  for (i = 0; i < (size_t) bytes; i++) {
    r->hash = (r->hash ^ dest[GUARD + dest_at + i]) * 1099511628211ULL;
  }
}

/* ---- the check of a method ---- */

/* A field in memory of the caller, and behind it bytes that must not change: more than any table of
   a field has, so that nothing else is overwritten */
#define BEHIND (1 << 20)
#define UNCHANGED 0x5a

typedef struct {
  gf_t gf;
  uint8_t *memory;
  int bytes;
} field_t;

/* Returns 0 if gf-complete does not have this method */
static int make_field(field_t *field, const method_t *m)
{
  field->bytes = gf_scratch_size(m->w, m->mult, m->region, GF_DIVIDE_DEFAULT, m->arg1, m->arg2);
  if (field->bytes <= 0) return 0;
  field->memory = malloc((size_t) field->bytes + BEHIND);
  memset(field->memory + field->bytes, UNCHANGED, BEHIND);
  if (gf_init_hard(&field->gf, m->w, m->mult, m->region, GF_DIVIDE_DEFAULT, 0, m->arg1, m->arg2,
                   NULL, field->memory)) {
    return 1;
  }
  free(field->memory);
  return 0;
}

static int is_intact(const field_t *field)
{
  int i;

  for (i = 0; i < BEHIND; i++) {
    if (field->memory[field->bytes + i] != UNCHANGED) return 0;
  }
  return 1;
}

/* The SSE and NEON kernels want source and destination to be the same modulo 16.  Then this program
   leaves out the other cases; with the variable a build without them does the same, so that their
   hashes can be compared. */
static int wants_equal_addresses(const method_t *method)
{
  return method->w != 8 || method->mult == GF_MULT_LOG_TABLE || method->mult == GF_MULT_BYTWO_b ||
         getenv("GF_REGION_CHECK_CONGRUENT_ONLY") != NULL || gf_cpu_supports_intel_sse2 ||
         gf_cpu_supports_intel_ssse3 || gf_cpu_supports_arm_neon;
}

/* addresses: how many bytes from a multiple of 16 on the regions begin.  Returns the mismatches. */
static long check_method(const method_t *method, const char *suffix, factors_t factors,
                         lengths_t lengths, int addresses)
{
  const int w = method->w;
  result_t r = {0, 0, 0, 1469598103934665603ULL};
  const char *function = "?";
  int f, l, at, add, bytes, other;
  field_t field;

  if (!make_field(&field, method)) {
    printf("%d,%s%s,unavailable,0,0,0,0,0\n", w, method->name, suffix);
    return 0;
  }
#ifdef DEBUG_FUNCTIONS
  function = ((gf_internal_t *) field.gf.scratch)->multiply_region;
#endif
  other = wants_equal_addresses(method) ? 0 : 5;
  for (f = 0; f < factors.n; f++) {
    set_factor(factors.factor[f]);
    for (l = 0; l < lengths.n; l++) {
      bytes = lengths.length[l] / word_bytes * word_bytes;
      if (bytes == 0 || (bytes > 4097 && f % 16 != 1)) continue; /* the longest takes its time */
      for (at = 0; at < addresses; at += word_bytes) {
        for (add = 0; add < 2; add++) {
          compare(&field.gf, factors.factor[f], bytes, at, at, add, &r);
        }
        for (add = 0; add < 2 && other > 0; add++) {
          compare(&field.gf, factors.factor[f], bytes, at, (at + other) % 16, add, &r);
        }
      }
    }
  }
  if (!is_intact(&field)) {
    r.mismatches++;
    fprintf(stderr, "MISMATCH w=%d %s: the field is larger than gf_scratch_size() says\n", w,
            method->name);
  }
  printf("%d,%s%s,%s,%d,%ld,%.0f,%ld,%016llx\n", w, method->name, suffix, function, factors.n,
         r.cases, r.bytes, r.mismatches, (unsigned long long) r.hash);
  free(field.memory);
  return r.mismatches;
}

static long check_all_methods(int w, factors_t factors, lengths_t lengths)
{
  long mismatches = 0;
  int i;

  for (i = 0; i < METHODS; i++) {
    if (methods[i].w == w) mismatches += check_method(&methods[i], "", factors, lengths, 16);
  }
  return mismatches;
}

/* most: at one length and address; more: for w = 16, at all of them */
static long check_exhaustively(int w, factors_t most, factors_t more)
{
  const method_t method = {"DEFAULT", w, GF_MULT_DEFAULT, 0, 0, 0};

  if (w == 32) return check_method(&method, "/65536-random-multipliers", most, one, 1);
  return check_method(&method, "/all-65536-multipliers", most, one, 1) +
         check_method(&method, "/4096-random-all-lengths", more, full, 16);
}

static int usage(void)
{
  fprintf(stderr, "usage: gf_region_check 4|8|16|32 [quick|full|exhaustive] [seed]\n"
                  "exhaustive: only for w = 16 and 32\n");
  return 2;
}

int main(int argc, char **argv)
{
  const int w = (argc > 1) ? atoi(argv[1]) : 0;
  const char *mode = (argc > 2) ? argv[2] : "quick";
  const int is_exhaustive = (strcmp(mode, "exhaustive") == 0);
  const int is_full = is_exhaustive || strcmp(mode, "full") == 0;
  factors_t factors, more = {NULL, 0}, most = {NULL, 0};
  long mismatches;
  int i;

  if (w != 4 && w != 8 && w != 16 && w != 32) return usage();
  if ((is_exhaustive && w < 16) || (!is_full && strcmp(mode, "quick") != 0)) return usage();
  if (argc > 3) random_state = strtoul(argv[3], NULL, 0);

  if (w <= 8) {
    factors = all_factors(w);
  } else {
    factors = random_factors(w, (is_full ? 512 : 64) * (w == 16 ? 4 : 1));
  }
  if (is_exhaustive) most = (w == 16) ? all_factors(w) : random_factors(w, 65536);
  if (is_exhaustive && w == 16) more = random_factors(w, 4096);
  make_reference(w);
  for (i = 0; i < SPACE - 64; i++) {
    source[i] = random_word();
  }

  printf("w,method,region_fn,multipliers,cases,bytes_compared,mismatches,hash\n");
  if (is_exhaustive) {
    mismatches = check_exhaustively(w, most, more);
  } else {
    mismatches = check_all_methods(w, factors, is_full ? full : quick);
  }
  fprintf(stderr, "rvv=%d total mismatches=%ld\n",
          &gf_cpu_supports_riscv_rvv ? gf_cpu_supports_riscv_rvv : -1, mismatches);
  return mismatches != 0;
}

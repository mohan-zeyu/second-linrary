/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * rsvand16_oracle
 *
 * gf-complete's GF(2^16) against the arithmetic that is built into liberasurecode
 * (src/builtin/rs_vand/rs_galois.c, the same polynomial, 0x1100b): single products and regions.
 *
 * Writes a table to standard output: check,cases,elements_compared,mismatches.  Exit status 1 if
 * there are mismatches.
 */

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "common.h"
#include "galois.h"
#include "rs_galois.h" /* of liberasurecode */

#define LONGEST (65536 + 32) /* bytes of a region */
#define FACTORS 512

static const int special[] = {0, 1, 2, 0xffff};
static long all_mismatches;

static int random_element(void)
{
  return random_word() & 0xffff;
}

static void compare_products(void)
{
  long i, n = 0, mismatches = 0;
  int a, b;

  for (i = 0; i < 1 << 20; i++, n++) {
    a = random_element();
    b = random_element();
    mismatches += (rs_galois_mult(a, b) != galois_single_multiply(a, b, 16));
  }
  for (a = 0; a < 65536; a++) {
    for (i = 0; i < 4; i++, n++) {
      mismatches += (rs_galois_mult(a, special[i]) != galois_single_multiply(a, special[i], 16));
    }
  }
  printf("single_multiply,%ld,%ld,%ld\n", n, n, mismatches);
  all_mismatches += mismatches;
}

/* Returns the number of words that differ */
static long compare_region(int factor, int bytes, int add)
{
  static uint16_t src[LONGEST / 2] __attribute__((aligned(64)));
  static uint16_t dest[LONGEST / 2] __attribute__((aligned(64)));
  static uint16_t expected[LONGEST / 2];
  const int words = bytes / 2;
  long mismatches = 0;
  int i;

  random_bytes(src, bytes);
  random_bytes(dest, bytes);
  for (i = 0; i < words; i++) {
    expected[i] = rs_galois_mult(src[i], factor) ^ (add ? dest[i] : 0);
  }
  galois_w16_region_multiply((char *) src, factor, bytes, (char *) dest, add);
  for (i = 0; i < words; i++) {
    mismatches += (dest[i] != expected[i]);
  }
  return mismatches;
}

static void compare_regions(void)
{
  static const int sizes[] = {2, 30, 64, 1000, 4096, LONGEST};
  long cases = 0, n = 0, mismatches = 0;
  int i, factor, add;
  size_t j;

  for (i = 0; i < FACTORS; i++) {
    factor = (i < 4) ? special[i] : random_element();
    for (j = 0; j < sizeof(sizes) / sizeof(sizes[0]); j++) {
      for (add = 0; add < 2; add++) {
        mismatches += compare_region(factor, sizes[j], add);
        n += sizes[j] / 2;
        cases++;
      }
    }
  }
  printf("region_multiply_w16,%ld,%ld,%ld\n", cases, n, mismatches);
  all_mismatches += mismatches;
}

int main(void)
{
  start_random(1);
  rs_galois_init_tables();
  printf("check,cases,elements_compared,mismatches\n");
  compare_products();
  compare_regions();
  fprintf(stderr, "rsvand16_oracle: total mismatches %ld\n", all_mismatches);
  return all_mismatches != 0;
}

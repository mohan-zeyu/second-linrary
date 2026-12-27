/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * gf_region_bench: one region function of gf-complete, repeated.
 *
 *   gf_region_bench <count|time> <w> <method> <bytes> <repetitions> <xor>
 *
 *   DEFAULT   the field of gf_init_easy(w), which jerasure, Ceph and Swift use
 *   SPLIT     the split tables 8,4 or 16,4 or 32,4, with the kernel that gf-complete chooses
 *   NOSIMD    the same without SIMD
 *   XOR       gf_multby_one(..., 1); w has no meaning
 *
 *   xor       0: overwrite the destination, 1: add to it
 *
 * The multiplier changes with every repetition and is never 0 or 1.  Prints a hash of the
 * destination, and with "time" the speed in MB/s of source.  With "count" the output does not
 * depend on the time, so that instructions can be counted (bench/counts.py).
 */
#include <string.h>

#include "common.h"
#include "gf_complete.h"
#include "gf_int.h" /* gf_multby_one() */

static void make_field(gf_t *gf, int w, const char *method)
{
  int done;

  if (strcmp(method, "XOR") == 0)
    done = gf_init_easy(gf, 8);
  else if (strcmp(method, "DEFAULT") == 0)
    done = gf_init_easy(gf, w);
  else if (strcmp(method, "SPLIT") == 0)
    done = gf_init_hard(gf, w, GF_MULT_SPLIT_TABLE, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, w, 4,
                        NULL, NULL);
  else if (strcmp(method, "NOSIMD") == 0)
    done = gf_init_hard(gf, w, GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, GF_DIVIDE_DEFAULT, 0, w, 4,
                        NULL, NULL);
  else {
    fprintf(stderr, "unknown method %s\n", method);
    exit(2);
  }
  if (!done) {
    fprintf(stderr, "no field for w = %d, method %s\n", w, method);
    exit(3);
  }
}

static void multiply(gf_t *gf, int w, uint8_t *from, uint8_t *to, int bytes, long repetitions,
                     int xor)
{
  uint32_t mask = w == 32 ? 0xffffffffu : (1u << w) - 1;

  for (long r = 0; r < repetitions; r++) {
    uint32_t by = 0x9e3779b9u * (uint32_t) (r + 1) & mask;
    if (by < 2) by += 2;
    gf->multiply_region.w32(gf, from, to, by, bytes, xor);
  }
}

static unsigned long hash(const uint8_t *region, int bytes)
{
  unsigned long h = 0;

  for (int i = 0; i < bytes; i += 61)
    h = h * 131 + region[i];
  return h;
}

int main(int argc, char **argv)
{
  gf_t gf;
  uint8_t *from, *to;
  long repetitions;
  double start, elapsed;
  int w, bytes, xor;

  if (argc != 7 || (strcmp(argv[1], "count") != 0 && strcmp(argv[1], "time") != 0)) {
    fprintf(stderr, "usage: %s count|time w DEFAULT|SPLIT|NOSIMD|XOR bytes repetitions xor\n",
            argv[0]);
    return 2;
  }
  w = (int) number(argv[2], 1);
  bytes = (int) number(argv[4], 1);
  repetitions = number(argv[5], 1);
  xor = (int) number(argv[6], 0);
  make_field(&gf, w, argv[3]);
  from = (uint8_t *) new_buffer(bytes, 0);
  to = (uint8_t *) new_buffer(bytes, 0);
  for (int i = 0; i < bytes; i++) {
    from[i] = (uint8_t) (i * 7 + 3);
    to[i] = (uint8_t) i;
  }

  start = seconds();
  if (strcmp(argv[3], "XOR") == 0)
    for (long r = 0; r < repetitions; r++)
      gf_multby_one(from, to, bytes, 1);
  else
    multiply(&gf, w, from, to, bytes, repetitions, xor);
  elapsed = seconds() - start;

  printf("w=%d method=%s bytes=%d reps=%ld xor=%d", w, argv[3], bytes, repetitions, xor);
  if (strcmp(argv[1], "time") == 0)
    printf(" MB/s=%.1f", (double) bytes * repetitions / elapsed / 1e6);
  printf(" hash=%lx\n", hash(to, bytes));
  return 0;
}

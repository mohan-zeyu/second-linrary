/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * isal_bench: Reed-Solomon encode with ISA-L, as Ceph's plugin "isa" does (gf_gen_rs_matrix,
 * ec_init_tables, ec_encode_data), with the data of jerasure_bench.
 *
 *   isal_bench <k> <m> <chunk> <iterations> [time]
 *
 * Prints a hash of the coding chunks, and with "time" the speed.  They differ from those of
 * jerasure, because the generator matrix of ISA-L is another one: this program is for comparing the
 * cost.  tests/isal_oracle.c compares the arithmetic.
 */
#include <string.h>

#include "common.h"
#include "erasure_code.h"

static unsigned long hash(unsigned char **chunks, int n, int bytes)
{
  unsigned long h = 1469598103934665603UL;

  for (int i = 0; i < n; i++)
    for (int j = 0; j < bytes; j++)
      h = (h ^ chunks[i][j]) * 1099511628211UL;
  return h;
}

int main(int argc, char **argv)
{
  unsigned char **chunks, *matrix, *tables;
  long iterations;
  double start, elapsed;
  int k, m, bytes;

  if (argc < 5 || (argc > 5 && strcmp(argv[5], "time") != 0)) {
    fprintf(stderr, "usage: %s k m chunk iterations [time]\n", argv[0]);
    return 2;
  }
  k = (int) number(argv[1], 1);
  m = (int) number(argv[2], 1);
  bytes = (int) number(argv[3], 1);
  iterations = number(argv[4], 1);
  if (k + m > 255) {
    fprintf(stderr, "at most 255 devices\n");
    return 2;
  }

  chunks = malloc(sizeof(*chunks) * (k + m));
  for (int i = 0; i < k + m; i++) {
    chunks[i] = (unsigned char *) new_buffer(bytes, 0);
    for (int j = 0; j < bytes; j++)
      chunks[i][j] = (unsigned char) (j * 31 + i * 7 + (j >> 9));
  }
  matrix = malloc((size_t) (k + m) * k);
  tables = malloc((size_t) 32 * k * m);
  gf_gen_rs_matrix(matrix, k + m, k);
  ec_init_tables(k, m, matrix + k * k, tables);
  start = seconds();
  for (long i = 0; i < iterations; i++)
    ec_encode_data(bytes, k, m, tables, chunks, chunks + k);
  elapsed = seconds() - start;
  printf("coding_hash=%016lx", hash(chunks + k, m, bytes));
  if (argc > 5) printf(", %.1f MB/s of data", (double) k * bytes * iterations / elapsed / 1e6);
  printf("\n");
  return 0;
}

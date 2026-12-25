/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Reed-Solomon 7+3, Ceph's usual code, for one file: splits it into seven blocks and writes three
 * parity blocks to the standard output.
 *
 *   encode <file>
 */
#include <stdio.h>
#include <stdlib.h>

#include <jerasure.h>
#include <reed_sol.h>

enum { K = 7, M = 3, W = 8, CACHE_LINE = 64 };

static void fail(const char *what)
{
  perror(what);
  exit(1);
}

/* The bytes of a file and zeros up to K blocks of whole cache lines; *block is their size. */
static char *read_blocks(const char *name, int *block)
{
  FILE *file = fopen(name, "rb");
  long size;
  char *bytes;

  if (!file || fseek(file, 0, SEEK_END) || (size = ftell(file)) < 0)
    fail(name);
  rewind(file);
  *block = (size + K * CACHE_LINE - 1) / (K * CACHE_LINE) * CACHE_LINE;
  bytes = calloc(K, *block);
  if (!bytes || fread(bytes, 1, size, file) != (size_t) size)
    fail(name);
  fclose(file);
  return bytes;
}

int main(int argc, char **argv)
{
  char *data[K], *parity[M];
  int block, i;
  int *matrix = reed_sol_vandermonde_coding_matrix(K, M, W);

  if (argc != 2) {
    fprintf(stderr, "usage: encode <file>\n");
    return 2;
  }
  data[0] = read_blocks(argv[1], &block);
  for (i = 1; i < K; i++)
    data[i] = data[0] + (size_t) i * block;
  for (i = 0; i < M; i++)
    if (!(parity[i] = malloc(block)))
      fail("encode");

  jerasure_matrix_encode(K, M, W, matrix, data, parity, block);

  for (i = 0; i < M; i++)
    if (fwrite(parity[i], 1, block, stdout) != (size_t) block)
      fail("encode");
  return 0;
}

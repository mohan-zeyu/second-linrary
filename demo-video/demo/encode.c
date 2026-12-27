/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Encode a file with Reed-Solomon 7+3, the default code of Ceph's plugin jerasure: for every seven
 * data chunks of 4 KiB, write three coding chunks to the standard output.
 *
 *   encode <file>
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <jerasure.h>
#include <reed_sol.h>

enum { K = 7, M = 3, W = 8, CHUNK = 4096 };

static _Alignas(64) char data[K][CHUNK], coding[M][CHUNK];

static void fail(const char *what)
{
  perror(what);
  exit(1);
}

int main(int argc, char **argv)
{
  char *data_chunks[K], *coding_chunks[M];
  int *matrix = reed_sol_vandermonde_coding_matrix(K, M, W);
  FILE *file;
  size_t size;
  int i;

  if (argc != 2) {
    fprintf(stderr, "usage: encode <file>\n");
    return 2;
  }
  for (i = 0; i < K; i++)
    data_chunks[i] = data[i];
  for (i = 0; i < M; i++)
    coding_chunks[i] = coding[i];

  file = fopen(argv[1], "rb");
  if (!file) fail(argv[1]);
  setvbuf(file, NULL, _IONBF, 0); /* no copies: read into the chunks, and write from them */
  setvbuf(stdout, NULL, _IONBF, 0);
  while ((size = fread(data, 1, sizeof data, file)) > 0) {
    memset((char *) data + size, 0, sizeof data - size); /* the end of the last chunks */
    jerasure_matrix_encode(K, M, W, matrix, data_chunks, coding_chunks, CHUNK);
    if (fwrite(coding, sizeof coding, 1, stdout) != 1) fail("encode");
  }
  if (ferror(file)) fail(argv[1]);
  return 0;
}

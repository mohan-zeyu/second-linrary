/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * isal_oracle
 *
 * jerasure for w = 8 against Intel ISA-L, which has the same field, polynomial 0x11d: all products,
 * and the coding chunks of both libraries with the matrix of either.  ISA-L encodes with its
 * portable code and with what it chooses for the CPU, such as its RVV assembly.  jerasure decodes
 * what ISA-L has encoded.
 *
 * Writes a table to standard output: check,k,m,chunk,bytes_compared,mismatches.  Exit status 1 if
 * there are mismatches.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "common.h"
#include "erasure_code.h" /* of ISA-L */
#include "galois.h"
#include "jerasure.h"
#include "reed_sol.h"

/* ISA-L's portable code: in the library, but in no public header */
void ec_encode_data_base(int len, int srcs, int dests, unsigned char *tables, unsigned char **src,
                         unsigned char **dest);

#define MOST 16        /* chunks of a code */
#define ISAL_TABLES 32 /* bytes for each element of a matrix */

static long all_mismatches;

static void report(const char *name, int k, int m, int chunk, long compared, long mismatches)
{
  if (k == 0) {
    printf("%s,-,-,-,%ld,%ld\n", name, compared, mismatches);
  } else {
    printf("%s,%d,%d,%d,%ld,%ld\n", name, k, m, chunk, compared, mismatches);
  }
  all_mismatches += mismatches;
}

static void compare_products(void)
{
  long mismatches = 0;
  int a, b;

  for (a = 0; a < 256; a++) {
    for (b = 0; b < 256; b++) {
      mismatches += (gf_mul(a, b) != galois_single_multiply(a, b, 8));
    }
  }
  report("gf_mul_all_pairs", 0, 0, 0, 256 * 256, mismatches);
}

static void allocate_chunks(unsigned char **chunks, int n, int bytes)
{
  int i;

  for (i = 0; i < n; i++) {
    chunks[i] = aligned_alloc(64, bytes);
    random_bytes(chunks[i], bytes);
  }
}

static void free_chunks(unsigned char **chunks, int n)
{
  int i;

  for (i = 0; i < n; i++) {
    free(chunks[i]);
  }
}

static long different_bytes(unsigned char **a, unsigned char **b, int n, int bytes)
{
  long different = 0;
  int i, j;

  for (i = 0; i < n; i++) {
    for (j = 0; j < bytes; j++) {
      different += (a[i][j] != b[i][j]);
    }
  }
  return different;
}

/* The first m data chunks are lost and restored from coding chunks of ISA-L */
static long decode(int k, int m, int *matrix, int bytes, unsigned char **data,
                   unsigned char **coding)
{
  unsigned char *original[MOST];
  int erasures[MOST + 1], i;
  long mismatches;

  allocate_chunks(original, k, bytes);
  for (i = 0; i < k; i++) {
    memcpy(original[i], data[i], bytes);
  }
  for (i = 0; i < m; i++) {
    erasures[i] = i;
    memset(data[i], 0, bytes);
  }
  erasures[m] = -1;
  mismatches = (jerasure_matrix_decode(k, m, 8, matrix, 1, erasures, (char **) data,
                                       (char **) coding, bytes) != 0);
  for (i = 0; i < k; i++) {
    mismatches += (memcmp(data[i], original[i], bytes) != 0);
  }
  free_chunks(original, k);
  return mismatches;
}

static void compare_encoders(int k, int m, int bytes)
{
  unsigned char *data[MOST], *ours[MOST], *base[MOST], *chosen[MOST];
  unsigned char elements[MOST * MOST], tables[ISAL_TABLES * MOST * MOST];
  int *matrix = reed_sol_vandermonde_coding_matrix(k, m, 8), i;

  allocate_chunks(data, k, bytes);
  allocate_chunks(ours, m, bytes);
  allocate_chunks(base, m, bytes);
  allocate_chunks(chosen, m, bytes);

  /* jerasure's matrix in all encoders */
  for (i = 0; i < k * m; i++) {
    elements[i] = matrix[i];
  }
  ec_init_tables(k, m, elements, tables);
  jerasure_matrix_encode(k, m, 8, matrix, (char **) data, (char **) ours, bytes);
  ec_encode_data_base(bytes, k, m, tables, data, base);
  ec_encode_data(bytes, k, m, tables, data, chosen);
  report("rs_vand_jerasure_vs_isal_base", k, m, bytes, (long) m * bytes,
         different_bytes(ours, base, m, bytes));
  report("rs_vand_jerasure_vs_isal_dispatch", k, m, bytes, (long) m * bytes,
         different_bytes(ours, chosen, m, bytes));
  report("decode_jerasure_from_isal_parity", k, m, bytes, (long) k * bytes,
         decode(k, m, matrix, bytes, data, chosen));

  /* ISA-L's Cauchy matrix, which has the rows of the identity first */
  gf_gen_cauchy1_matrix(elements, k + m, k);
  for (i = 0; i < k * m; i++) {
    matrix[i] = elements[k * k + i];
  }
  ec_init_tables(k, m, elements + k * k, tables);
  jerasure_matrix_encode(k, m, 8, matrix, (char **) data, (char **) ours, bytes);
  ec_encode_data(bytes, k, m, tables, data, chosen);
  report("isal_cauchy_matrix_jerasure_vs_isal", k, m, bytes, (long) m * bytes,
         different_bytes(ours, chosen, m, bytes));

  free_chunks(data, k);
  free_chunks(ours, m);
  free_chunks(base, m);
  free_chunks(chosen, m);
  free(matrix);
}

int main(void)
{
  static const int codes[][2] = {{2, 2}, {4, 2}, {6, 3}, {7, 3}, {8, 3}, {10, 4}, {12, 4}};
  static const int sizes[] = {4096, 4096 + 64, 65536, 1 << 20};
  size_t i, j;

  start_random(1);
  printf("check,k,m,chunk,bytes_compared,mismatches\n");
  compare_products();
  for (i = 0; i < sizeof(codes) / sizeof(codes[0]); i++) {
    for (j = 0; j < sizeof(sizes) / sizeof(sizes[0]); j++) {
      compare_encoders(codes[i][0], codes[i][1], sizes[j]);
    }
  }
  fprintf(stderr, "isal_oracle: total mismatches %ld\n", all_mismatches);
  return all_mismatches != 0;
}

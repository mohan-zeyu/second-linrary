/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * jerasure_bench: encode and decode as Ceph does
 * (src/erasure-code/jerasure/ErasureCodeJerasure.cc).
 *
 *   jerasure_bench <count|time> <technique>[:enc|:dec] <k> <m> <w> <chunk> <iterations> [packet]
 *
 *   reed_sol_van    jerasure_matrix_encode and jerasure_matrix_decode(row_k_ones = 1) with a
 *                   Vandermonde matrix, Ceph's default
 *   reed_sol_r6_op  reed_sol_r6_encode (m = 2) and jerasure_matrix_decode
 *   cauchy_good     jerasure_schedule_encode and jerasure_schedule_decode_lazy(smart = 1), which
 *                   only XOR; packets of 2048 bytes unless packet says otherwise
 *
 * An iteration encodes k data chunks into m coding chunks, erases the first m data chunks, the most
 * expensive case, and decodes them.  ":enc" and ":dec" run only one of the two.  At the end the
 * data are compared with the original: "verify=OK", or "verify=FAIL" and exit status 1.  "time"
 * also prints the speeds in MB/s of data; with "count" the output does not depend on the time, so
 * that instructions can be counted (bench/counts.py).
 */
#include <string.h>

#include "cauchy.h"
#include "common.h"
#include "galois.h"
#include "jerasure.h"
#include "reed_sol.h"

enum technique { REED_SOL_VAN, REED_SOL_R6_OP, CAUCHY_GOOD, TECHNIQUES };
static const char *const technique_name[TECHNIQUES] = {"reed_sol_van", "reed_sol_r6_op",
                                                       "cauchy_good"};

typedef struct {
  enum technique technique;
  int encodes, decodes; /* what an iteration does */
  int k, m, w;
  int chunk, packet; /* bytes */
  int *matrix, *bitmatrix, **schedule;
  int *erasures;
  char **data, **coding, **original;
} Bench;

/* "<technique>[:enc|:dec]" */
static void read_technique(Bench *b, const char *text)
{
  size_t length = strcspn(text, ":");
  const char *phase = text + length;
  int t;

  for (t = 0; t < TECHNIQUES; t++)
    if (strlen(technique_name[t]) == length && strncmp(text, technique_name[t], length) == 0) break;
  b->encodes = strcmp(phase, ":dec") != 0;
  b->decodes = strcmp(phase, ":enc") != 0;
  if (t == TECHNIQUES || (*phase != '\0' && b->encodes && b->decodes)) {
    fprintf(stderr, "unknown technique %s\n", text);
    exit(2);
  }
  b->technique = t;
}

static void check_shape(const Bench *b)
{
  const char *problem = NULL;

  if (b->technique == CAUCHY_GOOD && b->chunk % (b->w * b->packet) != 0)
    problem = "the chunk has to be a multiple of w * packet";
  if (b->technique == REED_SOL_R6_OP && b->m != 2) problem = "reed_sol_r6_op has m = 2";
  if (problem != NULL) {
    fprintf(stderr, "%s\n", problem);
    exit(2);
  }
}

static void make_matrices(Bench *b)
{
  if (b->technique == CAUCHY_GOOD) {
    b->matrix = cauchy_good_general_coding_matrix(b->k, b->m, b->w);
    b->bitmatrix = jerasure_matrix_to_bitmatrix(b->k, b->m, b->w, b->matrix);
    b->schedule = jerasure_smart_bitmatrix_to_schedule(b->k, b->m, b->w, b->bitmatrix);
  } else if (b->technique == REED_SOL_R6_OP) {
    b->matrix = reed_sol_r6_coding_matrix(b->k, b->w);
  } else {
    b->matrix = reed_sol_vandermonde_coding_matrix(b->k, b->m, b->w);
  }
  if (b->matrix == NULL) {
    fprintf(stderr, "no coding matrix for these numbers\n");
    exit(3);
  }
}

static char **new_chunks(int n, int bytes)
{
  char **chunks = malloc(sizeof(char *) * n);

  for (int i = 0; i < n; i++)
    chunks[i] = new_buffer(bytes, 0);
  return chunks;
}

static void make_chunks(Bench *b)
{
  b->data = new_chunks(b->k, b->chunk);
  b->original = new_chunks(b->k, b->chunk);
  b->coding = new_chunks(b->m, b->chunk);
  for (int i = 0; i < b->k; i++)
    for (int j = 0; j < b->chunk; j++)
      b->original[i][j] = b->data[i][j] = (char) (j * 31 + i * 7 + (j >> 9));
  b->erasures = malloc(sizeof(int) * (b->m + 1));
  for (int i = 0; i < b->m; i++)
    b->erasures[i] = i;
  b->erasures[b->m] = -1;
}

static void encode(Bench *b)
{
  if (b->technique == CAUCHY_GOOD)
    jerasure_schedule_encode(b->k, b->m, b->w, b->schedule, b->data, b->coding, b->chunk,
                             b->packet);
  else if (b->technique == REED_SOL_R6_OP)
    reed_sol_r6_encode(b->k, b->w, b->data, b->coding, b->chunk);
  else
    jerasure_matrix_encode(b->k, b->m, b->w, b->matrix, b->data, b->coding, b->chunk);
}

static int decode(Bench *b)
{
  for (int i = 0; i < b->m; i++)
    memset(b->data[i], 0, b->chunk);
  if (b->technique == CAUCHY_GOOD)
    return jerasure_schedule_decode_lazy(b->k, b->m, b->w, b->bitmatrix, b->erasures, b->data,
                                         b->coding, b->chunk, b->packet, 1);
  return jerasure_matrix_decode(b->k, b->m, b->w, b->matrix, 1, b->erasures, b->data, b->coding,
                                b->chunk);
}

static unsigned long hash(const Bench *b)
{
  unsigned long h = 0;

  for (int i = 0; i < b->m; i++)
    for (int j = 0; j < b->chunk; j += 61)
      h = h * 131 + (unsigned char) b->coding[i][j];
  return h;
}

static void read_arguments(Bench *b, int argc, char **argv)
{
  if (argc < 8 || argc > 9 || (strcmp(argv[1], "count") != 0 && strcmp(argv[1], "time") != 0)) {
    fprintf(stderr,
            "usage: %s count|time reed_sol_van|reed_sol_r6_op|cauchy_good[:enc|:dec] "
            "k m w chunk iterations [packet]\n",
            argv[0]);
    exit(2);
  }
  read_technique(b, argv[2]);
  b->k = (int) number(argv[3], 1);
  b->m = (int) number(argv[4], 1);
  b->w = (int) number(argv[5], 1);
  b->chunk = (int) number(argv[6], 1);
  b->packet = argc > 8 ? (int) number(argv[8], 1) : 2048;
  check_shape(b);
}

int main(int argc, char **argv)
{
  Bench b = {0};
  double encoding = 0, decoding = 0, megabytes;
  long iterations;
  int wrong = 0;

  read_arguments(&b, argc, argv);
  iterations = number(argv[7], 1);
  make_matrices(&b);
  make_chunks(&b);
  if (!b.encodes) encode(&b); /* the decoder needs coding chunks */

  for (long i = 0; i < iterations; i++) {
    double start = seconds(), middle;
    if (b.encodes) encode(&b);
    middle = seconds();
    if (b.decodes) wrong |= decode(&b) != 0;
    encoding += middle - start;
    decoding += seconds() - middle;
  }

  for (int i = 0; i < b.k; i++)
    wrong |= memcmp(b.data[i], b.original[i], b.chunk) != 0;
  printf("tech=%s k=%d m=%d w=%d chunk=%d iters=%ld", argv[2], b.k, b.m, b.w, b.chunk, iterations);
  if (strcmp(argv[1], "time") == 0) {
    megabytes = (double) b.k * b.chunk * iterations / 1e6;
    printf(" encode_MB/s=%.1f decode_MB/s=%.1f", b.encodes ? megabytes / encoding : 0,
           b.decodes ? megabytes / decoding : 0);
  }
  printf(" verify=%s coding_hash=%lx\n", wrong ? "FAIL" : "OK", hash(&b));
  return wrong;
}

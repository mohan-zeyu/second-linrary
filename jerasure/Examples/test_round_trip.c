/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Encodes, loses every combination of up to m devices, decodes and compares: small codes with every
 * encoder and decoder of jerasure, also for a caller who wants only one of the lost devices back.
 * Exit status 1 if a device differs.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cauchy.h"
#include "jerasure.h"
#include "liberation.h"
#include "reed_sol.h"

#define DEVICES 8 /* the most in a code */
#define PACKET 48 /* bytes */
#define STRIPES 3 /* of w packets, in a device */
#define LONGS (32 * PACKET * STRIPES / sizeof(long))

typedef struct {
  const char *name;
  int k, m, w;
  int first_row_of_ones; /* coding device 0 is the XOR of the data devices */
  int *matrix;           /* or its bitmatrix */
} code_t;

/* ptrs: the k data devices, then the m coding devices */
typedef void encoder_t(const code_t *c, char **ptrs, int size);
typedef int decoder_t(const code_t *c, int *erasures, char **ptrs, int size);

static long original[DEVICES][LONGS], repaired[DEVICES][LONGS];
static int decoded, failed;

/* Loses the devices that have a bit in lost and decodes.  If only_one, the caller wants only the
   first of them back and passes NULL for the others. */
static void round_trip(const code_t *c, decoder_t *decode, int lost, int only_one)
{
  const int devices = c->k + c->m, size = c->w * PACKET * STRIPES;
  int erasures[DEVICES + 1];
  char *ptrs[DEVICES];
  int i, n = 0, is_right;

  memcpy(repaired, original, sizeof(repaired));
  for (i = 0; i < devices; i++) {
    ptrs[i] = (char *) repaired[i];
    if ((lost >> i & 1) == 0) continue;
    memset(ptrs[i], 0xff, size);
    if (only_one && n > 0) ptrs[i] = NULL;
    erasures[n++] = i;
  }
  erasures[n] = -1;
  if (n > c->m) return;

  is_right = (decode(c, erasures, ptrs, size) == 0);
  for (i = 0; i < devices; i++) {
    if (ptrs[i] != NULL && memcmp(repaired[i], original[i], size) != 0) is_right = 0;
  }
  decoded++;
  if (is_right) return;
  failed++;
  printf("%s, k = %d, m = %d, w = %d: wrong after the loss of devices %#x%s\n", c->name, c->k, c->m,
         c->w, lost, only_one ? ", of which one is wanted" : "");
}

static void every_loss(const code_t *c, decoder_t *decode, int only_one)
{
  int lost;

  for (lost = 0; lost < 1 << (c->k + c->m); lost++) {
    round_trip(c, decode, lost, only_one);
  }
}

static void encode_random_data(const code_t *c, encoder_t *encode)
{
  char *ptrs[DEVICES], *data = (char *) original;
  size_t i;

  for (i = 0; i < sizeof(original); i++) {
    data[i] = rand() >> 8;
  }
  for (i = 0; i < DEVICES; i++) {
    ptrs[i] = (char *) original[i];
  }
  encode(c, ptrs, c->w * PACKET * STRIPES);
}

/* ---- codes with a matrix ---- */

static void encode_matrix(const code_t *c, char **ptrs, int size)
{
  jerasure_matrix_encode(c->k, c->m, c->w, c->matrix, ptrs, ptrs + c->k, size);
}

static void encode_raid6(const code_t *c, char **ptrs, int size)
{
  reed_sol_r6_encode(c->k, c->w, ptrs, ptrs + c->k, size);
}

static int decode_matrix(const code_t *c, int *erasures, char **ptrs, int size)
{
  return jerasure_matrix_decode(c->k, c->m, c->w, c->matrix, c->first_row_of_ones, erasures, ptrs,
                                ptrs + c->k, size);
}

static void try_matrix(const char *name, int k, int m, int w, int *matrix, encoder_t *encode)
{
  const code_t code = {name, k, m, w, 1, matrix};

  encode_random_data(&code, encode);
  every_loss(&code, decode_matrix, 0);
  every_loss(&code, decode_matrix, 1);
  free(matrix);
}

/* ---- codes with a bitmatrix ---- */

static void encode_bitmatrix(const code_t *c, char **ptrs, int size)
{
  jerasure_bitmatrix_encode(c->k, c->m, c->w, c->matrix, ptrs, ptrs + c->k, size, PACKET);
}

static void encode_dumb_schedule(const code_t *c, char **ptrs, int size)
{
  int **schedule = jerasure_dumb_bitmatrix_to_schedule(c->k, c->m, c->w, c->matrix);

  jerasure_schedule_encode(c->k, c->m, c->w, schedule, ptrs, ptrs + c->k, size, PACKET);
  jerasure_free_schedule(schedule);
}

static void encode_smart_schedule(const code_t *c, char **ptrs, int size)
{
  int **schedule = jerasure_smart_bitmatrix_to_schedule(c->k, c->m, c->w, c->matrix);

  jerasure_schedule_encode(c->k, c->m, c->w, schedule, ptrs, ptrs + c->k, size, PACKET);
  jerasure_free_schedule(schedule);
}

static int decode_bitmatrix(const code_t *c, int *erasures, char **ptrs, int size)
{
  return jerasure_bitmatrix_decode(c->k, c->m, c->w, c->matrix, c->first_row_of_ones, erasures,
                                   ptrs, ptrs + c->k, size, PACKET);
}

static int decode_dumb_schedule(const code_t *c, int *erasures, char **ptrs, int size)
{
  return jerasure_schedule_decode_lazy(c->k, c->m, c->w, c->matrix, erasures, ptrs, ptrs + c->k,
                                       size, PACKET, 0);
}

static int decode_smart_schedule(const code_t *c, int *erasures, char **ptrs, int size)
{
  return jerasure_schedule_decode_lazy(c->k, c->m, c->w, c->matrix, erasures, ptrs, ptrs + c->k,
                                       size, PACKET, 1);
}

static int decode_schedule_cache(const code_t *c, int *erasures, char **ptrs, int size)
{
  int ***cache = jerasure_generate_schedule_cache(c->k, c->m, c->w, c->matrix, 1);
  int status = jerasure_schedule_decode_cache(c->k, c->m, c->w, cache, erasures, ptrs, ptrs + c->k,
                                              size, PACKET);

  jerasure_free_schedule_cache(c->k, c->m, cache);
  return status;
}

static void try_bitmatrix(const char *name, int k, int m, int w, int first_row_of_ones,
                          int *bitmatrix)
{
  encoder_t *const encoders[] = {encode_bitmatrix, encode_dumb_schedule, encode_smart_schedule};
  const code_t code = {name, k, m, w, first_row_of_ones, bitmatrix};
  int i;

  for (i = 0; i < 3; i++) {
    encode_random_data(&code, encoders[i]);
    every_loss(&code, decode_bitmatrix, 0);
    every_loss(&code, decode_bitmatrix, 1);
    every_loss(&code, decode_dumb_schedule, 0);
    every_loss(&code, decode_smart_schedule, 0);
    if (m == 2) every_loss(&code, decode_schedule_cache, 0);
  }
  free(bitmatrix);
}

static void try_cauchy(const char *name, int k, int m, int w, int first_row_of_ones, int *matrix)
{
  try_bitmatrix(name, k, m, w, first_row_of_ones, jerasure_matrix_to_bitmatrix(k, m, w, matrix));
  free(matrix);
}

int main(void)
{
  static const int widths[] = {8, 16, 32};
  int i, w;

  for (i = 0; i < 3; i++) {
    w = widths[i];
    try_matrix("reed_sol_van", 5, 3, w, reed_sol_vandermonde_coding_matrix(5, 3, w), encode_matrix);
    try_matrix("reed_sol_r6_op", 4, 2, w, reed_sol_r6_coding_matrix(4, w), encode_raid6);
  }
  try_cauchy("cauchy_orig", 4, 3, 4, 0, cauchy_original_coding_matrix(4, 3, 4));
  try_cauchy("cauchy_good", 5, 3, 8, 1, cauchy_good_general_coding_matrix(5, 3, 8));
  try_bitmatrix("liberation", 5, 2, 5, 1, liberation_coding_bitmatrix(5, 5));
  try_bitmatrix("blaum_roth", 6, 2, 6, 1, blaum_roth_coding_bitmatrix(6, 6));
  try_bitmatrix("liber8tion", 6, 2, 8, 1, liber8tion_coding_bitmatrix(6));

  printf("test_round_trip: %d losses repaired, %d failed\n", decoded - failed, failed);
  return failed > 0;
}

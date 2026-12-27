/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * ec_shapes: the calls that Ceph and liberasurecode (OpenStack Swift) make into jerasure, one kind
 * per run, repeated.
 *
 *   ec_shapes <operation> <k> <m> <w> <bytes> <repetitions> [devices [packet [offset]]]
 *
 *   encode       jerasure_matrix_encode                   Ceph reed_sol_van, Swift jerasure_rs_vand
 *   decode       jerasure_matrix_decode(row_k_ones = 1)   both; computes every device of the list
 *   clay         the same; the calls of Ceph's clay plugin, see bench/clay_calls.py
 *   repair       the same, but only the first device of the list is wanted
 *   reconstruct  jerasure_make_decoding_matrix and jerasure_matrix_dotprod for the first device of
 *                the list                                 Swift
 *   delta        one data region changes: XOR of old and new, then every coding region is updated
 *                                                         Ceph encode_delta and apply_delta
 *   raid6        reed_sol_r6_encode (m = 2)               Ceph reed_sol_r6_op
 *   local        jerasure_matrix_encode; every coding region is the XOR of its own k/m data regions
 *                                                         locally repairable codes
 *   unlocal      jerasure_matrix_decode(row_k_ones = 0) of that
 *   schedule     jerasure_schedule_encode                 Ceph cauchy_good
 *   unschedule   jerasure_schedule_decode_lazy(smart = 1) Ceph cauchy_good
 *   bits         jerasure_bitmatrix_encode                Swift jerasure_rs_cauchy
 *   unbits       jerasure_bitmatrix_decode(row_k_ones = 0) Swift jerasure_rs_cauchy
 *   multiply     galois_wNN_region_multiply, added to the destination
 *   xor          galois_region_xor
 *
 * devices is a list such as 0,1,8: data 0 to k-1, coding k to k+m-1.  Every buffer begins offset
 * bytes behind a page boundary: Ceph's buffers are page aligned, those of liberasurecode begin
 * behind a header of 80 bytes.  At the end the regions are compared with those of a separate
 * encode: "ok", or "WRONG RESULT" and exit status 1.
 */
#include <string.h>

#include "cauchy.h"
#include "common.h"
#include "galois.h"
#include "jerasure.h"
#include "reed_sol.h"

/* jerasure_matrix_decode() leaves out an erased device whose pointer is NULL.  Versions before 2.0
   have no such rule and get buffers for all of them; the build sets 0 for these. */
#ifndef SKIPS_NULL
#  define SKIPS_NULL 1
#endif

#define MAX_DEVICES 64

typedef struct {
  int k, m, w;
  int bytes;                             /* of every region */
  int packet;                            /* bytes, for bit matrices and schedules */
  char *device[MAX_DEVICES];             /* data, then coding */
  char *truth[MAX_DEVICES];              /* what they have to contain at the end */
  int erased[MAX_DEVICES + 1], n_erased; /* the list of devices, with -1 at its end */
  int *matrix, *bitmatrix, **schedule;
} Code;

/* ---- the operations; each returns 0 if jerasure reports no error ---- */

static int encode(Code *c, long repetitions)
{
  while (repetitions-- > 0)
    jerasure_matrix_encode(c->k, c->m, c->w, c->matrix, c->device, c->device + c->k, c->bytes);
  return 0;
}

static int decode_matrix(Code *c, int row_k_ones, char **device, long repetitions)
{
  int error = 0;

  while (repetitions-- > 0)
    error |= jerasure_matrix_decode(c->k, c->m, c->w, c->matrix, row_k_ones, c->erased, device,
                                    device + c->k, c->bytes);
  return error;
}

static int decode(Code *c, long repetitions)
{
  return decode_matrix(c, 1, c->device, repetitions);
}

static int decode_local(Code *c, long repetitions)
{
  return decode_matrix(c, 0, c->device, repetitions);
}

static int repair(Code *c, long repetitions)
{
  char *wanted[MAX_DEVICES];

  memcpy(wanted, c->device, sizeof wanted);
  for (int i = 1; SKIPS_NULL && i < c->n_erased; i++)
    wanted[c->erased[i]] = NULL;
  return decode_matrix(c, 1, wanted, repetitions);
}

static int reconstruct(Code *c, long repetitions)
{
  int error = 0, device = c->erased[0];

  while (repetitions-- > 0) {
    int *sources = malloc(sizeof(int) * c->k);
    int *decoding = malloc(sizeof(int) * c->k * c->k);
    int *is_erased = jerasure_erasures_to_erased(c->k, c->m, c->erased);

    error |=
        jerasure_make_decoding_matrix(c->k, c->m, c->w, c->matrix, is_erased, decoding, sources);
    jerasure_matrix_dotprod(c->k, c->w, decoding + device * c->k, sources, device, c->device,
                            c->device + c->k, c->bytes);
    free(sources);
    free(decoding);
    free(is_erased);
  }
  return error;
}

/* to += by * from */
static void add_product(int w, char *from, int by, int bytes, char *to)
{
  if (w == 8)
    galois_w08_region_multiply(from, by, bytes, to, 1);
  else if (w == 16)
    galois_w16_region_multiply(from, by, bytes, to, 1);
  else
    galois_w32_region_multiply(from, by, bytes, to, 1);
}

static int delta(Code *c, long repetitions)
{
  char *fresh = new_buffer(c->bytes, 0), *change = new_buffer(c->bytes, 0);
  int device = c->erased[0];

  for (int i = 0; i < c->bytes; i++)
    fresh[i] = (char) (i * 7);
  while (repetitions-- > 0) {
    memcpy(change, c->device[device], c->bytes);
    galois_region_xor(fresh, change, c->bytes);
    for (int row = 0; row < c->m; row++) {
      int by = c->matrix[row * c->k + device];
      if (by == 1)
        galois_region_xor(change, c->device[c->k + row], c->bytes);
      else
        add_product(c->w, change, by, c->bytes, c->device[c->k + row]);
    }
  }
  return 0;
}

static int raid6(Code *c, long repetitions)
{
  int done = 1;

  while (repetitions-- > 0)
    done &= reed_sol_r6_encode(c->k, c->w, c->device, c->device + c->k, c->bytes);
  return !done;
}

static int encode_schedule(Code *c, long repetitions)
{
  while (repetitions-- > 0)
    jerasure_schedule_encode(c->k, c->m, c->w, c->schedule, c->device, c->device + c->k, c->bytes,
                             c->packet);
  return 0;
}

static int decode_schedule(Code *c, long repetitions)
{
  int error = 0;

  while (repetitions-- > 0)
    error |= jerasure_schedule_decode_lazy(c->k, c->m, c->w, c->bitmatrix, c->erased, c->device,
                                           c->device + c->k, c->bytes, c->packet, 1);
  return error;
}

static int encode_bits(Code *c, long repetitions)
{
  while (repetitions-- > 0)
    jerasure_bitmatrix_encode(c->k, c->m, c->w, c->bitmatrix, c->device, c->device + c->k, c->bytes,
                              c->packet);
  return 0;
}

static int decode_bits(Code *c, long repetitions)
{
  int error = 0;

  while (repetitions-- > 0)
    error |= jerasure_bitmatrix_decode(c->k, c->m, c->w, c->bitmatrix, 0, c->erased, c->device,
                                       c->device + c->k, c->bytes, c->packet);
  return error;
}

static int multiply(Code *c, long repetitions)
{
  for (long r = 0; r < repetitions; r++)
    add_product(c->w, c->device[0], (int) (2 + r % 100), c->bytes, c->device[1]);
  return 0;
}

static int xor_region(Code *c, long repetitions)
{
  while (repetitions-- > 0)
    galois_region_xor(c->device[0], c->device[1], c->bytes);
  return 0;
}

/* ---- set-up ---- */

enum matrix { VANDERMONDE, RAID6, LOCAL, CAUCHY_SCHEDULE, CAUCHY_BITS };

static const struct operation {
  const char *name;
  int (*run)(Code *c, long repetitions);
  enum matrix matrix;
  int changes; /* the regions are not those of an encode afterwards */
} operations[] = {{"encode", encode, VANDERMONDE, 0},
                  {"decode", decode, VANDERMONDE, 0},
                  {"clay", decode, VANDERMONDE, 0},
                  {"repair", repair, VANDERMONDE, 0},
                  {"reconstruct", reconstruct, VANDERMONDE, 0},
                  {"delta", delta, VANDERMONDE, 1},
                  {"raid6", raid6, RAID6, 0},
                  {"local", encode, LOCAL, 0},
                  {"unlocal", decode_local, LOCAL, 0},
                  {"schedule", encode_schedule, CAUCHY_SCHEDULE, 0},
                  {"unschedule", decode_schedule, CAUCHY_SCHEDULE, 0},
                  {"bits", encode_bits, CAUCHY_BITS, 0},
                  {"unbits", decode_bits, CAUCHY_BITS, 0},
                  {"multiply", multiply, VANDERMONDE, 1},
                  {"xor", xor_region, VANDERMONDE, 1}};

static const struct operation *find_operation(const char *name)
{
  for (size_t i = 0; i < sizeof operations / sizeof *operations; i++)
    if (strcmp(name, operations[i].name) == 0) return operations + i;
  fprintf(stderr, "unknown operation %s\n", name);
  exit(2);
}

/* Row i of a code of local parities has ones for data regions i * k/m to (i + 1) * k/m - 1. */
static int *local_parities(int k, int m)
{
  int *matrix = malloc(sizeof(int) * k * m);

  for (int i = 0; i < k * m; i++)
    matrix[i] = i % k * m / k == i / k;
  return matrix;
}

static void make_matrices(Code *c, enum matrix matrix)
{
  switch (matrix) {
    case VANDERMONDE:
      c->matrix = reed_sol_vandermonde_coding_matrix(c->k, c->m, c->w);
      break;
    case RAID6:
      c->matrix = reed_sol_r6_coding_matrix(c->k, c->w);
      break;
    case LOCAL:
      c->matrix = local_parities(c->k, c->m);
      break;
    case CAUCHY_SCHEDULE:
      c->matrix = cauchy_good_general_coding_matrix(c->k, c->m, c->w);
      break;
    case CAUCHY_BITS:
      c->matrix = cauchy_original_coding_matrix(c->k, c->m, c->w);
      break;
  }
  if (matrix == CAUCHY_SCHEDULE || matrix == CAUCHY_BITS)
    c->bitmatrix = jerasure_matrix_to_bitmatrix(c->k, c->m, c->w, c->matrix);
  if (matrix == CAUCHY_SCHEDULE)
    c->schedule = jerasure_smart_bitmatrix_to_schedule(c->k, c->m, c->w, c->bitmatrix);
}

/* Data, and the coding regions that belong to them. */
static void make_regions(Code *c, enum matrix matrix, int offset)
{
  for (int i = 0; i < c->k + c->m; i++) {
    c->device[i] = new_buffer(c->bytes, offset);
    c->truth[i] = new_buffer(c->bytes, offset);
    fill(c->device[i], c->bytes, i);
  }
  if (matrix == CAUCHY_SCHEDULE)
    encode_schedule(c, 1);
  else if (matrix == CAUCHY_BITS)
    encode_bits(c, 1);
  else
    encode(c, 1);
  for (int i = 0; i < c->k + c->m; i++)
    memcpy(c->truth[i], c->device[i], c->bytes);
}

static void read_devices(Code *c, const char *list)
{
  char *copy = strdup(list);

  for (char *t = strtok(copy, ","); t != NULL && c->n_erased < MAX_DEVICES; t = strtok(NULL, ","))
    c->erased[c->n_erased++] = (int) number(t, 0);
  c->erased[c->n_erased] = -1;
  free(copy);
}

static int is_possible(const Code *c, enum matrix matrix)
{
  if (c->k + c->m > MAX_DEVICES || (matrix == RAID6 && c->m != 2)) return 0;
  for (int i = 0; i < c->n_erased; i++)
    if (c->erased[i] >= c->k + c->m) return 0;
  return (matrix != CAUCHY_SCHEDULE && matrix != CAUCHY_BITS) || c->bytes % (c->w * c->packet) == 0;
}

int main(int argc, char **argv)
{
  Code c = {.packet = 2048};
  const struct operation *operation;
  const char *devices = argc > 7 ? argv[7] : "0";
  long repetitions;
  double start, elapsed;
  int offset, wrong;

  if (argc < 7 || argc > 10) {
    fprintf(stderr, "usage: %s operation k m w bytes repetitions [devices [packet [offset]]]\n",
            argv[0]);
    return 2;
  }
  operation = find_operation(argv[1]);
  c.k = (int) number(argv[2], 1);
  c.m = (int) number(argv[3], 1);
  c.w = (int) number(argv[4], 1);
  c.bytes = (int) number(argv[5], 1);
  repetitions = number(argv[6], 1);
  read_devices(&c, devices);
  if (argc > 8) c.packet = (int) number(argv[8], 1);
  offset = argc > 9 ? (int) number(argv[9], 0) : 0;
  if (!is_possible(&c, operation->matrix)) {
    fprintf(stderr, "%s is not possible with these numbers\n", argv[1]);
    return 2;
  }

  make_matrices(&c, operation->matrix);
  make_regions(&c, operation->matrix, offset);
  start = seconds();
  wrong = operation->run(&c, repetitions) != 0;
  elapsed = seconds() - start;
  for (int i = 0; !operation->changes && i < c.k + c.m; i++)
    wrong |= memcmp(c.device[i], c.truth[i], c.bytes) != 0;
  printf("%s k=%d m=%d w=%d bytes=%d devices=%s: %s, %.1f MB/s of data\n", operation->name, c.k,
         c.m, c.w, c.bytes, argc > 7 ? devices : "-", wrong ? "WRONG RESULT" : "ok",
         (double) c.k * c.bytes * repetitions / elapsed / 1e6);
  return wrong;
}

/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * ec_setup: the functions of jerasure that prepare encoding and decoding, and the region functions
 * that ec_shapes does not call, one kind per run, repeated.  They have no vector code.
 *
 *   ec_setup <function> <k> <m> <w> <bytes> <repetitions>
 *
 *   vandermonde  reed_sol_vandermonde_coding_matrix
 *   cauchy       cauchy_good_general_coding_matrix
 *   invert       jerasure_invert_matrix of a k x k Cauchy matrix
 *   smart, dumb  jerasure_{smart,dumb}_bitmatrix_to_schedule of the bit matrix of cauchy_good
 *   cache        jerasure_generate_schedule_cache of the same (m = 2)
 *   parity       jerasure_do_parity over k regions
 *   double       reed_sol_galois_wNN_region_multby_2
 *
 * Prints a check sum of what one more call returns: two versions of the library must agree on it.
 */
#include <string.h>

#include "cauchy.h"
#include "common.h"
#include "galois.h"
#include "jerasure.h"
#include "reed_sol.h"

#define MAX_DEVICES 64

typedef struct {
  int k, m, w;
  int bytes;                 /* of every region */
  char *device[MAX_DEVICES]; /* data, then coding */
  int *bitmatrix;            /* of the code cauchy_good */
  int *square;               /* the matrix that is inverted */
} Code;

static int checking; /* 1 in the last call: add up what it returns */
static uint32_t check_sum;

static void add(const int *values, int n)
{
  for (int i = 0; checking && i < n; i++)
    check_sum = check_sum * 31 + (uint32_t) values[i];
}

/* A schedule is a list of operations of five numbers that ends with a negative one. */
static void add_schedule(int **schedule)
{
  for (int i = 0; checking && schedule[i][0] >= 0; i++)
    add(schedule[i], 5);
}

static void vandermonde(Code *c)
{
  int *matrix = reed_sol_vandermonde_coding_matrix(c->k, c->m, c->w);

  add(matrix, c->k * c->m);
  free(matrix);
}

static void cauchy(Code *c)
{
  int *matrix = cauchy_good_general_coding_matrix(c->k, c->m, c->w);

  add(matrix, c->k * c->m);
  free(matrix);
}

static void invert(Code *c)
{
  static int work[MAX_DEVICES * MAX_DEVICES], inverse[MAX_DEVICES * MAX_DEVICES];
  int error;

  memcpy(work, c->square, sizeof(int) * c->k * c->k);
  error = jerasure_invert_matrix(work, inverse, c->k, c->w);
  add(&error, 1);
  add(inverse, c->k * c->k);
}

static void smart(Code *c)
{
  int **schedule = jerasure_smart_bitmatrix_to_schedule(c->k, c->m, c->w, c->bitmatrix);

  add_schedule(schedule);
  jerasure_free_schedule(schedule);
}

static void dumb(Code *c)
{
  int **schedule = jerasure_dumb_bitmatrix_to_schedule(c->k, c->m, c->w, c->bitmatrix);

  add_schedule(schedule);
  jerasure_free_schedule(schedule);
}

static void cache(Code *c)
{
  int ***schedules = jerasure_generate_schedule_cache(c->k, c->m, c->w, c->bitmatrix, 1);

  add_schedule(schedules[1]); /* for the loss of devices 0 and 1 */
  jerasure_free_schedule_cache(c->k, c->m, schedules);
}

static void parity(Code *c)
{
  jerasure_do_parity(c->k, c->device, c->device[c->k], c->bytes);
}

static void times_2(Code *c)
{
  if (c->w == 8)
    reed_sol_galois_w08_region_multby_2(c->device[0], c->bytes);
  else if (c->w == 16)
    reed_sol_galois_w16_region_multby_2(c->device[0], c->bytes);
  else
    reed_sol_galois_w32_region_multby_2(c->device[0], c->bytes);
}

static const struct function {
  const char *name;
  void (*call)(Code *c);
} functions[] = {{"vandermonde", vandermonde},
                 {"cauchy", cauchy},
                 {"invert", invert},
                 {"smart", smart},
                 {"dumb", dumb},
                 {"cache", cache},
                 {"parity", parity},
                 {"double", times_2}};

static const struct function *find_function(const char *name)
{
  for (size_t i = 0; i < sizeof functions / sizeof *functions; i++)
    if (strcmp(name, functions[i].name) == 0) return functions + i;
  fprintf(stderr, "unknown function %s\n", name);
  exit(2);
}

static void prepare(Code *c)
{
  int *matrix = cauchy_good_general_coding_matrix(c->k, c->m, c->w);

  c->bitmatrix = jerasure_matrix_to_bitmatrix(c->k, c->m, c->w, matrix);
  free(matrix);
  c->square = malloc(sizeof(int) * c->k * c->k);
  for (int i = 0; i < c->k * c->k; i++)
    c->square[i] = galois_single_divide(1, (i / c->k) ^ (c->k + i % c->k), c->w);
  for (int i = 0; i < c->k + c->m; i++) {
    c->device[i] = new_buffer(c->bytes, 0);
    fill(c->device[i], c->bytes, i);
  }
}

int main(int argc, char **argv)
{
  Code c;
  const struct function *function;
  long repetitions;

  if (argc != 7) {
    fprintf(stderr, "usage: %s function k m w bytes repetitions\n", argv[0]);
    return 2;
  }
  function = find_function(argv[1]);
  c.k = (int) number(argv[2], 1);
  c.m = (int) number(argv[3], 1);
  c.w = (int) number(argv[4], 1);
  c.bytes = (int) number(argv[5], 1);
  repetitions = number(argv[6], 0);
  if (c.k + c.m > MAX_DEVICES) {
    fprintf(stderr, "at most %d devices\n", MAX_DEVICES);
    return 2;
  }

  prepare(&c);
  while (repetitions-- > 0)
    function->call(&c);
  checking = 1;
  function->call(&c);
  for (int i = 0; i < c.k + c.m; i++)
    for (int j = 0; j < c.bytes; j++)
      check_sum = check_sum * 31 + (uint32_t) c.device[i][j];
  printf("%s k=%d m=%d w=%d bytes=%d: %08x\n", function->name, c.k, c.m, c.w, c.bytes,
         (unsigned) check_sum);
  return 0;
}

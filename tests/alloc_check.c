/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * alloc_check [seed] [cases] [test[:number]]
 *
 * jerasure when memory runs out.  Every function that allocates memory is called again and again,
 * and each time another one of its allocations fails.  It must report the error, or do without that
 * memory and give the right result; and it must not leave any memory behind, nor write behind the
 * end of a block.
 *
 * Linked with -Wl,--wrap=malloc,--wrap=calloc,--wrap=free.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cauchy.h"
#include "common.h"
#include "galois.h"
#include "jerasure.h"
#include "liberation.h"
#include "reed_sol.h"

/* ---- allocations that fail, and blocks that are watched ---- */

void *__real_malloc(size_t bytes);
void __real_free(void *p);

static long until_failure = -1; /* allocations before the one that fails; -1: none fails */
static long blocks;             /* that are in use */
static long overrun;            /* blocks behind whose end something was written */

/* A block has its size in front of it and a guard behind it */
#define HEADER 16 /* bytes, a multiple of the alignment that malloc() guarantees */
#define GUARD 64  /* bytes */

static const unsigned char guard[GUARD] = "written over by nobody";

void *__wrap_malloc(size_t bytes)
{
  char *p;

  if (until_failure >= 0 && until_failure-- == 0) return NULL;
  p = __real_malloc(HEADER + bytes + GUARD);
  if (p == NULL) return NULL;
  blocks++;
  memcpy(p, &bytes, sizeof(bytes));
  memcpy(p + HEADER + bytes, guard, GUARD);
  return p + HEADER;
}

void *__wrap_calloc(size_t n, size_t bytes)
{
  void *p = __wrap_malloc(n * bytes);

  if (p != NULL) memset(p, 0, n * bytes);
  return p;
}

void __wrap_free(void *p)
{
  size_t bytes;

  if (p == NULL) return;
  blocks--;
  memcpy(&bytes, (char *) p - HEADER, sizeof(bytes));
  overrun += (memcmp((char *) p + bytes, guard, GUARD) != 0);
  __real_free((char *) p - HEADER);
}

/* ---- the functions ---- */

/* The arguments for all of them */
static int k, m, w, size, packetsize;
static int *matrix, *bitmatrix, **schedule;
static int ids[MAX_REGIONS], erasures[MAX_REGIONS];
static regions_t devices, expected;
static char **data = devices.region, **coding;

/* Every function returns 1 if it has done its work, and 0 if it has reported an error */

static int is_made(int *array)
{
  const int made = (array != NULL);

  free(array);
  return made;
}

static int is_schedule(int **operations)
{
  if (operations == NULL) return 0;
  jerasure_free_schedule(operations);
  return 1;
}

static int dumb_schedule(void)
{
  return is_schedule(jerasure_dumb_bitmatrix_to_schedule(k, m, w, bitmatrix));
}

static int smart_schedule(void)
{
  return is_schedule(jerasure_smart_bitmatrix_to_schedule(k, m, w, bitmatrix));
}

/* A schedule that there was no memory for is missing in the cache: the decoder must say so */
static int schedule_cache(void)
{
  int ***cache = jerasure_generate_schedule_cache(k, m, w, bitmatrix, 1);
  int result;

  if (cache == NULL) return 0;
  result = jerasure_schedule_decode_cache(k, m, w, cache, erasures, data, coding, size, packetsize);
  jerasure_free_schedule_cache(k, m, cache);
  return result == 0;
}

static int decode_lazy_dumb(void)
{
  return jerasure_schedule_decode_lazy(k, m, w, bitmatrix, erasures, data, coding, size, packetsize,
                                       0) == 0;
}

static int decode_lazy_smart(void)
{
  return jerasure_schedule_decode_lazy(k, m, w, bitmatrix, erasures, data, coding, size, packetsize,
                                       1) == 0;
}

static int decode_bitmatrix(void)
{
  return jerasure_bitmatrix_decode(k, m, w, bitmatrix, 0, erasures, data, coding, size,
                                   packetsize) == 0;
}

static int decode_matrix(void)
{
  return jerasure_matrix_decode(k, m, w, matrix, 1, erasures, data, coding, size) == 0;
}

static int encode_parity(void)
{
  jerasure_do_parity(k, data, coding[0], size);
  return 1;
}

static int encode_matrix(void)
{
  jerasure_matrix_encode(k, m, w, matrix, data, coding, size);
  return 1;
}

static int encode_bitmatrix(void)
{
  jerasure_bitmatrix_encode(k, m, w, bitmatrix, data, coding, size, packetsize);
  return 1;
}

static int encode_schedule(void)
{
  jerasure_schedule_encode(k, m, w, schedule, data, coding, size, packetsize);
  return 1;
}

static int matrix_dotprods(void)
{
  int i;

  for (i = 0; i < m; i++) {
    jerasure_matrix_dotprod(k, w, matrix + i * k, ids, k + i, data, coding, size);
  }
  return 1;
}

static int bitmatrix_dotprods(void)
{
  int i;

  for (i = 0; i < m; i++) {
    jerasure_bitmatrix_dotprod(k, w, bitmatrix + i * k * w * w, ids, k + i, data, coding, size,
                               packetsize);
  }
  return 1;
}

static int multiply_matrices(void)
{
  return is_made(jerasure_matrix_multiply(matrix, matrix, m, k, k < m ? k : m, k, w));
}

static int make_bitmatrix(void)
{
  return is_made(jerasure_matrix_to_bitmatrix(k, m, w, matrix));
}

static int make_vandermonde(void)
{
  return is_made(reed_sol_vandermonde_coding_matrix(k, m, w));
}

static int make_raid6(void)
{
  return is_made(reed_sol_r6_coding_matrix(k, w));
}

static int make_cauchy_good(void)
{
  return is_made(cauchy_good_general_coding_matrix(k, m, w));
}

static int make_cauchy_original(void)
{
  return is_made(cauchy_original_coding_matrix(k, m, w));
}

static int make_liberation(void)
{
  return is_made(liberation_coding_bitmatrix(k < 7 ? k : 7, 7));
}

static int make_blaum_roth(void)
{
  return is_made(blaum_roth_coding_bitmatrix(k < 6 ? k : 6, 6));
}

static int make_liber8tion(void)
{
  return is_made(liber8tion_coding_bitmatrix(k < 8 ? k : 8));
}

/* What a function does with the regions of the devices */
typedef enum {
  NOTHING,
  PARITY,
  ENCODE_WITH_MATRIX,
  DECODE_WITH_MATRIX,
  ENCODE_WITH_BITMATRIX,
  DECODE_WITH_BITMATRIX
} work_t;

typedef struct {
  const char *name;
  int (*call)(void);
  work_t work;
  int only_words; /* only for w = 8, 16 and 32 */
  int only_raid6; /* only for m = 2 */
} function_t;

static const function_t functions[] = {
    {"jerasure_dumb_bitmatrix_to_schedule", dumb_schedule, NOTHING, 0, 0},
    {"jerasure_smart_bitmatrix_to_schedule", smart_schedule, NOTHING, 0, 0},
    {"jerasure_generate_schedule_cache", schedule_cache, DECODE_WITH_BITMATRIX, 0, 1},
    {"jerasure_schedule_decode_lazy, dumb", decode_lazy_dumb, DECODE_WITH_BITMATRIX, 0, 0},
    {"jerasure_schedule_decode_lazy, smart", decode_lazy_smart, DECODE_WITH_BITMATRIX, 0, 0},
    {"jerasure_bitmatrix_decode", decode_bitmatrix, DECODE_WITH_BITMATRIX, 0, 0},
    {"jerasure_matrix_decode", decode_matrix, DECODE_WITH_MATRIX, 1, 0},
    {"jerasure_do_parity", encode_parity, PARITY, 0, 0},
    {"jerasure_matrix_encode", encode_matrix, ENCODE_WITH_MATRIX, 1, 0},
    {"jerasure_bitmatrix_encode", encode_bitmatrix, ENCODE_WITH_BITMATRIX, 0, 0},
    {"jerasure_schedule_encode", encode_schedule, ENCODE_WITH_BITMATRIX, 0, 0},
    {"jerasure_matrix_dotprod", matrix_dotprods, ENCODE_WITH_MATRIX, 1, 0},
    {"jerasure_bitmatrix_dotprod", bitmatrix_dotprods, ENCODE_WITH_BITMATRIX, 0, 0},
    {"jerasure_matrix_multiply", multiply_matrices, NOTHING, 0, 0},
    {"jerasure_matrix_to_bitmatrix", make_bitmatrix, NOTHING, 0, 0},
    {"reed_sol_vandermonde_coding_matrix", make_vandermonde, NOTHING, 0, 0},
    {"reed_sol_r6_coding_matrix", make_raid6, NOTHING, 1, 1},
    {"cauchy_good_general_coding_matrix", make_cauchy_good, NOTHING, 0, 0},
    {"cauchy_original_coding_matrix", make_cauchy_original, NOTHING, 0, 0},
    {"liberation_coding_bitmatrix", make_liberation, NOTHING, 0, 0},
    {"blaum_roth_coding_bitmatrix", make_blaum_roth, NOTHING, 0, 0},
    {"liber8tion_coding_bitmatrix", make_liber8tion, NOTHING, 0, 0},
};

/* ---- the test ---- */

static void xor_data(char *to)
{
  int i, j;

  memset(to, 0, size);
  for (i = 0; i < k; i++) {
    for (j = 0; j < size; j++) {
      to[j] ^= data[i][j];
    }
  }
}

/* The right contents of all devices go to `expected`; those that the function has to make are
   destroyed */
static void prepare(work_t work)
{
  const int is_decoder = (work == DECODE_WITH_MATRIX || work == DECODE_WITH_BITMATRIX);
  int i;

  if (work == PARITY) xor_data(coding[0]);
  if (work == ENCODE_WITH_MATRIX || work == DECODE_WITH_MATRIX) encode_matrix();
  if (work == ENCODE_WITH_BITMATRIX || work == DECODE_WITH_BITMATRIX) encode_bitmatrix();
  copy_regions(&expected, &devices);
  if (is_decoder) {
    for (i = 0; erasures[i] >= 0; i++) {
      memset(devices.region[erasures[i]], 0x55, size);
    }
  } else {
    for (i = 0; i < (work == PARITY ? 1 : m); i++) {
      memset(coding[i], 0x55, size);
    }
  }
}

/* Lets each of the first 40 allocations fail, then some of the others: a schedule has one for
   each operation */
static void run_out_of_memory(const function_t *f)
{
  long n, blocks_before;
  int is_done, has_failed;

  for (n = 0;; n += (n < 40) ? 1 : 1 + n / 6 + below(7)) {
    describe("%s without allocation %ld, k=%d m=%d w=%d size=%d packetsize=%d", f->name, n, k, m, w,
             size, packetsize);
    if (f->work != NOTHING) prepare(f->work);
    blocks_before = blocks;
    overrun = 0;
    until_failure = n;
    is_done = f->call();
    has_failed = (until_failure < 0);
    until_failure = -1;
    check(blocks == blocks_before, "%ld blocks left behind", blocks - blocks_before);
    check(overrun == 0, "something written behind the end of %ld blocks", overrun);
    check(is_done || has_failed, "an error although no allocation has failed");
    if (f->work != NOTHING) {
      check(!is_done || different_region(&devices, &expected) < 0, "wrong data without an error");
      free_regions(&expected);
    }
    if (!has_failed) break;
  }
}

/* All functions with one random code.  With 65 and more devices the lists do not fit into the
   arrays on the stack, and in case 0 neither do the rows and the plan of a decoder. */
static void every_function(int number)
{
  static const int widths[] = {3, 4, 5, 7, 8, 8, 16, 32};
  const int many_rows = (number == 0);
  size_t i;
  int j, all[MAX_REGIONS], n;

  w = many_rows ? 32 : widths[below(8)];
  m = many_rows ? 4 : (number % 3 == 0) ? 1 + below(4) : 2;
  k = many_rows ? 4 : (number % 5 == 4) ? 65 + below(40) : 1 + below(12);
  if (w < 8 && k + m > (1 << w)) k = (1 << w) - m;
  packetsize = 8 * (1 + below(4));
  size = packetsize * w * (1 + below(3));
  matrix = reed_sol_vandermonde_coding_matrix(k, m, w);
  bitmatrix = jerasure_matrix_to_bitmatrix(k, m, w, matrix);
  schedule = jerasure_smart_bitmatrix_to_schedule(k, m, w, bitmatrix);
  make_regions(&devices, k + m, size, 16);
  coding = data + k;

  for (j = 0; j < k + m; j++) {
    all[j] = ids[j] = j;
  }
  n = many_rows ? m : 1 + below(m);
  for (j = 0; j < n; j++) {
    const int other = many_rows ? j : j + below(k + m - j);

    erasures[j] = all[other];
    all[other] = all[j];
  }
  erasures[n] = -1;

  for (i = 0; i < sizeof(functions) / sizeof(functions[0]); i++) {
    if (functions[i].only_words && w != 8 && w != 16 && w != 32) continue;
    if (functions[i].only_raid6 && m != 2) continue;
    if (functions[i].call == schedule_cache && k * w > 200) continue; /* (k+m)^2/2 schedules */
    run_out_of_memory(&functions[i]);
  }
  free_regions(&devices);
  jerasure_free_schedule(schedule);
  free(bitmatrix);
  free(matrix);
}

int main(int argc, char **argv)
{
  static const test_t tests[] = {{"every-function", every_function, 0}, {NULL, NULL, 0}};
  static const int widths[] = {3, 4, 5, 6, 7, 8, 16, 32};
  int i;

  /* Without memory for a field jerasure gives up, so all fields are made before */
  for (i = 0; i < 8; i++) {
    if (galois_init_default_field(widths[i]) != 0) {
      fprintf(stderr, "alloc_check: no field for w = %d\n", widths[i]);
      return 2;
    }
  }
  return run_tests(argc, argv, "alloc_check", 40, tests);
}

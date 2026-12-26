/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Calls that are allowed, but rare: no data, any schedule, pointers that are not needed, very many
 * devices, very little stack.
 */

#include <limits.h>
#include <pthread.h>
#include <unistd.h>

#include "jerasure_check.h"

/* Sometimes a device is named twice, or there are more losses than coding devices */
static void any_erasures(int k, int m, int *erasures)
{
  int n = random_erasures(k, m, erasures);

  if (one_in(3)) {
    erasures[n] = erasures[below(n)];
    erasures[n + 1] = -1;
  }
  if (one_in(8)) {
    for (n = 0; n <= m && n < k + m; n++) {
      erasures[n] = n;
    }
    erasures[n] = -1;
  }
}

/* Decoders without data only tell whether the losses can be repaired */
void no_data(int number)
{
  const int k = 1 + below(12), m = 1 + below(4), w = 8 << below(3), width = 2 + below(9);
  const int packetsize = 8 * (1 + below(20)), size = packetsize * width * (1 + below(4));
  int *matrix = random_matrix(k, m, w), *small = random_matrix(k, m, width), *bits;
  int erasures[MAX_DEVICES], i;
  stripe_t stripe, *s = &stripe;

  (void) number;
  any_erasures(k, m, erasures);

  describe("k=%d m=%d w=%d size=0", k, m, w);
  make_stripe(s, k + m, w, w / 8);
  TEST(s, p, jerasure_matrix_encode, (k, m, w, matrix, p, p + k, 0));
  TEST_RESULT(s, p, jerasure_matrix_decode, (k, m, w, matrix, 0, erasures, p, p + k, 0));
  for (i = 0; i < k + m; i++) {
    put_device(s, i, -1);
  }
  TEST_RESULT(s, p, jerasure_matrix_decode, (k, m, w, matrix, 0, erasures, p, p + k, 0));
  free_stripe(s);

  describe("k=%d m=%d w=%d size=%d packetsize=%d", k, m, width, size, packetsize);
  bits = jerasure_matrix_to_bitmatrix(k, m, width, small);
  make_stripe(s, k + m, size, 8);
  /* 2 is not 1: no row of ones */
  TEST_RESULT(s, p, jerasure_bitmatrix_decode,
              (k, m, width, bits, 2, erasures, p, p + k, size, packetsize));
  for (i = 0; i < k + m; i++) {
    put_device(s, i, -1);
  }
  TEST_RESULT(s, p, jerasure_bitmatrix_decode,
              (k, m, width, bits, 0, erasures, p, p + k, 0, packetsize));
  free_stripe(s);
  free(matrix);
  free(small);
  free(bits);
}

/* n operations and the end.  Often one is for the same device or the same packet as the one before,
   and it may add a packet to itself. */
static void random_schedule(int (*operation)[5], int **schedule, int n, int devices, int w)
{
  int i, *o;

  for (i = 0; i <= n; i++) {
    o = schedule[i] = operation[i];
    o[0] = (i < n) ? below(devices) : -1;
    o[1] = below(w);
    o[2] = (i > 0 && one_in(3)) ? operation[i - 1][2] : below(devices);
    o[3] = (i > 0 && one_in(3)) ? operation[i - 1][3] : below(w);
    o[4] = (o[0] == o[2] && o[1] == o[3]) || !one_in(4);
  }
}

/* The application may make its own schedules.  The last stripe may be incomplete. */
void any_schedule(int number)
{
  enum { MOST = 60 };
  const int k = 1 + below(12), m = 1 + below(4), w = 2 + below(9), packetsize = 8 * (1 + below(20));
  const int size = packetsize * w * (1 + below(4)), part = size - below(packetsize * w);
  int operation[MOST + 1][5], *schedule[MOST + 1];
  stripe_t stripe, *s = &stripe;

  (void) number;
  describe("k=%d m=%d w=%d size=%d packetsize=%d", k, m, w, part, packetsize);
  random_schedule(operation, schedule, below(MOST + 1), k + m, w);
  make_stripe(s, k + m, size, 8);
  TEST(s, p, jerasure_schedule_encode, (k, m, w, schedule, p, p + k, part, packetsize));
  free_stripe(s);
}

/* A parity goes into one of its own sources.  Also the XOR functions that no header declares, and a
   word size that RAID-6 does not have. */
void parity_into_source(int number)
{
  const int k = 2 + below(75), size = random_size(8);
  const int dest = (k > 64 && one_in(2)) ? 64 : below(k);
  stripe_t stripe, *s = &stripe;

  (void) number;
  describe("k=%d size=%d, into device %d", k, size, dest);
  make_stripe(s, k + 1, size, 8);
  TEST(s, p, jerasure_do_parity, (k, p, p[dest], size));
  TEST(s, p, galois_w8_region_xor, (p[0], p[k], size));
  TEST(s, p, galois_w16_region_xor, (p[0], p[k], size));
  TEST(s, p, galois_w32_region_xor, (p[0], p[k], size));
  if (k > 2) TEST_RESULT(s, p, reed_sol_r6_encode, (k - 1, 7, p, p + k - 1, 0));
  free_stripe(s);
}

/* What nothing is read from need not be there */
void null_pointers(int number)
{
  int matrix[] = {1, 1, 1, 1, 1, 2, 4, 8}, *bits = jerasure_matrix_to_bitmatrix(4, 2, 8, matrix);
  int row[] = {0, 1, 1, 0}, ids[] = {4, 1, 2, INT_MAX / 8}, nobody[] = {-1};
  stripe_t stripe, *s = &stripe;
  int result;

  (void) number;
  describe("k=4 w=8 size=4096");
  make_stripe(s, 4, 4096, 8);
  TEST(s, p, jerasure_matrix_dotprod, (4, 8, row, ids, 0, p, NULL, 4096));

  jerasure_matrix_encode(4, 0, 8, matrix, s->ptrs, NULL, 4096);
  jerasure_bitmatrix_encode(4, 0, 8, bits, s->ptrs, NULL, 4096, 512);
  result = jerasure_matrix_decode(4, 2, 8, matrix, 1, nobody, NULL, NULL, 4096);
  check(result == 0, "jerasure_matrix_decode without a loss returns %d", result);
  result = jerasure_bitmatrix_decode(4, 2, 8, bits, 1, nobody, NULL, NULL, 4096, 512);
  check(result == 0, "jerasure_bitmatrix_decode without a loss returns %d", result);
  compare(s, "nothing to encode or to decode");
  check(jerasure_generate_schedule_cache(2, 1, 8, bits, 1) == NULL, "a schedule cache for m = 1");
  free_stripe(s);
  free(bits);
}

/* ---- more devices than the arrays on the stack have room for ---- */

#define MANY 300
#define SIZE 192 /* bytes */

/* All devices of a stripe, one behind the other */
typedef struct {
  char bytes[MANY][SIZE];
} many_t;

static many_t many, ref_many, encoded;
static char *many_ptrs[MANY], *ref_many_ptrs[MANY];

/* Calls a function of both libraries, as TEST does */
#define TEST_MANY(p, function, arguments)                                \
  do {                                                                   \
    char **p = many_ptrs;                                                \
                                                                         \
    function arguments;                                                  \
    p = ref_many_ptrs;                                                   \
    ref_##function arguments;                                            \
    check(memcmp(&many, &ref_many, sizeof(many)) == 0, "%s", #function); \
  } while (0)

/* The encoded stripe without these devices */
static void lose_some_of_many(const int *erasures)
{
  int i;

  many = encoded;
  for (i = 0; erasures[i] >= 0; i++) {
    memset(many.bytes[erasures[i]], i, SIZE);
  }
}

/* Some of the random codes cannot repair these losses: then the result is -1 */
static void check_many(int result, const char *function)
{
  if (result != 0) return;
  check(memcmp(&many, &encoded, sizeof(many)) == 0, "%s: wrong data", function);
}

static void many_with_matrix(int k, int m, int w, int *erasures)
{
  char **data = many_ptrs, **coding = many_ptrs + k;
  int *matrix = random_matrix(k, m, w), i, result;

  for (i = 0; i < m; i++) {
    matrix[i * k] |= 1; /* no row of zeros: its coding device would not be written */
  }
  describe("k=%d m=%d w=%d size=%d", k, m, w, SIZE);
  random_bytes(&many, sizeof(many));
  ref_many = many;
  TEST_MANY(p, jerasure_matrix_encode, (k, m, w, matrix, p, p + k, SIZE));
  encoded = many;
  lose_some_of_many(erasures);
  result = jerasure_matrix_decode(k, m, w, matrix, 0, erasures, data, coding, SIZE);
  check_many(result, "jerasure_matrix_decode");
  free(matrix);
}

static void many_with_bitmatrix(int k, int m, int *erasures)
{
  const int w = 4, packetsize = 16;
  char **data = many_ptrs, **coding = many_ptrs + k;
  int *bits = malloc(sizeof(int) * k * m * w * w), i, result;

  for (i = 0; i < k * m * w * w; i++) {
    bits[i] = one_in(8);
  }
  describe("k=%d m=%d w=%d size=%d packetsize=%d", k, m, w, SIZE, packetsize);
  random_bytes(&many, sizeof(many));
  ref_many = many;
  TEST_MANY(p, jerasure_bitmatrix_encode, (k, m, w, bits, p, p + k, SIZE, packetsize));
  encoded = many;
  lose_some_of_many(erasures);
  result = jerasure_bitmatrix_decode(k, m, w, bits, 0, erasures, data, coding, SIZE, packetsize);
  check_many(result, "jerasure_bitmatrix_decode");
  lose_some_of_many(erasures);
  result =
      jerasure_schedule_decode_lazy(k, m, w, bits, erasures, data, coding, SIZE, packetsize, 1);
  check_many(result, "jerasure_schedule_decode_lazy");
  free(bits);
}

/* Nearly all devices have data, or a third of them parity */
void many_devices(int number)
{
  enum { OPERATIONS = 500 };
  const int k = (number & 1) ? MANY - 4 : 200, m = MANY - k, w = (number & 2) ? 8 : 16;
  int operation[OPERATIONS + 1][5], *schedule[OPERATIONS + 1], erasures[5], i;

  for (i = 0; i < MANY; i++) {
    many_ptrs[i] = many.bytes[i];
    ref_many_ptrs[i] = ref_many.bytes[i];
  }
  random_ids(MANY, 4, erasures);
  many_with_matrix(k, m, w, erasures);
  many_with_bitmatrix(k, m, erasures);

  many = ref_many;
  random_schedule(operation, schedule, OPERATIONS, MANY, 4);
  TEST_MANY(p, jerasure_schedule_encode, (k, m, 4, schedule, p, p + k, SIZE, 16));
  TEST_MANY(p, jerasure_do_parity, (MANY - 1, p, p[MANY - 1], SIZE));
  forget_statistics();
}

/* ---- the smallest stack that the system allows ---- */

typedef struct {
  code_t code;
  int **schedule, *erasures;
  char **ptrs;
  int result;
} job_t;

/* All lost devices are data, and none is restored with the row of ones: the most look-up tables */
static void *work_with_matrix(void *argument)
{
  job_t *job = argument;
  const code_t *c = &job->code;
  char **data = job->ptrs, **coding = job->ptrs + c->k;
  int lost[] = {0, 5, 9, 15, -1}, i;

  jerasure_matrix_encode(c->k, c->m, c->w, c->matrix, data, coding, c->size);
  for (i = 0; lost[i] >= 0; i++) {
    memset(data[lost[i]], 0, c->size);
  }
  job->result = jerasure_matrix_decode(c->k, c->m, c->w, c->matrix, 0, lost, data, coding, c->size);
  jerasure_matrix_dotprod(c->k, c->w, c->matrix + c->k, NULL, c->k + 1, data, coding, c->size);
  return NULL;
}

static void *work_with_schedule(void *argument)
{
  job_t *job = argument;
  const code_t *c = &job->code;
  char **data = job->ptrs, **coding = job->ptrs + c->k;

  jerasure_schedule_encode(c->k, c->m, c->w, job->schedule, data, coding, c->size, c->packetsize);
  memset(job->ptrs[job->erasures[0]], 0, c->size);
  job->result = jerasure_schedule_decode_lazy(c->k, c->m, c->w, c->bitmatrix, job->erasures, data,
                                              coding, c->size, c->packetsize, 1);
  jerasure_bitmatrix_dotprod(c->k, c->w, c->bitmatrix, NULL, c->k, data, coding, c->size,
                             c->packetsize);
  return NULL;
}

static void run_with_small_stack(void *(*work)(void *), job_t *job)
{
  pthread_attr_t attributes;
  pthread_t thread;

  job->result = -1;
  pthread_attr_init(&attributes);
  pthread_attr_setstacksize(&attributes, sysconf(_SC_THREAD_STACK_MIN));
  if (pthread_create(&thread, &attributes, work, job) == 0) pthread_join(thread, NULL);
  pthread_attr_destroy(&attributes);
  check(job->result == 0, "no result");
}

/* There are more sources than a kernel takes at a time, so that it has its largest tables. */
void small_stack(int number)
{
  const int k = 40, m = 4, w = 8 << number, size = 4096, packetsize = size / w;
  int erasures[] = {1, 2, k + 1, -1};
  int *matrix = reed_sol_vandermonde_coding_matrix(k, m, w);
  int *bits = jerasure_matrix_to_bitmatrix(k, m, w, matrix);
  int **schedule = jerasure_smart_bitmatrix_to_schedule(k, m, w, bits);
  stripe_t stripe, *s = &stripe;
  job_t job = {{VANDERMONDE, k, m, w, matrix, bits, size, packetsize}, schedule, erasures, NULL, 0};

  make_stripe(s, k + m, size, 8);
  job.ptrs = s->ptrs;

  describe("matrix, k=%d m=%d w=%d size=%d", k, m, w, size);
  run_with_small_stack(work_with_matrix, &job);
  ref_jerasure_matrix_encode(k, m, w, matrix, s->ref_ptrs, s->ref_ptrs + k, size);
  check(different_region(&s->ours, &s->theirs) < 0, "wrong data");

  describe("bitmatrix, k=%d m=%d w=%d size=%d packetsize=%d", k, m, w, size, packetsize);
  run_with_small_stack(work_with_schedule, &job);
  ref_jerasure_bitmatrix_encode(k, m, w, bits, s->ref_ptrs, s->ref_ptrs + k, size, packetsize);
  check(different_region(&s->ours, &s->theirs) < 0, "wrong data");

  forget_statistics();
  free_stripe(s);
  jerasure_free_schedule(schedule);
  free(bits);
  free(matrix);
}

/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Codes with a bitmatrix, and schedules.
 */

#include "jerasure_check.h"

/* Schedules are public: applications may keep, print or change them */
static int is_same_schedule(int **a, int **b)
{
  int i;

  if (a == NULL || b == NULL) return a == b;
  for (i = 0; a[i][0] >= 0 && b[i][0] >= 0; i++) {
    if (memcmp(a[i], b[i], sizeof(int) * 5) != 0) return 0;
  }
  return a[i][0] == b[i][0];
}

static int **make_schedule(const code_t *c, int smart)
{
  const int k = c->k, m = c->m, w = c->w;

  return smart ? jerasure_smart_bitmatrix_to_schedule(k, m, w, c->bitmatrix)
               : jerasure_dumb_bitmatrix_to_schedule(k, m, w, c->bitmatrix);
}

static void compare_schedules(const code_t *c)
{
  int **schedule, **ref_schedule, smart;

  for (smart = 0; smart < 2; smart++) {
    schedule = make_schedule(c, smart);
    if (smart) {
      ref_schedule = ref_jerasure_smart_bitmatrix_to_schedule(c->k, c->m, c->w, c->bitmatrix);
    } else {
      ref_schedule = ref_jerasure_dumb_bitmatrix_to_schedule(c->k, c->m, c->w, c->bitmatrix);
    }
    check(is_same_schedule(schedule, ref_schedule), "another %s schedule",
          smart ? "smart" : "dumb");
    jerasure_free_schedule(schedule);
    ref_jerasure_free_schedule(ref_schedule);
  }
}

static void encode(const code_t *c, stripe_t *s)
{
  const int k = c->k, m = c->m, w = c->w;
  int **schedule = make_schedule(c, one_in(2));
  int coding[MAX_DEVICES], i;

  TEST(s, p, jerasure_bitmatrix_encode, (k, m, w, c->bitmatrix, p, p + k, c->size, c->packetsize));

  for (i = 0; i < m; i++) {
    coding[i] = k + i;
  }
  coding[m] = -1;
  lose_devices(s, coding);
  TEST(s, p, jerasure_schedule_encode, (k, m, w, schedule, p, p + k, c->size, c->packetsize));
  TEST(s, p, jerasure_do_scheduled_operations, (p, schedule, c->packetsize));
  jerasure_free_schedule(schedule);
}

static int decode_bitmatrix(const code_t *c, int row_k_ones, int *erasures, char **ptrs)
{
  return jerasure_bitmatrix_decode(c->k, c->m, c->w, c->bitmatrix, row_k_ones, erasures, ptrs,
                                   ptrs + c->k, c->size, c->packetsize);
}

/* One row of the decoding matrix */
static void repair_one(const code_t *c, stripe_t *s, int *erasures)
{
  const int k = c->k, w = c->w, lost = below(k);
  int ids[MAX_DEVICES];
  int *decoding = make_decoding_matrix(c, 1, erasures, ids);

  if (decoding == NULL) return;
  TEST(s, p, jerasure_bitmatrix_dotprod,
       (k, w, decoding + lost * k * w * w, ids, lost, p, p + k, c->size, c->packetsize));
  free(decoding);
}

/* These losses cannot be repaired.  Upstream's decoder with a schedule returns 0 and wrong data. */
static void decode_in_vain(const code_t *c, stripe_t *s, int *erasures)
{
  int result = jerasure_schedule_decode_lazy(c->k, c->m, c->w, c->bitmatrix, erasures, s->ptrs,
                                             s->ptrs + c->k, c->size, c->packetsize, one_in(2));

  check(result == -1, "jerasure_schedule_decode_lazy returns %d for a singular matrix", result);
  compare(s, "jerasure_schedule_decode_lazy with a singular matrix");
}

static void decode(const code_t *c, stripe_t *s)
{
  const int k = c->k, m = c->m, w = c->w, row_k_ones = has_parity(c) && one_in(2);
  const int smart = one_in(2);
  int erasures[MAX_DEVICES];
  regions_t lost;

  random_erasures(k, m, erasures);
  lose_devices(s, erasures);
  copy_regions(&lost, &s->ours);
  TEST_RESULT(s, p, jerasure_bitmatrix_decode,
              (k, m, w, c->bitmatrix, row_k_ones, erasures, p, p + k, c->size, c->packetsize));
  if (s->result < 0) {
    check(different_region(&s->ours, &lost) < 0, "jerasure_bitmatrix_decode fails, but writes");
    decode_in_vain(c, s, erasures);
  } else {
    decode_some(c, decode_bitmatrix, row_k_ones, erasures, &lost, &s->ours);
    lose_devices(s, erasures);
    TEST_RESULT(s, p, jerasure_schedule_decode_lazy,
                (k, m, w, c->bitmatrix, erasures, p, p + k, c->size, c->packetsize, smart));
    repair_one(c, s, erasures);
  }
  free_regions(&lost);
}

/* Any bits, also none in a row or a column, and any devices as sources and destination */
static void any_dotprod(const code_t *c, stripe_t *s)
{
  const int k = c->k, w = c->w, dest = below(k + c->m);
  int *bits = calloc(k * w * w, sizeof(int));
  int ids[MAX_DEVICES], *src_ids = one_in(3) ? NULL : ids;
  int i, j;

  for (i = 0; i < w; i++) {
    if (one_in(8)) continue;
    for (j = 0; j < k * w; j++) {
      bits[i * k * w + j] = one_in(4);
    }
  }
  for (i = 0; i < k; i++) {
    ids[i] = below(k + c->m);
  }
  TEST(s, p, jerasure_bitmatrix_dotprod,
       (k, w, bits, src_ids, dest, p, p + k, c->size, c->packetsize));
  free(bits);
}

/* All schedules for the loss of one or two devices.  Upstream cannot make them for losses that
   cannot be repaired. */
static void schedule_cache(const code_t *c, stripe_t *s)
{
  const int k = c->k, m = c->m, w = c->w, smart = one_in(2);
  int ***cache = jerasure_generate_schedule_cache(k, m, w, c->bitmatrix, smart);
  int ***ref_cache = ref_jerasure_generate_schedule_cache(k, m, w, c->bitmatrix, smart);
  int erasures[MAX_DEVICES], i;

  for (i = 0; i < (k + m) * (k + m); i++) {
    if (!is_same_schedule(cache[i], ref_cache[i])) break;
  }
  check(i == (k + m) * (k + m), "jerasure_generate_schedule_cache: schedule %d differs", i);
  ref_jerasure_free_schedule_cache(k, m, ref_cache);

  random_erasures(k, m, erasures);
  lose_devices(s, erasures);
  TEST_RESULT(s, p, jerasure_schedule_decode_cache,
              (k, m, w, cache, erasures, p, p + k, c->size, c->packetsize));
  check(s->result == 0, "jerasure_schedule_decode_cache returns %d", s->result);
  jerasure_free_schedule_cache(k, m, cache);
}

void bitmatrix_codes(int number)
{
  code_t code;
  const code_t *c = &code;
  stripe_t stripe, *s = &stripe;
  int may_be_singular;

  (void) number;
  random_bitmatrix_code(&code);
  may_be_singular = (c->kind == RANDOM_MATRIX || c->kind == RANDOM_BITS);
  make_stripe(s, c->k + c->m, c->size, 8);
  encode(c, s);
  compare_schedules(c);
  decode(c, s);
  decode(c, s);
  any_dotprod(c, s);
  if (c->m == 2 && c->k <= 5 && !may_be_singular) schedule_cache(c, s);
  free_stripe(s);
  free_code(&code);
}

/* ---- what upstream cannot do ---- */

static void check_restored(const regions_t *r, const regions_t *expected, int result,
                           const char *function)
{
  const int region = different_region(r, expected);

  check(result == 0, "%s returns %d", function, result);
  check(region < 0, "%s: region %d is not restored", function, region);
}

/* No device is lost, or one is in the list twice.  Two losses that cannot be repaired. */
void unusual_erasures(int number)
{
  static const int widths[] = {4, 5, 7, 8};
  const int w = widths[below(4)], k = 2 + below(4), m = 2, packetsize = 64;
  const int size = packetsize * w * 2, smart = one_in(2), first = below(k + m);
  const int second = (first + 1 + below(k + m - 1)) % (k + m);
  int none[] = {-1}, two[] = {0, 1, -1}, twice[] = {first, second, first, -1};
  int *matrix = cauchy_original_coding_matrix(k, m, w), *bits, ***cache;
  regions_t r, expected;
  char **ptrs = r.region;
  int result;

  (void) number;
  describe("k=%d m=%d w=%d", k, m, w);
  bits = jerasure_matrix_to_bitmatrix(k, m, w, matrix);
  cache = jerasure_generate_schedule_cache(k, m, w, bits, 1);
  make_regions(&r, k + m, size, 16);
  jerasure_bitmatrix_encode(k, m, w, bits, ptrs, ptrs + k, size, packetsize);
  copy_regions(&expected, &r);

  result = jerasure_bitmatrix_decode(k, m, w, bits, 0, none, ptrs, ptrs + k, size, packetsize);
  check_restored(&r, &expected, result, "jerasure_bitmatrix_decode without a loss");
  result = jerasure_schedule_decode_cache(k, m, w, cache, none, ptrs, ptrs + k, size, packetsize);
  check_restored(&r, &expected, result, "jerasure_schedule_decode_cache without a loss");
  result =
      jerasure_schedule_decode_lazy(k, m, w, bits, none, ptrs, ptrs + k, size, packetsize, smart);
  check_restored(&r, &expected, result, "jerasure_schedule_decode_lazy without a loss");

  memset(r.region[first], 1, size);
  memset(r.region[second], 2, size);
  result =
      jerasure_schedule_decode_lazy(k, m, w, bits, twice, ptrs, ptrs + k, size, packetsize, smart);
  check_restored(&r, &expected, result, "jerasure_schedule_decode_lazy, a device named twice");
  jerasure_free_schedule_cache(k, m, cache);

  /* With two equal coding devices the loss of two data devices cannot be repaired */
  memcpy(bits + k * w * w, bits, sizeof(int) * k * w * w);
  cache = jerasure_generate_schedule_cache(k, m, w, bits, 1);
  result = jerasure_schedule_decode_cache(k, m, w, cache, two, ptrs, ptrs + k, size, packetsize);
  check(result == -1, "jerasure_schedule_decode_cache returns %d for a singular matrix", result);
  result = jerasure_schedule_decode_cache(k, m, w, cache, twice, ptrs, ptrs + k, size, packetsize);
  check(result == -1, "jerasure_schedule_decode_cache returns %d for a list of three", result);
  check(different_region(&r, &expected) < 0, "jerasure_schedule_decode_cache fails, but writes");

  forget_statistics();
  jerasure_free_schedule_cache(k, m, cache);
  free_regions(&r);
  free_regions(&expected);
  free(matrix);
  free(bits);
}

/* Blaum-Roth codes need w + 1 to be a prime.  Ceph accepts w = 7 all the same, for old pools.  Then
   some losses cannot be repaired, and the decoder has to say so. */
void blaum_roth_7(int number)
{
  static const int unrepairable[] = {0, 1, 1, 4, 6, 9}; /* pairs of devices, for k = 2 to 7 */
  const int k = 2 + number, w = 7, packetsize = 64, size = packetsize * w;
  int *bits = blaum_roth_coding_bitmatrix(k, w);
  int first, second, result, errors = 0;
  regions_t r, expected;

  for (first = 0; first < k + 2; first++) {
    for (second = first + 1; second < k + 2; second++) {
      int erasures[] = {first, second, -1};

      describe("k=%d m=2 w=7, lost: %d and %d", k, first, second);
      make_regions(&r, k + 2, size, 16);
      jerasure_bitmatrix_encode(k, 2, w, bits, r.region, r.region + k, size, packetsize);
      copy_regions(&expected, &r);
      memset(r.region[first], 1, size);
      memset(r.region[second], 2, size);
      result = jerasure_schedule_decode_lazy(k, 2, w, bits, erasures, r.region, r.region + k, size,
                                             packetsize, one_in(2));
      errors += (result != 0);
      if (result == 0) check_restored(&r, &expected, result, "Blaum-Roth with w = 7");
      free_regions(&r);
      free_regions(&expected);
    }
  }
  check(errors == unrepairable[number], "%d losses cannot be repaired instead of %d", errors,
        unrepairable[number]);
  forget_statistics();
  free(bits);
}

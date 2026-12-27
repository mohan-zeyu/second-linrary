/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Several devices in one buffer.  Ceph passes one buffer of zeros for all devices that are absent
 * or that nobody wants, so regions that are written are also sources, and the result depends on the
 * order.  It must be the one of upstream, whether it makes sense or not.
 */

#include "jerasure_check.h"

/* The stripe has one more region than devices.  Puts some of the devices into it, often the last
   ones of the data, as for a short object; or puts any devices into the regions of others. */
static void share_regions(stripe_t *s, int k, int m)
{
  const int devices = k + m, spare = devices;
  const int first_absent = below(k + 1), absent = one_in(3) ? 0 : 1 + below(2);
  int i;

  if (one_in(3)) {
    for (i = 1 + below(3); i > 0; i--) {
      put_device(s, below(devices), below(devices));
    }
    return;
  }
  for (i = 0; i < k; i++) {
    if (absent == 0 ? i >= first_absent : below(3) < absent) put_device(s, i, spare);
  }
  for (i = 0; i < m; i++) {
    if (one_in(2)) put_device(s, k + i, spare);
  }
  if (one_in(2)) {
    memset(s->ours.region[spare], 0, s->ours.size);
    memset(s->theirs.region[spare], 0, s->theirs.size);
  }
}

/* Some of the devices to be restored in the additional region, too */
static void random_losses(stripe_t *s, int k, int m, int *erasures)
{
  int i;

  random_erasures(k, m, erasures);
  for (i = 0; erasures[i] >= 0; i++) {
    if (one_in(2)) put_device(s, erasures[i], k + m);
  }
}

void shared_buffers(int number)
{
  const int w = 8 << below(3), word = w / 8, k = 1 + below(one_in(3) ? 60 : 12), m = 1 + below(6);
  const int any_size = random_size(word), size = (any_size > 3000) ? 3000 : any_size;
  int *matrix = one_in(2) ? random_matrix(k, m, w) : reed_sol_vandermonde_coding_matrix(k, m, w);
  const code_t code = {.kind = RANDOM_MATRIX, .k = k, .m = m, .w = w, .matrix = matrix};
  const int row_k_ones = has_parity(&code);
  stripe_t stripe, *s = &stripe;
  int erasures[MAX_DEVICES];

  (void) number;
  describe("k=%d m=%d w=%d size=%d", k, m, w, size);
  make_stripe(s, k + m + 1, size, word);
  share_regions(s, k, m);
  TEST(s, p, jerasure_matrix_encode, (k, m, w, matrix, p, p + k, size));
  random_losses(s, k, m, erasures);
  TEST_RESULT(s, p, jerasure_matrix_decode,
              (k, m, w, matrix, row_k_ones, erasures, p, p + k, size));
  TEST(s, p, jerasure_do_parity, (k, p, p[k], size));
  if (m > 1) TEST_RESULT(s, p, reed_sol_r6_encode, (k, w, p, p + k, size));
  free_stripe(s);
  free(matrix);
}

void shared_packets(int number)
{
  code_t code;
  const code_t *c = &code;
  stripe_t stripe, *s = &stripe;
  int k, m, w, *bits, size, packetsize, smart, **schedule, erasures[MAX_DEVICES];

  (void) number;
  random_bitmatrix_code(&code);
  k = c->k;
  m = c->m;
  w = c->w;
  bits = c->bitmatrix;
  size = c->size;
  packetsize = c->packetsize;
  make_stripe(s, k + m + 1, size, 8);
  share_regions(s, k, m);
  TEST(s, p, jerasure_bitmatrix_encode, (k, m, w, bits, p, p + k, size, packetsize));
  smart = one_in(2);
  schedule = smart ? jerasure_smart_bitmatrix_to_schedule(k, m, w, bits)
                   : jerasure_dumb_bitmatrix_to_schedule(k, m, w, bits);
  TEST(s, p, jerasure_schedule_encode, (k, m, w, schedule, p, p + k, size, packetsize));
  jerasure_free_schedule(schedule);

  random_losses(s, k, m, erasures);
  TEST_RESULT(s, p, jerasure_bitmatrix_decode,
              (k, m, w, bits, 0, erasures, p, p + k, size, packetsize));
  if (s->result == 0) {
    TEST_RESULT(s, p, jerasure_schedule_decode_lazy,
                (k, m, w, bits, erasures, p, p + k, size, packetsize, smart));
  }
  free_stripe(s);
  free_code(&code);
}

/* Every pair of devices of a small RAID-6 code in one region */
void every_pair(int number)
{
  const int k = 2 + number % 3, w = 8 << number / 3, size = 480;
  int *matrix = reed_sol_r6_coding_matrix(k, w);
  int i, j;

  for (i = 0; i < k + 2; i++) {
    for (j = 0; j < i; j++) {
      stripe_t stripe, *s = &stripe;

      describe("k=%d w=%d, devices %d and %d in one buffer", k, w, j, i);
      make_stripe(s, k + 2, size, w / 8);
      put_device(s, i, j);
      TEST_RESULT(s, p, reed_sol_r6_encode, (k, w, p, p + k, size));
      check(s->result == 1, "reed_sol_r6_encode returns %d", s->result);
      TEST(s, p, jerasure_matrix_encode, (k, 2, w, matrix, p, p + k, size));
      TEST(s, p, jerasure_do_parity, (k, p, p[k], size));
      free_stripe(s);
    }
  }
  free(matrix);
}

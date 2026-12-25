/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Codes with a matrix in GF(2^8), GF(2^16) or GF(2^32), RAID-6, and the functions for one region.
 */

#include "jerasure_check.h"

static int decode(const code_t *c, int row_k_ones, int *erasures, char **ptrs)
{
  return jerasure_matrix_decode(c->k, c->m, c->w, c->matrix, row_k_ones, erasures, ptrs,
                                ptrs + c->k, c->size);
}

/* One row of the decoding matrix: that is how liberasurecode repairs a fragment */
static void repair_one(const code_t *c, stripe_t *s, int *erasures)
{
  const int k = c->k, lost = below(k);
  int ids[MAX_DEVICES];
  int *decoding = make_decoding_matrix(c, 0, erasures, ids);

  if (decoding == NULL) return;
  TEST(s, p, jerasure_matrix_dotprod, (k, c->w, decoding + lost * k, ids, lost, p, p + k, c->size));
  free(decoding);
}

/* The pointers to devices that no row of the matrix mentions may be NULL */
static void encode_without_unneeded(const code_t *c, stripe_t *s)
{
  int i, j;

  for (j = 0; j < c->k; j++) {
    if (!one_in(3)) continue;
    for (i = 0; i < c->m; i++) {
      c->matrix[i * c->k + j] = 0;
    }
    put_device(s, j, -1);
  }
  TEST(s, p, jerasure_matrix_encode, (c->k, c->m, c->w, c->matrix, p, p + c->k, c->size));
}

void matrix_codes(int number)
{
  code_t code;
  const code_t *c = &code;
  stripe_t stripe, *s = &stripe;
  regions_t lost;
  int erasures[MAX_DEVICES], row_k_ones, i;

  (void) number;
  random_matrix_code(&code);
  make_stripe(s, c->k + c->m, c->size, c->w / 8);
  TEST(s, p, jerasure_matrix_encode, (c->k, c->m, c->w, c->matrix, p, p + c->k, c->size));

  for (i = 0; i < 3; i++) {
    random_erasures(c->k, c->m, erasures);
    repair_one(c, s, erasures);

    lose_devices(s, erasures);
    copy_regions(&lost, &s->ours);
    row_k_ones = has_parity(c) && !one_in(3);
    TEST_RESULT(s, p, jerasure_matrix_decode,
                (c->k, c->m, c->w, c->matrix, row_k_ones, erasures, p, p + c->k, c->size));
    if (s->result == 0) {
      decode_some(c, decode, row_k_ones, erasures, &lost, &s->ours);
    } else {
      check(different_region(&s->ours, &lost) < 0, "jerasure_matrix_decode fails, but writes");
    }
    free_regions(&lost);
  }
  encode_without_unneeded(c, s);
  free_stripe(s);
  free_code(&code);
}

/* ---- RAID-6, parity, and one region ---- */

region_multiply_t *const region_multiply[] = {
    galois_w08_region_multiply, galois_w16_region_multiply, galois_w32_region_multiply};
region_multiply_t *const ref_region_multiply[] = {
    ref_galois_w08_region_multiply, ref_galois_w16_region_multiply, ref_galois_w32_region_multiply};

region_multby_2_t *const region_multby_2[] = {reed_sol_galois_w08_region_multby_2,
                                              reed_sol_galois_w16_region_multby_2,
                                              reed_sol_galois_w32_region_multby_2};
region_multby_2_t *const ref_region_multby_2[] = {ref_reed_sol_galois_w08_region_multby_2,
                                                  ref_reed_sol_galois_w16_region_multby_2,
                                                  ref_reed_sol_galois_w32_region_multby_2};

void region_functions(int number)
{
  const int w = 8 << below(3), k = 1 + below(one_in(10) ? 75 : 14), size = random_size(w / 8);
  const int factor = one_in(4) ? below(3) : (int) (random_word() >> (32 - w)), add = one_in(2);
  stripe_t stripe, *s = &stripe;

  (void) number;
  describe("k=%d w=%d size=%d factor=%#x add=%d", k, w, size, (unsigned) factor, add);
  make_stripe(s, k + 2, size, w / 8);
  TEST_RESULT(s, p, reed_sol_r6_encode, (k, w, p, p + k, size));
  check(s->result == 1, "reed_sol_r6_encode returns %d", s->result);
  TEST(s, p, jerasure_do_parity, (k, p, p[k], size));
  TEST(s, p, galois_region_xor, (p[0], p[k], size));
  TEST(s, p, region_multiply[w / 16], (p[0], factor, size, p[k + 1], add));
  TEST(s, p, region_multby_2[w / 16], (p[k], size));

  /* Without a destination the product goes into the region itself, whatever add says.  Upstream
     crashes, so it is told the destination. */
  region_multiply[w / 16](s->ptrs[0], factor, size, NULL, add);
  ref_region_multiply[w / 16](s->ref_ptrs[0], factor, size, s->ref_ptrs[0], 0);
  compare(s, "region_multiply without a destination");
  free_stripe(s);
}

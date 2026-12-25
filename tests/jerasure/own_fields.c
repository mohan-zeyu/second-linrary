/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * An application that changes the fields: another polynomial, or functions of its own.
 */

#include "jerasure_check.h"

/* RAID-6 encoding and multiplication by two use the polynomial of the present field.  The choice of
   a Cauchy matrix does not follow a change of it, because there may be data encoded with it. */
void other_polynomial(int number)
{
  static const uint64_t polynomials[] = {0x169, 0x1002d, 0x1000000c5};
  const uint64_t polynomial = polynomials[number];
  const int k = 5, w = 8 << number, size = 1000;
  int *matrix, *ref_matrix;
  stripe_t stripe, *s = &stripe;

  describe("k=%d w=%d size=%d, polynomial %#llx", k, w, size, (unsigned long long) polynomial);
  make_stripe(s, k + 2, size, w / 8);
  reed_sol_r6_encode(k, w, s->ptrs, s->ptrs + k, size); /* with the default field */
  galois_change_technique(
      galois_init_field(w, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, polynomial, 0, 0),
      w);
  matrix = reed_sol_r6_coding_matrix(k, w);
  reed_sol_r6_encode(k, w, s->ptrs, s->ptrs + k, size);
  jerasure_matrix_encode(k, 2, w, matrix, s->ref_ptrs, s->ref_ptrs + k, size);
  free(matrix);
  region_multby_2[w / 16](s->ptrs[0], size);
  region_multiply[w / 16](s->ref_ptrs[0], 2, size, NULL, 0);
  check(different_region(&s->ours, &s->theirs) < 0, "RAID-6 or multby_2 with this polynomial");
  forget_statistics();
  free_stripe(s);

  ref_galois_change_technique(ref_galois_init_field(w, GF_MULT_DEFAULT, GF_REGION_DEFAULT,
                                                    GF_DIVIDE_DEFAULT, polynomial, 0, 0),
                              w);
  matrix = cauchy_good_general_coding_matrix(4, 3, w);
  ref_matrix = ref_cauchy_good_general_coding_matrix(4, 3, w);
  check(memcmp(matrix, ref_matrix, sizeof(int) * 4 * 3) == 0, "cauchy_good: another matrix");
  free(matrix);
  free(ref_matrix);

  /* The next call makes the default field again */
  ref_galois_uninit_field(w);
  galois_uninit_field(w);
  make_stripe(s, k + 2, size, w / 8);
  TEST(s, p, region_multby_2[w / 16], (p[0], size));
  TEST_RESULT(s, p, reed_sol_r6_encode, (k, w, p, p + k, size));
  check(s->result == 1, "reed_sol_r6_encode returns %d", s->result);
  free_stripe(s);
}

/* ---- a field with functions of the application ---- */

static gf_val_32_t multiply(gf_t *gf, gf_val_32_t a, gf_val_32_t b)
{
  gf_val_32_t product = 0;

  (void) gf;
  for (; b != 0; b >>= 1) {
    if (b & 1) product ^= a;
    a = (a << 1) ^ ((a & 0x80) ? 0x11d : 0);
  }
  return product;
}

static gf_val_32_t inverse(gf_t *gf, gf_val_32_t a)
{
  gf_val_32_t i = 1;

  while (multiply(gf, a, i) != 1) {
    i++;
  }
  return i;
}

static gf_val_32_t divide(gf_t *gf, gf_val_32_t a, gf_val_32_t b)
{
  return multiply(gf, a, inverse(gf, b));
}

static void multiply_region(gf_t *gf, void *src, void *dest, gf_val_32_t factor, int bytes, int add)
{
  const uint8_t *from = src;
  uint8_t *to = dest;
  int i;

  for (i = 0; i < bytes; i++) {
    to[i] = (add ? to[i] : 0) ^ multiply(gf, from[i], factor);
  }
}

static gf_val_32_t extract_word(gf_t *gf, void *start, int bytes, int index)
{
  (void) gf;
  (void) bytes;
  return ((const uint8_t *) start)[index];
}

/* galois_change_technique() only wants to see five functions, and nothing can free such a field, so
   this test is the last one */
void own_field(int number)
{
  static gf_t gf = {
      .multiply.w32 = multiply,
      .divide.w32 = divide,
      .inverse.w32 = inverse,
      .multiply_region.w32 = multiply_region,
      .extract_word.w32 = extract_word,
  };
  const int k = 4, m = 3, w = 8, size = 1000;
  int *matrix = reed_sol_vandermonde_coding_matrix(k, m, w);
  int erasures[] = {1, 4, -1};
  stripe_t stripe, *s = &stripe;

  (void) number;
  describe("k=%d m=%d w=%d size=%d", k, m, w, size);
  galois_change_technique(&gf, w);
  make_stripe(s, k + m, size, 1);
  TEST(s, p, jerasure_matrix_encode, (k, m, w, matrix, p, p + k, size));
  lose_devices(s, erasures);
  TEST_RESULT(s, p, jerasure_matrix_decode, (k, m, w, matrix, 1, erasures, p, p + k, size));
  check(s->result == 0, "jerasure_matrix_decode returns %d", s->result);
  TEST_RESULT(s, p, reed_sol_r6_encode, (k, w, p, p + k, size));
  free_stripe(s);
  free(matrix);
}

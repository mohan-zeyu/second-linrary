/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * The functions that make coding matrices, invert matrices and divide, for every word size.
 */

#include "jerasure_check.h"

/* Both libraries must give this matrix, or none.  Frees them. */
static void compare_matrices(int *matrix, int *ref_matrix, int elements, const char *function)
{
  check((matrix == NULL) == (ref_matrix == NULL) &&
            (matrix == NULL || memcmp(matrix, ref_matrix, sizeof(int) * elements) == 0),
        "%s: another matrix", function);
  free(matrix);
  free(ref_matrix);
}

#define TEST_MATRIX(elements, function, arguments) \
  compare_matrices(function arguments, ref_##function arguments, elements, #function)

static int random_value(int w)
{
  return (int) (random_word() >> (32 - w));
}

/* Every word size has a number of its own */
void coding_matrices(int number)
{
  const int w = 2 + number;
  const uint32_t mask = 0xffffffff >> (32 - w);
  int x[] = {0, 1, 2, 3}, y[] = {4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
  int i, k, m, n, value;

  describe("w=%d", w);
  for (i = n = 0; i < 2000; i++) {
    value = (int) ((i < 1000 ? (uint32_t) i : random_word()) & mask);
    n += (cauchy_n_ones(value, w) != ref_cauchy_n_ones(value, w));
  }
  check(n == 0, "cauchy_n_ones: %d of 2000 differ", n);

  for (m = 1; m <= 4; m++) {
    for (k = 1; k <= 12; k += 1 + below(3)) {
      describe("k=%d m=%d w=%d", k, m, w);
      TEST_MATRIX(k * m, cauchy_original_coding_matrix, (k, m, w));
      TEST_MATRIX(k * m, cauchy_good_general_coding_matrix, (k, m, w));
      if (w >= 4) TEST_MATRIX(k * m, cauchy_xy_coding_matrix, (k, m, w, x, y));
      if (w != 8 && w != 16 && w != 32) continue;
      TEST_MATRIX(k * m, reed_sol_vandermonde_coding_matrix, (k, m, w));
      TEST_MATRIX(k * 2, reed_sol_r6_coding_matrix, (k, w));
    }
  }
  for (k = 1; k <= 9; k++) { /* there is none if k > w */
    describe("k=%d w=%d", k, w);
    TEST_MATRIX(2 * k * w * w, liberation_coding_bitmatrix, (k, w));
    TEST_MATRIX(2 * k * w * w, blaum_roth_coding_bitmatrix, (k, w));
    if (w == 8) TEST_MATRIX(2 * k * w * w, liber8tion_coding_bitmatrix, (k));
  }
  if (w < 8) return;
  describe("k=100 m=2 w=%d", w);
  TEST_MATRIX(100 * 2, cauchy_good_general_coding_matrix, (100, 2, w));
  if (w > 11 && w != 16) return; /* 1023 devices: from tables up to w = 11, otherwise slow */
  describe("k=1023 m=2 w=%d", w);
  TEST_MATRIX(1023 * 2, cauchy_good_general_coding_matrix, (1023, 2, w));
}

/* A square matrix.  The functions overwrite the one that they invert. */
#define MAX_ROWS 12
typedef struct {
  int elements[MAX_ROWS * MAX_ROWS];
} square_t;

static void invert(int k, int w, int is_bitmatrix)
{
  square_t before = {{0}}, a, b, inverse = {{0}}, ref_inverse = {{0}};
  int i, result, ref_result;

  describe("%s, k=%d w=%d", is_bitmatrix ? "bitmatrix" : "matrix", k, w);
  for (i = 0; i < k * k; i++) {
    before.elements[i] = one_in(2) ? 0 : is_bitmatrix ? 1 : random_value(w);
  }

  a = b = before;
  if (is_bitmatrix) {
    result = jerasure_invertible_bitmatrix(a.elements, k);
    ref_result = ref_jerasure_invertible_bitmatrix(b.elements, k);
  } else {
    result = jerasure_invertible_matrix(a.elements, k, w);
    ref_result = ref_jerasure_invertible_matrix(b.elements, k, w);
  }
  check(result == ref_result, "can it be inverted: %d instead of %d", result, ref_result);

  a = b = before;
  if (is_bitmatrix) {
    result = jerasure_invert_bitmatrix(a.elements, inverse.elements, k);
    ref_result = ref_jerasure_invert_bitmatrix(b.elements, ref_inverse.elements, k);
  } else {
    result = jerasure_invert_matrix(a.elements, inverse.elements, k, w);
    ref_result = ref_jerasure_invert_matrix(b.elements, ref_inverse.elements, k, w);
  }
  check(result == ref_result, "the inversion returns %d instead of %d", result, ref_result);
  if (result == 0) {
    check(memcmp(&inverse, &ref_inverse, sizeof(inverse)) == 0, "another inverse matrix");
  }
}

void any_matrices(int number)
{
  const int k = 1 + below(MAX_ROWS), m = 1 + below(4), w = 2 + below(31);
  code_t code = {.kind = RANDOM_MATRIX, .k = k, .m = m, .w = w};
  int erasures[MAX_DEVICES], ids[MAX_DEVICES], i, n, a, b;

  (void) number;
  n = random_erasures(k, m, erasures);
  if (one_in(3)) { /* one device twice */
    erasures[n] = erasures[below(n)];
    erasures[n + 1] = -1;
  }
  describe("k=%d m=%d w=%d, %d devices lost", k, m, w, n);
  code.matrix = random_matrix(k, m, w);
  free(make_decoding_matrix(&code, 0, erasures, ids));
  free(code.matrix);

  invert(k, w, 0);
  invert(k, w, 1);

  describe("w=%d", w);
  check(galois_inverse(0, w) == ref_galois_inverse(0, w), "galois_inverse of 0");
  for (i = 0; i < 4; i++) {
    a = (i & 1) ? 0 : random_value(w);
    b = (i & 2) ? 0 : random_value(w);
    check(galois_single_divide(a, b, w) == ref_galois_single_divide(a, b, w),
          "galois_single_divide(%d, %d)", a, b);
  }
}

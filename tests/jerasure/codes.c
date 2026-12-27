/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Random codes, sizes and losses, and what the tests of matrices and bitmatrices share.
 */

#include "jerasure_check.h"

int random_size(int unit)
{
  static const int typical[] = {1024, 1400, 2048, 4096, 8192, 65536, 104858};
  int size;

  switch (below(6)) {
    case 0:
      size = typical[below(7)];
      break;
    case 1:
      size = unit * (1 + below(16));
      break;
    case 2:
      size = 1 + below(20000);
      break;
    default:
      size = 1 + below(3000);
      break;
  }
  return (size < unit) ? unit : size / unit * unit;
}

void random_ids(int devices, int n, int *ids)
{
  int all[devices];
  int i, j;

  for (i = 0; i < devices; i++) {
    all[i] = i;
  }
  for (i = 0; i < n; i++) {
    j = i + below(devices - i);
    ids[i] = all[j];
    all[j] = all[i];
  }
  ids[n] = -1;
}

int random_erasures(int k, int m, int *erasures)
{
  const int n = 1 + below(m);

  random_ids(k + m, n, erasures);
  return n;
}

/* ---- matrices ---- */

static int random_element(int w)
{
  const uint32_t mask = (w == 32) ? 0xffffffff : (1u << w) - 1;

  switch (below(10)) {
    case 0:
    case 1:
      return 0;
    case 2:
    case 3:
    case 4:
      return 1;
    default:
      return (int) (random_word() & mask);
  }
}

static void fill_row(int *matrix, int k, int row, int element)
{
  int j;

  for (j = 0; j < k; j++) {
    matrix[row * k + j] = element;
  }
}

/* Every device has an element in one row only, which is usually 1 */
static void make_local_parities(int *matrix, int k, int m)
{
  int i, j, own;

  for (j = 0; j < k; j++) {
    own = below(m);
    for (i = 0; i < m; i++) {
      if (i != own) {
        matrix[i * k + j] = 0;
      } else if (!one_in(9)) {
        matrix[i * k + j] = 1;
      }
    }
  }
}

int *random_matrix(int k, int m, int w)
{
  int *matrix = malloc(sizeof(int) * k * m);
  int i;

  for (i = 0; i < k * m; i++) {
    matrix[i] = random_element(w);
  }
  switch (below(8)) {
    case 0:
      for (i = 0; i < m; i++) {
        fill_row(matrix, k, i, 1);
      }
      break;
    case 1: /* small elements */
      for (i = 0; i < k * m; i++) {
        if (matrix[i] > 1 || matrix[i] < 0) matrix[i] = 1 + below(3);
      }
      break;
    case 2:
      fill_row(matrix, k, 0, 1);
      break;
    case 3:
      if (m > 1) fill_row(matrix, k, 1, 0);
      break;
    case 4: /* two equal rows: the loss of two data devices cannot be repaired */
      if (m > 1) memcpy(matrix + k, matrix, sizeof(int) * k);
      break;
    case 5: /* zeros and ones */
      for (i = 0; i < k * m; i++) {
        matrix[i] = (matrix[i] != 0);
      }
      break;
    case 6:
      make_local_parities(matrix, k, m);
      break;
  }
  return matrix;
}

/* ---- codes ---- */

static const char *const kind_names[] = {
    "random matrix", "vandermonde", "cauchy_orig",      "cauchy_good",
    "liberation",    "liberation",  "random bitmatrix",
};

static void describe_code(const code_t *c)
{
  describe("%s, k=%d m=%d w=%d size=%d packetsize=%d", kind_names[c->kind], c->k, c->m, c->w,
           c->size, c->packetsize);
}

void random_matrix_code(code_t *c)
{
  static const kind_t kinds[] = {RANDOM_MATRIX, CAUCHY_ORIGINAL, VANDERMONDE, VANDERMONDE};

  c->kind = kinds[below(4)];
  c->w = one_in(8) ? 32 : 8 << below(2);
  c->k = 1 + below(one_in(12) ? 70 : 12);
  c->m = 1 + below(6);
  c->size = random_size(c->w / 8);
  c->packetsize = 0;
  c->bitmatrix = NULL;
  switch (c->kind) {
    case RANDOM_MATRIX:
      c->matrix = random_matrix(c->k, c->m, c->w);
      break;
    case CAUCHY_ORIGINAL:
      c->matrix = cauchy_original_coding_matrix(c->k, c->m, c->w);
      break;
    case VANDERMONDE:
    default:
      c->matrix = reed_sol_vandermonde_coding_matrix(c->k, c->m, c->w);
      break;
  }
  describe_code(c);
}

/* The first row is a parity, the others are any sums */
static int *random_bits(int k, int m)
{
  int *bits = malloc(sizeof(int) * k * m);
  int i;

  for (i = 0; i < k * m; i++) {
    bits[i] = (i < k) || one_in(2);
  }
  return bits;
}

void random_bitmatrix_code(code_t *c)
{
  static const kind_t kinds[] = {LIBERATION, RANDOM_MATRIX, CAUCHY_ORIGINAL, CAUCHY_GOOD};
  static const int widths[] = {4, 5, 7, 8};

  c->kind = kinds[below(4)];
  if (one_in(12)) c->kind = one_in(2) ? WIDE_LIBERATION : RANDOM_BITS;
  c->w = one_in(20) ? 16 << below(2) : widths[below(4)];
  c->k = 2 + below((c->w == 4) ? 9 : 6);
  c->m = 1 + below(4);
  c->packetsize = one_in(4) ? 1024 : 8 * (1 + below(one_in(3) ? 300 : 40));
  c->matrix = NULL;
  switch (c->kind) {
    case RANDOM_MATRIX:
      c->matrix = random_matrix(c->k, c->m, c->w);
      break;
    case CAUCHY_ORIGINAL:
      c->matrix = cauchy_original_coding_matrix(c->k, c->m, c->w);
      break;
    case CAUCHY_GOOD:
      c->matrix = cauchy_good_general_coding_matrix(c->k, c->m, c->w);
      break;
    case WIDE_LIBERATION:
      c->w = 67;
      c->k = 2 + below(3);
      c->m = 2;
      c->packetsize = 8 * (1 + below(9));
      c->bitmatrix = liberation_coding_bitmatrix(c->k, c->w);
      break;
    case RANDOM_BITS:
      c->w = 1;
      c->k = 2 + below(60);
      c->bitmatrix = random_bits(c->k, c->m);
      break;
    case LIBERATION:
    default:
      c->w = one_in(2) ? 5 : 7;
      c->k = 2 + below(c->w - 1);
      c->m = 2;
      c->bitmatrix = liberation_coding_bitmatrix(c->k, c->w);
      break;
  }
  if (c->matrix != NULL) c->bitmatrix = jerasure_matrix_to_bitmatrix(c->k, c->m, c->w, c->matrix);
  c->size = c->packetsize * c->w * (1 + below(4));
  describe_code(c);
}

void free_code(code_t *c)
{
  free(c->matrix);
  free(c->bitmatrix);
}

/* ---- decoding ---- */

int has_parity(const code_t *c)
{
  int j;

  if (c->kind == LIBERATION || c->kind == WIDE_LIBERATION || c->kind == RANDOM_BITS) return 1;
  for (j = 0; j < c->k; j++) {
    if (c->matrix[j] != 1) return 0;
  }
  return 1;
}

int *make_decoding_matrix(const code_t *c, int is_bitmatrix, int *erasures, int *ids)
{
  const int k = c->k, m = c->m, w = c->w;
  const size_t bytes = sizeof(int) * k * k * (is_bitmatrix ? w * w : 1);
  const char *function;
  int *decoding = malloc(bytes), *ref_decoding = malloc(bytes);
  int *erased = jerasure_erasures_to_erased(k, m, erasures);
  int ref_ids[MAX_DEVICES], result, ref_result;

  if (is_bitmatrix) {
    function = "jerasure_make_decoding_bitmatrix";
    result = jerasure_make_decoding_bitmatrix(k, m, w, c->bitmatrix, erased, decoding, ids);
    ref_result =
        ref_jerasure_make_decoding_bitmatrix(k, m, w, c->bitmatrix, erased, ref_decoding, ref_ids);
  } else {
    function = "jerasure_make_decoding_matrix";
    result = jerasure_make_decoding_matrix(k, m, w, c->matrix, erased, decoding, ids);
    ref_result =
        ref_jerasure_make_decoding_matrix(k, m, w, c->matrix, erased, ref_decoding, ref_ids);
  }
  check(result == ref_result, "%s returns %d instead of %d", function, result, ref_result);
  check(memcmp(ids, ref_ids, sizeof(int) * k) == 0, "%s: other devices", function);
  if (result == 0) {
    check(memcmp(decoding, ref_decoding, bytes) == 0, "%s: another matrix", function);
  } else {
    free(decoding);
    decoding = NULL;
  }
  free(ref_decoding);
  free(erased);
  return decoding;
}

void decode_some(const code_t *c, decoder_t *decode, int row_k_ones, int *erasures, regions_t *lost,
                 const regions_t *repaired)
{
  regions_t expected;
  char *ptrs[MAX_REGIONS];
  int i, id, region;

  copy_regions(&expected, lost);
  memcpy(ptrs, lost->region, sizeof(ptrs));
  for (i = 0; erasures[i] >= 0; i++) {
    id = erasures[i];
    if (one_in(2)) {
      ptrs[id] = NULL;
    } else {
      memcpy(expected.region[id], repaired->region[id], c->size);
    }
  }
  check(decode(c, row_k_ones, erasures, ptrs) == 0, "an error if some devices are not wanted");
  region = different_region(lost, &expected);
  check(region < 0, "if some devices are not wanted, region %d differs", region);
  forget_statistics();
  free_regions(&expected);
}

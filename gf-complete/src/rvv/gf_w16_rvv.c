/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * RISC-V Vector kernels for GF(2^16), split 4,16 tables, standard memory layout (ALTMAP stays with
 * the scalar code, see gf_w16.c).  Segment accesses separate the low and the high bytes of the
 * words.  A product is then the sum of eight look-ups, one for each digit d of the word and byte b
 * of the product:
 *
 *   byte b = sum over d of table[2d + b][digit d]
 */

#include "gf_int.h"
#include "gf_rvv_common.h"
#include "gf_w16.h"

/* Bytes of the tables of a multiplier: 4 digits, 2 bytes of the product, 16 entries */
#define GF_W16_TABLES 128

/* Part i of the bytes of this number in the words of a segment load */
#define GF_W16_PART(planes, byte, i) \
  __riscv_vget_v_u8m2_u8m1(__riscv_vget_v_u8m2x2_u8m2(planes, byte), i)

/* s = n <= 2 vlmax words of memory: s0 and s1 have the low bytes, s2 and s3 the high ones.  planes
   is a variable to load them. */
#define GF_W16_LOAD(s, planes, address, n)                                           \
  (planes = __riscv_vlseg2e8_v_u8m2x2(address, n), s##0 = GF_W16_PART(planes, 0, 0), \
   s##1 = GF_W16_PART(planes, 0, 1), s##2 = GF_W16_PART(planes, 1, 0),               \
   s##3 = GF_W16_PART(planes, 1, 1))

#define GF_W16_STORE(address, s, n, vlmax) \
  gf_w16_store_rvv(address, s##0, s##1, s##2, s##3, n, vlmax)

GF_RVV_INLINE void gf_w16_store_rvv(uint8_t *address, vuint8m1_t low0, vuint8m1_t low1,
                                    vuint8m1_t high0, vuint8m1_t high1, size_t n, size_t vlmax)
{
  const size_t first = (n < vlmax) ? n : vlmax;

  __riscv_vsseg2e8_v_u8m1x2(address, __riscv_vcreate_v_u8m1x2(low0, high0), first);
  __riscv_vsseg2e8_v_u8m1x2(address + 2 * first, __riscv_vcreate_v_u8m1x2(low1, high1), n - first);
}

/* s += what one digit of the words contributes to their products with a multiplier.  digit0 and
   digit1 are this digit in the first and the second half of the words.  low and high are variables
   to load its two tables. */
#define GF_W16_ADD_DIGIT(s, low, high, tables, digit0, digit1, vl)                     \
  (low = __riscv_vle8_v_u8m1(tables, vl), high = __riscv_vle8_v_u8m1(tables + 16, vl), \
   s##0 = gf_rvv_add_look_up(s##0, low, digit0, vl),                                   \
   s##1 = gf_rvv_add_look_up(s##1, low, digit1, vl),                                   \
   s##2 = gf_rvv_add_look_up(s##2, high, digit0, vl),                                  \
   s##3 = gf_rvv_add_look_up(s##3, high, digit1, vl))

/* s += the products, digit by digit.  tables moves on to those of the next product. */
#define GF_W16_ADD_PRODUCT(s, low, high, tables, low_digit, high_digit, vl)       \
  (GF_W16_ADD_DIGIT(s, low, high, tables, low_digit##0, low_digit##1, vl),        \
   GF_W16_ADD_DIGIT(s, low, high, tables + 32, high_digit##0, high_digit##1, vl), \
   GF_W16_ADD_DIGIT(s, low, high, tables + 64, low_digit##2, low_digit##3, vl),   \
   GF_W16_ADD_DIGIT(s, low, high, tables + 96, high_digit##2, high_digit##3, vl), \
   tables += GF_W16_TABLES)

/* gf_rvv_sum_of_products.  The sums of dest[0] to dest[3] stay in registers, sumA to sumD, while
   the sources go by, so that every segment access is made once, and not once for every pair of a
   source and a destination. */
GF_RVV_INLINE void gf_w16_sums_rvv(int k, const int m, const gf_rvv_source *src,
                                   const uint8_t *tables, uint8_t *const *dest, size_t bytes)
{
  const size_t vlmax = __riscv_vsetvlmax_e8m1();
  size_t at, n;
  int s;

  for (at = 0; at < bytes; at += 2 * n) {
    const uint8_t *t = tables;
    vuint8m2x2_t planes;
    vuint8m1_t low, high;
    GF_RVV_DECLARE(x);
    GF_RVV_DECLARE(low_digit);
    GF_RVV_DECLARE(high_digit);
    GF_RVV_DECLARE(sumA);
    GF_RVV_DECLARE(sumB);
    GF_RVV_DECLARE(sumC);
    GF_RVV_DECLARE(sumD);

    n = __riscv_vsetvl_e8m2((bytes - at) / 2);
    GF_RVV_ZERO(sumA, vlmax);
    GF_RVV_ZERO(sumB, vlmax);
    GF_RVV_ZERO(sumC, vlmax);
    GF_RVV_ZERO(sumD, vlmax);
    for (s = 0; s < k; s++) {
      const uint8_t *action = src[s].action;

      GF_W16_LOAD(x, planes, src[s].region + at, n);
      if (m > 0 && action[0] == GF_RVV_ITSELF) GF_RVV_ADD(sumA, x, vlmax);
      if (m > 1 && action[1] == GF_RVV_ITSELF) GF_RVV_ADD(sumB, x, vlmax);
      if (m > 2 && action[2] == GF_RVV_ITSELF) GF_RVV_ADD(sumC, x, vlmax);
      if (m > 3 && action[3] == GF_RVV_ITSELF) GF_RVV_ADD(sumD, x, vlmax);
      if (src[s].products == 0) continue;
      GF_RVV_LOW_DIGITS(low_digit, x, vlmax);
      GF_RVV_HIGH_DIGITS(high_digit, x, vlmax); /* the last use of x: m = 4 needs its registers */
      if (m > 0 && action[0] == GF_RVV_PRODUCT)
        GF_W16_ADD_PRODUCT(sumA, low, high, t, low_digit, high_digit, vlmax);
      if (m > 1 && action[1] == GF_RVV_PRODUCT)
        GF_W16_ADD_PRODUCT(sumB, low, high, t, low_digit, high_digit, vlmax);
      if (m > 2 && action[2] == GF_RVV_PRODUCT)
        GF_W16_ADD_PRODUCT(sumC, low, high, t, low_digit, high_digit, vlmax);
      if (m > 3 && action[3] == GF_RVV_PRODUCT)
        GF_W16_ADD_PRODUCT(sumD, low, high, t, low_digit, high_digit, vlmax);
    }
    if (m > 0) GF_W16_STORE(dest[0] + at, sumA, n, vlmax);
    if (m > 1) GF_W16_STORE(dest[1] + at, sumB, n, vlmax);
    if (m > 2) GF_W16_STORE(dest[2] + at, sumC, n, vlmax);
    if (m > 3) GF_W16_STORE(dest[3] + at, sumD, n, vlmax);
  }
}

/* gf_rvv_multiply with registers for all eight tables */
static void gf_w16_split_region_rvv(const uint8_t *src, uint8_t *dest, size_t bytes,
                                    const uint8_t *tables, int add)
{
  const size_t vlmax = __riscv_vsetvlmax_e8m1();
  const vuint8m1_t t0 = __riscv_vle8_v_u8m1(tables, vlmax);
  const vuint8m1_t t1 = __riscv_vle8_v_u8m1(tables + 16, vlmax);
  const vuint8m1_t t2 = __riscv_vle8_v_u8m1(tables + 32, vlmax);
  const vuint8m1_t t3 = __riscv_vle8_v_u8m1(tables + 48, vlmax);
  const vuint8m1_t t4 = __riscv_vle8_v_u8m1(tables + 64, vlmax);
  const vuint8m1_t t5 = __riscv_vle8_v_u8m1(tables + 80, vlmax);
  const vuint8m1_t t6 = __riscv_vle8_v_u8m1(tables + 96, vlmax);
  const vuint8m1_t t7 = __riscv_vle8_v_u8m1(tables + 112, vlmax);
  size_t words, vl;

  for (words = bytes / 2; words > 0; words -= vl, src += 2 * vl, dest += 2 * vl) {
    vuint8m1x2_t planes;
    vuint8m1_t x, digit, low, high;

    vl = __riscv_vsetvl_e8m1(words);
    planes = __riscv_vlseg2e8_v_u8m1x2(src, vl);
    x = __riscv_vget_v_u8m1x2_u8m1(planes, 0);
    digit = gf_rvv_low_digit(x, vl);
    low = gf_rvv_look_up(t0, digit, vl);
    high = gf_rvv_look_up(t1, digit, vl);
    digit = gf_rvv_high_digit(x, vl);
    low = gf_rvv_add_look_up(low, t2, digit, vl);
    high = gf_rvv_add_look_up(high, t3, digit, vl);
    x = __riscv_vget_v_u8m1x2_u8m1(planes, 1);
    digit = gf_rvv_low_digit(x, vl);
    low = gf_rvv_add_look_up(low, t4, digit, vl);
    high = gf_rvv_add_look_up(high, t5, digit, vl);
    digit = gf_rvv_high_digit(x, vl);
    low = gf_rvv_add_look_up(low, t6, digit, vl);
    high = gf_rvv_add_look_up(high, t7, digit, vl);
    if (add) {
      planes = __riscv_vlseg2e8_v_u8m1x2(dest, vl);
      low = gf_rvv_add(low, __riscv_vget_v_u8m1x2_u8m1(planes, 0), vl);
      high = gf_rvv_add(high, __riscv_vget_v_u8m1x2_u8m1(planes, 1), vl);
    }
    __riscv_vsseg2e8_v_u8m1x2(dest, __riscv_vcreate_v_u8m1x2(low, high), vl);
  }
}

static void gf_w16_split_4_16_lazy_multiply_region_rvv(gf_t *gf, void *src, void *dest,
                                                       gf_val_32_t val, int bytes, int add)
{
  uint8_t tables[GF_W16_TABLES + __riscv_vlenb()];

  if (gf_rvv_begin_region(gf, src, dest, val, bytes, add)) return;
  gf_rvv_digit_tables(gf, val, tables);
  gf_w16_split_region_rvv(src, dest, bytes, tables, add);
}

/* One copy of the loop for every m > 1, in which the compiler has answered all questions about m */
static void gf_w16_sum_of_products_rvv(int k, int m, const gf_rvv_source *src,
                                       const uint8_t *tables, uint8_t *const *dest, size_t bytes)
{
  switch (m) {
    case 1:
      gf_rvv_one_destination(k, src, tables, GF_W16_TABLES, gf_w16_split_region_rvv, dest[0],
                             bytes);
      break;
    case 2:
      gf_w16_sums_rvv(k, 2, src, tables, dest, bytes);
      break;
    case 3:
      gf_w16_sums_rvv(k, 3, src, tables, dest, bytes);
      break;
    case 4:
      gf_w16_sums_rvv(k, 4, src, tables, dest, bytes);
      break;
  }
}

const gf_rvv_kernels gf_w16_rvv_kernels = {
    .multiply_region = gf_w16_split_4_16_lazy_multiply_region_rvv,
    .word_bytes = 2,
    .destinations = GF_RVV_DESTINATIONS,
    .sources = 16,
    .table_bytes = GF_W16_TABLES,
    .make_tables = gf_rvv_digit_tables,
    .sum_of_products = gf_w16_sum_of_products_rvv,
};

void gf_w16_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf, multiply_region, w32, gf_w16_split_4_16_lazy_multiply_region_rvv)
}

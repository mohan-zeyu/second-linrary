/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * RISC-V Vector kernels for GF(2^8).  With the split 8,4 tables of Plank, Greenan and Miller
 * (FAST'13) a product is two look-ups in tables of 16 bytes:
 *
 *   a * x = low[a][x & 15] ^ high[a][x >> 4]
 */

#include "gf_int.h"
#include "gf_rvv_common.h"
#include "gf_w8.h"

/* Bytes of the two tables of a multiplier, low and high */
#define GF_W8_TABLES 32

/* s += the product of the bytes that have these digits with the multiplier of these tables.  low
   and high are variables to load the tables; tables moves on to those of the next product. */
#define GF_W8_ADD_PRODUCT(s, low, high, tables, low_digit, high_digit, vl)                 \
  (low = __riscv_vle8_v_u8m1(tables, vl), high = __riscv_vle8_v_u8m1(tables + 16, vl),     \
   GF_RVV_ADD_LOOK_UP(s, low, low_digit, vl), GF_RVV_ADD_LOOK_UP(s, high, high_digit, vl), \
   tables += GF_W8_TABLES)

/* s = what the first source, the bytes x, contributes to destination i.  There are digits of x only
   if the source has products. */
#define GF_W8_BEGIN(s, source, i, x, low, high, tables, low_digit, high_digit, vl) \
  do {                                                                             \
    if ((source)->action[i] == GF_RVV_ITSELF) {                                    \
      GF_RVV_COPY(s, x);                                                           \
    } else if ((source)->products > 0 && (source)->action[i] == GF_RVV_PRODUCT) {  \
      low = __riscv_vle8_v_u8m1(tables, vl);                                       \
      high = __riscv_vle8_v_u8m1(tables + 16, vl);                                 \
      GF_RVV_LOOK_UP(s, low, low_digit, vl);                                       \
      GF_RVV_ADD_LOOK_UP(s, high, high_digit, vl);                                 \
      tables += GF_W8_TABLES;                                                      \
    } else {                                                                       \
      GF_RVV_ZERO(s, vl);                                                          \
    }                                                                              \
  } while (0)

/* gf_rvv_sum_of_products.  The sums of dest[0] to dest[3] stay in registers, sumA to sumD, while
   the sources go by, so that every source is read once and every destination is written once. */
GF_RVV_INLINE void gf_w8_sums_rvv(int k, const int m, const gf_rvv_source *src,
                                  const uint8_t *tables, uint8_t *const *dest, size_t bytes)
{
  const size_t vlmax = __riscv_vsetvlmax_e8m1();
  size_t at, n;
  int s;

  for (at = 0; at < bytes; at += n) {
    const uint8_t *t = tables;
    vuint8m4_t group;
    vuint8m1_t low, high;
    GF_RVV_DECLARE(x);
    GF_RVV_DECLARE(low_digit);
    GF_RVV_DECLARE(high_digit);
    GF_RVV_DECLARE(sumA);
    GF_RVV_DECLARE(sumB);
    GF_RVV_DECLARE(sumC);
    GF_RVV_DECLARE(sumD);

    n = __riscv_vsetvl_e8m4(bytes - at);
    GF_RVV_LOAD(x, group, src[0].region + at, n);
    if (src[0].products > 0) {
      GF_RVV_LOW_DIGITS(low_digit, x, vlmax);
      GF_RVV_HIGH_DIGITS(high_digit, x, vlmax);
    }
    if (m > 0) GF_W8_BEGIN(sumA, src, 0, x, low, high, t, low_digit, high_digit, vlmax);
    if (m > 1) GF_W8_BEGIN(sumB, src, 1, x, low, high, t, low_digit, high_digit, vlmax);
    if (m > 2) GF_W8_BEGIN(sumC, src, 2, x, low, high, t, low_digit, high_digit, vlmax);
    if (m > 3) GF_W8_BEGIN(sumD, src, 3, x, low, high, t, low_digit, high_digit, vlmax);
    for (s = 1; s < k; s++) {
      const uint8_t *action = src[s].action;

      GF_RVV_LOAD(x, group, src[s].region + at, n);
      if (m > 0 && action[0] == GF_RVV_ITSELF) GF_RVV_ADD(sumA, x, vlmax);
      if (m > 1 && action[1] == GF_RVV_ITSELF) GF_RVV_ADD(sumB, x, vlmax);
      if (m > 2 && action[2] == GF_RVV_ITSELF) GF_RVV_ADD(sumC, x, vlmax);
      if (m > 3 && action[3] == GF_RVV_ITSELF) GF_RVV_ADD(sumD, x, vlmax);
      if (src[s].products == 0) continue;
      GF_RVV_LOW_DIGITS(low_digit, x, vlmax);
      GF_RVV_HIGH_DIGITS(high_digit, x, vlmax); /* the last use of x: m = 4 needs its registers */
      if (m > 0 && action[0] == GF_RVV_PRODUCT)
        GF_W8_ADD_PRODUCT(sumA, low, high, t, low_digit, high_digit, vlmax);
      if (m > 1 && action[1] == GF_RVV_PRODUCT)
        GF_W8_ADD_PRODUCT(sumB, low, high, t, low_digit, high_digit, vlmax);
      if (m > 2 && action[2] == GF_RVV_PRODUCT)
        GF_W8_ADD_PRODUCT(sumC, low, high, t, low_digit, high_digit, vlmax);
      if (m > 3 && action[3] == GF_RVV_PRODUCT)
        GF_W8_ADD_PRODUCT(sumD, low, high, t, low_digit, high_digit, vlmax);
    }
    if (m > 0) GF_RVV_STORE(dest[0] + at, sumA, n, vlmax);
    if (m > 1) GF_RVV_STORE(dest[1] + at, sumB, n, vlmax);
    if (m > 2) GF_RVV_STORE(dest[2] + at, sumC, n, vlmax);
    if (m > 3) GF_RVV_STORE(dest[3] + at, sumD, n, vlmax);
  }
}

/* One copy of the loop for every m, in which the compiler has answered all questions about m */
static void gf_w8_sum_of_products_rvv(int k, int m, const gf_rvv_source *src, const uint8_t *tables,
                                      uint8_t *const *dest, size_t bytes)
{
  switch (m) {
    case 1:
      gf_w8_sums_rvv(k, 1, src, tables, dest, bytes);
      break;
    case 2:
      gf_w8_sums_rvv(k, 2, src, tables, dest, bytes);
      break;
    case 3:
      gf_w8_sums_rvv(k, 3, src, tables, dest, bytes);
      break;
    case 4:
      gf_w8_sums_rvv(k, 4, src, tables, dest, bytes);
      break;
  }
}

static void gf_w8_copy_tables(gf_t *gf, uint32_t val, uint8_t *tables)
{
  const struct gf_w8_half_table_data *all = ((gf_internal_t *) gf->scratch)->private;

  memcpy(tables, all->low[val], 16);
  memcpy(tables + 16, all->high[val], 16);
}

void gf_rvv_translate_bytes(const uint8_t *src, uint8_t *dest, size_t bytes,
                            const uint8_t *low_table, const uint8_t *high_table, int add)
{
  const size_t vlmax = __riscv_vsetvlmax_e8m1();
  const vuint8m1_t low = __riscv_vle8_v_u8m1(low_table, 16);
  const vuint8m1_t high = __riscv_vle8_v_u8m1(high_table, 16);
  size_t vl;

  for (; bytes >= 4 * vlmax; bytes -= 4 * vlmax, src += 4 * vlmax, dest += 4 * vlmax) {
    vuint8m4_t group;
    GF_RVV_DECLARE(x);
    GF_RVV_DECLARE(low_digit);
    GF_RVV_DECLARE(high_digit);
    GF_RVV_DECLARE(sum);

    GF_RVV_LOAD(x, group, src, 4 * vlmax);
    GF_RVV_LOW_DIGITS(low_digit, x, vlmax);
    GF_RVV_HIGH_DIGITS(high_digit, x, vlmax);
    GF_RVV_LOOK_UP(sum, low, low_digit, vlmax);
    GF_RVV_ADD_LOOK_UP(sum, high, high_digit, vlmax);
    if (add) {
      GF_RVV_LOAD(x, group, dest, 4 * vlmax);
      GF_RVV_ADD(sum, x, vlmax);
    }
    GF_RVV_STORE(dest, sum, 4 * vlmax, vlmax);
  }
  for (; bytes > 0; bytes -= vl, src += vl, dest += vl) {
    vl = __riscv_vsetvl_e8m1(bytes);
    vuint8m1_t x = __riscv_vle8_v_u8m1(src, vl);
    vuint8m1_t sum = gf_rvv_look_up(low, gf_rvv_low_digit(x, vl), vl);
    sum = gf_rvv_add_look_up(sum, high, gf_rvv_high_digit(x, vl), vl);
    if (add) sum = gf_rvv_add(sum, __riscv_vle8_v_u8m1(dest, vl), vl);
    __riscv_vse8_v_u8m1(dest, sum, vl);
  }
}

static void gf_w8_split_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val,
                                            int bytes, int add)
{
  /* Also right for GF_MULT_DEFAULT: its gf_w8_default_data begins with the same tables */
  const struct gf_w8_half_table_data *tables = ((gf_internal_t *) gf->scratch)->private;

  if (gf_rvv_begin_region(gf, src, dest, val, bytes, add)) return;
  gf_rvv_translate_bytes(src, dest, bytes, tables->low[val], tables->high[val], add);
}

const gf_rvv_kernels gf_w8_rvv_kernels = {
    .multiply_region = gf_w8_split_multiply_region_rvv,
    .word_bytes = 1,
    .destinations = GF_RVV_DESTINATIONS,
    .sources = GF_RVV_SOURCES,
    .table_bytes = GF_W8_TABLES,
    .make_tables = gf_w8_copy_tables,
    .sum_of_products = gf_w8_sum_of_products_rvv,
};

/* Shift and add: for val = sum of 2^i, the sum of 2^i * src */
static void gf_w8_bytwo_b_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val,
                                              int bytes, int add)
{
  const uint8_t poly = (uint8_t) ((gf_internal_t *) gf->scratch)->prim_poly;
  const uint8_t *from = src;
  uint8_t *to = dest;
  size_t left, vl;
  gf_val_32_t bits;

  if (gf_rvv_begin_region(gf, src, dest, val, bytes, add)) return;

  for (left = bytes; left > 0; left -= vl, from += vl, to += vl) {
    vl = __riscv_vsetvl_e8m8(left);
    vuint8m8_t power = __riscv_vle8_v_u8m8(from, vl), sum;
    for (bits = val; (bits & 1) == 0; bits >>= 1) {
      power = gf_rvv_times_two_w8(power, poly, vl);
    }
    sum = add ? __riscv_vxor_vv_u8m8(power, __riscv_vle8_v_u8m8(to, vl), vl) : power;
    while (bits >>= 1) {
      power = gf_rvv_times_two_w8(power, poly, vl);
      if (bits & 1) sum = __riscv_vxor_vv_u8m8(sum, power, vl);
    }
    __riscv_vse8_v_u8m8(to, sum, vl);
  }
}

void gf_w8_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf, multiply_region, w32, gf_w8_split_multiply_region_rvv)
}

void gf_w8_rvv_bytwo_b_init(gf_t *gf)
{
  SET_FUNCTION(gf, multiply_region, w32, gf_w8_bytwo_b_multiply_region_rvv)
}

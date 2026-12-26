/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * RISC-V Vector kernels for GF(2^32), split 4,32 tables, standard memory layout (ALTMAP is not
 * offered, see gf.c).  Segment accesses separate the four bytes of the words.  A product is then
 * the sum of 32 look-ups, one for each digit d of the word and byte b of the product:
 *
 *   byte b = sum over d of table[4d + b][digit d]
 */

#include "gf_int.h"
#include "gf_rvv_common.h"
#include "gf_w32.h"

/* Bytes of the tables of a multiplier: 8 digits, 4 bytes of the product, 16 entries */
#define GF_W32_TABLES 512

/* The table of digit d for byte b of the product */
GF_RVV_INLINE vuint8m1_t gf_w32_table_rvv(const uint8_t *tables, int d, int b, size_t vl)
{
  return __riscv_vle8_v_u8m1(tables + 64 * d + 16 * b, vl);
}

/* t0 to t3 = the tables of digit d */
#define GF_W32_LOAD_TABLES(t, tables, d, vl)                                             \
  (t##0 = gf_w32_table_rvv(tables, d, 0, vl), t##1 = gf_w32_table_rvv(tables, d, 1, vl), \
   t##2 = gf_w32_table_rvv(tables, d, 2, vl), t##3 = gf_w32_table_rvv(tables, d, 3, vl))

/* s0 to s3 are the four bytes of the products.  s = and s += the part of a digit that has the
   tables t0 to t3. */
#define GF_W32_LOOK_UP(s, t, digit, vl)                                            \
  (s##0 = gf_rvv_look_up(t##0, digit, vl), s##1 = gf_rvv_look_up(t##1, digit, vl), \
   s##2 = gf_rvv_look_up(t##2, digit, vl), s##3 = gf_rvv_look_up(t##3, digit, vl))
#define GF_W32_ADD_LOOK_UP(s, t, digit, vl)          \
  (s##0 = gf_rvv_add_look_up(s##0, t##0, digit, vl), \
   s##1 = gf_rvv_add_look_up(s##1, t##1, digit, vl), \
   s##2 = gf_rvv_add_look_up(s##2, t##2, digit, vl), \
   s##3 = gf_rvv_add_look_up(s##3, t##3, digit, vl))

/* s += the part of digit d, whose tables are in memory: each one is loaded where it is needed */
#define GF_W32_LOAD_AND_ADD_LOOK_UP(s, tables, d, digit, vl)                       \
  (s##0 = gf_rvv_add_look_up(s##0, gf_w32_table_rvv(tables, d, 0, vl), digit, vl), \
   s##1 = gf_rvv_add_look_up(s##1, gf_w32_table_rvv(tables, d, 1, vl), digit, vl), \
   s##2 = gf_rvv_add_look_up(s##2, gf_w32_table_rvv(tables, d, 2, vl), digit, vl), \
   s##3 = gf_rvv_add_look_up(s##3, gf_w32_table_rvv(tables, d, 3, vl), digit, vl))

/* gf_rvv_multiply, with registers for half of the 32 tables, those of the digits 0 to 3 */
static void gf_w32_split_region_rvv(const uint8_t *src, uint8_t *dest, size_t bytes,
                                    const uint8_t *tables, int add)
{
  const size_t vlmax = __riscv_vsetvlmax_e8m1();
  size_t words, vl;
  GF_RVV_DECLARE(t0_);
  GF_RVV_DECLARE(t1_);
  GF_RVV_DECLARE(t2_);
  GF_RVV_DECLARE(t3_);

  GF_W32_LOAD_TABLES(t0_, tables, 0, vlmax);
  GF_W32_LOAD_TABLES(t1_, tables, 1, vlmax);
  GF_W32_LOAD_TABLES(t2_, tables, 2, vlmax);
  GF_W32_LOAD_TABLES(t3_, tables, 3, vlmax);

  for (words = bytes / 4; words > 0; words -= vl, src += 4 * vl, dest += 4 * vl) {
    vuint8m1x4_t planes;
    vuint8m1_t x, digit;
    GF_RVV_DECLARE(sum);

    vl = __riscv_vsetvl_e8m1(words);
    planes = __riscv_vlseg4e8_v_u8m1x4(src, vl);
    x = __riscv_vget_v_u8m1x4_u8m1(planes, 0);
    digit = gf_rvv_low_digit(x, vlmax);
    GF_W32_LOOK_UP(sum, t0_, digit, vlmax);
    digit = gf_rvv_high_digit(x, vlmax);
    GF_W32_ADD_LOOK_UP(sum, t1_, digit, vlmax);
    x = __riscv_vget_v_u8m1x4_u8m1(planes, 1);
    digit = gf_rvv_low_digit(x, vlmax);
    GF_W32_ADD_LOOK_UP(sum, t2_, digit, vlmax);
    digit = gf_rvv_high_digit(x, vlmax);
    GF_W32_ADD_LOOK_UP(sum, t3_, digit, vlmax);
    x = __riscv_vget_v_u8m1x4_u8m1(planes, 2);
    digit = gf_rvv_low_digit(x, vlmax);
    GF_W32_LOAD_AND_ADD_LOOK_UP(sum, tables, 4, digit, vlmax);
    digit = gf_rvv_high_digit(x, vlmax);
    GF_W32_LOAD_AND_ADD_LOOK_UP(sum, tables, 5, digit, vlmax);
    x = __riscv_vget_v_u8m1x4_u8m1(planes, 3);
    digit = gf_rvv_low_digit(x, vlmax);
    GF_W32_LOAD_AND_ADD_LOOK_UP(sum, tables, 6, digit, vlmax);
    digit = gf_rvv_high_digit(x, vlmax);
    GF_W32_LOAD_AND_ADD_LOOK_UP(sum, tables, 7, digit, vlmax);
    if (add) {
      planes = __riscv_vlseg4e8_v_u8m1x4(dest, vl);
      sum0 = gf_rvv_add(sum0, __riscv_vget_v_u8m1x4_u8m1(planes, 0), vlmax);
      sum1 = gf_rvv_add(sum1, __riscv_vget_v_u8m1x4_u8m1(planes, 1), vlmax);
      sum2 = gf_rvv_add(sum2, __riscv_vget_v_u8m1x4_u8m1(planes, 2), vlmax);
      sum3 = gf_rvv_add(sum3, __riscv_vget_v_u8m1x4_u8m1(planes, 3), vlmax);
    }
    __riscv_vsseg4e8_v_u8m1x4(dest, __riscv_vcreate_v_u8m1x4(sum0, sum1, sum2, sum3), vl);
  }
}

static void gf_w32_split_4_32_lazy_multiply_region_rvv(gf_t *gf, void *src, void *dest,
                                                       gf_val_32_t val, int bytes, int add)
{
  uint8_t tables[GF_W32_TABLES + __riscv_vlenb()];

  if (gf_rvv_begin_region(gf, src, dest, val, bytes, add)) return;
  gf_rvv_digit_tables(gf, val, tables);
  gf_w32_split_region_rvv(src, dest, bytes, tables, add);
}

/* Several destinations in one pass would need all 32 tables again for every vector, which costs
   what the fewer accesses to the regions save.  So m is 1. */
static void gf_w32_sum_of_products_rvv(int k, int m, const gf_rvv_source *src,
                                       const uint8_t *tables, uint8_t *const *dest, size_t bytes)
{
  (void) m;
  gf_rvv_one_destination(k, src, tables, GF_W32_TABLES, gf_w32_split_region_rvv, dest[0], bytes);
}

const gf_rvv_kernels gf_w32_rvv_kernels = {
    .multiply_region = gf_w32_split_4_32_lazy_multiply_region_rvv,
    .word_bytes = 4,
    .destinations = 1,
    .sources = 16,
    .table_bytes = GF_W32_TABLES,
    .make_tables = gf_rvv_digit_tables,
    .sum_of_products = gf_w32_sum_of_products_rvv,
};

void gf_w32_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf, multiply_region, w32, gf_w32_split_4_32_lazy_multiply_region_rvv)
}

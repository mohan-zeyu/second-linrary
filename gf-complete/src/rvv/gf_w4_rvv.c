/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * RISC-V Vector region multiply for GF(2^4).  A byte holds two words, so with the 16 products T of
 * the multiplier the product of a byte is T[x & 15] ^ (T << 4)[x >> 4]: the loop of GF(2^8) with
 * other tables.
 */

#include "gf_int.h"
#include "gf_rvv_common.h"
#include "gf_w4.h"

static void gf_w4_single_table_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val,
                                                   int bytes, int add)
{
  const struct gf_single_table_data *tables = ((gf_internal_t *) gf->scratch)->private;
  uint8_t high[16];
  int i;

  if (gf_rvv_begin_region(gf, src, dest, val, bytes, add)) return;

  for (i = 0; i < 16; i++) {
    high[i] = tables->mult[val][i] << 4;
  }
  gf_rvv_translate_bytes(src, dest, bytes, tables->mult[val], high, add);
}

void gf_w4_rvv_single_table_init(gf_t *gf)
{
  SET_FUNCTION(gf, multiply_region, w32, gf_w4_single_table_multiply_region_rvv)
}

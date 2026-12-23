/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_w4_rvv.c
 *
 * RISC-V Vector (RVV 1.0) region multiply for GF(2^4), single-table method: the RVV twin of
 * gf_w4_single_table_sse_multiply_region() and w4_single_table_multiply_region_neon().  A byte holds two words, so with the 16
 * products T of the multiplier the product of a byte is T[x & 15] ^ (T << 4)[x >> 4]: the loop of GF(2^8) with other tables.
 */

#include "gf_int.h"
#include "gf_w4.h"
#include "gf_rvv_common.h"

static
void
gf_w4_single_table_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int xor)
{
  struct gf_single_table_data *std;
  gf_region_data rd;
  uint8_t high[16];
  int i;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  std = (struct gf_single_table_data *) ((gf_internal_t *) (gf->scratch))->private;
  for (i = 0; i < 16; i++) high[i] = std->mult[val][i] << 4;

  /* The argument checks of the scalar single-table path; RVV needs no aligned part, so the kernel gets the whole region. */
  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 1);
  gf_rvv_split_region((const uint8_t *) src, (uint8_t *) dest, bytes, std->mult[val], high, xor);
}

void gf_w4_rvv_single_table_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w4_single_table_multiply_region_rvv)
}

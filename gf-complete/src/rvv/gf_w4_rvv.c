/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_w4_rvv.c
 *
 * RISC-V Vector (RVV 1.0) region multiply for GF(2^4), single-table method:
 * the RVV twin of gf_w4_single_table_sse_multiply_region() and
 * w4_single_table_multiply_region_neon().  Every byte holds two GF(16)
 * elements; with T = mult[val] (values 0..15):
 *
 *   result = T[x & 0x0f] ^ (T << 4)[x >> 4]
 */

#include "gf_int.h"
#include "gf_w4.h"
#include "gf_rvv_common.h"

GF_RVV_INLINE gf_rvv_u8n_t
w4_mul(gf_rvv_u8n_t x, gf_rvv_u8n_t tl, gf_rvv_u8n_t th, size_t vl)
{
  gf_rvv_u8n_t il = gf_rvv_and_n(x, 0x0f, vl);
  gf_rvv_u8n_t ih = gf_rvv_srl_n(x, 4, vl);
  return gf_rvv_xor_n(gf_rvv_gather_n(tl, il, vl), gf_rvv_gather_n(th, ih, vl), vl);
}

GF_RVV_INLINE void
w4_single_table_region(const uint8_t *s, uint8_t *d, size_t n,
                       const uint8_t *row, const int xor)
{
  gf_rvv_u8n_t tl = gf_rvv_le_n(row, 16);
  gf_rvv_u8n_t th = gf_rvv_sll_n(tl, 4, 16);

#if GF_RVV_UNROLL >= 2
  size_t vlmax = gf_rvv_setvlmax_n();
  while (n >= 2 * vlmax) {
    gf_rvv_u8n_t r0 = w4_mul(gf_rvv_le_n(s, vlmax), tl, th, vlmax);
    gf_rvv_u8n_t r1 = w4_mul(gf_rvv_le_n(s + vlmax, vlmax), tl, th, vlmax);
    if (xor) {
      r0 = gf_rvv_xor_n(r0, gf_rvv_le_n(d, vlmax), vlmax);
      r1 = gf_rvv_xor_n(r1, gf_rvv_le_n(d + vlmax, vlmax), vlmax);
    }
    gf_rvv_se_n(d, r0, vlmax);
    gf_rvv_se_n(d + vlmax, r1, vlmax);
    s += 2 * vlmax;
    d += 2 * vlmax;
    n -= 2 * vlmax;
  }
#endif
  while (n > 0) {
    size_t vl = gf_rvv_setvl_n(n);
    gf_rvv_u8n_t r = w4_mul(gf_rvv_le_n(s, vl), tl, th, vl);
    if (xor) r = gf_rvv_xor_n(r, gf_rvv_le_n(d, vl), vl);
    gf_rvv_se_n(d, r, vl);
    s += vl;
    d += vl;
    n -= vl;
  }
}

static
void
gf_w4_single_table_multiply_region_rvv(gf_t *gf, void *src, void *dest,
                                       gf_val_32_t val, int bytes, int xor)
{
  struct gf_single_table_data *std;
  gf_region_data rd;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  std = (struct gf_single_table_data *) ((gf_internal_t *) (gf->scratch))->private;

  /* Argument checks as the scalar single-table path; no alignment region. */
  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 1);

  if (xor)
    w4_single_table_region((const uint8_t *) rd.s_start, (uint8_t *) rd.d_start, bytes,
                           std->mult[val], 1);
  else
    w4_single_table_region((const uint8_t *) rd.s_start, (uint8_t *) rd.d_start, bytes,
                           std->mult[val], 0);
}

void gf_w4_rvv_single_table_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w4_single_table_multiply_region_rvv)
}

/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_w8_rvv.c
 *
 * RISC-V Vector (RVV 1.0) region multiply for GF(2^8): the split 8,4 table
 * method of Plank et al. (FAST'13), i.e. the RVV twin of
 * gf_w8_split_multiply_region_sse() (pshufb) and
 * gf_w8_split_multiply_region_neon() (tbl).
 *
 *   a * x = low[a][x & 0x0f] ^ high[a][x >> 4]
 *
 * Both 16-entry rows live in vector registers; vrgather.vv does 16-way table
 * lookups for a whole register group at once.  Used for GF_MULT_DEFAULT (via
 * the hybrid gf_w8_default_data) and for explicit SPLIT 8 4.
 */

#include "gf_int.h"
#include "gf_w8.h"
#include "gf_rvv_common.h"

GF_RVV_INLINE gf_rvv_u8n_t
w8_mul(gf_rvv_u8n_t x, gf_rvv_u8n_t tl, gf_rvv_u8n_t th, size_t vl)
{
  gf_rvv_u8n_t il = gf_rvv_and_n(x, 0x0f, vl);
  gf_rvv_u8n_t ih = gf_rvv_srl_n(x, 4, vl);
  return gf_rvv_xor_n(gf_rvv_gather_n(tl, il, vl), gf_rvv_gather_n(th, ih, vl), vl);
}

GF_RVV_INLINE void
w8_split_region(const uint8_t *s, uint8_t *d, size_t n,
                const uint8_t *low, const uint8_t *high, const int xor)
{
  gf_rvv_u8n_t tl = gf_rvv_le_n(low, 16);   /* lanes >= 16 are never indexed */
  gf_rvv_u8n_t th = gf_rvv_le_n(high, 16);

#if GF_RVV_UNROLL >= 2
  size_t vlmax = gf_rvv_setvlmax_n();
  while (n >= 2 * vlmax) {
    gf_rvv_u8n_t x0 = gf_rvv_le_n(s, vlmax);
    gf_rvv_u8n_t x1 = gf_rvv_le_n(s + vlmax, vlmax);
    gf_rvv_u8n_t r0 = w8_mul(x0, tl, th, vlmax);
    gf_rvv_u8n_t r1 = w8_mul(x1, tl, th, vlmax);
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
    gf_rvv_u8n_t r = w8_mul(gf_rvv_le_n(s, vl), tl, th, vl);
    if (xor) r = gf_rvv_xor_n(r, gf_rvv_le_n(d, vl), vl);
    gf_rvv_se_n(d, r, vl);
    s += vl;
    d += vl;
    n -= vl;
  }
}

static
void
gf_w8_split_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int xor)
{
  struct gf_w8_half_table_data *htd;
  gf_region_data rd;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  /* gf_w8_half_table_data is the prefix of gf_w8_default_data (gf_w8.h), so
     this serves both the DEFAULT hybrid and SPLIT 8 4. */
  htd = (struct gf_w8_half_table_data *) ((gf_internal_t *) (gf->scratch))->private;

  /* Same argument checks as the scalar table path (align 1): RVV needs no
     alignment region, so the whole buffer is processed by the vector loop. */
  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 1);

  if (xor)
    w8_split_region((const uint8_t *) rd.s_start, (uint8_t *) rd.d_start, bytes,
                    htd->low[val], htd->high[val], 1);
  else
    w8_split_region((const uint8_t *) rd.s_start, (uint8_t *) rd.d_start, bytes,
                    htd->low[val], htd->high[val], 0);
}

void gf_w8_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w8_split_multiply_region_rvv)
}

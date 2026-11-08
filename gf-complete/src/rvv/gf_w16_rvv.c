/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_w16_rvv.c
 *
 * RISC-V Vector (RVV 1.0) region multiply for GF(2^16), split 4,16 lazy
 * method: the RVV twin of gf_w16_split_4_16_lazy_sse_multiply_region() and
 * neon_w16_split_4_multiply_region().  Used for GF_MULT_DEFAULT and SPLIT 16 4
 * (standard memory layout; ALTMAP stays on the scalar path, see gf_w16.c).
 *
 * Per call, eight 16-byte tables are built (as NEON does):
 *   tl[i][j] = low  byte of (j << 4i) * val,   th[i][j] = high byte,  i = 0..3
 * A 2-field segment load splits the 16-bit words into a low-byte vector and a
 * high-byte vector (little-endian), so every lane holds one word:
 *   lo' = tl0[lo&15] ^ tl1[lo>>4] ^ tl2[hi&15] ^ tl3[hi>>4]
 *   hi' = th0[lo&15] ^ th1[lo>>4] ^ th2[hi&15] ^ th3[hi>>4]
 * 8 gathers per word vector; the segment store re-interleaves the result.
 */

#include "gf_int.h"
#include "gf_w16.h"
#include "gf_rvv_common.h"

/* GCC's pre-register-allocation scheduler hoists the many independent table gathers and raises register
   pressure past the 32 vector registers, which turns into extra whole-register spills and reloads (each
   reload also needs scalar address arithmetic).  Without it GCC 14 matches clang 18 (w=32: 1.59 -> 1.23
   instructions/byte at VLEN 256, bit-identical output; see docs/performance-report.md T7). */
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize ("no-schedule-insns")
#endif

/* Eight resident tables: LMUL 2 at most keeps them out of memory. */
#if GF_RVV_LMUL >= 2
#define W16_LMUL 2
#else
#define W16_LMUL 1
#endif

#define vu8w_t        GF_RVV_CAT3(vuint8m, W16_LMUL, _t)
#define vu8wx2_t      GF_RVV_CAT3(vuint8m, W16_LMUL, x2_t)
#define w_setvl(n)    GF_RVV_CAT(__riscv_vsetvl_e8m, W16_LMUL)(n)
#define w_le(p, vl)   GF_RVV_CAT(__riscv_vle8_v_u8m, W16_LMUL)((p), (vl))
#define w_and(v, vl)  GF_RVV_CAT(__riscv_vand_vx_u8m, W16_LMUL)((v), 0x0f, (vl))
#define w_srl(v, vl)  GF_RVV_CAT(__riscv_vsrl_vx_u8m, W16_LMUL)((v), 4, (vl))
#define w_xor(a, b, vl) GF_RVV_CAT(__riscv_vxor_vv_u8m, W16_LMUL)((a), (b), (vl))
#define w_g(t, i, vl) GF_RVV_CAT(__riscv_vrgather_vv_u8m, W16_LMUL)((t), (i), (vl))
#define w_lseg2(p, vl) GF_RVV_CAT3(__riscv_vlseg2e8_v_u8m, W16_LMUL, x2)((p), (vl))
#define w_sseg2(p, t, vl) GF_RVV_CAT3(__riscv_vsseg2e8_v_u8m, W16_LMUL, x2)((p), (t), (vl))
#define w_get(t, k)   GF_RVV_CAT(GF_RVV_CAT3(__riscv_vget_v_u8m, W16_LMUL, x2_u8m), W16_LMUL)((t), (k))
#define w_set(t, k, v) GF_RVV_CAT(GF_RVV_CAT3(__riscv_vset_v_u8m, W16_LMUL, _u8m), GF_RVV_CAT(W16_LMUL, x2))((t), (k), (v))
#define w_undef()     GF_RVV_CAT3(__riscv_vundefined_u8m, W16_LMUL, x2)()

GF_RVV_INLINE void
w16_split_4_region(const uint8_t *s, uint8_t *d, size_t words,
                   const uint8_t tbl[2][4][16], const int xor)
{
  vu8w_t tl0 = w_le(tbl[0][0], 16), tl1 = w_le(tbl[0][1], 16);
  vu8w_t tl2 = w_le(tbl[0][2], 16), tl3 = w_le(tbl[0][3], 16);
  vu8w_t th0 = w_le(tbl[1][0], 16), th1 = w_le(tbl[1][1], 16);
  vu8w_t th2 = w_le(tbl[1][2], 16), th3 = w_le(tbl[1][3], 16);

  while (words > 0) {
    size_t vl = w_setvl(words);
    vu8wx2_t v = w_lseg2(s, vl);
    vu8w_t lo = w_get(v, 0), hi = w_get(v, 1);
    vu8w_t a = w_and(lo, vl), b = w_srl(lo, vl), c = w_and(hi, vl), e = w_srl(hi, vl);
    vu8w_t rl = w_xor(w_xor(w_g(tl0, a, vl), w_g(tl1, b, vl), vl),
                      w_xor(w_g(tl2, c, vl), w_g(tl3, e, vl), vl), vl);
    vu8w_t rh = w_xor(w_xor(w_g(th0, a, vl), w_g(th1, b, vl), vl),
                      w_xor(w_g(th2, c, vl), w_g(th3, e, vl), vl), vl);
    if (xor) {
      vu8wx2_t dv = w_lseg2(d, vl);
      rl = w_xor(rl, w_get(dv, 0), vl);
      rh = w_xor(rh, w_get(dv, 1), vl);
    }
    vu8wx2_t r = w_undef();
    r = w_set(r, 0, rl);
    r = w_set(r, 1, rh);
    w_sseg2(d, r, vl);
    s += 2 * vl;
    d += 2 * vl;
    words -= vl;
  }
}

static
void
gf_w16_split_4_16_lazy_multiply_region_rvv(gf_t *gf, void *src, void *dest,
                                           gf_val_32_t val, int bytes, int xor)
{
  gf_region_data rd;
  uint8_t tbl[2][4][16];
  uint32_t i, j, prod;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  for (i = 0; i < 4; i++) {
    for (j = 0; j < 16; j++) {
      prod = gf->multiply.w32(gf, j << (i * 4), val);
      tbl[0][i][j] = (uint8_t) (prod & 0xff);
      tbl[1][i][j] = (uint8_t) (prod >> 8);
    }
  }

  /* Same checks as the scalar split 8,16 path (2-byte words); no alignment
     region is needed by RVV, so all words go through the vector loop. */
  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 2);

  if (xor)
    w16_split_4_region((const uint8_t *) rd.s_start, (uint8_t *) rd.d_start,
                       (size_t) bytes / 2, (const uint8_t (*)[4][16]) tbl, 1);
  else
    w16_split_4_region((const uint8_t *) rd.s_start, (uint8_t *) rd.d_start,
                       (size_t) bytes / 2, (const uint8_t (*)[4][16]) tbl, 0);
}

void gf_w16_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w16_split_4_16_lazy_multiply_region_rvv)
}

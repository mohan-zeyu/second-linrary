/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_w32_rvv.c
 *
 * RISC-V Vector (RVV 1.0) region multiply for GF(2^32), split 4,32 lazy
 * method: the RVV twin of gf_w32_split_4_32_lazy_sse_multiply_region() and
 * neon_w32_split_4_32_multiply_region().  Used for GF_MULT_DEFAULT and
 * SPLIT 32 4 (standard layout; ALTMAP is not offered on RVV, see gf.c).
 *
 * btable[i][j][n] = byte j of ((n << 4i) * val), i = nibble 0..7, j = byte 0..3.
 * A 4-field segment load puts byte k of every word in vector b[k]; nibble 2k
 * is b[k] & 15 and nibble 2k+1 is b[k] >> 4, and output byte j is
 *   p[j] = XOR_i btable[i][j][nibble_i]
 * i.e. 32 gathers per word vector (NEON does the same count).  32 tables do
 * not fit in the register file next to the data, so the compiler keeps part
 * of them on the stack and reloads them with whole-register loads.
 */

#include "gf_int.h"
#include "gf_w32.h"
#include "gf_rvv_common.h"

/* GCC's pre-register-allocation scheduler hoists the many independent table gathers and raises register
   pressure past the 32 vector registers, which turns into extra whole-register spills and reloads (each
   reload also needs scalar address arithmetic).  Without it GCC 14 matches clang 18 (w=32: 1.59 -> 1.23
   instructions/byte at VLEN 256, bit-identical output; see docs/performance-report.md T7). */
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize ("no-schedule-insns")
#endif

/* Sizeless RVV types cannot form arrays (GCC), so the 32 tables and the
   per-nibble steps are spelled out with macros. */
#define W32_T(i, j)  vuint8m1_t t##i##j = __riscv_vle8_v_u8m1(btable[i][j], 16);
#define W32_TROW(i)  W32_T(i, 0) W32_T(i, 1) W32_T(i, 2) W32_T(i, 3)
#define W32_G(i, j)  __riscv_vrgather_vv_u8m1(t##i##j, idx, vl)
#define W32_LO(b)    idx = __riscv_vand_vx_u8m1((b), 0x0f, vl);
#define W32_HI(b)    idx = __riscv_vsrl_vx_u8m1((b), 4, vl);
#define W32_ACC(i)   p0 = __riscv_vxor_vv_u8m1(p0, W32_G(i, 0), vl); \
                     p1 = __riscv_vxor_vv_u8m1(p1, W32_G(i, 1), vl); \
                     p2 = __riscv_vxor_vv_u8m1(p2, W32_G(i, 2), vl); \
                     p3 = __riscv_vxor_vv_u8m1(p3, W32_G(i, 3), vl);

GF_RVV_INLINE void
w32_split_4_region(const uint8_t *s, uint8_t *d, size_t words,
                   const uint8_t btable[8][4][16], const int xor)
{
  W32_TROW(0) W32_TROW(1) W32_TROW(2) W32_TROW(3)
  W32_TROW(4) W32_TROW(5) W32_TROW(6) W32_TROW(7)

  while (words > 0) {
    size_t vl = __riscv_vsetvl_e8m1(words);
    vuint8m1x4_t v = __riscv_vlseg4e8_v_u8m1x4(s, vl);
    vuint8m1_t b0 = __riscv_vget_v_u8m1x4_u8m1(v, 0);
    vuint8m1_t b1 = __riscv_vget_v_u8m1x4_u8m1(v, 1);
    vuint8m1_t b2 = __riscv_vget_v_u8m1x4_u8m1(v, 2);
    vuint8m1_t b3 = __riscv_vget_v_u8m1x4_u8m1(v, 3);
    vuint8m1_t idx, p0, p1, p2, p3;

    W32_LO(b0)
    if (xor) {
      vuint8m1x4_t dv = __riscv_vlseg4e8_v_u8m1x4(d, vl);
      p0 = __riscv_vget_v_u8m1x4_u8m1(dv, 0);
      p1 = __riscv_vget_v_u8m1x4_u8m1(dv, 1);
      p2 = __riscv_vget_v_u8m1x4_u8m1(dv, 2);
      p3 = __riscv_vget_v_u8m1x4_u8m1(dv, 3);
      W32_ACC(0)
    } else {
      p0 = W32_G(0, 0); p1 = W32_G(0, 1); p2 = W32_G(0, 2); p3 = W32_G(0, 3);
    }
    W32_HI(b0) W32_ACC(1)
    W32_LO(b1) W32_ACC(2)
    W32_HI(b1) W32_ACC(3)
    W32_LO(b2) W32_ACC(4)
    W32_HI(b2) W32_ACC(5)
    W32_LO(b3) W32_ACC(6)
    W32_HI(b3) W32_ACC(7)

    vuint8m1x4_t r = __riscv_vundefined_u8m1x4();
    r = __riscv_vset_v_u8m1_u8m1x4(r, 0, p0);
    r = __riscv_vset_v_u8m1_u8m1x4(r, 1, p1);
    r = __riscv_vset_v_u8m1_u8m1x4(r, 2, p2);
    r = __riscv_vset_v_u8m1_u8m1x4(r, 3, p3);
    __riscv_vsseg4e8_v_u8m1x4(d, r, vl);
    s += 4 * vl;
    d += 4 * vl;
    words -= vl;
  }
}

static
void
gf_w32_split_4_32_lazy_multiply_region_rvv(gf_t *gf, void *src, void *dest,
                                           gf_val_32_t val, int bytes, int xor)
{
  gf_internal_t *h;
  gf_region_data rd;
  uint8_t btable[8][4][16];
  uint32_t pp, v, tmp_table[16];
  int i, j, k;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  h = (gf_internal_t *) gf->scratch;
  pp = h->prim_poly;

  /* Table construction identical to the NEON version (gf_w32_neon.c). */
  v = val;
  for (i = 0; i < 8; i++) {
    tmp_table[0] = 0;
    for (j = 1; j < 16; j <<= 1) {
      for (k = 0; k < j; k++) {
        tmp_table[k^j] = (v ^ tmp_table[k]);
      }
      v = (v & GF_FIRST_BIT) ? ((v << 1) ^ pp) : (v << 1);
    }
    for (j = 0; j < 4; j++) {
      for (k = 0; k < 16; k++) {
        btable[i][j][k] = (uint8_t) tmp_table[k];
        tmp_table[k] >>= 8;
      }
    }
  }

  /* Same checks as the scalar split paths (4-byte words), no alignment region. */
  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 4);

  if (xor)
    w32_split_4_region((const uint8_t *) rd.s_start, (uint8_t *) rd.d_start,
                       (size_t) bytes / 4, (const uint8_t (*)[4][16]) btable, 1);
  else
    w32_split_4_region((const uint8_t *) rd.s_start, (uint8_t *) rd.d_start,
                       (size_t) bytes / 4, (const uint8_t (*)[4][16]) btable, 0);
}

void gf_w32_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w32_split_4_32_lazy_multiply_region_rvv)
}

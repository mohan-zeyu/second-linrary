/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * RISC-V Vector kernels that need no look-up tables (XOR and RAID-6), and what the fields of 16 and
 * 32 bits share.  XOR and doubling use the largest register groups, LMUL 8.
 */

#include "gf_rvv_common.h"

/* "ta, ma" are reserved bits in the draft V 0.7.1, which some operating systems report as V.  There
   vtype becomes illegal, that is negative. */
unsigned long gf_rvv_vlenb(void)
{
  long vtype;

  __asm__ volatile("vsetvli %0, zero, e8, m1, ta, ma\n\tcsrr %0, vtype"
                   : "=r"(vtype)
                   :
                   : "vl", "vtype");
  return (vtype < 0) ? 0 : __riscv_vlenb();
}

void gf_rvv_region_xor(const uint8_t *src, uint8_t *dest, size_t bytes)
{
  size_t vl;

  for (; bytes > 0; bytes -= vl, src += vl, dest += vl) {
    vl = __riscv_vsetvl_e8m8(bytes);
    vuint8m8_t data = __riscv_vle8_v_u8m8(src, vl);
    vuint8m8_t sum = __riscv_vxor_vv_u8m8(__riscv_vle8_v_u8m8(dest, vl), data, vl);
    __riscv_vse8_v_u8m8(dest, sum, vl);
  }
}

/* group[0] = XOR of the regions group[1] to group[sources], from one offset to another */
GF_RVV_INLINE void gf_rvv_xor_part(int sources, uint8_t *const *group, size_t from, size_t to)
{
  size_t at, vl;
  int i;

  for (at = from; at < to; at += vl) {
    vl = __riscv_vsetvl_e8m8(to - at);
    vuint8m8_t sum = __riscv_vle8_v_u8m8(group[1] + at, vl);
    for (i = 2; i <= sources; i++) {
      sum = __riscv_vxor_vv_u8m8(sum, __riscv_vle8_v_u8m8(group[i] + at, vl), vl);
    }
    __riscv_vse8_v_u8m8(group[0] + at, sum, vl);
  }
}

void gf_rvv_xor_group(int sources, uint8_t *const *group, size_t bytes)
{
  gf_rvv_xor_part(sources, group, 0, bytes);
}

void gf_rvv_xor_regions(int groups, const int *sources, uint8_t *const *regions, size_t bytes,
                        size_t stride, size_t total)
{
  size_t packet, from, to;
  int g;

  for (packet = 0; packet < total; packet += stride) {
    for (from = packet; from < packet + bytes; from = to) {
      uint8_t *const *group = regions;

      to = (packet + bytes - from > GF_RVV_XOR_PIECE) ? from + GF_RVV_XOR_PIECE : packet + bytes;
      for (g = 0; g < groups; g++) {
        gf_rvv_xor_part(sources[g], group, from, to);
        group += sources[g] + 1;
      }
    }
  }
}

/* P and Q of RAID-6 in GF(2^W), with Horner's rule from the last source down: q = 2 q + data.  A
   macro, because the widths differ in the types of their registers. */
#define GF_RVV_RAID6(W)                                                               \
  static void gf_w##W##_raid6_rvv(int k, uint8_t *const *src, uint8_t *p, uint8_t *q, \
                                  size_t bytes, uint32_t poly)                        \
  {                                                                                   \
    size_t at, vl;                                                                    \
    int j;                                                                            \
                                                                                      \
    for (at = 0; at < bytes; at += vl * (W / 8)) {                                    \
      vl = __riscv_vsetvl_e##W##m8((bytes - at) / (W / 8));                           \
      vuint##W##m8_t sum =                                                            \
          __riscv_vle##W##_v_u##W##m8((const uint##W##_t *) (src[k - 1] + at), vl);   \
      vuint##W##m8_t horner = sum;                                                    \
      for (j = k - 2; j >= 0; j--) {                                                  \
        horner = gf_rvv_times_two_w##W(horner, poly, vl);                             \
        vuint##W##m8_t data =                                                         \
            __riscv_vle##W##_v_u##W##m8((const uint##W##_t *) (src[j] + at), vl);     \
        sum = __riscv_vxor_vv_u##W##m8(sum, data, vl);                                \
        horner = __riscv_vxor_vv_u##W##m8(horner, data, vl);                          \
      }                                                                               \
      __riscv_vse##W##_v_u##W##m8((uint##W##_t *) (p + at), sum, vl);                 \
      __riscv_vse##W##_v_u##W##m8((uint##W##_t *) (q + at), horner, vl);              \
    }                                                                                 \
  }

GF_RVV_RAID6(8)
GF_RVV_RAID6(16)
GF_RVV_RAID6(32)

void gf_rvv_raid6_regions(int w, uint32_t poly, int k, uint8_t *const *src, uint8_t *p, uint8_t *q,
                          size_t bytes)
{
  switch (w) {
    case 8:
      gf_w8_raid6_rvv(k, src, p, q, bytes, poly);
      break;
    case 16:
      gf_w16_raid6_rvv(k, src, p, q, bytes, poly);
      break;
    case 32:
      gf_w32_raid6_rvv(k, src, p, q, bytes, poly);
      break;
  }
}

/* Of the numbers 0 to 15 in the lanes of a register, those that have this bit */
GF_RVV_INLINE vbool8_t gf_rvv_lanes_with_bit(int bit)
{
  return __riscv_vmsne_vx_u8m1_b8(__riscv_vand_vx_u8m1(__riscv_vid_v_u8m1(16), 1 << bit, 16), 0,
                                  16);
}

/* The tables of the multiplier val for words of w bits: for every digit d of a word and every byte
   b of the product, one after the other, 16 bytes whose entry v is byte b of val * (v << 4d).

   val * (v << 4d) is the sum of val * 2^(4d+i) over the bits i of v.  So each of these four
   constants is added to the eight lanes whose number has the bit. */
void gf_rvv_digit_tables(gf_t *gf, uint32_t val, uint8_t *tables)
{
  const gf_internal_t *h = (const gf_internal_t *) gf->scratch;
  const int w = h->w;
  const uint32_t poly = (uint32_t) h->prim_poly;
  const vbool8_t bit0 = gf_rvv_lanes_with_bit(0), bit1 = gf_rvv_lanes_with_bit(1);
  const vbool8_t bit2 = gf_rvv_lanes_with_bit(2), bit3 = gf_rvv_lanes_with_bit(3);
  uint32_t constant[4];
  int d, b, i;

  for (d = 0; d < w / 4; d++) {
    for (i = 0; i < 4; i++) {
      constant[i] = val;
      val = (val >> (w - 1) & 1) ? (val << 1) ^ poly : val << 1;
    }
    for (b = 0; b < w; b += 8, tables += 16) {
      vuint8m1_t table = __riscv_vmv_v_x_u8m1(0, 16);
      table = __riscv_vxor_vx_u8m1_mu(bit0, table, table, (uint8_t) (constant[0] >> b), 16);
      table = __riscv_vxor_vx_u8m1_mu(bit1, table, table, (uint8_t) (constant[1] >> b), 16);
      table = __riscv_vxor_vx_u8m1_mu(bit2, table, table, (uint8_t) (constant[2] >> b), 16);
      table = __riscv_vxor_vx_u8m1_mu(bit3, table, table, (uint8_t) (constant[3] >> b), 16);
      __riscv_vse8_v_u8m1(tables, table, 16);
    }
  }
}

/* gf_rvv_sum_of_products for one destination: one product after the other, because then the tables
   of a multiplier stay in registers */
void gf_rvv_one_destination(int k, const gf_rvv_source *src, const uint8_t *tables,
                            size_t table_bytes, gf_rvv_multiply *multiply, uint8_t *dest,
                            size_t bytes)
{
  uint8_t *group[1 + GF_RVV_LIST]; /* dest and the sources with the coefficient 1 */
  size_t at, n;
  int s, sources, begun;

  for (at = 0; at < bytes; at += n) {
    const uint8_t *t = tables;

    n = (bytes - at < GF_RVV_SUM_PIECE) ? bytes - at : GF_RVV_SUM_PIECE;
    group[0] = dest + at;
    sources = 0;
    for (s = 0; s < k; s++) {
      if (src[s].action[0] == GF_RVV_ITSELF) group[++sources] = src[s].region + at;
    }
    begun = (sources > 0);
    if (begun) gf_rvv_xor_part(sources, group, 0, n);
    for (s = 0; s < k; s++) {
      if (src[s].action[0] != GF_RVV_PRODUCT) continue;
      multiply(src[s].region + at, dest + at, n, t, begun);
      begun = 1;
      t += table_bytes;
    }
  }
}

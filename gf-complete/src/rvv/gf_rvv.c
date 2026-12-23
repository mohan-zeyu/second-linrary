/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_rvv.c
 *
 * RISC-V Vector kernels that do not depend on a field, and helpers for those that do:
 *   gf_rvv_vlenb()          VLEN in bytes; gf_cpu_identify() calls it only after the kernel reported V, so it never traps
 *   gf_rvv_region_xor()     dest ^= src, behind gf_multby_one()
 *   gf_rvv_xor_regions()    XOR of many regions in one pass, behind gf_xor_regions()
 *   gf_rvv_raid6_regions()  P and Q of RAID-6 in one pass, behind gf_raid6_regions()
 *   gf_rvv_digit_tables()   look-up tables of a multiplier in GF(2^16) or GF(2^32)
 *   gf_rvv_multiply_regions()  the part of gf_multiply_regions() that all widths share
 * XOR needs no look-ups, so these loops use the largest register groups.  Byte accesses are always aligned, whatever the pointers.
 */

#include "gf_rvv_common.h"

unsigned long gf_rvv_vlenb(void)
{
  return __riscv_vlenb();
}

void gf_rvv_region_xor(const uint8_t *src, uint8_t *dest, size_t bytes)
{
  size_t vl;

  for (; bytes > 0; bytes -= vl, src += vl, dest += vl) {
    vl = __riscv_vsetvl_e8m8(bytes);
    vuint8m8_t s = __riscv_vle8_v_u8m8(src, vl);
    __riscv_vse8_v_u8m8(dest, __riscv_vxor_vv_u8m8(__riscv_vle8_v_u8m8(dest, vl), s, vl), vl);
  }
}

/* The groups are worked off slice by slice: a region that one group writes and a later one reads (XOR schedules do that all the
   time), or that several groups read, is still in the L2 cache then, however long the regions are. */
void gf_rvv_xor_regions(int groups, const int *sources, uint8_t *const *regions, size_t bytes, size_t stride, size_t total)
{
  const size_t slice = 4096;
  size_t base, at, end, p, vl;
  int g, i;

  for (base = 0; base < total; base += stride) {
    for (at = base; at < base + bytes; at = end) {
      uint8_t *const *r = regions;
      end = (base + bytes - at > slice) ? at + slice : base + bytes;
      for (g = 0; g < groups; g++) {
        for (p = at; p < end; p += vl) {
          vl = __riscv_vsetvl_e8m8(end - p);
          vuint8m8_t sum = __riscv_vle8_v_u8m8(r[1] + p, vl);
          for (i = 2; i <= sources[g]; i++) sum = __riscv_vxor_vv_u8m8(sum, __riscv_vle8_v_u8m8(r[i] + p, vl), vl);
          __riscv_vse8_v_u8m8(r[0] + p, sum, vl);
        }
        r += sources[g] + 1;
      }
    }
  }
}

/* Horner's rule from the last source down: q = 2 q + src[j].  Doubling shifts a word left and adds the polynomial where the top bit
   was set. */
#define RAID6(W, RATIO)                                                                                                       \
static void raid6_w##W(int k, uint8_t *const *src, uint8_t *pp, uint8_t *qq, size_t bytes, uint32_t poly)                     \
{                                                                                                                             \
  size_t at, vl;                                                                                                              \
  int j;                                                                                                                      \
                                                                                                                              \
  for (at = 0; at < bytes; at += vl * (W / 8)) {                                                                              \
    vl = __riscv_vsetvl_e##W##m8((bytes - at) / (W / 8));                                                                     \
    vuint##W##m8_t p = __riscv_vle##W##_v_u##W##m8((const uint##W##_t *) (src[k-1] + at), vl), q = p, d;                      \
    for (j = k-2; j >= 0; j--) {                                                                                              \
      vbool##RATIO##_t top = __riscv_vmslt_vx_i##W##m8_b##RATIO(__riscv_vreinterpret_v_u##W##m8_i##W##m8(q), 0, vl);          \
      q = __riscv_vadd_vv_u##W##m8(q, q, vl);                                                                                 \
      q = __riscv_vxor_vx_u##W##m8_mu(top, q, q, poly, vl);                                                                   \
      d = __riscv_vle##W##_v_u##W##m8((const uint##W##_t *) (src[j] + at), vl);                                               \
      p = __riscv_vxor_vv_u##W##m8(p, d, vl);                                                                                 \
      q = __riscv_vxor_vv_u##W##m8(q, d, vl);                                                                                 \
    }                                                                                                                         \
    __riscv_vse##W##_v_u##W##m8((uint##W##_t *) (pp + at), p, vl);                                                            \
    __riscv_vse##W##_v_u##W##m8((uint##W##_t *) (qq + at), q, vl);                                                            \
  }                                                                                                                           \
}
RAID6(8, 1)
RAID6(16, 2)
RAID6(32, 4)

int gf_rvv_raid6_regions(int w, uint32_t poly, int k, uint8_t *const *src, uint8_t *p, uint8_t *q, size_t bytes)
{
  uintptr_t low = (uintptr_t) p | (uintptr_t) q | bytes;
  int j;

  for (j = 0; j < k; j++) low |= (uintptr_t) src[j];
  if (k < 1 || (low & (w / 8 - 1)) != 0) return 0;      /* whole, aligned words only */
  switch (w) {
    case 8:  raid6_w8(k, src, p, q, bytes, poly); return 1;
    case 16: raid6_w16(k, src, p, q, bytes, poly); return 1;
    case 32: raid6_w32(k, src, p, q, bytes, poly); return 1;
  }
  return 0;
}

/* Look-up tables of a multiplier in GF(2^w), 4 w bytes: tables[(d * (w/8) + b) * 16 + v] = byte b of (v << 4d) * val, for the digits
   d, the bytes b of the product and the values v of a digit.  The product is the sum of val * 2^(4d+i) over the set bits i of v,
   which adds each of these four constants to eight of the lanes. */
void gf_rvv_digit_tables(gf_t *gf, uint32_t val, uint8_t *tables)
{
  gf_internal_t *h = (gf_internal_t *) gf->scratch;
  int w = h->w, d, b, i;
  uint32_t c[4], poly = (uint32_t) h->prim_poly;
  vuint8m1_t v = __riscv_vid_v_u8m1(16);
#define BIT(i) vbool8_t bit##i = __riscv_vmsne_vx_u8m1_b8(__riscv_vand_vx_u8m1(v, 1 << i, 16), 0, 16);
  BIT(0) BIT(1) BIT(2) BIT(3)
#undef BIT

  for (d = 0; d < w / 4; d++) {
    for (i = 0; i < 4; i++) {
      c[i] = val;
      val = ((val >> (w-1)) & 1) ? (val << 1) ^ poly : val << 1;
    }
    for (b = 0; b < w; b += 8, tables += 16) {
      vuint8m1_t t = __riscv_vmv_v_x_u8m1(0, 16);
#define ADD(i) t = __riscv_vxor_vx_u8m1_mu(bit##i, t, t, (uint8_t) (c[i] >> b), 16);
      ADD(0) ADD(1) ADD(2) ADD(3)
#undef ADD
      __riscv_vse8_v_u8m1(tables, t, 16);
    }
  }
}

/* The kernel for one destination in the wider words: one product after the other, because then the tables of a multiplier stay in
   registers.  In pieces of a page the sum does not leave the L1 cache. */
void gf_rvv_one_destination(int k, const uint8_t *how, const uint8_t *tables, uint8_t *const *src, uint8_t *dest, size_t bytes, int add,
                            gf_rvv_region *multiply, size_t table_bytes)
{
  uint8_t *plain[GF_RVV_SOURCES + 2];
  size_t p, n;
  int s, count, begun;

  for (p = 0; p < bytes; p += n) {
    const uint8_t *t = tables;

    n = (bytes - p < 4096) ? bytes - p : 4096;
    begun = add;
    plain[0] = plain[1] = dest + p;
    count = add;
    for (s = 0; s < k; s++) if (how[2*s] == GF_RVV_ITSELF) plain[++count] = src[s] + p;
    if (count > add) {
      gf_rvv_xor_regions(1, &count, plain, n, n, n);
      begun = 1;
    }
    for (s = 0; s < k; s++) {
      if (how[2*s] != GF_RVV_PRODUCT) continue;
      multiply(src[s] + p, dest + p, n, t, begun);
      begun = 1;
      t += table_bytes;
    }
  }
}

void gf_rvv_multiply_regions(gf_t *gf, int k, int m, const int *matrix, uint8_t *const *src, uint8_t *const *dest, size_t bytes,
                             gf_rvv_kernel *const *kernels, void (*make_tables)(gf_t *gf, uint32_t val, uint8_t *tables), size_t table_bytes)
{
  uint8_t how[GF_RVV_SOURCES * 5], *c, *used[GF_RVV_SOURCES];
  uint8_t tables[GF_RVV_TABLE_BYTES + __riscv_vlenb()], *t;     /* kernels load whole registers */
  int row, rows, count, most, add, s, i;
  uint32_t val, any;

  for (row = 0; row < m; row += rows) {
    rows = (m - row < 4) ? m - row : 4;
    most = GF_RVV_TABLE_BYTES / (rows * table_bytes);
    if (most > GF_RVV_SOURCES) most = GF_RVV_SOURCES;
    for (add = s = 0; s < k || !add; add = 1) {
      c = how; t = tables;
      for (count = 0; s < k && count < most; s++) {
        c[rows] = 0;
        any = 0;
        for (i = 0; i < rows; i++) {
          val = (uint32_t) matrix[(row+i)*k+s];
          any |= val;
          c[i] = (val == 0) ? GF_RVV_NOTHING : (val == 1) ? GF_RVV_ITSELF : GF_RVV_PRODUCT;
          if (val <= 1) continue;
          c[rows]++;
          make_tables(gf, val, t);
          t += table_bytes;
        }
        if (any == 0) continue;           /* not wanted by any row: it is not read, and may be NULL */
        used[count++] = src[s];
        c += rows + 1;
      }
      if (count > 0) kernels[rows-1](count, how, tables, used, dest + row, bytes, add);
      else if (!add) for (i = 0; i < rows; i++) memset(dest[row+i], 0, bytes);
    }
  }
}

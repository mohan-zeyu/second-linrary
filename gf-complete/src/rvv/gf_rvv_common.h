/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_rvv_common.h
 *
 * Shared by the RISC-V Vector (RVV 1.0) kernels in src/rvv/.  Only the files in src/rvv/ include this header and only they are
 * compiled with a V-enabled -march, so the rest of the library contains no vector instructions and stays loadable on cores
 * without V.
 *
 * Rules the kernels follow (docs/design.md has the reasons):
 *  - No assumption about VLEN except VLEN >= 128, which gf_cpu.c checks before it enables them: a 16-byte table fits one register.
 *  - Data moves in groups of four registers (LMUL 4), so that a visit to a region takes at least one whole 64-byte cache line.
 *    Table look-ups (vrgather.vv) stay at LMUL 1: on most cores the cost of one gather grows with the square of LMUL, and where it
 *    does not, LMUL 1 costs next to nothing.
 *  - Gather indices are 0..15, except in lanes past vl, which hold anything; their results are never stored.
 *  - Kernels replace multiply_region and run several regions at once; single multiplies stay scalar.
 */

#ifndef GF_COMPLETE_GF_RVV_COMMON_H
#define GF_COMPLETE_GF_RVV_COMMON_H

#include <riscv_vector.h>
#include <stdint.h>
#include <stddef.h>
#include "gf_int.h"

#define GF_RVV_INLINE static inline __attribute__((always_inline))

/* Four registers that take part in look-ups are four single variables s0..s3 and not a group: GCC copies a whole group for every
   register it replaces in one.  h = VLMAX of e8, m1. */
#define GF_RVV_DECLARE(s) vuint8m1_t s##0, s##1, s##2, s##3
#define GF_RVV_PART(group, q) __riscv_vget_v_u8m4_u8m1(group, q)
#define GF_RVV_SPLIT(s, group) \
  s##0 = GF_RVV_PART(group, 0); s##1 = GF_RVV_PART(group, 1); s##2 = GF_RVV_PART(group, 2); s##3 = GF_RVV_PART(group, 3)
#define GF_RVV_ZERO(s) s##0 = s##1 = s##2 = s##3 = __riscv_vmv_v_x_u8m1(0, h)
/* s ^= x */
#define GF_RVV_XOR_TO(s, x) s = __riscv_vxor_vv_u8m1(s, x, h)
#define GF_RVV_ADD(s, x) GF_RVV_XOR_TO(s##0, x##0); GF_RVV_XOR_TO(s##1, x##1); GF_RVV_XOR_TO(s##2, x##2); GF_RVV_XOR_TO(s##3, x##3)
#define GF_RVV_LOOK_UP(table, index) __riscv_vrgather_vv_u8m1(table, index, h)
/* the two digits of a byte */
#define GF_RVV_LOW_DIGIT(x) __riscv_vand_vx_u8m1(x, 15, h)
#define GF_RVV_HIGH_DIGIT(x) __riscv_vsrl_vx_u8m1(x, 4, h)

/* The first vl <= 4 h bytes of s0..s3.  Not left to vsetvl: between VLMAX and 2 VLMAX it may return less than VLMAX. */
#define GF_RVV_STORE(dest, s, vl) gf_rvv_store(dest, s##0, s##1, s##2, s##3, h, vl)
GF_RVV_INLINE void
gf_rvv_store(uint8_t *dest, vuint8m1_t s0, vuint8m1_t s1, vuint8m1_t s2, vuint8m1_t s3, size_t h, size_t vl)
{
  size_t n;

  if (vl == 4 * h) {
    __riscv_vse8_v_u8m1(dest, s0, h);
    __riscv_vse8_v_u8m1(dest + h, s1, h);
    __riscv_vse8_v_u8m1(dest + 2 * h, s2, h);
    __riscv_vse8_v_u8m1(dest + 3 * h, s3, h);
  } else {
    n = (vl < h) ? vl : h; __riscv_vse8_v_u8m1(dest, s0, n); dest += n; vl -= n;
    n = (vl < h) ? vl : h; __riscv_vse8_v_u8m1(dest, s1, n); dest += n; vl -= n;
    n = (vl < h) ? vl : h; __riscv_vse8_v_u8m1(dest, s2, n); dest += n; vl -= n;
    __riscv_vse8_v_u8m1(dest, s3, vl);
  }
}

/* k sources, m destinations, one pass over the memory (gf_multiply_regions).  gf_rvv_multiply_regions() cuts the work into pieces of
   at most 4 destinations and GF_RVV_SOURCES sources, prepares the look-up tables and calls the kernel of the width for M = 1..4
   destinations:

     dest[i] = sum over s of coefficient(i, s) * src[s]  (+ dest[i] if add)

   how has M+1 bytes per source: what its coefficient for each destination means, and how many of them are products.  The tables of
   the products stand one after the other in the order of use, first those of source 0. */
#define GF_RVV_SOURCES 32
#define GF_RVV_TABLE_BYTES 8192
enum { GF_RVV_NOTHING, GF_RVV_ITSELF, GF_RVV_PRODUCT };       /* coefficient 0, 1, other */
typedef void gf_rvv_kernel(int k, const uint8_t *how, const uint8_t *tables, uint8_t *const *src, uint8_t *const *dest, size_t bytes, int add);

/* the four kernels of a width: single for one destination, the others out of name(M, ...) */
#define GF_RVV_KERNELS(name, single)                                                                                         \
  static __attribute__((noinline)) gf_rvv_kernel name##_2, name##_3, name##_4;                                               \
  GF_RVV_KERNEL(name, 2) GF_RVV_KERNEL(name, 3) GF_RVV_KERNEL(name, 4)                                                       \
  static gf_rvv_kernel *const name##_kernels[4] = { single, name##_2, name##_3, name##_4 };
#define GF_RVV_KERNEL(name, M)                                                                                               \
  static void name##_##M(int k, const uint8_t *how, const uint8_t *tables, uint8_t *const *src, uint8_t *const *dest,        \
                         size_t bytes, int add)                                                                              \
  { name(M, k, how, tables, src, dest, bytes, add); }

/* Inside name(), for the source with the data x0..x3: add it where its coefficient is 1 */
#define GF_RVV_PLAIN(i, sum) if (M > i && how[i] == GF_RVV_ITSELF) { GF_RVV_ADD(sum, x); }

/* gf_rvv.c */
unsigned long gf_rvv_vlenb(void);
void gf_rvv_region_xor(const uint8_t *src, uint8_t *dest, size_t bytes);
void gf_rvv_xor_regions(int groups, const int *sources, uint8_t *const *regions, size_t bytes, size_t stride, size_t total);
int gf_rvv_raid6_regions(int w, uint32_t poly, int k, uint8_t *const *src, uint8_t *p, uint8_t *q, size_t bytes);
void gf_rvv_digit_tables(gf_t *gf, uint32_t val, uint8_t *tables);
typedef void gf_rvv_region(const uint8_t *s, uint8_t *d, size_t bytes, const uint8_t *tables, int xor);      /* d = a s (+ d) */
void gf_rvv_one_destination(int k, const uint8_t *how, const uint8_t *tables, uint8_t *const *src, uint8_t *dest, size_t bytes, int add,
                            gf_rvv_region *multiply, size_t table_bytes);
void gf_rvv_multiply_regions(gf_t *gf, int k, int m, const int *matrix, uint8_t *const *src, uint8_t *const *dest, size_t bytes,
                             gf_rvv_kernel *const *kernels, void (*make_tables)(gf_t *gf, uint32_t val, uint8_t *tables), size_t table_bytes);
/* gf_w8_rvv.c */
void gf_rvv_split_region(const uint8_t *s, uint8_t *d, size_t bytes, const uint8_t *low, const uint8_t *high, int xor);

#endif /* GF_COMPLETE_GF_RVV_COMMON_H */

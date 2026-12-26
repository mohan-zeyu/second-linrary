/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Shared by the RISC-V Vector (RVV 1.0) kernels in this directory.  Only they include this header,
 * and only they are compiled with V, so the rest of the library runs on cores without it.
 *
 * What the kernels have in common:
 *  - They work with any vector length from 128 bits on, which gf_cpu.c checks before it enables
 *    them.  So a table of 16 bytes fits one register.
 *  - Data moves in groups of four registers (LMUL 4): every visit to a region takes at least a
 *    cache line of 64 bytes.
 *  - Look-ups (vrgather.vv) take one register at a time.  On most cores the cost of a look-up grows
 *    with the square of LMUL; on the others single registers cost next to nothing.
 *  - The arithmetic takes whole registers, vlmax bytes, also at the end of a region.  Lanes behind
 *    the data hold anything and are not stored.
 */

#ifndef GF_COMPLETE_GF_RVV_COMMON_H
#define GF_COMPLETE_GF_RVV_COMMON_H

#include <riscv_vector.h>

#include "gf_rvv.h"

#define GF_RVV_INLINE static inline __attribute__((always_inline))

/* a + b in GF(2^w) */
GF_RVV_INLINE vuint8m1_t gf_rvv_add(vuint8m1_t a, vuint8m1_t b, size_t vl)
{
  return __riscv_vxor_vv_u8m1(a, b, vl);
}

/* The two digits of 4 bits of every byte */
GF_RVV_INLINE vuint8m1_t gf_rvv_low_digit(vuint8m1_t bytes, size_t vl)
{
  return __riscv_vand_vx_u8m1(bytes, 15, vl);
}

GF_RVV_INLINE vuint8m1_t gf_rvv_high_digit(vuint8m1_t bytes, size_t vl)
{
  return __riscv_vsrl_vx_u8m1(bytes, 4, vl);
}

/* table[digit] for a table of 16 bytes */
GF_RVV_INLINE vuint8m1_t gf_rvv_look_up(vuint8m1_t table, vuint8m1_t digit, size_t vl)
{
  return __riscv_vrgather_vv_u8m1(table, digit, vl);
}

GF_RVV_INLINE vuint8m1_t gf_rvv_add_look_up(vuint8m1_t sum, vuint8m1_t table, vuint8m1_t digit,
                                            size_t vl)
{
  return gf_rvv_add(sum, gf_rvv_look_up(table, digit, vl), vl);
}

/* gf_rvv_times_two_w8(a, poly, vl), _w16 and _w32: 2 a in GF(2^W), a shift to the left and the
   polynomial added where the top bit was set.  A macro, because the widths differ in the types of
   their registers; RATIO is W / LMUL. */
#define GF_RVV_TIMES_TWO(W, RATIO)                                                              \
  GF_RVV_INLINE vuint##W##m8_t gf_rvv_times_two_w##W(vuint##W##m8_t a, uint##W##_t poly,        \
                                                     size_t vl)                                 \
  {                                                                                             \
    const vbool##RATIO##_t top =                                                                \
        __riscv_vmslt_vx_i##W##m8_b##RATIO(__riscv_vreinterpret_v_u##W##m8_i##W##m8(a), 0, vl); \
                                                                                                \
    a = __riscv_vadd_vv_u##W##m8(a, a, vl);                                                     \
    return __riscv_vxor_vx_u##W##m8_mu(top, a, a, poly, vl);                                    \
  }

GF_RVV_TIMES_TWO(8, 1)
GF_RVV_TIMES_TWO(16, 2)
GF_RVV_TIMES_TWO(32, 4)
#undef GF_RVV_TIMES_TWO

/* Four registers that take part in look-ups are four variables, x0 to x3, and not a group: GCC
   copies a whole group for every register that it replaces in one.  These macros do the same with
   each of the four.  Their arguments s, x and digit are the names without the number. */

#define GF_RVV_DECLARE(s) vuint8m1_t s##0, s##1, s##2, s##3

/* s = n <= 4 vlmax bytes of memory; group is a variable to load them */
#define GF_RVV_LOAD(s, group, address, n)                                                \
  (group = __riscv_vle8_v_u8m4(address, n), s##0 = __riscv_vget_v_u8m4_u8m1(group, 0),   \
   s##1 = __riscv_vget_v_u8m4_u8m1(group, 1), s##2 = __riscv_vget_v_u8m4_u8m1(group, 2), \
   s##3 = __riscv_vget_v_u8m4_u8m1(group, 3))

#define GF_RVV_STORE(address, s, n, vlmax) gf_rvv_store(address, s##0, s##1, s##2, s##3, n, vlmax)

#define GF_RVV_ZERO(s, vl) (s##0 = s##1 = s##2 = s##3 = __riscv_vmv_v_x_u8m1(0, vl))

#define GF_RVV_COPY(s, x) (s##0 = x##0, s##1 = x##1, s##2 = x##2, s##3 = x##3)

/* s += x */
#define GF_RVV_ADD(s, x, vl)                                             \
  (s##0 = gf_rvv_add(s##0, x##0, vl), s##1 = gf_rvv_add(s##1, x##1, vl), \
   s##2 = gf_rvv_add(s##2, x##2, vl), s##3 = gf_rvv_add(s##3, x##3, vl))

/* digit = the low or the high digits of x */
#define GF_RVV_LOW_DIGITS(digit, x, vl)                                          \
  (digit##0 = gf_rvv_low_digit(x##0, vl), digit##1 = gf_rvv_low_digit(x##1, vl), \
   digit##2 = gf_rvv_low_digit(x##2, vl), digit##3 = gf_rvv_low_digit(x##3, vl))
#define GF_RVV_HIGH_DIGITS(digit, x, vl)                                           \
  (digit##0 = gf_rvv_high_digit(x##0, vl), digit##1 = gf_rvv_high_digit(x##1, vl), \
   digit##2 = gf_rvv_high_digit(x##2, vl), digit##3 = gf_rvv_high_digit(x##3, vl))

/* s = table[digit], s += table[digit] */
#define GF_RVV_LOOK_UP(s, table, digit, vl)                                                \
  (s##0 = gf_rvv_look_up(table, digit##0, vl), s##1 = gf_rvv_look_up(table, digit##1, vl), \
   s##2 = gf_rvv_look_up(table, digit##2, vl), s##3 = gf_rvv_look_up(table, digit##3, vl))
#define GF_RVV_ADD_LOOK_UP(s, table, digit, vl)          \
  (s##0 = gf_rvv_add_look_up(s##0, table, digit##0, vl), \
   s##1 = gf_rvv_add_look_up(s##1, table, digit##1, vl), \
   s##2 = gf_rvv_add_look_up(s##2, table, digit##2, vl), \
   s##3 = gf_rvv_add_look_up(s##3, table, digit##3, vl))

/* How many of the first n bytes of four registers are in register i */
GF_RVV_INLINE size_t gf_rvv_part(size_t n, int i, size_t vlmax)
{
  const size_t before = i * vlmax;

  if (n <= before) return 0;
  return (n - before < vlmax) ? n - before : vlmax;
}

/* Stores the first n <= 4 vlmax bytes of s0 to s3.  The parts are not left to vsetvl, which may
   return less than vlmax between vlmax and 2 vlmax. */
GF_RVV_INLINE void gf_rvv_store(uint8_t *address, vuint8m1_t s0, vuint8m1_t s1, vuint8m1_t s2,
                                vuint8m1_t s3, size_t n, size_t vlmax)
{
  if (n == 4 * vlmax) {
    __riscv_vse8_v_u8m1(address, s0, vlmax);
    __riscv_vse8_v_u8m1(address + vlmax, s1, vlmax);
    __riscv_vse8_v_u8m1(address + 2 * vlmax, s2, vlmax);
    __riscv_vse8_v_u8m1(address + 3 * vlmax, s3, vlmax);
  } else {
    __riscv_vse8_v_u8m1(address, s0, gf_rvv_part(n, 0, vlmax));
    __riscv_vse8_v_u8m1(address + vlmax, s1, gf_rvv_part(n, 1, vlmax));
    __riscv_vse8_v_u8m1(address + 2 * vlmax, s2, gf_rvv_part(n, 2, vlmax));
    __riscv_vse8_v_u8m1(address + 3 * vlmax, s3, gf_rvv_part(n, 3, vlmax));
  }
}

/* What every multiply_region() begins with: the factors 0 and 1, and the checks that the scalar
   code makes of its arguments.  The kernels need no aligned part, so they get the whole region.
   Returns 1 if nothing is left to do. */
GF_RVV_INLINE int gf_rvv_begin_region(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes,
                                      int add)
{
  const int w = ((const gf_internal_t *) gf->scratch)->w;
  gf_region_data rd;

  if (val == 0) {
    gf_multby_zero(dest, bytes, add);
    return 1;
  }
  if (val == 1) {
    gf_multby_one(src, dest, bytes, add);
    return 1;
  }
  gf_set_region_data(&rd, gf, src, dest, bytes, val, add, (w < 8) ? 1 : w / 8);
  return 0;
}

/* dest = a * src (+ dest if add) for a with these tables */
typedef void gf_rvv_multiply(const uint8_t *src, uint8_t *dest, size_t bytes, const uint8_t *tables,
                             int add);

/* gf_rvv.c: helpers of the words of 16 and 32 bits */
void gf_rvv_digit_tables(gf_t *gf, uint32_t val, uint8_t *tables);
void gf_rvv_one_destination(int k, const gf_rvv_source *src, const uint8_t *tables,
                            size_t table_bytes, gf_rvv_multiply *multiply, uint8_t *dest,
                            size_t bytes);

/* gf_w8_rvv.c: dest = low[byte & 15] ^ high[byte >> 4] (^ dest if add) for every byte of src */
void gf_rvv_translate_bytes(const uint8_t *src, uint8_t *dest, size_t bytes, const uint8_t *low,
                            const uint8_t *high, int add);

#endif /* GF_COMPLETE_GF_RVV_COMMON_H */

/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_rvv.c
 *
 * RISC-V Vector helpers shared by the whole library:
 *   gf_rvv_vlenb()       - VLEN in bytes; called by gf_cpu_identify() only after
 *                          the kernel reported V, so it never traps.
 *   gf_rvv_region_xor()  - dest ^= src over any length/alignment; backs
 *                          gf_multby_one() (region XOR), which every
 *                          schedule-based jerasure technique (cauchy, liberation,
 *                          blaum_roth, liber8tion, reed_sol_r6_op) and Ceph's
 *                          parity-delta path reduce to.
 */

#include "gf_rvv_common.h"

unsigned long gf_rvv_vlenb(void)
{
  return __riscv_vlenb();
}

void gf_rvv_region_xor(const uint8_t *src, uint8_t *dest, size_t bytes)
{
  /* e8 accesses are always element-aligned, so one loop serves congruent and
     non-congruent src/dest alike (the SSE2/NEON versions need two). */
  while (bytes > 0) {
    size_t vl = gf_rvv_setvl_x(bytes);
    gf_rvv_u8x_t s = __riscv_vle8_v_u8m8(src, vl);
    gf_rvv_u8x_t d = __riscv_vle8_v_u8m8(dest, vl);
    __riscv_vse8_v_u8m8(dest, __riscv_vxor_vv_u8m8(d, s, vl), vl);
    src += vl;
    dest += vl;
    bytes -= vl;
  }
}

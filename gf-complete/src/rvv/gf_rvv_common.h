/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_rvv_common.h
 *
 * Shared helpers for the RISC-V Vector (RVV 1.0) region kernels in src/rvv/.
 * Only the files in src/rvv/ include this header and only they are compiled
 * with a V-enabled -march, so the rest of the library never contains vector
 * instructions and stays loadable on cores without V.
 *
 * Design rules (see docs/design.md):
 *  - Vector-length agnostic: every data loop strip-mines with vsetvl(remaining);
 *    nothing assumes a particular VLEN.  The only fixed-length operations are the
 *    16-byte nibble-table loads (vl = 16), which are legal because the library
 *    only enables RVV when VLEN >= 128 (gf_cpu.c), so VLMAX(e8, m1) >= 16.
 *  - vrgather.vv indices are always 0..15 (x & 0x0f or x >> 4 on unsigned bytes),
 *    hence always < VLMAX; table lanes >= 16 are never read.
 *  - Kernels only replace multiply_region; single multiplies stay scalar.
 *
 * Compile-time knobs (defaults chosen for real cores, where vrgather.vv cost
 * grows with LMUL; QEMU instruction counts for all variants are in results/):
 *   GF_RVV_LMUL    1, 2 or 4   register group size of the w=4/8 kernels and XOR
 *   GF_RVV_UNROLL  1 or 2      independent vector groups per loop iteration
 */

#ifndef GF_COMPLETE_GF_RVV_COMMON_H
#define GF_COMPLETE_GF_RVV_COMMON_H

#include <riscv_vector.h>
#include <stdint.h>
#include <stddef.h>

#ifndef GF_RVV_LMUL
#define GF_RVV_LMUL 1
#endif
#ifndef GF_RVV_UNROLL
#define GF_RVV_UNROLL 2
#endif

#if GF_RVV_LMUL != 1 && GF_RVV_LMUL != 2 && GF_RVV_LMUL != 4
#error "GF_RVV_LMUL must be 1, 2 or 4"
#endif

#define GF_RVV_INLINE static inline __attribute__((always_inline))

#define GF_RVV_CAT_(a, b) a##b
#define GF_RVV_CAT(a, b) GF_RVV_CAT_(a, b)
#define GF_RVV_CAT3(a, b, c) GF_RVV_CAT(GF_RVV_CAT(a, b), c)

/* Byte vectors at the configured LMUL ("N" for natural) */
#define gf_rvv_u8n_t            GF_RVV_CAT3(vuint8m, GF_RVV_LMUL, _t)
#define gf_rvv_setvl_n(n)       GF_RVV_CAT(__riscv_vsetvl_e8m, GF_RVV_LMUL)(n)
#define gf_rvv_setvlmax_n()     GF_RVV_CAT(__riscv_vsetvlmax_e8m, GF_RVV_LMUL)()
#define gf_rvv_le_n(p, vl)      GF_RVV_CAT(__riscv_vle8_v_u8m, GF_RVV_LMUL)((p), (vl))
#define gf_rvv_se_n(p, v, vl)   GF_RVV_CAT(__riscv_vse8_v_u8m, GF_RVV_LMUL)((p), (v), (vl))
#define gf_rvv_and_n(v, x, vl)  GF_RVV_CAT(__riscv_vand_vx_u8m, GF_RVV_LMUL)((v), (x), (vl))
#define gf_rvv_srl_n(v, x, vl)  GF_RVV_CAT(__riscv_vsrl_vx_u8m, GF_RVV_LMUL)((v), (x), (vl))
#define gf_rvv_sll_n(v, x, vl)  GF_RVV_CAT(__riscv_vsll_vx_u8m, GF_RVV_LMUL)((v), (x), (vl))
#define gf_rvv_xor_n(a, b, vl)  GF_RVV_CAT(__riscv_vxor_vv_u8m, GF_RVV_LMUL)((a), (b), (vl))
#define gf_rvv_gather_n(t, i, vl) GF_RVV_CAT(__riscv_vrgather_vv_u8m, GF_RVV_LMUL)((t), (i), (vl))

/* XOR kernel always uses the largest register group: it has no gathers. */
#define gf_rvv_u8x_t            vuint8m8_t
#define gf_rvv_setvl_x(n)       __riscv_vsetvl_e8m8(n)

/* Implemented in gf_rvv.c */
void gf_rvv_region_xor(const uint8_t *src, uint8_t *dest, size_t bytes);
unsigned long gf_rvv_vlenb(void);

#endif /* GF_COMPLETE_GF_RVV_COMMON_H */

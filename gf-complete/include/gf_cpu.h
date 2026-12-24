/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 * James S. Plank, Ethan L. Miller, Kevin M. Greenan,
 * Benjamin A. Arnold, John A. Burnum, Adam W. Disney, Allen C. McBride.
 *
 * gf_cpu.h
 *
 * Identifies whether the CPU supports SIMD instructions at runtime.
 */

#pragma once

extern int gf_cpu_supports_intel_pclmul;
extern int gf_cpu_supports_intel_sse4;
extern int gf_cpu_supports_intel_ssse3;
extern int gf_cpu_supports_intel_sse3;
extern int gf_cpu_supports_intel_sse2;
extern int gf_cpu_supports_arm_neon;
extern int gf_cpu_supports_riscv_rvv;

/* Whoever sees the flag set must also see the answers above, because scratch sizes and tables depend on them */
extern int gf_cpu_identified;
#if defined(__GNUC__)
#define GF_CPU_IDENTIFIED __atomic_load_n(&gf_cpu_identified, __ATOMIC_ACQUIRE)
#else
#define GF_CPU_IDENTIFIED gf_cpu_identified
#endif

void gf_cpu_identify(void);

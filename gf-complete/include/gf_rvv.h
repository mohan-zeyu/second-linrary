/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_rvv.h
 *
 * What the rest of the library uses of the RISC-V Vector kernels in src/rvv/.  Only the files there are compiled with V, and they
 * include gf_rvv_common.h, too.
 */

#ifndef GF_COMPLETE_GF_RVV_H
#define GF_COMPLETE_GF_RVV_H

#include <stdint.h>
#include <stddef.h>
#include "gf_int.h"

/* gf_rvv.c */
unsigned long gf_rvv_vlenb(void);
void gf_rvv_region_xor(const uint8_t *src, uint8_t *dest, size_t bytes);
void gf_rvv_xor_regions(int groups, const int *sources, uint8_t *const *regions, size_t bytes, size_t stride, size_t total);
int gf_rvv_raid6_regions(int w, uint32_t poly, int k, uint8_t *const *src, uint8_t *p, uint8_t *q, size_t bytes);

/* The kernels behind gf_multiply_regions().  kernel[M-1] is for M destinations and up to GF_RVV_SOURCES sources, in one pass over the
   memory:

     dest[i] = sum over s of coefficient(i, s) * src[s]  (+ dest[i] if add)

   how has M+1 bytes per source: what its coefficient for each destination means, and how many of them are products.  tables are what
   make_tables() makes of the coefficients, table_bytes for each product, in the order of use, first those of source 0.  A kernel may
   read one vector register beyond the last ones. */
#define GF_RVV_SOURCES 32
#define GF_RVV_TABLES 8192
enum { GF_RVV_NOTHING, GF_RVV_ITSELF, GF_RVV_PRODUCT };       /* coefficient 0, 1, other */
typedef void gf_rvv_kernel(int k, const uint8_t *how, const uint8_t *tables, uint8_t *const *src, uint8_t *const *dest, size_t bytes, int add);

typedef struct {
  void (*multiply_region)(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int xor);    /* the fields with this one are meant */
  int word_bytes;
  gf_rvv_kernel *kernel[4];           /* NULL for more destinations than one if one after the other is as fast */
  void (*make_tables)(gf_t *gf, uint32_t val, uint8_t *tables);
  int table_bytes;
  int sources;                        /* so many at a time: at most GF_RVV_SOURCES, and their tables fit into GF_RVV_TABLES bytes */
} gf_rvv_kernels;

extern const gf_rvv_kernels gf_w8_rvv_kernels, gf_w16_rvv_kernels, gf_w32_rvv_kernels;

#endif /* GF_COMPLETE_GF_RVV_H */

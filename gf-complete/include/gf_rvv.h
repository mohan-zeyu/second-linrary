/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * What the rest of the library uses of the RISC-V Vector kernels in src/rvv/.  Only the files there
 * are compiled with V: call none of these functions before gf_cpu_supports_riscv_rvv is set, except
 * gf_rvv_vlenb(), which helps to find out.
 */

#ifndef GF_COMPLETE_GF_RVV_H
#define GF_COMPLETE_GF_RVV_H

#include <stddef.h>
#include <stdint.h>

#include "gf_int.h"

/* The length of a vector register in bytes, 0 if the CPU has only the draft V 0.7.1.  May be called
   once the operating system has reported V. */
unsigned long gf_rvv_vlenb(void);

/* dest ^= src */
void gf_rvv_region_xor(const uint8_t *src, uint8_t *dest, size_t bytes);

/* group[0] = XOR of the regions group[1] to group[sources] */
void gf_rvv_xor_group(int sources, uint8_t *const *group, size_t bytes);

/* gf_xor_regions(), see gf_complete.h */
void gf_rvv_xor_regions(int groups, const int *sources, uint8_t *const *regions, size_t bytes,
                        size_t stride, size_t total);

/* gf_raid6_regions() for w = 8, 16 or 32 and the polynomial poly.  The regions consist of whole
   words, are aligned to them and do not overlap. */
void gf_rvv_raid6_regions(int w, uint32_t poly, int k, uint8_t *const *src, uint8_t *p, uint8_t *q,
                          size_t bytes);

/* Long regions are worked off in pieces, so that what one step has read or written is still in the
   cache when the next one needs it.  Bytes, for three kinds of steps:
    - the groups of a schedule, which read each other's results (L2)
    - one product after the other, added to the same destination (L1)
    - one destination after the other, made of the same sources (L2) */
#define GF_RVV_XOR_PIECE 4096
#define GF_RVV_SUM_PIECE 4096
#define GF_RVV_ROWS_PIECE 16384

/* The kernels of gf_multiply_regions() take several sources and destinations in one pass over the
   memory.  32 registers have room for the sums of four destinations.  If there are more sources,
   the sums of the first ones are listed as sources of the others. */
#define GF_RVV_DESTINATIONS 4
#define GF_RVV_SOURCES 32
#define GF_RVV_LIST (GF_RVV_DESTINATIONS + GF_RVV_SOURCES)

/* What a source contributes to a destination: its coefficient is 0, 1 or another one */
enum { GF_RVV_NOTHING, GF_RVV_ITSELF, GF_RVV_PRODUCT };

typedef struct {
  uint8_t *region;
  uint8_t action[GF_RVV_DESTINATIONS]; /* one for each destination */
  uint8_t products;                    /* how many of them are GF_RVV_PRODUCT */
} gf_rvv_source;

/* dest[i] = sum over the k <= GF_RVV_LIST sources of coefficient i times the source, for i < m.  A
   destination may be a source with the coefficient 1.
   tables: those of every product, first the products of source 0 in the order of the destinations.
   One vector register may be read beyond them. */
typedef void gf_rvv_sum_of_products(int k, int m, const gf_rvv_source *src, const uint8_t *tables,
                                    uint8_t *const *dest, size_t bytes);

typedef struct {
  /* These kernels are for the fields that have this function */
  void (*multiply_region)(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int add);
  int word_bytes;
  int destinations; /* the most at a time; 1 if several in one pass are not faster */
  int sources;      /* the most at a time: their tables are on the stack, up to 6 KiB */
  int table_bytes;  /* for each product */
  void (*make_tables)(gf_t *gf, uint32_t val, uint8_t *tables);
  gf_rvv_sum_of_products *sum_of_products;
} gf_rvv_kernels;

extern const gf_rvv_kernels gf_w8_rvv_kernels, gf_w16_rvv_kernels, gf_w32_rvv_kernels;

#endif /* GF_COMPLETE_GF_RVV_H */

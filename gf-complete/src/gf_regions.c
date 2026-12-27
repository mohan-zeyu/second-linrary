/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Operations on many regions at once: gf_multiply_regions(), gf_xor_regions() and
 * gf_raid6_regions(), see gf_complete.h.  With the vector kernels of src/rvv/ they take one pass
 * over the memory, without them they consist of multiply_region() and gf_multby_one().
 *
 * What prepares the work of the kernels is here and not in src/rvv/, because there the compiler
 * uses vector instructions for short loops, too, where they are slower.
 */

#include <string.h>

#include "gf_cpu.h"
#include "gf_int.h"
#if defined(RISCV_RVV)
#  include "gf_rvv.h"
#endif

/* dest += src, or without add a copy.  The two may be the same region.  Copies and very short sums
   do not take the way through gf_multby_one(), which would take longer than they do. */
static void gf_add_or_copy(char *src, char *dest, int bytes, int add)
{
  int i;

  if (!add) {
    if (src != dest) memcpy(dest, src, bytes);
  } else if (bytes < 16) {
    for (i = 0; i < bytes; i++) {
      dest[i] ^= src[i];
    }
  } else {
    gf_multby_one(src, dest, bytes, 1);
  }
}

/* dest = sum over j of row[j] * src[j], first the sources with a factor of 1.  A row of zeros
   leaves dest as it is. */
static void gf_multiply_row(gf_t *gf, int k, const int *row, char **src, char *dest, int bytes)
{
  int j, begun = 0, products = 0;

  for (j = 0; j < k; j++) {
    if (row[j] == 1) {
      gf_add_or_copy(src[j], dest, bytes, begun);
      begun = 1;
    } else if (row[j] != 0) {
      products++;
    }
  }
  for (j = 0; products > 0; j++) {
    if (row[j] == 0 || row[j] == 1) continue;
    gf->multiply_region.w32(gf, src[j], dest, row[j], bytes, begun);
    begun = 1;
    products--;
  }
}

/* group[0] = XOR of the regions group[1] to group[sources], from the offset at on */
static void gf_xor_group(int sources, char **group, size_t at, int bytes)
{
  int i;

  for (i = 1; i <= sources; i++) {
    gf_add_or_copy(group[i] + at, group[0] + at, bytes, i > 1);
  }
}

#if defined(RISCV_RVV)

/* The kernels for gf_multiply_regions() in this field, or NULL */
static const gf_rvv_kernels *rvv_find_kernels(gf_t *gf)
{
  if (gf->multiply_region.w32 == gf_w8_rvv_kernels.multiply_region) return &gf_w8_rvv_kernels;
  if (gf->multiply_region.w32 == gf_w16_rvv_kernels.multiply_region) return &gf_w16_rvv_kernels;
  if (gf->multiply_region.w32 == gf_w32_rvv_kernels.multiply_region) return &gf_w32_rvv_kernels;
  return NULL;
}

/* Counts the elements of the matrix that are not 0, and those that are neither 0 nor 1.  Returns 0
   if the kernels cannot be used: they do not keep the order of the rows and sources, which matters
   if a destination is also a source, and they would write zeros for a row of zeros. */
static int rvv_examine(int k, int m, const int *matrix, char **src, char **dest, int *elements,
                       int *products)
{
  int i, j;
  uint32_t factor, any;

  *elements = *products = 0;
  for (i = 0; i < m; i++) {
    any = 0;
    for (j = 0; j < k; j++) {
      if (dest[i] == src[j]) return 0;
      factor = *matrix++;
      any |= factor;
      *elements += (factor > 0);
      *products += (factor > 1);
    }
    if (any == 0) return 0;
  }
  return 1;
}

static int rvv_has_products(int k, const int *row)
{
  int j;

  for (j = 0; j < k; j++) {
    if ((uint32_t) row[j] > 1) return 1;
  }
  return 0;
}

/* dest = XOR of the sources that have a 1 in the row; its other elements are 0 */
static void rvv_xor_row(int k, const int *row, char **src, char *dest, size_t at, size_t bytes)
{
  uint8_t *group[1 + GF_RVV_SOURCES]; /* dest and its sources, which may be more than fit in here */
  int j = 0, n, begun = 0;

  group[0] = (uint8_t *) dest + at;
  while (j < k) {
    n = 0;
    if (begun) group[++n] = group[0];
    for (; j < k && n < GF_RVV_SOURCES; j++) {
      if (row[j] != 0) group[++n] = (uint8_t *) src[j] + at;
    }
    if (n > begun) gf_rvv_xor_group(n, group, bytes);
    begun = 1;
  }
}

/* Lists what the first n sources contribute to the rows, and makes the tables of the products.  A
   source that no row wants is left out: it is not read, and may be NULL.  Returns how many are
   listed. */
static int rvv_list_sources(gf_t *gf, const gf_rvv_kernels *kernels, int rows, int k,
                            const int *matrix, int n, char **src, size_t at, gf_rvv_source *list,
                            uint8_t *tables)
{
  int i, j, count = 0;
  uint32_t factor, any;

  for (j = 0; j < n; j++) {
    list[count].products = 0;
    any = 0;
    for (i = 0; i < rows; i++) {
      factor = matrix[i * k + j];
      any |= factor;
      if (factor <= 1) {
        list[count].action[i] = factor ? GF_RVV_ITSELF : GF_RVV_NOTHING;
      } else {
        list[count].action[i] = GF_RVV_PRODUCT;
        list[count].products++;
        kernels->make_tables(gf, factor, tables);
        tables += kernels->table_bytes;
      }
    }
    if (any != 0) list[count++].region = (uint8_t *) src[j] + at;
  }
  return count;
}

/* Lists the destinations as sources, each of itself.  Returns how many are listed. */
static int rvv_list_sums(int rows, uint8_t *const *dest, gf_rvv_source *list)
{
  int i;

  for (i = 0; i < rows; i++) {
    list[i] = (gf_rvv_source){.region = dest[i]};
    list[i].action[i] = GF_RVV_ITSELF;
  }
  return rows;
}

/* At most kernels->destinations rows, for a part of the regions */
static void rvv_multiply_together(gf_t *gf, const gf_rvv_kernels *kernels, int rows, int k,
                                  const int *matrix, char **src, char **dest, size_t at,
                                  size_t bytes)
{
  const int most = (k < kernels->sources) ? k : kernels->sources;
  gf_rvv_source list[GF_RVV_LIST];
  uint8_t tables[(size_t) rows * most * kernels->table_bytes + gf_rvv_vlenb()]; /* see gf_rvv.h */
  uint8_t *to[GF_RVV_DESTINATIONS];
  int i, j, n, count, sums = 0, begun = 0;

  for (i = 0; i < rows; i++) {
    to[i] = (uint8_t *) dest[i] + at;
  }
  for (j = 0; j < k; j += n) {
    if (begun) sums = rvv_list_sums(rows, to, list);
    n = (k - j < most) ? k - j : most;
    count = rvv_list_sources(gf, kernels, rows, k, matrix + j, n, src + j, at, list + sums, tables);
    if (count == 0) continue;
    kernels->sum_of_products(sums + count, rows, list, tables, to, bytes);
    begun = 1;
  }
}

/* gf_multiply_regions() with the kernels.  Returns 0 if that is not possible. */
static int rvv_multiply_regions(gf_t *gf, int k, int m, const int *matrix, char **src, char **dest,
                                int bytes)
{
  const gf_rvv_kernels *kernels = rvv_find_kernels(gf);
  int i, rows, elements, products, together;
  size_t at, n, piece = bytes;

  if (kernels == NULL || bytes % kernels->word_bytes != 0) return 0;
  if (!rvv_examine(k, m, matrix, src, dest, &elements, &products)) return 0;

  /* Zeros and ones mean the same in every field, and as bytes they are the least work */
  if (products == 0) kernels = &gf_w8_rvv_kernels;

  /* Several rows take one pass over their sources, but one after the other if that is as fast: when
     no source is in two rows; and for w = 16 when most sources have a single product, because its
     kernels for several destinations load the tables for every vector.  Codes with m = 2 are such a
     case: their first row is ones. */
  together = kernels->destinations;
  if (elements <= k || (kernels->word_bytes == 2 && products <= k)) together = 1;
  if (m > together && elements > k) piece = GF_RVV_ROWS_PIECE;

  for (at = 0; at < (size_t) bytes; at += n) {
    n = (bytes - at < piece) ? bytes - at : piece;
    for (i = 0; i < m; i += rows) {
      rows = (m - i < together) ? m - i : together;
      if (together == 1 && (products == 0 || !rvv_has_products(k, matrix + i * k))) {
        rvv_xor_row(k, matrix + i * k, src, dest[i], at, n);
      } else {
        rvv_multiply_together(gf, kernels, rows, k, matrix + i * k, src, dest + i, at, n);
      }
    }
  }
  return 1;
}

/* gf_raid6_regions() with a kernel.  Returns 0 if there is none for the field or the regions. */
static int rvv_raid6_regions(gf_t *times_two, int k, char **src, char *p, char *q, int bytes)
{
  const gf_internal_t *h = (const gf_internal_t *) times_two->scratch;
  uintptr_t misaligned = (uintptr_t) p | (uintptr_t) q | (uintptr_t) bytes;
  int j;

  if (!gf_cpu_supports_riscv_rvv || (h->region_type & GF_REGION_NOSIMD) != 0) return 0;
  if (h->mult_type != GF_MULT_BYTWO_b || (h->w != 8 && h->w != 16 && h->w != 32)) return 0;
  for (j = 0; j < k; j++) {
    if (src[j] == p || src[j] == q) return 0;
    misaligned |= (uintptr_t) src[j];
  }
  if (misaligned % (h->w / 8) != 0) return 0;
  gf_rvv_raid6_regions(h->w, (uint32_t) h->prim_poly, k, (uint8_t *const *) src, (uint8_t *) p,
                       (uint8_t *) q, bytes);
  return 1;
}

#endif

int gf_regions_in_one_pass(gf_t *gf)
{
#if defined(RISCV_RVV)
  return rvv_find_kernels(gf) != NULL;
#else
  (void) gf;
  return 0;
#endif
}

void gf_multiply_regions(gf_t *gf, int k, int m, const int *matrix, char **src, char **dest,
                         int bytes)
{
  int i;

#if defined(RISCV_RVV)
  if (rvv_multiply_regions(gf, k, m, matrix, src, dest, bytes)) return;
#endif
  for (i = 0; i < m; i++) {
    gf_multiply_row(gf, k, matrix + i * k, src, dest[i], bytes);
  }
}

void gf_xor_regions(int groups, const int *sources, char **regions, int bytes, int stride,
                    int total)
{
  char **group;
  size_t at;
  int g;

#if defined(RISCV_RVV)
  if (!GF_CPU_IDENTIFIED) gf_cpu_identify(); /* there may be no field yet */
  if (gf_cpu_supports_riscv_rvv) {
    gf_rvv_xor_regions(groups, sources, (uint8_t *const *) regions, bytes, stride, total);
    return;
  }
#endif
  for (at = 0; at < (size_t) total; at += stride) {
    group = regions;
    for (g = 0; g < groups; g++) {
      gf_xor_group(sources[g], group, at, bytes);
      group += sources[g] + 1;
    }
  }
}

void gf_raid6_regions(gf_t *times_two, int k, char **src, char *p, char *q, int bytes)
{
  int j;

#if defined(RISCV_RVV)
  if (rvv_raid6_regions(times_two, k, src, p, q, bytes)) return;
#endif
  for (j = 0; j < k; j++) {
    gf_add_or_copy(src[j], p, bytes, j > 0);
  }

  /* Horner's rule, from the last source down */
  gf_add_or_copy(src[k - 1], q, bytes, 0);
  for (j = k - 2; j >= 0; j--) {
    times_two->multiply_region.w32(times_two, q, q, 2, bytes, 0);
    gf_add_or_copy(src[j], q, bytes, 1);
  }
}

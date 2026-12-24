/* *
 * Copyright (c) 2014, James S. Plank and Kevin Greenan
 * All rights reserved.
 *
 * Jerasure - A C/C++ Library for a Variety of Reed-Solomon and RAID-6 Erasure
 * Coding Techniques
 *
 * Revision 2.0: Galois Field backend now links to GF-Complete
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions
 * are met:
 *
 *  - Redistributions of source code must retain the above copyright
 *    notice, this list of conditions and the following disclaimer.
 *
 *  - Redistributions in binary form must reproduce the above copyright
 *    notice, this list of conditions and the following disclaimer in
 *    the documentation and/or other materials provided with the
 *    distribution.
 *
 *  - Neither the name of the University of Tennessee nor the names of its
 *    contributors may be used to endorse or promote products derived
 *    from this software without specific prior written permission.
 *
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
 * "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
 * LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
 * A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
 * HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
 * INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
 * BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS
 * OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED
 * AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
 * LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY
 * WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
 * POSSIBILITY OF SUCH DAMAGE.
 */

/* Jerasure's authors:

   Revision 2.x - 2014: James S. Plank and Kevin M. Greenan
   Revision 1.2 - 2008: James S. Plank, Scott Simmerman and Catherine D. Schuman.
   Revision 1.0 - 2007: James S. Plank
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <assert.h>

#include "galois.h"

/* gf_complete.h declares these as well.  Declared here, and weak, so that this
   library can be built and used with a gf-complete that does not have them. */
extern int gf_multiply_regions(gf_t *gf, int k, int m, const int *matrix, char **src, char **dest, int bytes);
extern int gf_xor_regions(int groups, const int *sources, char **regions, int bytes, int stride, int total);
extern int gf_raid6_regions(int w, uint32_t poly, int k, char **src, char *p, char *q, int bytes);
#ifdef __ELF__
#pragma weak gf_multiply_regions
#pragma weak gf_xor_regions
#pragma weak gf_raid6_regions
#define HAVE(function) (function != NULL)
#else
#define HAVE(function) 1
#endif

/* For the files of this library only */
#ifdef __ELF__
__attribute__((visibility("hidden")))
#endif
uint32_t galois_polynomial(int w);

/* In every gf-complete, but in no public header: dest = src or dest ^= src */
extern void gf_multby_one(void *src, void *dest, int bytes, int xor);

#define MAX_GF_INSTANCES 64
gf_t *gfp_array[MAX_GF_INSTANCES] = { 0 };
int  gfp_is_composite[MAX_GF_INSTANCES] = { 0 };

/* Of these fields, see galois_polynomial(); 0 if not known */
static uint32_t polynomials[MAX_GF_INSTANCES];

gf_t *galois_get_field_ptr(int w)
{
  return __atomic_load_n(&gfp_array[w], __ATOMIC_ACQUIRE);
}

gf_t* galois_init_field(int w,
                        int mult_type,
                        int region_type,
                        int divide_type,
                        uint64_t prim_poly,
                        int arg1,
                        int arg2)
{
  int scratch_size;
  void *scratch_memory;
  gf_t *gfp;

  if (w <= 0 || w > 32) {
    fprintf(stderr, "ERROR -- cannot init default Galois field for w=%d\n", w);
    assert(0);
  }

  gfp = (gf_t *) malloc(sizeof(gf_t));
  if (!gfp) {
    fprintf(stderr, "ERROR -- cannot allocate memory for Galois field w=%d\n", w);
    assert(0);
  }

  scratch_size = gf_scratch_size(w, mult_type, region_type, divide_type, arg1, arg2);
  if (!scratch_size) {
    fprintf(stderr, "ERROR -- cannot get scratch size for base field w=%d\n", w);
    assert(0);
  }

  scratch_memory = malloc(scratch_size);
  if (!scratch_memory) {
    fprintf(stderr, "ERROR -- cannot get scratch memory for base field w=%d\n", w);
    assert(0);
  }

  if(!gf_init_hard(gfp,
                   w, 
                   mult_type, 
                   region_type, 
                   divide_type, 
                   prim_poly, 
                   arg1, 
                   arg2, 
                   NULL, 
                   scratch_memory))
  {
    fprintf(stderr, "ERROR -- cannot init default Galois field for w=%d\n", w);
    assert(0);
  }

  gfp_is_composite[w] = 0;
  return gfp;
}

gf_t* galois_init_composite_field(int w,
                                int region_type,
                                int divide_type,
                                int degree,
                                gf_t* base_gf)
{
  int scratch_size;
  void *scratch_memory;
  gf_t *gfp;
  
  if (w <= 0 || w > 32) {
    fprintf(stderr, "ERROR -- cannot init composite field for w=%d\n", w);
    assert(0);
  }
  
  gfp = (gf_t *) malloc(sizeof(gf_t));
  if (!gfp) {
    fprintf(stderr, "ERROR -- cannot allocate memory for Galois field w=%d\n", w);
    assert(0);
  }

  scratch_size = gf_scratch_size(w, GF_MULT_COMPOSITE, region_type, divide_type, degree, 0);
  if (!scratch_size) {
    fprintf(stderr, "ERROR -- cannot get scratch size for composite field w=%d\n", w);
    assert(0);
  }

  scratch_memory = malloc(scratch_size);
  if (!scratch_memory) {
    fprintf(stderr, "ERROR -- cannot get scratch memory for composite field w=%d\n", w);
    assert(0);
  }

  if(!gf_init_hard(gfp,
                   w,
                   GF_MULT_COMPOSITE,
                   region_type,
                   divide_type,
                   0, 
                   degree, 
                   0, 
                   base_gf,
                   scratch_memory))
  {
    fprintf(stderr, "ERROR -- cannot init default composite field for w=%d\n", w);
    assert(0);
  }
  gfp_is_composite[w] = 1;
  return gfp;
}

/* Fields are created on first use, possibly by several threads at once: a field
   becomes visible when it is complete, and only the first one stays. */
int galois_init_default_field(int w)
{
  gf_t *gf, *none = NULL;

  if (__atomic_load_n(&gfp_array[w], __ATOMIC_ACQUIRE) != NULL)
    return 0;
  gf = (gf_t*)malloc(sizeof(gf_t));
  if (gf == NULL)
    return ENOMEM;
  if (!gf_init_easy(gf, w)) {
    free(gf);
    return EINVAL;
  }
  if (!__atomic_compare_exchange_n(&gfp_array[w], &none, gf, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
    gf_free(gf, 1);
    free(gf);
  }
  return 0;
}

int galois_uninit_field(int w)
{
  int ret = 0;
  if (gfp_array[w] != NULL) {
    int recursive = 1;
    ret = gf_free(gfp_array[w], recursive);
    free(gfp_array[w]);
    gfp_array[w] = NULL;
    polynomials[w] = 0;
  }
  return ret;
}

/* Not inlined: the many calls of field() would pay for it */
static __attribute__((noinline)) void galois_init(int w)
{
  if (w <= 0 || w > 32) {
    fprintf(stderr, "ERROR -- cannot init default Galois field for w=%d\n", w);
    assert(0);
  }

  switch (galois_init_default_field(w)) {
  case ENOMEM:
    fprintf(stderr, "ERROR -- cannot allocate memory for Galois field w=%d\n", w);
    assert(0);
    break;
  case EINVAL:
    fprintf(stderr, "ERROR -- cannot init default Galois field for w=%d\n", w);
    assert(0);
    break;
  }
}

/* The field of GF(2^w), created on first use.  Not with galois_get_field_ptr(): in a shared library that is a call. */
static gf_t *field(int w)
{
  gf_t *gf = __atomic_load_n(&gfp_array[w], __ATOMIC_ACQUIRE);

  if (gf == NULL) {
    galois_init(w);
    gf = __atomic_load_n(&gfp_array[w], __ATOMIC_ACQUIRE);
  }
  return gf;
}

static int is_valid_gf(gf_t *gf, int w)
{
  // TODO: I assume we may eventually
  // want to do w=64 and 128, so w
  // will be needed to perform this check
  (void)w;

  if (gf == NULL) {
    return 0;
  }
  if (gf->multiply.w32 == NULL) {
    return 0;
  }
  if (gf->multiply_region.w32 == NULL) {
    return 0;
  }
  if (gf->divide.w32 == NULL) {
    return 0;
  }
  if (gf->inverse.w32 == NULL) {
    return 0;
  }
  if (gf->extract_word.w32 == NULL) {
    return 0;
  }

  return 1;
}

void galois_change_technique(gf_t *gf, int w)
{
  if (w <= 0 || w > 32) {
    fprintf(stderr, "ERROR -- cannot support Galois field for w=%d\n", w);
    assert(0);
  }

  if (!is_valid_gf(gf, w)) {
    fprintf(stderr, "ERROR -- overriding with invalid Galois field for w=%d\n", w);
    assert(0);
  }

  if (gfp_array[w] != NULL) {
    gf_free(gfp_array[w], gfp_is_composite[w]);
  }

  gfp_array[w] = gf;
  polynomials[w] = 0;
}

int galois_single_multiply(int x, int y, int w)
{
  gf_t *gf;

  if (x == 0 || y == 0) return 0;
  
  gf = field(w);
  if (w <= 32) {
    return gf->multiply.w32(gf, x, y);
  } else {
    fprintf(stderr, "ERROR -- Galois field not implemented for w=%d\n", w);
    return 0;
  }
}

int galois_single_divide(int x, int y, int w)
{
  gf_t *gf;

  if (x == 0) return 0;
  if (y == 0) return -1;

  gf = field(w);
  if (w <= 32) {
    return gf->divide.w32(gf, x, y);
  } else {
    fprintf(stderr, "ERROR -- Galois field not implemented for w=%d\n", w);
    return 0;
  }
}

/* The polynomial of the field without its leading 1: 2 * 2^(w-1).  Also for reed_sol.c.  It is kept until the field is replaced, because
   a multiplication can take longer than the work on a short region. */
uint32_t galois_polynomial(int w)
{
  uint32_t poly = __atomic_load_n(&polynomials[w], __ATOMIC_RELAXED);

  if (poly == 0) {
    poly = (uint32_t) galois_single_multiply((int) (1U << (w-1)), 2, w);
    __atomic_store_n(&polynomials[w], poly, __ATOMIC_RELAXED);
  }
  return poly;
}

/* galois.h: the region is overwritten if r2 is NULL */
static void region_multiply(gf_t *gf, char *region, int multby, int nbytes, char *r2, int add)
{
  if (r2 == NULL) { r2 = region; add = 0; }
  gf->multiply_region.w32(gf, region, r2, multby, nbytes, add);
}

void galois_w08_region_multiply(char *region,      /* Region to multiply */
                                  int multby,       /* Number to multiply by */
                                  int nbytes,        /* Number of bytes in region */
                                  char *r2,          /* If r2 != NULL, products go here */
                                  int add)
{
  region_multiply(field(8), region, multby, nbytes, r2, add);
}

void galois_w16_region_multiply(char *region,      /* Region to multiply */
                                  int multby,       /* Number to multiply by */
                                  int nbytes,        /* Number of bytes in region */
                                  char *r2,          /* If r2 != NULL, products go here */
                                  int add)
{
  region_multiply(field(16), region, multby, nbytes, r2, add);
}


void galois_w32_region_multiply(char *region,      /* Region to multiply */
                                  int multby,       /* Number to multiply by */
                                  int nbytes,        /* Number of bytes in region */
                                  char *r2,          /* If r2 != NULL, products go here */
                                  int add)
{
  region_multiply(field(32), region, multby, nbytes, r2, add);
}

void galois_w8_region_xor(void *src, void *dest, int nbytes)
{
  gf_t *gf = field(8);

  gf->multiply_region.w32(gf, src, dest, 1, nbytes, 1);
}

void galois_w16_region_xor(void *src, void *dest, int nbytes)
{
  gf_t *gf = field(16);

  gf->multiply_region.w32(gf, src, dest, 1, nbytes, 1);
}

void galois_w32_region_xor(void *src, void *dest, int nbytes)
{
  gf_t *gf = field(32);

  gf->multiply_region.w32(gf, src, dest, 1, nbytes, 1);
}

void galois_region_xor(char *src, char *dest, int nbytes)
{
  if (nbytes >= 16) {
    if (!HAVE(gf_xor_regions)) field(32);       /* an older gf-complete looks at the CPU when it makes a field */
    gf_multby_one(src, dest, nbytes, 1);
  } else {
    int i = 0;
    for (i = 0; i < nbytes; i++) {
      *dest ^= *src;
      dest++;
      src++;
    } 
  }
}

int galois_multiply_regions(int k, int m, int w, int *matrix, char **src, char **dest, int nbytes)
{
  return HAVE(gf_multiply_regions) && gf_multiply_regions(field(w), k, m, matrix, src, dest, nbytes);
}

int galois_xor_regions(int groups, int *sources, char **regions, int nbytes, int stride, int total)
{
  return HAVE(gf_xor_regions) && gf_xor_regions(groups, sources, regions, nbytes, stride, total);
}

int galois_raid6_regions(int k, int w, char **src, char *p, char *q, int nbytes)
{
  int i;

  for (i = 0; i < k; i++) if (src[i] == p || src[i] == q) return 0;
  return HAVE(gf_raid6_regions) && gf_raid6_regions(w, galois_polynomial(w), k, src, p, q, nbytes);
}

int galois_inverse(int y, int w)
{
  if (y == 0) return -1;
  return galois_single_divide(1, y, w);
}

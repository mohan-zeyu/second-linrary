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
#include <assert.h>

#include "galois.h"
#include "jerasure.h"

#define talloc(type, num) (type *) malloc(sizeof(type)*(num))

/* The same, but in the array few, if it is large enough: small codes do without malloc() */
#define TALLOC(few, type, num) (((size_t) (num) <= sizeof(few)/sizeof(type)) ? few : talloc(type, num))
#define TFREE(few, p) do { if ((p) != few) free(p); } while (0)

static uint64_t jerasure_total_xor_bytes = 0;
static uint64_t jerasure_total_gf_bytes = 0;
static uint64_t jerasure_total_memcpy_bytes = 0;

/* All threads share the counters: add to them once per call, not once per region */
#if defined(__GCC_ATOMIC_LLONG_LOCK_FREE) && __GCC_ATOMIC_LLONG_LOCK_FREE == 2
#define ADD(counter, n) do { if ((n) != 0) __atomic_fetch_add(&counter, n, __ATOMIC_RELAXED); } while (0)
#define TAKE(counter) __atomic_exchange_n(&counter, 0, __ATOMIC_RELAXED)
#else
#define ADD(counter, n) counter += (n)
#define TAKE(counter) counter; counter = 0
#endif

static void count_bytes(uint64_t xored, uint64_t multiplied, uint64_t copied)
{
  ADD(jerasure_total_xor_bytes, xored);
  ADD(jerasure_total_gf_bytes, multiplied);
  ADD(jerasure_total_memcpy_bytes, copied);
}

/* dest = XOR of the n regions list[2...] (and of dest itself, if add), 0 < n <= LIST, in one
   pass unless dest is also one of them */
#define LIST 64
static void xor_regions(int n, char **list, char *dest, int size, int add)
{
  char **src = list+2;
  int i, sources;

  for (i = (add ? 0 : 1); i < n && src[i] != dest; i++) ;
  if (i >= n) {
    list[0] = list[1] = dest;
    sources = n + (add ? 1 : 0);
    if (galois_xor_regions(1, &sources, add ? list : list+1, size, size, size)) return;
  }

  if (!add) memcpy(dest, src[0], size);
  for (i = (add ? 0 : 1); i < n; i++) galois_region_xor(src[i], dest, size);
}

/* Whether a destination is one of the sources.  Then it matters when it is written, and the
   work has to be done in the old order, region by region.  Ceph, for one, has a single buffer
   of zeros in the place of all absent devices: a coding device that it does not want goes
   where it reads missing data from. */
static int shared_regions(int k, int m, char **src, char **dest)
{
  uintptr_t low, high, s, d;
  int i, j;

  low = high = (uintptr_t) dest[0];
  for (i = 1; i < m; i++) {
    d = (uintptr_t) dest[i];
    if (d < low) low = d;
    if (d > high) high = d;
  }
  for (j = 0; j < k; j++) {
    s = (uintptr_t) src[j];
    if (s < low || s > high) continue;
    for (i = 0; i < m; i++) if (dest[i] == src[j]) return 1;
  }
  return 0;
}

/* dest[i] = sum over j of matrix[i*k+j] * src[j], for the m rows i.
   A row of zeros leaves its destination as it is, and a source is not read if its column is
   zeros. */
static void matrix_products(int k, int m, int w, int *matrix, char **src, char **dest, int size)
{
  int i, j, n, ones, others, zero_row, init, *row;
  uint64_t xors, copies;
  char *list[2+LIST];

  xors = copies = 0;
  zero_row = others = 0;
  for (i = 0; i < m; i++) {
    row = matrix+(i*k);
    ones = n = 0;
    for (j = 0; j < k; j++) {
      ones += (row[j] == 1);
      n += (row[j] != 0);
    }
    if (n == 0) zero_row = 1;
    others += n-ones;
    if (ones > 0) { copies++; xors += ones-1; }
  }
  count_bytes(xors*size, (uint64_t) others*size, copies*size);

  /* All rows in one pass over the regions.  A single row of ones is a plain XOR. */

  if (!zero_row && (m > 1 || others > 0) && !shared_regions(k, m, src, dest) &&
      galois_multiply_regions(k, m, w, matrix, src, dest, size)) return;

  /* Row by row, and region by region where it needs multiplications */

  for (i = 0; i < m; i++) {
    row = matrix+(i*k);
    init = 0;

    /* First copy or xor any data that does not need to be multiplied by a factor */

    n = 0;
    for (j = 0; j < k; j++) {
      if (row[j] == 1) list[2 + n++] = src[j];
      if (n == LIST || (n > 0 && j == k-1)) {
        xor_regions(n, list, dest[i], size, init);
        init = 1;
        n = 0;
      }
    }

    /* Now do the data that needs to be multiplied by a factor */

    for (j = 0; j < k; j++) {
      if (row[j] != 0 && row[j] != 1) {
        switch (w) {
          case 8:  galois_w08_region_multiply(src[j], row[j], size, dest[i], init); break;
          case 16: galois_w16_region_multiply(src[j], row[j], size, dest[i], init); break;
          case 32: galois_w32_region_multiply(src[j], row[j], size, dest[i], init); break;
        }
        init = 1;
      }
    }
  }
}

void jerasure_print_matrix(int *m, int rows, int cols, int w)
{
  int i, j;
  int fw;
  char s[30];
  unsigned int w2;

  if (w == 32) {
    fw = 10;
  } else {
    w2 = (1 << w);
    sprintf(s, "%u", w2-1);
    fw = strlen(s);
  }

  for (i = 0; i < rows; i++) {
    for (j = 0; j < cols; j++) {
      if (j != 0) printf(" ");
      printf("%*u", fw, m[i*cols+j]); 
    }
    printf("\n");
  }
}

void jerasure_print_bitmatrix(int *m, int rows, int cols, int w)
{
  int i, j;

  for (i = 0; i < rows; i++) {
    if (i != 0 && i%w == 0) printf("\n");
    for (j = 0; j < cols; j++) {
      if (j != 0 && j%w == 0) printf(" ");
      printf("%d", m[i*cols+j]); 
    }
    printf("\n");
  }
}

/* The rows of the decoding matrix that belong to the lost data devices, in the order of
   their id's; the other rows are rows of the identity.  Fills in dm_ids as
   jerasure_make_decoding_matrix() does and returns the number of rows, or -1.

   With e lost devices the survivors are k-e data devices S and e coding devices C.  The coding
   rows say C = A*S + B*L, where B is the e by e block of the lost devices L, so
   L = inverse(B)*(C - A*S), and only B has to be inverted. */
static int decoding_rows(int k, int w, int *matrix, int *erased, int *rows, int *dm_ids)
{
  int i, j, e, r, s, x, *block, *inverse, *row;
  int few[32];

  j = 0;
  for (i = 0; j < k; i++) {
    if (erased[i] == 0) {
      dm_ids[j] = i;
      j++;
    }
  }
  e = 0;
  while (e < k && dm_ids[k-1-e] >= k) e++;
  if (e == 0) return 0;

  block = TALLOC(few, int, 2*e*e);
  if (block == NULL) { return -1; }
  inverse = block+e*e;
  for (r = 0; r < e; r++) {
    row = matrix+(dm_ids[k-e+r]-k)*k;
    j = 0;
    for (i = 0; i < k; i++) if (erased[i]) block[r*e+j++] = row[i];
  }
  if (jerasure_invert_matrix(block, inverse, e, w) < 0) {
    TFREE(few, block);
    return -1;
  }

  for (r = 0; r < e; r++) {
    for (j = 0; j < k; j++) rows[r*k+j] = 0;
    for (s = 0; s < e; s++) {
      x = inverse[r*e+s];
      rows[r*k+k-e+s] = x;
      row = matrix+(dm_ids[k-e+s]-k)*k;
      for (j = 0; j < k-e; j++) rows[r*k+j] ^= galois_single_multiply(x, row[dm_ids[j]], w);
    }
  }
  TFREE(few, block);
  return e;
}

int jerasure_make_decoding_matrix(int k, int m, int w, int *matrix, int *erased, int *decoding_matrix, int *dm_ids)
{
  int i, j, r;

  /* The rows of the lost devices at the top first, then every row to its place, from the bottom up */

  r = decoding_rows(k, w, matrix, erased, decoding_matrix, dm_ids);
  if (r < 0) return -1;
  for (i = k-1; i >= 0; i--) {
    if (erased[i]) {
      r--;
      if (r != i) memcpy(decoding_matrix+i*k, decoding_matrix+r*k, sizeof(int)*k);
    } else {
      for (j = 0; j < k; j++) decoding_matrix[i*k+j] = 0;
    }
  }
  for (j = 0; j < k && dm_ids[j] < k; j++) decoding_matrix[dm_ids[j]*k+j] = 1;
  return 0;
}

/* Internal Routine */
int jerasure_make_decoding_bitmatrix(int k, int m, int w, int *matrix, int *erased, int *decoding_matrix, int *dm_ids)
{
  int i, j, *tmpmat;
  int index, mindex;

  j = 0;
  for (i = 0; j < k; i++) {
    if (erased[i] == 0) {
      dm_ids[j] = i;
      j++;
    }
  }

  tmpmat = talloc(int, k*k*w*w);
  if (tmpmat == NULL) { return -1; }
  for (i = 0; i < k; i++) {
    if (dm_ids[i] < k) {
      index = i*k*w*w;
      for (j = 0; j < k*w*w; j++) tmpmat[index+j] = 0;
      index = i*k*w*w+dm_ids[i]*w;
      for (j = 0; j < w; j++) {
        tmpmat[index] = 1;
        index += (k*w+1);
      }
    } else {
      index = i*k*w*w;
      mindex = (dm_ids[i]-k)*k*w*w;
      for (j = 0; j < k*w*w; j++) {
        tmpmat[index+j] = matrix[mindex+j];
      }
    }
  }

  i = jerasure_invert_bitmatrix(tmpmat, decoding_matrix, k*w);
  free(tmpmat);
  return i;
}

/* The rows of a coding device that are to be multiplied with the k survivors dm_ids instead of
   the data devices: rows = those of the lost data devices in the decoding matrix, in the order
   of their id's.  b = 1, or w for a bitmatrix: there are b rows per device and k*b columns. */
static void coding_rows(int k, int w, int b, int *matrix, int *erased, int *dm_ids, int *rows, int *to)
{
  int i, j, r, x, *from;

  for (r = 0; r < b; r++, matrix += k*b, to += k*b) {
    for (j = 0; j < k; j++) {
      for (i = 0; i < b; i++) to[j*b+i] = (dm_ids[j] < k) ? matrix[dm_ids[j]*b+i] : 0;
    }
    from = rows;
    for (i = 0; i < k*b; i++) {
      if (!erased[i/b]) continue;
      x = matrix[i];
      if (x == 1) for (j = 0; j < k*b; j++) to[j] ^= from[j];
      if (x > 1 || x < 0) for (j = 0; j < k*b; j++) to[j] ^= galois_single_multiply(x, from[j], w);
      from += k*b;
    }
  }
}

/* What jerasure_matrix_decode() and jerasure_bitmatrix_decode() have to compute.  Up to
   three steps, each a product of rows of a matrix with a list of k regions. */
typedef struct {
  int rows;                  /* 0 = nothing to do */
  int *matrix;
  char **src, **dest;
} step_t;

typedef struct {
  step_t lost;               /* devices from the survivors, with the decoding matrix */
  step_t last;               /* the last data device from the others and coding device 0 */
  step_t coding;             /* coding devices from the data devices */
  int *ints, few_ints[256];
  char **ptrs, *few_ptrs[80];    /* memory of the above; pointers that are not used are NULL */
} decoding_t;

static void free_decoding(decoding_t *d)
{
  TFREE(d->few_ints, d->ints);
  TFREE(d->few_ptrs, d->ptrs);
}

/* b = 1 for a matrix, w for a bitmatrix: rows per device.  Returns 0 or -1. */
static int plan_decoding(decoding_t *d, int k, int m, int w, int b, int *matrix, int row_k_ones, int *erasures,
                         char **data_ptrs, char **coding_ptrs)
{
  int i, j, r, lost, last, unwanted, coding, parity, from_matrix, row;
  int *erased, *dm_ids, *rows;
  char **data;

  d->lost.rows = d->last.rows = d->coding.rows = 0;
  erased = jerasure_erasures_to_erased(k, m, erasures);
  if (erased == NULL) return -1;

  /* Find the devices that failed.  A NULL pointer says that the caller does not want the
     device back. */

  lost = unwanted = coding = 0;
  last = k;
  for (i = 0; i < k; i++) {
    if (erased[i]) {
      lost++;
      last = i;
      if (data_ptrs[i] == NULL) unwanted++;
    }
  }
  for (i = 0; i < m; i++) if (erased[k+i] && coding_ptrs[i] != NULL) coding++;

  /* If row_k_ones is true and coding device 0 is intact, the last data device can do without
     the decoding matrix, once the other data devices are there. */

  parity = (row_k_ones && !erased[k] && lost > 0 && unwanted == 0);
  from_matrix = lost - parity;
  if (lost == unwanted && coding == 0) from_matrix = 0;

  row = k*b*b;               /* ints per device in a matrix */
  r = (from_matrix > 0 && b > 1) ? k : lost;
  d->ints = TALLOC(d->few_ints, int, (r+coding)*row + k + 1);
  d->ptrs = TALLOC(d->few_ptrs, char *, 4*k + m);
  if (d->ints == NULL || d->ptrs == NULL) goto failed;
  memset(d->ptrs, 0, sizeof(char *)*(4*k + m));
  rows = d->ints;
  dm_ids = d->ints + (r+coding)*row;
  data = d->ptrs;
  memcpy(data, data_ptrs, sizeof(char *)*k);

  /* Coding devices are products of all data devices */

  d->coding.matrix = rows + r*row;
  d->coding.src = data;
  d->coding.dest = data+3*k+lost;
  for (i = 0; i < m; i++) {
    if (erased[k+i] && coding_ptrs[i] != NULL) {
      memcpy(d->coding.matrix + d->coding.rows*row, matrix + i*row, sizeof(int)*row);
      d->coding.dest[d->coding.rows++] = coding_ptrs[i];
    }
  }

  if (from_matrix > 0) {
    if (b == 1) {
      if (decoding_rows(k, w, matrix, erased, rows, dm_ids) < 0) goto failed;
    } else {
      if (jerasure_make_decoding_bitmatrix(k, m, w, matrix, erased, rows, dm_ids) < 0) goto failed;
      for (i = r = 0; i < k; i++) if (erased[i]) memmove(rows + row*r++, rows + row*i, sizeof(int)*row);
    }
    d->lost.matrix = rows;
    d->lost.src = data+k;
    d->lost.dest = data+3*k;
    for (j = 0; j < k; j++) d->lost.src[j] = (dm_ids[j] < k) ? data[dm_ids[j]] : coding_ptrs[dm_ids[j]-k];

    /* or, if some of the data devices will not be there, of the survivors */

    if (unwanted > 0) {
      for (i = r = 0; i < m; i++) {
        if (erased[k+i] && coding_ptrs[i] != NULL)
          coding_rows(k, w, b, matrix + i*row, erased, dm_ids, rows, d->coding.matrix + row*r++);
      }
    }

    for (i = r = 0; i < k; i++) {
      if (!erased[i]) continue;
      if (data[i] != NULL && !(parity && i == last)) {
        if (d->lost.rows != r) memmove(rows + d->lost.rows*row, rows + r*row, sizeof(int)*row);
        d->lost.dest[d->lost.rows++] = data[i];
      }
      r++;
    }
    if (unwanted > 0) {
      memmove(rows + d->lost.rows*row, d->coding.matrix, sizeof(int)*coding*row);
      memmove(d->lost.dest + d->lost.rows, d->coding.dest, sizeof(char *)*coding);
      d->lost.rows += coding;
      d->coding.rows = 0;
    }
  }

  if (parity) {
    d->last.rows = 1;
    d->last.matrix = matrix;
    d->last.src = data+2*k;
    d->last.dest = data+last;
    for (i = 0; i < k; i++) {
      j = (i < last) ? i : i+1;
      d->last.src[i] = (j < k) ? data[j] : coding_ptrs[0];
    }
  }
  free(erased);
  return 0;

failed:
  free_decoding(d);
  free(erased);
  return -1;
}

int jerasure_matrix_decode(int k, int m, int w, int *matrix, int row_k_ones, int *erasures,
                          char **data_ptrs, char **coding_ptrs, int size)
{
  decoding_t d;
  int i, n, done, piece;

  if (w != 8 && w != 16 && w != 32) return -1;

  if (plan_decoding(&d, k, m, w, 1, matrix, row_k_ones, erasures, data_ptrs, coding_ptrs) < 0) return -1;

  /* A later step reads what an earlier one wrote.  In pieces, that is still in the cache.
     Not without one-pass kernels, which would have to set up their tables for every region
     and piece.  Those of larger words take longer to set up. */

  piece = size;
  if ((d.lost.rows > 0) + (d.last.rows > 0) + (d.coding.rows > 0) > 1 &&
      galois_multiply_regions(0, 0, w, NULL, NULL, NULL, 0)) piece = (w == 8) ? 4096 : 16384;

  for (done = 0; done < size; done += n) {
    n = (size-done < piece) ? size-done : piece;
    if (d.lost.rows > 0) matrix_products(k, d.lost.rows, w, d.lost.matrix, d.lost.src, d.lost.dest, n);
    if (d.last.rows > 0) matrix_products(k, 1, w, d.last.matrix, d.last.src, d.last.dest, n);
    if (d.coding.rows > 0) matrix_products(k, d.coding.rows, w, d.coding.matrix, d.coding.src, d.coding.dest, n);
    if (done+n < size) for (i = 0; i < 4*k+m; i++) if (d.ptrs[i] != NULL) d.ptrs[i] += n;
  }

  free_decoding(&d);
  return 0;
}


int *jerasure_matrix_to_bitmatrix(int k, int m, int w, int *matrix) 
{
  int *bitmatrix;
  int rowelts, rowindex, colindex, elt, i, j, l, x;

  if (matrix == NULL) { return NULL; }

  bitmatrix = talloc(int, k*m*w*w);
  if (!bitmatrix) return NULL;

  rowelts = k * w;
  rowindex = 0;

  for (i = 0; i < m; i++) {
    colindex = rowindex;
    for (j = 0; j < k; j++) {
      elt = matrix[i*k+j];
      for (x = 0; x < w; x++) {
        for (l = 0; l < w; l++) {
          bitmatrix[colindex+x+l*rowelts] = ((elt & (1 << l)) ? 1 : 0);
        }
        elt = galois_single_multiply(elt, 2, w);
      }
      colindex += w;
    }
    rowindex += rowelts * w;
  }
  return bitmatrix;
}

void jerasure_matrix_encode(int k, int m, int w, int *matrix,
                          char **data_ptrs, char **coding_ptrs, int size)
{
  if (w != 8 && w != 16 && w != 32) {
    fprintf(stderr, "ERROR: jerasure_matrix_encode() and w is not 8, 16 or 32\n");
    assert(0);
  }

  matrix_products(k, m, w, matrix, data_ptrs, coding_ptrs, size);
}

/* The regions of k devices by their id's, see jerasure_matrix_dotprod() */
static char **source_regions(int k, int *src_ids, char **data_ptrs, char **coding_ptrs, char **src)
{
  int i;

  if (src_ids == NULL) return data_ptrs;
  for (i = 0; i < k; i++) {
    src[i] = (src_ids[i] < k) ? data_ptrs[src_ids[i]] : coding_ptrs[src_ids[i]-k];
  }
  return src;
}

/* The w packets of dest[i] in every w*packetsize bytes = the rows i*w to i*w+w-1 of the
   bitmatrix times the k*w packets of the regions src.  A row of zeros leaves its packet as
   it is. */
static void bitmatrix_products(int k, int m, int w, int *bitmatrix, char **src, char **dest, int size, int packetsize)
{
  int i, j, x, y, n, ones, copies, sindex, groups, done, *row, *sources;
  char *dptr, *pptr, **regions, **next;

  if (size%(w*packetsize) != 0) {
    fprintf(stderr, "jerasure_bitmatrix_dotprod - size%c(w*packetsize)) must = 0\n", '%');
    assert(0);
  }

  ones = copies = 0;
  for (i = 0; i < m*w; i++) {
    n = 0;
    for (j = 0; j < k*w; j++) n += (bitmatrix[i*k*w+j] != 0);
    ones += n;
    if (n > 0) copies++;
  }
  count_bytes((uint64_t) (ones-copies)*(size/w), 0, (uint64_t) copies*(size/w));

  /* Every packet in one pass over its sources, unless that is just a few bytes */

  done = 0;
  if ((packetsize >= 16 || size > packetsize*w) && !shared_regions(k, m, src, dest) &&
      galois_xor_regions(0, NULL, NULL, 0, 0, 0)) {
    sources = talloc(int, copies+1);
    regions = talloc(char *, ones+copies+1);
    if (sources != NULL && regions != NULL) {
      next = regions;
      groups = 0;
      for (i = 0; i < m*w; i++) {
        row = bitmatrix+i*k*w;
        n = 0;
        for (j = 0; j < k*w; j++) {
          if (row[j]) {
            if (n == 0) *next++ = dest[i/w] + (i%w)*packetsize;
            *next++ = src[j/w] + (j%w)*packetsize;
            n++;
          }
        }
        if (n > 0) sources[groups++] = n;
      }
      done = galois_xor_regions(groups, sources, regions, packetsize, packetsize*w, size);
    }
    free(sources);
    free(regions);
  }
  if (done) return;

  for (i = 0; i < m; i++) {
    for (sindex = 0; sindex < size; sindex += (packetsize*w)) {
      row = bitmatrix+i*k*w*w;
      for (j = 0; j < w; j++) {
        n = 0;
        pptr = dest[i] + sindex + j*packetsize;
        for (x = 0; x < k; x++) {
          for (y = 0; y < w; y++) {
            if (*row++) {
              dptr = src[x] + sindex + y*packetsize;
              if (n == 0) {
                memcpy(pptr, dptr, packetsize);
              } else {
                galois_region_xor(dptr, pptr, packetsize);
              }
              n = 1;
            }
          }
        }
      }
    }
  }
}

void jerasure_bitmatrix_dotprod(int k, int w, int *bitmatrix_row,
                             int *src_ids, int dest_id,
                             char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  char *dest, *few[LIST], **src;

  src = (k <= LIST) ? few : talloc(char *, k);
  if (src == NULL) {
    fprintf(stderr, "jerasure_bitmatrix_dotprod - out of memory\n");
    assert(0);
  }
  dest = (dest_id < k) ? data_ptrs[dest_id] : coding_ptrs[dest_id-k];
  bitmatrix_products(k, 1, w, bitmatrix_row, source_regions(k, src_ids, data_ptrs, coding_ptrs, src), &dest,
                     size, packetsize);
  if (src != few) free(src);
}

void jerasure_do_parity(int k, char **data_ptrs, char *parity_ptr, int size) 
{
  char *list[2+LIST];
  int i, n;

  for (i = 0; i < k; i += n) {
    n = (k-i < LIST) ? k-i : LIST;
    memcpy(list+2, data_ptrs+i, sizeof(char *)*n);
    xor_regions(n, list, parity_ptr, size, i > 0);
  }
  count_bytes((uint64_t) (k-1)*size, 0, size);
}

int jerasure_invert_matrix(int *mat, int *inv, int rows, int w)
{
  int cols, i, j, k, x, rs2;
  int row_start, tmp, inverse;
 
  cols = rows;

  k = 0;
  for (i = 0; i < rows; i++) {
    for (j = 0; j < cols; j++) {
      inv[k] = (i == j) ? 1 : 0;
      k++;
    }
  }

  /* First -- convert into upper triangular  */
  for (i = 0; i < cols; i++) {
    row_start = cols*i;

    /* Swap rows if we ave a zero i,i element.  If we can't swap, then the 
       matrix was not invertible  */

    if (mat[row_start+i] == 0) { 
      for (j = i+1; j < rows && mat[cols*j+i] == 0; j++) ;
      if (j == rows) return -1;
      rs2 = j*cols;
      for (k = 0; k < cols; k++) {
        tmp = mat[row_start+k];
        mat[row_start+k] = mat[rs2+k];
        mat[rs2+k] = tmp;
        tmp = inv[row_start+k];
        inv[row_start+k] = inv[rs2+k];
        inv[rs2+k] = tmp;
      }
    }
 
    /* Multiply the row by 1/element i,i  */
    tmp = mat[row_start+i];
    if (tmp != 1) {
      inverse = galois_single_divide(1, tmp, w);
      for (j = 0; j < cols; j++) { 
        mat[row_start+j] = galois_single_multiply(mat[row_start+j], inverse, w);
        inv[row_start+j] = galois_single_multiply(inv[row_start+j], inverse, w);
      }
    }

    /* Now for each j>i, add A_ji*Ai to Aj  */
    k = row_start+i;
    for (j = i+1; j != cols; j++) {
      k += cols;
      if (mat[k] != 0) {
        if (mat[k] == 1) {
          rs2 = cols*j;
          for (x = 0; x < cols; x++) {
            mat[rs2+x] ^= mat[row_start+x];
            inv[rs2+x] ^= inv[row_start+x];
          }
        } else {
          tmp = mat[k];
          rs2 = cols*j;
          for (x = 0; x < cols; x++) {
            mat[rs2+x] ^= galois_single_multiply(tmp, mat[row_start+x], w);
            inv[rs2+x] ^= galois_single_multiply(tmp, inv[row_start+x], w);
          }
        }
      }
    }
  }

  /* Now the matrix is upper triangular.  Start at the top and multiply down  */

  for (i = rows-1; i >= 0; i--) {
    row_start = i*cols;
    for (j = 0; j < i; j++) {
      rs2 = j*cols;
      if (mat[rs2+i] != 0) {
        tmp = mat[rs2+i];
        mat[rs2+i] = 0; 
        for (k = 0; k < cols; k++) {
          inv[rs2+k] ^= galois_single_multiply(tmp, inv[row_start+k], w);
        }
      }
    }
  }
  return 0;
}

int jerasure_invertible_matrix(int *mat, int rows, int w)
{
  int cols, i, j, k, x, rs2;
  int row_start, tmp, inverse;
 
  cols = rows;

  /* First -- convert into upper triangular  */
  for (i = 0; i < cols; i++) {
    row_start = cols*i;

    /* Swap rows if we ave a zero i,i element.  If we can't swap, then the 
       matrix was not invertible  */

    if (mat[row_start+i] == 0) { 
      for (j = i+1; j < rows && mat[cols*j+i] == 0; j++) ;
      if (j == rows) return 0;
      rs2 = j*cols;
      for (k = 0; k < cols; k++) {
        tmp = mat[row_start+k];
        mat[row_start+k] = mat[rs2+k];
        mat[rs2+k] = tmp;
      }
    }
 
    /* Multiply the row by 1/element i,i  */
    tmp = mat[row_start+i];
    if (tmp != 1) {
      inverse = galois_single_divide(1, tmp, w);
      for (j = 0; j < cols; j++) { 
        mat[row_start+j] = galois_single_multiply(mat[row_start+j], inverse, w);
      }
    }

    /* Now for each j>i, add A_ji*Ai to Aj  */
    k = row_start+i;
    for (j = i+1; j != cols; j++) {
      k += cols;
      if (mat[k] != 0) {
        if (mat[k] == 1) {
          rs2 = cols*j;
          for (x = 0; x < cols; x++) {
            mat[rs2+x] ^= mat[row_start+x];
          }
        } else {
          tmp = mat[k];
          rs2 = cols*j;
          for (x = 0; x < cols; x++) {
            mat[rs2+x] ^= galois_single_multiply(tmp, mat[row_start+x], w);
          }
        }
      }
    }
  }
  return 1;
}

/* Converts a list-style version of the erasures into an array of k+m elements
   where the element = 1 if the index has been erased, and zero otherwise */

int *jerasure_erasures_to_erased(int k, int m, int *erasures)
{
  int td;
  int t_non_erased;
  int *erased;
  int i;

  td = k+m;
  erased = talloc(int, td);
  if (erased == NULL) return NULL;
  t_non_erased = td;

  for (i = 0; i < td; i++) erased[i] = 0;

  for (i = 0; erasures[i] != -1; i++) {
    if (erased[erasures[i]] == 0) {
      erased[erasures[i]] = 1;
      t_non_erased--;
      if (t_non_erased < k) {
        free(erased);
        return NULL;
      }
    }
  }
  return erased;
}
  
void jerasure_free_schedule(int **schedule)
{
  int i;

  for (i = 0; schedule[i][0] >= 0; i++) free(schedule[i]);
  free(schedule[i]);
  free(schedule);
}

void jerasure_free_schedule_cache(int k, int m, int ***cache)
{
  int e1, e2;

  if (m != 2) {
    fprintf(stderr, "jerasure_free_schedule_cache(): m must equal 2\n");
    assert(0);
  }

  for (e1 = 0; e1 < k+m; e1++) {
    for (e2 = 0; e2 < e1; e2++) {
      jerasure_free_schedule(cache[e1*(k+m)+e2]);
    }
    jerasure_free_schedule(cache[e1*(k+m)+e1]);
  }
  free(cache);
}

void jerasure_matrix_dotprod(int k, int w, int *matrix_row,
                          int *src_ids, int dest_id,
                          char **data_ptrs, char **coding_ptrs, int size)
{
  char *dest, *few[LIST], **src;

  if (w != 1 && w != 8 && w != 16 && w != 32) {
    fprintf(stderr, "ERROR: jerasure_matrix_dotprod() called and w is not 1, 8, 16 or 32\n");
    assert(0);
  }

  src = (k <= LIST) ? few : talloc(char *, k);
  if (src == NULL) {
    fprintf(stderr, "ERROR: jerasure_matrix_dotprod() is out of memory\n");
    assert(0);
  }
  dest = (dest_id < k) ? data_ptrs[dest_id] : coding_ptrs[dest_id-k];
  matrix_products(k, 1, w, matrix_row, source_regions(k, src_ids, data_ptrs, coding_ptrs, src), &dest, size);
  if (src != few) free(src);
}


int jerasure_bitmatrix_decode(int k, int m, int w, int *bitmatrix, int row_k_ones, int *erasures,
                            char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  decoding_t d;

  if (plan_decoding(&d, k, m, w, w, bitmatrix, row_k_ones == 1, erasures, data_ptrs, coding_ptrs) < 0) return -1;

  if (d.lost.rows > 0) bitmatrix_products(k, d.lost.rows, w, d.lost.matrix, d.lost.src, d.lost.dest, size, packetsize);
  if (d.last.rows > 0) bitmatrix_products(k, 1, w, d.last.matrix, d.last.src, d.last.dest, size, packetsize);
  if (d.coding.rows > 0) bitmatrix_products(k, d.coding.rows, w, d.coding.matrix, d.coding.src, d.coding.dest, size, packetsize);

  free_decoding(&d);
  return 0;
}

static char **set_up_ptrs_for_scheduled_decoding(int k, int m, int *erasures, char **data_ptrs, char **coding_ptrs)
{
  int ddf, cdf;
  int *erased;
  char **ptrs;
  int i, j, x;

  ddf = 0;
  cdf = 0;
  for (i = 0; erasures[i] != -1; i++) {
    if (erasures[i] < k) ddf++; else cdf++;
  }
  
  erased = jerasure_erasures_to_erased(k, m, erasures);
  if (erased == NULL) return NULL;

  /* Set up ptrs.  It will be as follows:

       - If data drive i has not failed, then ptrs[i] = data_ptrs[i].
       - If data drive i has failed, then ptrs[i] = coding_ptrs[j], where j is the 
            lowest unused non-failed coding drive.
       - Elements k to k+ddf-1 are data_ptrs[] of the failed data drives.
       - Elements k+ddf to k+ddf+cdf-1 are coding_ptrs[] of the failed data drives.

       The array row_ids contains the ids of ptrs.
       The array ind_to_row_ids contains the row_id of drive i.
  
       However, we're going to set row_ids and ind_to_row in a different procedure.
   */
         
  ptrs = talloc(char *, k+m);
  if (!ptrs) {
    free(erased);
    return NULL;
  }

  j = k;
  x = k;
  for (i = 0; i < k; i++) {
    if (erased[i] == 0) {
      ptrs[i] = data_ptrs[i];
    } else {
      while (erased[j]) j++;
      ptrs[i] = coding_ptrs[j-k];
      j++;
      ptrs[x] = data_ptrs[i];
      x++;
    }
  }
  for (i = k; i < k+m; i++) {
    if (erased[i]) {
      ptrs[x] = coding_ptrs[i-k];
      x++;
    }
  }
  free(erased);
  return ptrs;
}

static int set_up_ids_for_scheduled_decoding(int k, int m, int *erasures, int *row_ids, int *ind_to_row)
{
  int ddf, cdf;
  int *erased;
  int i, j, x;

  ddf = 0;
  cdf = 0;
  for (i = 0; erasures[i] != -1; i++) {
    if (erasures[i] < k) ddf++; else cdf++;
  }
  
  erased = jerasure_erasures_to_erased(k, m, erasures);
  if (erased == NULL) return -1;

  /* See set_up_ptrs_for_scheduled_decoding for how these are set */

  j = k;
  x = k;
  for (i = 0; i < k; i++) {
    if (erased[i] == 0) {
      row_ids[i] = i;
      ind_to_row[i] = i;
    } else {
      while (erased[j]) j++;
      row_ids[i] = j;
      ind_to_row[j] = i;
      j++;
      row_ids[x] = i;
      ind_to_row[i] = x;
      x++;
    }
  }
  for (i = k; i < k+m; i++) {
    if (erased[i]) {
      row_ids[x] = i;
      ind_to_row[i] = x;
      x++;
    }
  }
  free(erased);
  return 0;
}

static int **jerasure_generate_decoding_schedule(int k, int m, int w, int *bitmatrix, int *erasures, int smart)
{
  int i, j, x, drive, y, index, z;
  int *decoding_matrix, *inverse, *real_decoding_matrix;
  int *ptr;
  int *row_ids;
  int *ind_to_row;
  int ddf, cdf;
  int **schedule;
  int *b1, *b2;
 
 /* First, figure out the number of data drives that have failed, and the
    number of coding drives that have failed: ddf and cdf */

  ddf = 0;
  cdf = 0;
  for (i = 0; erasures[i] != -1; i++) {
    if (erasures[i] < k) ddf++; else cdf++;
  }
  
  row_ids = talloc(int, k+m);
  if (!row_ids) return NULL;
  ind_to_row = talloc(int, k+m);
  if (!ind_to_row) {
    free(row_ids);
    return NULL;
  }

  if (set_up_ids_for_scheduled_decoding(k, m, erasures, row_ids, ind_to_row) < 0) {
    free(row_ids);
    free(ind_to_row);
    return NULL;
  }

  /* Now, we're going to create one decoding matrix which is going to 
     decode everything with one call.  The hope is that the scheduler
     will do a good job.    This matrix has w*e rows, where e is the
     number of erasures (ddf+cdf) */

  real_decoding_matrix = talloc(int, k*w*(cdf+ddf)*w);
  if (!real_decoding_matrix) {
    free(row_ids);
    free(ind_to_row);
    return NULL;
  }

  /* First, if any data drives have failed, then initialize the first
     ddf*w rows of the decoding matrix from the standard decoding
     matrix inversion */

  if (ddf > 0) {
    
    decoding_matrix = talloc(int, k*k*w*w);
    if (!decoding_matrix) {
      free(row_ids);
      free(ind_to_row);
      return NULL;
    }
    ptr = decoding_matrix;
    for (i = 0; i < k; i++) {
      if (row_ids[i] == i) {
        bzero(ptr, k*w*w*sizeof(int));
        for (x = 0; x < w; x++) {
          ptr[x+i*w+x*k*w] = 1;
        } 
      } else {
        memcpy(ptr, bitmatrix+k*w*w*(row_ids[i]-k), k*w*w*sizeof(int));
      }
      ptr += (k*w*w);
    }
    inverse = talloc(int, k*k*w*w);
    if (!inverse) {
      free(row_ids);
      free(ind_to_row);
      free(decoding_matrix);
      return NULL;
    }
    jerasure_invert_bitmatrix(decoding_matrix, inverse, k*w);

/*    printf("\nMatrix to invert\n");
    jerasure_print_bitmatrix(decoding_matrix, k*w, k*w, w);
    printf("\n");
    printf("\nInverse\n");
    jerasure_print_bitmatrix(inverse, k*w, k*w, w);
    printf("\n"); */

    free(decoding_matrix);
    ptr = real_decoding_matrix;
    for (i = 0; i < ddf; i++) {
      memcpy(ptr, inverse+k*w*w*row_ids[k+i], sizeof(int)*k*w*w);
      ptr += (k*w*w);
    }
    free(inverse);
  } 

  /* Next, here comes the hard part.  For each coding node that needs
     to be decoded, you start by putting its rows of the distribution
     matrix into the decoding matrix.  If there were no failed data
     nodes, then you're done.  However, if there have been failed
     data nodes, then you need to modify the columns that correspond
     to the data nodes.  You do that by first zeroing them.  Then
     whereever there is a one in the distribution matrix, you XOR
     in the corresponding row from the failed data node's entry in
     the decoding matrix.  The whole process kind of makes my head
     spin, but it works.
   */

  for (x = 0; x < cdf; x++) {
    drive = row_ids[x+ddf+k]-k;
    ptr = real_decoding_matrix + k*w*w*(ddf+x);
    memcpy(ptr, bitmatrix+drive*k*w*w, sizeof(int)*k*w*w);

    for (i = 0; i < k; i++) {
      if (row_ids[i] != i) {
        for (j = 0; j < w; j++) {
          bzero(ptr+j*k*w+i*w, sizeof(int)*w);
        }
      }  
    }

    /* There's the yucky part */

    index = drive*k*w*w;
    for (i = 0; i < k; i++) {
      if (row_ids[i] != i) {
        b1 = real_decoding_matrix+(ind_to_row[i]-k)*k*w*w;
        for (j = 0; j < w; j++) {
          b2 = ptr + j*k*w;
          for (y = 0; y < w; y++) {
            if (bitmatrix[index+j*k*w+i*w+y]) {
              for (z = 0; z < k*w; z++) {
                b2[z] = b2[z] ^ b1[z+y*k*w];
              }
            }
          }
        }
      }  
    }
  }

/*
  printf("\n\nReal Decoding Matrix\n\n");
  jerasure_print_bitmatrix(real_decoding_matrix, (ddf+cdf)*w, k*w, w);
  printf("\n"); */
  if (smart) {
    schedule = jerasure_smart_bitmatrix_to_schedule(k, ddf+cdf, w, real_decoding_matrix);
  } else {
    schedule = jerasure_dumb_bitmatrix_to_schedule(k, ddf+cdf, w, real_decoding_matrix);
  }
  free(row_ids);
  free(ind_to_row);
  free(real_decoding_matrix);
  return schedule;
}

/* Executes a schedule on packetsize bytes per packet, in every stride bytes up to total.
   The packet numbers of the operations count from ptrs. */
static void run_schedule(char **ptrs, int **operations, int packetsize, int stride, int total)
{
  int op, n, copies, groups, done, sindex, d, p, *o, *sources;
  char *sptr, *dptr, **regions, **next;

  copies = 0;
  for (n = 0; operations[n][0] >= 0; n++) if (!operations[n][4]) copies++;
  if (stride > 0) {
    done = (total+stride-1)/stride;
    count_bytes((uint64_t) (n-copies)*packetsize*done, 0, (uint64_t) copies*packetsize*done);
  }

  /* Consecutive operations on the same packet are one XOR of several sources, unless one of
     these is the packet itself.  Not worth it for a few bytes. */

  done = 0;
  if ((packetsize >= 16 || total > stride) && galois_xor_regions(0, NULL, NULL, 0, 0, 0)) {
    sources = talloc(int, n+1);
    regions = talloc(char *, 3*n+1);
    if (sources != NULL && regions != NULL) {
      next = regions;
      groups = 0;
      for (op = 0; op < n; groups++) {
        d = operations[op][2];
        p = operations[op][3];
        dptr = ptrs[d] + p*packetsize;
        *next++ = dptr;
        sources[groups] = 0;
        if (operations[op][4]) {
          *next++ = dptr;
          sources[groups]++;
        }
        do {
          o = operations[op++];
          *next++ = ptrs[o[0]] + o[1]*packetsize;
          sources[groups]++;
        } while (op < n && operations[op][4] && operations[op][2] == d && operations[op][3] == p &&
                 ptrs[operations[op][0]] + operations[op][1]*packetsize != dptr);
      }
      done = galois_xor_regions(groups, sources, regions, packetsize, stride, total);
    }
    free(sources);
    free(regions);
  }
  if (done) return;

  for (sindex = 0; sindex < total; sindex += stride) {
    for (op = 0; op < n; op++) {
      sptr = ptrs[operations[op][0]] + operations[op][1]*packetsize + sindex;
      dptr = ptrs[operations[op][2]] + operations[op][3]*packetsize + sindex;
      if (operations[op][4]) {
        galois_region_xor(sptr, dptr, packetsize);
      } else {
        memcpy(dptr, sptr, packetsize);
      }
    }
  }
}

int jerasure_schedule_decode_lazy(int k, int m, int w, int *bitmatrix, int *erasures,
                            char **data_ptrs, char **coding_ptrs, int size, int packetsize, 
                            int smart)
{
  char **ptrs;
  int **schedule;
 
  ptrs = set_up_ptrs_for_scheduled_decoding(k, m, erasures, data_ptrs, coding_ptrs);
  if (ptrs == NULL) return -1;

  schedule = jerasure_generate_decoding_schedule(k, m, w, bitmatrix, erasures, smart);
  if (schedule == NULL) {
    free(ptrs);
    return -1;
  }

  run_schedule(ptrs, schedule, packetsize, packetsize*w, size);

  jerasure_free_schedule(schedule);
  free(ptrs);

  return 0;
}

int jerasure_schedule_decode_cache(int k, int m, int w, int ***scache, int *erasures,
                            char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  char **ptrs;
  int **schedule;
  int index;
 
  if (erasures[1] == -1) {
    index = erasures[0]*(k+m) + erasures[0];
  } else if (erasures[2] == -1) {
    index = erasures[0]*(k+m) + erasures[1];
  } else {
    return -1;
  }

  schedule = scache[index];

  ptrs = set_up_ptrs_for_scheduled_decoding(k, m, erasures, data_ptrs, coding_ptrs);
  if (ptrs == NULL) return -1;

  run_schedule(ptrs, schedule, packetsize, packetsize*w, size);

  free(ptrs);

  return 0;
}

/* This only works when m = 2 */

int ***jerasure_generate_schedule_cache(int k, int m, int w, int *bitmatrix, int smart)
{
  int ***scache;
  int erasures[3];
  int e1, e2;
 
  /* Ok -- this is yucky, but it's how I'm doing it.  You will make an index out
     of erasures, which will be  e1*(k+m)+(e2).  If there is no e2, then e2 = e1.
     Isn't that clever and confusing.  Sorry.

     We're not going to worry about ordering -- in other words, the schedule for
     e1,e2 will be the same as e2,e1.  They will have the same pointer -- the 
     schedule will not be duplicated. */

  if (m != 2) return NULL;

  scache = talloc(int **, (k+m)*(k+m+1));
  if (scache == NULL) return NULL;
  
  for (e1 = 0; e1 < k+m; e1++) {
    erasures[0] = e1;
    for (e2 = 0; e2 < e1; e2++) {
      erasures[1] = e2;
      erasures[2] = -1;
      scache[e1*(k+m)+e2] = jerasure_generate_decoding_schedule(k, m, w, bitmatrix, erasures, smart);
      scache[e2*(k+m)+e1] = scache[e1*(k+m)+e2];
    }
    erasures[1] = -1;
    scache[e1*(k+m)+e1] = jerasure_generate_decoding_schedule(k, m, w, bitmatrix, erasures, smart);
  }
  return scache;

}

int jerasure_invert_bitmatrix(int *mat, int *inv, int rows)
{
  int cols, i, j, k;
  int tmp;
 
  cols = rows;

  k = 0;
  for (i = 0; i < rows; i++) {
    for (j = 0; j < cols; j++) {
      inv[k] = (i == j) ? 1 : 0;
      k++;
    }
  }

  /* First -- convert into upper triangular */

  for (i = 0; i < cols; i++) {

    /* Swap rows if we have a zero i,i element.  If we can't swap, then the 
       matrix was not invertible */

    if ((mat[i*cols+i]) == 0) { 
      for (j = i+1; j < rows && (mat[j*cols+i]) == 0; j++) ;
      if (j == rows) return -1;
      for (k = 0; k < cols; k++) {
        tmp = mat[i*cols+k]; mat[i*cols+k] = mat[j*cols+k]; mat[j*cols+k] = tmp;
        tmp = inv[i*cols+k]; inv[i*cols+k] = inv[j*cols+k]; inv[j*cols+k] = tmp;
      }
    }
 
    /* Now for each j>i, add A_ji*Ai to Aj */
    for (j = i+1; j != rows; j++) {
      if (mat[j*cols+i] != 0) {
        galois_region_xor((char *) (mat+i*cols), (char *) (mat+j*cols), sizeof(int)*cols);
        galois_region_xor((char *) (inv+i*cols), (char *) (inv+j*cols), sizeof(int)*cols);
      }
    }
  }

  /* Now the matrix is upper triangular.  Start at the top and multiply down */

  for (i = rows-1; i >= 0; i--) {
    for (j = 0; j < i; j++) {
      if (mat[j*cols+i]) {
        galois_region_xor((char *) (mat+i*cols), (char *) (mat+j*cols), sizeof(int)*cols);
        galois_region_xor((char *) (inv+i*cols), (char *) (inv+j*cols), sizeof(int)*cols);
      }
    }
  } 
  return 0;
}

int jerasure_invertible_bitmatrix(int *mat, int rows)
{
  int cols, i, j, k;
  int tmp;
 
  cols = rows;

  /* First -- convert into upper triangular */

  for (i = 0; i < cols; i++) {

    /* Swap rows if we have a zero i,i element.  If we can't swap, then the 
       matrix was not invertible */

    if ((mat[i*cols+i]) == 0) { 
      for (j = i+1; j < rows && (mat[j*cols+i]) == 0; j++) ;
      if (j == rows) return 0;
      for (k = 0; k < cols; k++) {
        tmp = mat[i*cols+k]; mat[i*cols+k] = mat[j*cols+k]; mat[j*cols+k] = tmp;
      }
    }
 
    /* Now for each j>i, add A_ji*Ai to Aj */
    for (j = i+1; j != rows; j++) {
      if (mat[j*cols+i] != 0) {
        galois_region_xor((char *) (mat+i*cols), (char *) (mat+j*cols), sizeof(int)*cols);
      }
    }
  }
  return 1;
}

  
int *jerasure_matrix_multiply(int *m1, int *m2, int r1, int c1, int r2, int c2, int w)
{
  int *product, i, j, k;

  product = (int *) malloc(sizeof(int)*r1*c2);
  for (i = 0; i < r1*c2; i++) product[i] = 0;

  for (i = 0; i < r1; i++) {
    for (j = 0; j < c2; j++) {
      for (k = 0; k < r2; k++) {
        product[i*c2+j] ^= galois_single_multiply(m1[i*c1+k], m2[k*c2+j], w);
      }
    }
  }
  return product;
}

void jerasure_get_stats(double *fill_in)
{
  fill_in[0] = TAKE(jerasure_total_xor_bytes);
  fill_in[1] = TAKE(jerasure_total_gf_bytes);
  fill_in[2] = TAKE(jerasure_total_memcpy_bytes);
}

void jerasure_do_scheduled_operations(char **ptrs, int **operations, int packetsize)
{
  run_schedule(ptrs, operations, packetsize, packetsize, packetsize);
}

void jerasure_schedule_encode(int k, int m, int w, int **schedule,
                                   char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  char **ptr_copy;
  int i;

  ptr_copy = talloc(char *, (k+m));
  for (i = 0; i < k; i++) ptr_copy[i] = data_ptrs[i];
  for (i = 0; i < m; i++) ptr_copy[i+k] = coding_ptrs[i];
  run_schedule(ptr_copy, schedule, packetsize, packetsize*w, size);
  free(ptr_copy);
}
    
int **jerasure_dumb_bitmatrix_to_schedule(int k, int m, int w, int *bitmatrix)
{
  int **operations;
  int op;
  int index, optodo, i, j;

  operations = talloc(int *, k*m*w*w+1);
  if (!operations) return NULL;
  op = 0;
  
  index = 0;
  for (i = 0; i < m*w; i++) {
    optodo = 0;
    for (j = 0; j < k*w; j++) {
      if (bitmatrix[index]) {
        operations[op] = talloc(int, 5);
	if (!operations[op]) {
	  // -ENOMEM
          goto error;
        }
        operations[op][4] = optodo;
        operations[op][0] = j/w;
        operations[op][1] = j%w;
        operations[op][2] = k+i/w;
        operations[op][3] = i%w;
        optodo = 1;
        op++;
        
      }
      index++;
    }
  }
  operations[op] = talloc(int, 5);
  if (!operations[op]) {
    // -ENOMEM
    goto error;
  }
  operations[op][0] = -1;
  return operations;

error:
  for (i = 0; i <= op; i++) {
    free(operations[op]);
  }
  free(operations);
  return NULL;
}

int **jerasure_smart_bitmatrix_to_schedule(int k, int m, int w, int *bitmatrix)
{
  int **operations;
  int op;
  int i, j;
  int *diff, *from, *b1, *flink, *blink;
  int *ptr, no, row;
  int optodo;
  int bestrow = 0, bestdiff, top;

/*   printf("Scheduling:\n\n");
  jerasure_print_bitmatrix(bitmatrix, m*w, k*w, w); */

  operations = talloc(int *, k*m*w*w+1);
  if (!operations) return NULL;
  op = 0;
  
  diff = talloc(int, m*w);
  if (!diff) {
    free(operations);
    return NULL;
  }
  from = talloc(int, m*w);
  if (!from) {
    free(operations);
    free(diff);
    return NULL;
  }
  flink = talloc(int, m*w);
  if (!flink) {
    free(operations);
    free(diff);
    free(from);
    return NULL;
  }
  blink = talloc(int, m*w);
  if (!blink) {
    free(operations);
    free(diff);
    free(from);
    free(flink);
    return NULL;
  }

  ptr = bitmatrix;

  bestdiff = k*w+1;
  top = 0;
  for (i = 0; i < m*w; i++) {
    no = 0;
    for (j = 0; j < k*w; j++) {
      no += *ptr;
      ptr++;
    }
    diff[i] = no;
    from[i] = -1;
    flink[i] = i+1;
    blink[i] = i-1;
    if (no < bestdiff) {
      bestdiff = no;
      bestrow = i;
    }
  }

  flink[m*w-1] = -1;
  
  while (top != -1) {
    row = bestrow;
    /* printf("Doing row %d - %d from %d\n", row, diff[row], from[row]);  */

    if (blink[row] == -1) {
      top = flink[row];
      if (top != -1) blink[top] = -1;
    } else {
      flink[blink[row]] = flink[row];
      if (flink[row] != -1) {
        blink[flink[row]] = blink[row];
      }
    }

    ptr = bitmatrix + row*k*w;
    if (from[row] == -1) {
      optodo = 0;
      for (j = 0; j < k*w; j++) {
        if (ptr[j]) {
          operations[op] = talloc(int, 5);
          if (!operations[op]) goto error;
          operations[op][4] = optodo;
          operations[op][0] = j/w;
          operations[op][1] = j%w;
          operations[op][2] = k+row/w;
          operations[op][3] = row%w;
          optodo = 1;
          op++;
        }
      }
    } else {
      operations[op] = talloc(int, 5);
      if (!operations[op]) goto error;
      operations[op][4] = 0;
      operations[op][0] = k+from[row]/w;
      operations[op][1] = from[row]%w;
      operations[op][2] = k+row/w;
      operations[op][3] = row%w;
      op++;
      b1 = bitmatrix + from[row]*k*w;
      for (j = 0; j < k*w; j++) {
        if (ptr[j] ^ b1[j]) {
          operations[op] = talloc(int, 5);
          if (!operations[op]) goto error;
          operations[op][4] = 1;
          operations[op][0] = j/w;
          operations[op][1] = j%w;
          operations[op][2] = k+row/w;
          operations[op][3] = row%w;
          optodo = 1;
          op++;
        }
      }
    }
    bestdiff = k*w+1;
    for (i = top; i != -1; i = flink[i]) {
      no = 1;
      b1 = bitmatrix + i*k*w;
      for (j = 0; j < k*w; j++) no += (ptr[j] ^ b1[j]);
      if (no < diff[i]) {
        from[i] = row;
        diff[i] = no;
      }
      if (diff[i] < bestdiff) {
        bestdiff = diff[i];
        bestrow = i;
      }
    }
  }
  
  operations[op] = talloc(int, 5);
  if (!operations[op]) goto error;
  operations[op][0] = -1;
  free(from);
  free(diff);
  free(blink);
  free(flink);

  return operations;

error:
  for (i = 0; i <= op; i++) {
    free(operations[op]);
  }
  free(operations);
  free(from);
  free(diff);
  free(blink);
  free(flink);
  return NULL;
}

void jerasure_bitmatrix_encode(int k, int m, int w, int *bitmatrix,
                            char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  if (packetsize%sizeof(long) != 0) {
    fprintf(stderr, "jerasure_bitmatrix_encode - packetsize(%d) %c sizeof(long) != 0\n", packetsize, '%');
    assert(0);
  }
  if (size%(packetsize*w) != 0) {
    fprintf(stderr, "jerasure_bitmatrix_encode - size(%d) %c (packetsize(%d)*w(%d))) != 0\n", 
         size, '%', packetsize, w);
    assert(0);
  }

  bitmatrix_products(k, m, w, bitmatrix, data_ptrs, coding_ptrs, size, packetsize);
}

/*
 * Exported function for use by autoconf to perform quick 
 * spot-check.
 */
int jerasure_autoconf_test()
{
  int x = galois_single_multiply(1, 2, 8);
  if (x != 2) {
    return -1;
  }
  return 0;
}


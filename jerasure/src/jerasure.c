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

/* All threads share the counters.  An addition may get lost, as ever, but this is no data race. */
#if defined(__GCC_ATOMIC_LLONG_LOCK_FREE) && __GCC_ATOMIC_LLONG_LOCK_FREE == 2
#define ADD(counter, n) __atomic_store_n(&counter, __atomic_load_n(&counter, __ATOMIC_RELAXED) + (n), __ATOMIC_RELAXED)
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

/* dest[i] = sum over j of matrix[i*k+j] * src[j], for the m rows i.
   A row of zeros leaves its destination as it is, and a source is not read if its column is
   zeros. */
static void matrix_products(int k, int m, int w, int *matrix, char **src, char **dest, int size)
{
  int i, j, init, done, *row;
  uint64_t xors, products, copies;

  /* In one pass over the regions, if there are kernels for that.  Then only the counting is
     left, otherwise it goes region by region. */

  done = (w >= 8 && galois_multiply_regions(k, m, w, matrix, src, dest, size));

  xors = products = copies = 0;
  for (i = 0; i < m; i++) {
    row = matrix+(i*k);
    init = 0;

    /* First copy or xor any data that does not need to be multiplied by a factor */

    for (j = 0; j < k; j++) {
      if (row[j] == 1) {
        if (init == 0) {
          if (!done) memcpy(dest[i], src[j], size);
          copies++;
          init = 1;
        } else {
          if (!done) galois_region_xor(src[j], dest[i], size);
          xors++;
        }
      } else if (row[j] != 0) {
        products++;
      }
    }

    /* Now do the data that needs to be multiplied by a factor */

    for (j = 0; j < k && !done; j++) {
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
  count_bytes(xors*size, products*size, copies*size);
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

/* The rows of a matrix (b = 1) or a bitmatrix (b = w: w rows and columns per device) say how
   coding devices are made of the k data devices.  This makes rows that say how lost devices are
   made of k devices that are there.

   The first e devices of rows become the lost data devices, in the order of their id's.  Behind
   them the caller may have put the rows of more coding devices, to have the lost data devices
   replaced in them.  The columns of a lost data device become those of a coding device, the
   first intact one for the first lost one and so on.  ids[i] = the device of columns i.  If
   sorted, the coding devices are moved behind the data devices, as in the dm_ids of
   jerasure_make_decoding_matrix().

   C = x*D + rest is the same as D = 1/x*C + 1/x*rest.  So each lost column changes places with
   one of the rows, and that row is added to all others that need D.  This is Gauss-Jordan
   elimination, but only for the lost columns, and in place.

   Returns e, or -1 if the devices that are there do not determine the lost ones. */
static int replace_lost(int k, int w, int b, int *matrix, int *erased, int *rows, int more, int *ids, int sorted)
{
  int c, e, i, j, n, p, q, x, cols, swapped, *row, *to, *column, *from, *moved;
  int few[160];
  gf_t *gf;

  if (b == 1 && galois_init_default_field(w) != 0) return -1;
  gf = (b == 1) ? galois_get_field_ptr(w) : NULL;      /* the elements of a bitmatrix are 0 and 1, and its w can be anything */
  cols = k*b;
  e = 0;
  for (i = 0; i < k; i++) if (erased[i]) e++;
  column = TALLOC(few, int, 3*e*b);
  if (column == NULL) return -1;
  from = column+e*b;                      /* from[p] = what row p had been before rows were swapped */
  moved = from+e*b;

  j = n = p = 0;
  for (i = 0; i < k; i++) {
    if (!erased[i]) {
      ids[sorted ? n++ : i] = i;
      continue;
    }
    while (erased[k+j]) j++;
    memcpy(rows + p*cols, matrix + j*b*cols, sizeof(int)*b*cols);
    ids[sorted ? k-e+p/b : i] = k + j++;
    for (x = 0; x < b; x++, p++) {
      column[p] = i*b+x;
      from[p] = p;
    }
  }

  swapped = 0;
  for (p = 0; p < e*b; p++) {
    c = column[p];
    to = rows + p*cols;
    for (q = p; q < e*b && rows[q*cols+c] == 0; q++) ;
    if (q == e*b) {
      TFREE(few, column);
      return -1;
    }
    if (q != p) {
      swapped = 1;
      x = from[p]; from[p] = from[q]; from[q] = x;
      row = rows + q*cols;
      for (j = 0; j < cols; j++) { x = to[j]; to[j] = row[j]; row[j] = x; }
    }
    if (to[c] != 1) {
      x = gf->divide.w32(gf, 1, to[c]);
      to[c] = 1;
      for (j = 0; j < cols; j++) to[j] = gf->multiply.w32(gf, to[j], x);
    }
    for (q = 0; q < (e+more)*b; q++) {
      row = rows + q*cols;
      x = row[c];
      if (q == p || x == 0) continue;
      row[c] = 0;
      if (x == 1) {
        for (j = 0; j < cols; j++) row[j] ^= to[j];
      } else {
        for (j = 0; j < cols; j++) row[j] ^= gf->multiply.w32(gf, x, to[j]);
      }
    }
  }

  /* The columns follow the rows that were swapped, and those of coding devices go to the end */

  for (q = 0; q < (e+more)*b && (swapped || sorted); q++) {
    row = to = rows + q*cols;
    for (p = 0; p < e*b; p++) moved[from[p]] = row[column[p]];
    if (sorted) {
      for (i = 0; i < k; i++, row += b) if (!erased[i]) for (x = 0; x < b; x++) *to++ = row[x];
      for (p = 0; p < e*b; p++) to[p] = moved[p];
    } else {
      for (p = 0; p < e*b; p++) row[column[p]] = moved[p];
    }
  }
  TFREE(few, column);
  return e;
}

/* The whole decoding matrix: the rows of lost data devices as above, the other ones are rows of
   the identity */
static int make_decoding(int k, int w, int b, int *matrix, int *erased, int *decoding_matrix, int *dm_ids)
{
  int i, j, e, r, cols;

  e = replace_lost(k, w, b, matrix, erased, decoding_matrix, 0, dm_ids, 1);
  if (e < 0) return -1;

  /* Every row to its place, from the bottom up */

  cols = k*b;
  r = e*b;
  for (i = cols-1; i >= 0; i--) {
    if (!erased[i/b]) {
      memset(decoding_matrix + i*cols, 0, sizeof(int)*cols);
    } else if (--r != i) {
      memcpy(decoding_matrix + i*cols, decoding_matrix + r*cols, sizeof(int)*cols);
    }
  }
  for (j = 0; j < (k-e)*b; j++) decoding_matrix[(dm_ids[j/b]*b + j%b)*cols + j] = 1;
  return 0;
}

int jerasure_make_decoding_matrix(int k, int m, int w, int *matrix, int *erased, int *decoding_matrix, int *dm_ids)
{
  return make_decoding(k, w, 1, matrix, erased, decoding_matrix, dm_ids);
}

/* Internal Routine */
int jerasure_make_decoding_bitmatrix(int k, int m, int w, int *matrix, int *erased, int *decoding_matrix, int *dm_ids)
{
  return make_decoding(k, w, w, matrix, erased, decoding_matrix, dm_ids);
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
  int *erased, *ids, *rows;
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

  row = k*b*b;               /* ints per device in a matrix */
  d->ints = TALLOC(d->few_ints, int, (lost+coding)*row + k);
  d->ptrs = TALLOC(d->few_ptrs, char *, 4*k + m);
  if (d->ints == NULL || d->ptrs == NULL) goto failed;
  memset(d->ptrs, 0, sizeof(char *)*(4*k + m));
  rows = d->ints;
  ids = d->ints + (lost+coding)*row;
  data = d->ptrs;
  if (lost+coding > 0) memcpy(data, data_ptrs, sizeof(char *)*k);

  /* Coding devices are products of all data devices */

  d->coding.matrix = rows + lost*row;
  d->coding.src = data;
  d->coding.dest = data+3*k+lost;
  for (i = 0; i < m; i++) {
    if (erased[k+i] && coding_ptrs[i] != NULL) {
      memcpy(d->coding.matrix + d->coding.rows*row, matrix + i*row, sizeof(int)*row);
      d->coding.dest[d->coding.rows++] = coding_ptrs[i];
    }
  }

  /* Lost data devices are products of the k devices that are there, and if some of the data
     devices will not be back, the coding devices have to be as well */

  if (from_matrix > 0) {
    if (replace_lost(k, w, b, matrix, erased, rows, unwanted > 0 ? coding : 0, ids, 1) < 0) goto failed;
    d->lost.matrix = rows;
    d->lost.src = data+k;
    d->lost.dest = data+3*k;
    for (i = 0; i < k; i++) d->lost.src[i] = (ids[i] < k) ? data[ids[i]] : coding_ptrs[ids[i]-k];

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
     Not without one-pass kernels, because every piece would need tables for every region.
     Those of larger words take longer to set up. */

  piece = (w == 8) ? 8192 : 16384;
  if (size <= piece || (d.lost.rows > 0) + (d.last.rows > 0) + (d.coding.rows > 0) == 1 ||
      !galois_multiply_regions(0, 0, w, NULL, NULL, NULL, 0)) piece = size;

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
          bitmatrix[colindex+x+l*rowelts] = ((elt & (1u << l)) ? 1 : 0);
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

/* The regions of k devices by their id's, see jerasure_matrix_dotprod().  NULL for one that the
   row of the matrix (b = 1) or the b rows of the bitmatrix do not mention. */
static char **source_regions(int k, int b, int *rows, int *src_ids, char **data_ptrs, char **coding_ptrs, char **src)
{
  int i, x, y, used;

  if (src_ids == NULL) return data_ptrs;
  for (i = 0; i < k; i++) {
    used = 0;
    for (y = 0; y < b && !used; y++) for (x = 0; x < b && !used; x++) used = rows[(y*k+i)*b+x];
    src[i] = !used ? NULL : (src_ids[i] < k) ? data_ptrs[src_ids[i]] : coding_ptrs[src_ids[i]-k];
  }
  return src;
}

/* Whether a destination is one of the sources.  Then the work has to be done in the old order.
   Ceph, for one, has a single buffer of zeros in the place of all absent devices. */
static int shared_regions(int k, int m, char **src, char **dest)
{
  int i, j;

  for (i = 0; i < m; i++) for (j = 0; j < k; j++) if (dest[i] == src[j]) return 1;
  return 0;
}

/* The w packets of dest[i] in every w*packetsize bytes = the rows i*w to i*w+w-1 of the
   bitmatrix times the k*w packets of the regions src.  A row of zeros leaves its packet as
   it is. */
static void bitmatrix_products(int k, int m, int w, int *bitmatrix, char **src, char **dest, int size, int packetsize)
{
  int i, j, x, y, n, sindex, stripes, groups, done, *row, *sources;
  uint64_t xors, copies;
  char *dptr, *pptr, **regions, **next;

  if (size%(w*packetsize) != 0) {
    fprintf(stderr, "jerasure_bitmatrix_dotprod - size%c(w*packetsize)) must = 0\n", '%');
    assert(0);
  }
  stripes = size/(w*packetsize);

  /* Every packet in one pass over its sources, if there is a kernel for that.  For a few bytes it would take longer to list them. */

  if ((packetsize >= 16 || stripes > 1) && galois_xor_regions(0, NULL, NULL, 0, 0, 0) && !shared_regions(k, m, src, dest)) {
    sources = talloc(int, m*w);
    regions = talloc(char *, (size_t) m*w*(1+k*w));
    done = groups = 0;
    next = regions;
    if (sources != NULL && regions != NULL) {
      row = bitmatrix;
      for (i = 0; i < m; i++) {
        for (j = 0; j < w; j++) {
          *next = dest[i] + j*packetsize;
          n = 0;
          for (x = 0; x < k; x++) {
            for (y = 0; y < w; y++) {
              if (*row++) next[++n] = src[x] + y*packetsize;
            }
          }
          if (n == 0) continue;
          sources[groups++] = n;
          next += 1+n;
        }
      }
      done = galois_xor_regions(groups, sources, regions, packetsize, packetsize*w, size);
    }
    xors = next-regions - 2*groups;
    free(sources);
    free(regions);
    if (done) {
      count_bytes(xors*stripes*packetsize, 0, (uint64_t) groups*stripes*packetsize);
      return;
    }
  }

  xors = copies = 0;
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
                copies++;
              } else {
                galois_region_xor(dptr, pptr, packetsize);
                xors++;
              }
              n = 1;
            }
          }
        }
      }
    }
  }
  count_bytes(xors*packetsize, 0, copies*packetsize);
}

void jerasure_bitmatrix_dotprod(int k, int w, int *bitmatrix_row,
                             int *src_ids, int dest_id,
                             char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  char *dest, *few[256], **src;

  src = TALLOC(few, char *, k);
  if (src == NULL) {
    fprintf(stderr, "jerasure_bitmatrix_dotprod - out of memory\n");
    assert(0);
  }
  dest = (dest_id < k) ? data_ptrs[dest_id] : coding_ptrs[dest_id-k];
  bitmatrix_products(k, 1, w, bitmatrix_row, source_regions(k, w, bitmatrix_row, src_ids, data_ptrs, coding_ptrs, src), &dest,
                     size, packetsize);
  TFREE(few, src);
}

void jerasure_do_parity(int k, char **data_ptrs, char *parity_ptr, int size) 
{
  char *few[65], **regions;
  int i, done;

  done = 0;
  if (size >= 16 && galois_xor_regions(0, NULL, NULL, 0, 0, 0)) {
    regions = TALLOC(few, char *, k+1);
    if (regions != NULL) {
      regions[0] = parity_ptr;
      for (i = 0; i < k && data_ptrs[i] != parity_ptr; i++) regions[1+i] = data_ptrs[i];
      if (i == k) done = galois_xor_regions(1, &k, regions, size, size, size);
    }
    TFREE(few, regions);
  }
  if (!done) {
    memcpy(parity_ptr, data_ptrs[0], size);
    for (i = 1; i < k; i++) galois_region_xor(data_ptrs[i], parity_ptr, size);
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

  if (schedule == NULL) return;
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
  char *dest, *few[256], **src;

  if (w != 1 && w != 8 && w != 16 && w != 32) {
    fprintf(stderr, "ERROR: jerasure_matrix_dotprod() called and w is not 1, 8, 16 or 32\n");
    assert(0);
  }

  src = TALLOC(few, char *, k);
  if (src == NULL) {
    fprintf(stderr, "ERROR: jerasure_matrix_dotprod() is out of memory\n");
    assert(0);
  }
  dest = (dest_id < k) ? data_ptrs[dest_id] : coding_ptrs[dest_id-k];
  matrix_products(k, 1, w, matrix_row, source_regions(k, 1, matrix_row, src_ids, data_ptrs, coding_ptrs, src), &dest, size);
  TFREE(few, src);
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
  int *erased;
  char **ptrs;
  int i, j, x;

  erased = jerasure_erasures_to_erased(k, m, erasures);
  if (erased == NULL) return NULL;

  /* Set up ptrs.  It will be as follows, like the rows and columns of replace_lost():

       - If data drive i has not failed, then ptrs[i] = data_ptrs[i].
       - If data drive i has failed, then ptrs[i] = coding_ptrs[j], where j is the 
            lowest unused non-failed coding drive.
       - Then come the data_ptrs[] of the failed data drives.
       - Then come the coding_ptrs[] of the failed coding drives.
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

static int bits_set(uint64_t x)
{
  x -= (x >> 1) & 0x5555555555555555ULL;
  x = (x & 0x3333333333333333ULL) + ((x >> 2) & 0x3333333333333333ULL);
  x = (x + (x >> 4)) & 0x0f0f0f0f0f0f0f0fULL;
  return (int) ((x * 0x0101010101010101ULL) >> 56);
}

/* The next operation of a schedule: in the block of memory `*room', or if that is NULL, in one of its own */
static int *operation(int **room, int from, int from_packet, int to, int to_packet, int add)
{
  int *o = *room;

  if (o != NULL) *room += 5; else o = talloc(int, 5);
  if (o != NULL) {
    o[0] = from;
    o[1] = from_packet;
    o[2] = to;
    o[3] = to_packet;
    o[4] = add;
  }
  return o;
}

/* The schedule of a bitmatrix.  A dumb one XORs what the ones of each row stand for.  A smart one
   always goes on with the row that takes the fewest operations, either from its ones, or from a
   row that is there already and the differences from that.
   If separate, every operation has its own block of memory, as jerasure_free_schedule() expects
   it.  Otherwise everything is in one, for free(). */
static int **make_schedule(int k, int m, int w, int *bitmatrix, int smart, int separate)
{
  int i, n, x, y, no, rows, words, row, best, total, bit, to, packet, add, *left, *diff, *from, *room;
  int **operations, **op;
  uint64_t *packed, *a, *b, ones;

  rows = m*w;
  words = (k*w+63)/64;
  operations = op = NULL;
  left = talloc(int, 3*rows+1);
  packed = (uint64_t *) calloc((rows+1)*words, sizeof(uint64_t));     /* a bit per element, and a row of zeros */
  if (left == NULL || packed == NULL) goto done;
  diff = left+rows;
  from = diff+rows;

  best = 0;
  total = 1;
  for (i = 0; i < rows; i++) {
    no = 0;
    for (x = 0; x < k*w; x++) {
      if (*bitmatrix++) {
        packed[i*words + x/64] |= (uint64_t) 1 << x%64;
        no++;
      }
    }
    left[i] = i;
    diff[i] = no;
    from[i] = -1;
    if (smart && no < diff[best]) best = i;
    total += no;
  }

  operations = (int **) malloc(total*(sizeof(int *) + (separate ? 0 : 5*sizeof(int))));
  if (operations == NULL) goto done;
  op = operations;
  room = separate ? NULL : (int *) (operations+total);

  for (n = rows; n > 0; ) {
    row = best;
    to = k+row/w;
    packet = row%w;
    add = (from[row] >= 0);
    a = packed + row*words;
    b = packed + (add ? from[row] : rows)*words;
    if (add) {
      *op = operation(&room, k+from[row]/w, from[row]%w, to, packet, 0);
      if (*op++ == NULL) goto failed;
    }
    x = bit = 0;                          /* the device of the next source, and the first of its columns */
    for (i = 0; i < words; i++) {
      for (ones = a[i] ^ b[i]; ones != 0; ones &= ones-1) {
        y = i*64 + __builtin_ctzll(ones);
        for (; y >= bit+w; bit += w) x++;
        *op = operation(&room, x, y-bit, to, packet, add);
        if (*op++ == NULL) goto failed;
        add = 1;
      }
    }
    if (!smart) {                         /* row by row */
      best++;
      n--;
      continue;
    }

    best = -1;
    for (i = x = 0; i < n; i++) {
      y = left[i];
      if (y == row) continue;
      left[x++] = y;
      b = packed + y*words;
      no = 1;
      for (bit = 0; bit < words; bit++) no += bits_set(a[bit] ^ b[bit]);
      if (no < diff[y]) {
        from[y] = row;
        diff[y] = no;
      }
      if (best < 0 || diff[y] < diff[best]) best = y;
    }
    n = x;
  }

  *op = operation(&room, -1, -1, -1, -1, -1);
  if (*op++ != NULL) goto done;

failed:
  while (separate && op > operations) free(*--op);
  free(operations);
  operations = NULL;
done:
  free(left);
  free(packed);
  return operations;
}

static int **jerasure_generate_decoding_schedule(int k, int m, int w, int *bitmatrix, int *erasures, int smart, int separate)
{
  int i, lost, coding, row;
  int *erased, *rows;
  int **schedule;

  erased = jerasure_erasures_to_erased(k, m, erasures);
  if (erased == NULL) return NULL;
  lost = coding = 0;
  for (i = 0; i < k; i++) if (erased[i]) lost++;

  /* We're going to create one decoding matrix which is going to decode everything with one call.
     The hope is that the scheduler will do a good job.  This matrix has w rows for each lost
     data device, then w for each lost coding device. */

  row = k*w*w;
  rows = talloc(int, m*row + k);
  if (rows == NULL) {
    free(erased);
    return NULL;
  }
  for (i = 0; i < m; i++) {
    if (erased[k+i]) memcpy(rows + (lost + coding++)*row, bitmatrix + i*row, sizeof(int)*row);
  }

  schedule = NULL;
  if (replace_lost(k, w, w, bitmatrix, erased, rows, coding, rows + m*row, 0) >= 0) {
    schedule = make_schedule(k, lost+coding, w, rows, smart, separate);
  }
  free(rows);
  free(erased);
  return schedule;
}

/* Executes a schedule on packetsize bytes per packet, in every stride bytes up to total.
   The packet numbers of the operations count from ptrs. */
static void run_schedule(char **ptrs, int **operations, int packetsize, int stride, int total)
{
  int op, n, groups, done, sindex, stripes, d, p, *o, *sources;
  uint64_t xors, copies;
  char *sptr, *dptr, **regions, **next;

  xors = copies = 0;

  /* Consecutive operations on the same packet are one XOR of several sources, unless one of
     these is the packet itself.  For a few bytes it would take longer to list them. */

  if ((packetsize >= 16 || total > stride) && galois_xor_regions(0, NULL, NULL, 0, 0, 0)) {
    for (n = 0; operations[n][0] >= 0; n++) if (!operations[n][4]) copies++;
    sources = talloc(int, n+1);
    regions = talloc(char *, 3*n+1);
    done = groups = 0;
    if (sources != NULL && regions != NULL) {
      next = regions;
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
    if (done) {
      stripes = (total > 0) ? (total-1)/stride+1 : 0;
      count_bytes((n-copies)*stripes*packetsize, 0, copies*stripes*packetsize);
      return;
    }
    copies = 0;
  }

  for (sindex = 0; sindex < total; sindex += stride) {
    for (op = 0; operations[op][0] >= 0; op++) {
      o = operations[op];
      sptr = ptrs[o[0]] + o[1]*packetsize + sindex;
      dptr = ptrs[o[2]] + o[3]*packetsize + sindex;
      if (o[4]) {
        galois_region_xor(sptr, dptr, packetsize);
        xors++;
      } else {
        memcpy(dptr, sptr, packetsize);
        copies++;
      }
    }
  }
  count_bytes(xors*packetsize, 0, copies*packetsize);
}

int jerasure_schedule_decode_lazy(int k, int m, int w, int *bitmatrix, int *erasures,
                            char **data_ptrs, char **coding_ptrs, int size, int packetsize, 
                            int smart)
{
  char **ptrs;
  int **schedule;
 
  ptrs = set_up_ptrs_for_scheduled_decoding(k, m, erasures, data_ptrs, coding_ptrs);
  if (ptrs == NULL) return -1;

  schedule = jerasure_generate_decoding_schedule(k, m, w, bitmatrix, erasures, smart, 0);
  if (schedule == NULL) {
    free(ptrs);
    return -1;
  }

  run_schedule(ptrs, schedule, packetsize, packetsize*w, size);

  free(schedule);
  free(ptrs);

  return 0;
}

int jerasure_schedule_decode_cache(int k, int m, int w, int ***scache, int *erasures,
                            char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  char **ptrs;
  int **schedule;
  int index;
 
  if (erasures[0] == -1) return 0;
  if (erasures[1] == -1) {
    index = erasures[0]*(k+m) + erasures[0];
  } else if (erasures[2] == -1) {
    index = erasures[0]*(k+m) + erasures[1];
  } else {
    return -1;
  }

  schedule = scache[index];
  if (schedule == NULL) return -1;            /* these devices cannot be decoded */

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
      scache[e1*(k+m)+e2] = jerasure_generate_decoding_schedule(k, m, w, bitmatrix, erasures, smart, 1);
      scache[e2*(k+m)+e1] = scache[e1*(k+m)+e2];
    }
    erasures[1] = -1;
    scache[e1*(k+m)+e1] = jerasure_generate_decoding_schedule(k, m, w, bitmatrix, erasures, smart, 1);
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
        for (k = 0; k < cols; k++) {
          mat[j*cols+k] ^= mat[i*cols+k]; 
          inv[j*cols+k] ^= inv[i*cols+k];
        }
      }
    }
  }

  /* Now the matrix is upper triangular.  Start at the top and multiply down */

  for (i = rows-1; i >= 0; i--) {
    for (j = 0; j < i; j++) {
      if (mat[j*cols+i]) {
        for (k = 0; k < cols; k++) {
          mat[j*cols+k] ^= mat[i*cols+k]; 
          inv[j*cols+k] ^= inv[i*cols+k];
        }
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
        for (k = 0; k < cols; k++) {
          mat[j*cols+k] ^= mat[i*cols+k]; 
        }
      }
    }
  }
  return 1;
}

  
int *jerasure_matrix_multiply(int *m1, int *m2, int r1, int c1, int r2, int c2, int w)
{
  int *product, i, j, k;

  product = (int *) malloc(sizeof(int)*r1*c2);
  if (product == NULL) return NULL;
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
  char *few[256], **ptr_copy;
  int i;

  ptr_copy = TALLOC(few, char *, k+m);
  if (ptr_copy == NULL) {
    fprintf(stderr, "jerasure_schedule_encode - out of memory\n");
    assert(0);
  }
  for (i = 0; i < k; i++) ptr_copy[i] = data_ptrs[i];
  for (i = 0; i < m; i++) ptr_copy[i+k] = coding_ptrs[i];
  run_schedule(ptr_copy, schedule, packetsize, packetsize*w, size);
  TFREE(few, ptr_copy);
}
    
int **jerasure_dumb_bitmatrix_to_schedule(int k, int m, int w, int *bitmatrix)
{
  return make_schedule(k, m, w, bitmatrix, 0, 1);
}

int **jerasure_smart_bitmatrix_to_schedule(int k, int m, int w, int *bitmatrix)
{
  return make_schedule(k, m, w, bitmatrix, 1, 1);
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


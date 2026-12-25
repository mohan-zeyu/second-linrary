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
#include "galois_private.h"
#include "jerasure.h"

#define talloc(type, num) (type *) malloc(sizeof(type)*(num))

/* An array of so many bytes: the small one of the caller if it is large enough, because for small
   codes and regions malloc() would take a good part of the time */
static void *small_or_malloc(void *small, size_t small_bytes, size_t bytes)
{
  return (bytes <= small_bytes) ? small : malloc(bytes);
}

static void free_unless_small(void *small, void *array)
{
  if (array != small) free(array);
}

/* What the arrays on the stack have room for.  Together they are small enough for a thread with
   the smallest stack, 16 KiB, in which gf-complete needs up to 9 KiB for its tables. */
#define FEW_DEVICES 256                   /* pointers to the regions of a call */
#define FEW_XORS 32                       /* in a list of XORs: destinations */
#define FEW_REGIONS 96                    /* and those with their sources */
#define FEW_MARKS 64                      /* that say whether a device is erased */
#define FEW_LOST_ROWS 64                  /* of a matrix that is being solved */
#define FEW_ELEMENTS 256                  /* in a plan for decoding: elements of a matrix */
#define FEW_POINTERS 80                   /* and pointers to regions */

/* All threads share these counters.  If two of them count at the same time, a part may get lost. */
static uint64_t jerasure_total_xor_bytes = 0;
static uint64_t jerasure_total_gf_bytes = 0;
static uint64_t jerasure_total_memcpy_bytes = 0;

static void count_bytes(uint64_t xored, uint64_t multiplied, uint64_t copied)
{
  JERASURE_STORE(jerasure_total_xor_bytes, JERASURE_LOAD(jerasure_total_xor_bytes) + xored);
  JERASURE_STORE(jerasure_total_gf_bytes, JERASURE_LOAD(jerasure_total_gf_bytes) + multiplied);
  JERASURE_STORE(jerasure_total_memcpy_bytes, JERASURE_LOAD(jerasure_total_memcpy_bytes) + copied);
}

/* dest[i] = sum over j of matrix[i*k+j] * src[j], for the m rows i.  See gf_multiply_regions()
   about rows and columns of zeros, and destinations that are also sources. */
static void matrix_products(int k, int m, int w, const int *matrix, char **src, char **dest,
                            int size)
{
  int i, j, ones, xors = 0, products = 0, copies = 0;

  /* With w = 1 there are only zeros and ones, which are the same in every field */

  gf_multiply_regions(galois_field(w == 1 ? 8 : w), k, m, matrix, src, dest, size);

  /* The first 1 of a row is a copy, the others are XORs */

  for (i = 0; i < m; i++, matrix += k) {
    ones = 0;
    for (j = 0; j < k; j++) {
      if (matrix[j] == 1) {
        ones++;
      } else if (matrix[j] != 0) {
        products++;
      }
    }
    if (ones > 0) {
      copies++;
      xors += ones-1;
    }
  }
  count_bytes((uint64_t) xors*size, (uint64_t) products*size, (uint64_t) copies*size);
}

/* A list of XORs for gf_xor_regions(), which describes bytes, stride and total: groups of a
   destination and its sources */
typedef struct {
  int bytes, stride, total;
  int groups, max_groups;                 /* that are complete, and for which there is room */
  int *sources, few_sources[FEW_XORS];    /* of each group */
  char **regions, *few_regions[FEW_REGIONS], **end;
  void *memory;
  char **group;                           /* the present group: its place in regions */
  int add;                                /* and whether its first source is its destination */
  uint64_t xors, copies;                  /* for the statistics: a copy, then XORs */
} xor_list_t;

/* If the list needs more groups or regions than that, or if there is no memory for them, the work
   will be done in several parts */
static void xor_list_begin(xor_list_t *list, int bytes, int stride, int total,
                           size_t groups, size_t regions)
{
  list->bytes = bytes;
  list->stride = stride;
  list->total = total;
  list->groups = 0;
  list->xors = list->copies = 0;
  list->memory = NULL;
  if (groups > FEW_XORS || regions > FEW_REGIONS) {
    list->memory = malloc(regions*sizeof(char *) + groups*sizeof(int));
  }
  if (list->memory != NULL) {
    list->regions = (char **) list->memory;
    list->sources = (int *) (list->regions + regions);
    list->max_groups = groups;
    list->end = list->regions + regions;
  } else {
    list->regions = list->few_regions;
    list->sources = list->few_sources;
    list->max_groups = FEW_XORS;
    list->end = list->regions + FEW_REGIONS;
  }
  list->group = list->regions;
}

static void xor_list_run(xor_list_t *list)
{
  gf_xor_regions(list->groups, list->sources, list->regions,
                 list->bytes, list->stride, list->total);
  list->groups = 0;
  list->group = list->regions;
}

static void xor_list_end(xor_list_t *list)
{
  uint64_t stripes = (list->total > 0) ? (list->total-1)/list->stride + 1 : 0;

  xor_list_run(list);
  free(list->memory);
  count_bytes(list->xors*stripes*list->bytes, 0, list->copies*stripes*list->bytes);
}

/* If add, the destination is the first one of its own sources.  Returns the place for the next. */
static char **xor_group_begin(xor_list_t *list, char *dest, int add)
{
  if (list->groups == list->max_groups || list->end - list->group < 3) xor_list_run(list);
  list->add = add;
  list->group[0] = dest;
  if (!add) return list->group+1;
  list->group[1] = dest;
  return list->group+2;
}

/* next: the place behind the last source.  Without sources there is no group. */
static void xor_group_end(xor_list_t *list, char **next)
{
  int sources = (int) (next - list->group) - 1;

  if (sources == 0) return;
  list->sources[list->groups++] = sources;
  list->group = next;
  list->xors += sources-1;
  if (!list->add) list->copies++;
}

/* The group goes on in another one, which begins with the sum up to here */
static JERASURE_COLD char **xor_group_split(xor_list_t *list, char **next)
{
  char *dest = list->group[0];

  if (next == list->group+1) return next;
  xor_group_end(list, next);
  return xor_group_begin(list, dest, 1);
}

/* Returns the place for the next source.  The result is the same as if every source was added to
   the destination in memory: if the source is the destination itself, it is the sum up to here.
   That happens: Ceph has one buffer of zeros in the place of all absent devices.
   end is list->end, which the compiler would otherwise load for every source. */
static char **xor_group_add(xor_list_t *list, char **next, char *const *end, const char *dest,
                            char *source)
{
  if (source == dest || next == end) next = xor_group_split(list, next);
  *next = source;
  return next+1;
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

/* A code.  In its matrix each data device has one column, and each coding device one row.  In a
   bitmatrix they have w of them. */
typedef struct {
  int k, m, w;
  int width;                              /* rows or columns of a device: 1 or w */
  int *matrix;
} code_t;

/* The number of elements in the rows of a device */
static size_t row_elements(const code_t *code)
{
  return (size_t) code->k*code->width*code->width;
}

/* erased[i] = 1 for the devices in the list, 0 for the others.  Returns -1 if fewer than k are
   left. */
static int mark_erased(int k, int m, const int *erasures, int *erased)
{
  int i, left = k+m;

  for (i = 0; i < k+m; i++) erased[i] = 0;

  for (i = 0; erasures[i] != -1; i++) {
    if (erased[erasures[i]]) continue;
    erased[erasures[i]] = 1;
    left--;
    if (left < k) return -1;
  }
  return 0;
}

static int count_lost_data(int k, const int *erased)
{
  int i, lost = 0;

  for (i = 0; i < k; i++) lost += (erased[i] != 0);
  return lost;
}

static char *device_ptr(int id, int k, char **data_ptrs, char **coding_ptrs)
{
  return (id < k) ? data_ptrs[id] : coding_ptrs[id-k];
}

/* Equations that say how devices are made of k others.  The first lost_rows of them are the rows of
   coding devices that will be solved for the columns of the lost data devices, row i for column
   lost_column[i]. */
typedef struct {
  int rows, cols;
  int *element;                           /* rows*cols */
  int lost_rows, *lost_column;
  int *row_before;                        /* where row i was before rows changed places */
  int changed;                            /* whether any did */
} equations_t;

/* Row i needs an element other than 0 in this column: takes one from further down if it has none.
   Returns 0 if there is no such row. */
static int place_pivot(equations_t *eq, int i, int column)
{
  const int cols = eq->cols;
  int j, x, tmp, *a, *b;

  for (j = i; j < eq->lost_rows && eq->element[j*cols + column] == 0; j++) ;
  if (j == eq->lost_rows) return 0;
  if (j == i) return 1;

  a = eq->element + i*cols;
  b = eq->element + j*cols;
  for (x = 0; x < cols; x++) {
    tmp = a[x];
    a[x] = b[x];
    b[x] = tmp;
  }
  tmp = eq->row_before[i];
  eq->row_before[i] = eq->row_before[j];
  eq->row_before[j] = tmp;
  eq->changed = 1;
  return 1;
}

/* row += factor * other.  gf may be NULL if the factor is 1. */
static void add_multiple(int *row, int factor, const int *other, int cols, gf_t *gf)
{
  int x;

  if (factor == 1) {
    for (x = 0; x < cols; x++) row[x] ^= other[x];
  } else {
    for (x = 0; x < cols; x++) row[x] ^= gf->multiply.w32(gf, factor, other[x]);
  }
}

/* C = x*D + rest is the same as D = 1/x*C + 1/x*rest.  So each lost column changes places with one
   of the rows, and that row is added to all others that need D.  This is Gauss-Jordan elimination,
   but only for the lost columns, and in place.  gf may be NULL if all elements are 0 or 1.
   Returns -1 if the rows do not determine the lost columns. */
static int solve(equations_t *eq, gf_t *gf)
{
  const int rows = eq->rows, cols = eq->cols, lost_rows = eq->lost_rows;
  int i, j, x, factor, column, *solved, *row;

  for (i = 0; i < lost_rows; i++) {
    column = eq->lost_column[i];
    if (!place_pivot(eq, i, column)) return -1;
    solved = eq->element + i*cols;
    factor = solved[column];
    solved[column] = 1;
    if (factor != 1) {
      factor = gf->divide.w32(gf, 1, factor);
      for (x = 0; x < cols; x++) solved[x] = gf->multiply.w32(gf, solved[x], factor);
    }

    for (j = 0, row = eq->element; j < rows; j++, row += cols) {
      factor = row[column];
      if (j == i || factor == 0) continue;
      row[column] = 0;
      add_multiple(row, factor, solved, cols, gf);
    }
  }
  return 0;
}

/* After solve(), lost_column[i] is the column of the coding device whose row was row_before[i].
   Puts these columns into the order of the coding devices: in the places of the lost data devices,
   or if sorted, behind all intact ones.  tmp has room for lost_rows elements. */
static void order_columns(equations_t *eq, int sorted, int *tmp)
{
  const int *lost = eq->lost_column;      /* in ascending order */
  const int rows = eq->rows, cols = eq->cols, n = eq->lost_rows;
  int i, j, x, end, *row, *to;

  for (j = 0, row = eq->element; j < rows; j++, row += cols) {
    for (i = 0; i < n; i++) tmp[eq->row_before[i]] = row[lost[i]];
    if (sorted) {
      to = row + lost[0];
      for (i = 0; i < n; i++) {
        end = (i+1 < n) ? lost[i+1] : cols;
        for (x = lost[i]+1; x < end; x++) *to++ = row[x];
      }
      for (i = 0; i < n; i++) to[i] = tmp[i];
    } else {
      for (i = 0; i < n; i++) row[lost[i]] = tmp[i];
    }
  }
}

/* The rows of the code say how coding devices are made of the k data devices.  This makes rows that
   say how lost devices are made of the survivors: the intact data devices, and as many coding
   devices as data devices are lost, the first ones that are intact.

   The first rows are those of all lost data devices, in the order of their id's.  Behind them the
   caller may have put the rows of more devices, in which the lost data devices are replaced, too.
   Of the columns, the coding devices take the places of the lost data devices, the first one that
   of the first and so on, or if sorted, all survivors are in the order of their id's.

   Returns -1 if the survivors do not determine the lost devices, or if there is no memory. */
static int replace_lost(const code_t *code, const int *erased, int *rows, int more, int sorted)
{
  const int k = code->k, lost = count_lost_data(k, erased), width = code->width;
  const size_t elements = row_elements(code);
  int few[3*FEW_LOST_ROWS], *to = rows;
  int i, x, n = 0, coding = 0, rc;
  equations_t eq;

  eq.rows = (lost+more)*width;
  eq.cols = k*width;
  eq.element = rows;
  eq.lost_rows = lost*width;
  eq.changed = 0;
  eq.lost_column = (int *) small_or_malloc(few, sizeof(few), sizeof(int)*3*eq.lost_rows);
  if (eq.lost_column == NULL) return -1;
  eq.row_before = eq.lost_column + eq.lost_rows;

  for (i = 0; i < k; i++) {
    if (!erased[i]) continue;
    while (erased[k+coding]) coding++;
    memcpy(to, code->matrix + coding*elements, sizeof(int)*elements);
    coding++;
    to += elements;
    for (x = 0; x < width; x++, n++) {
      eq.lost_column[n] = i*width+x;
      eq.row_before[n] = n;
    }
  }

  rc = solve(&eq, (width == 1) ? galois_field(code->w) : NULL);
  if (rc == 0 && lost > 0 && (sorted || eq.changed)) {
    order_columns(&eq, sorted, eq.row_before + eq.lost_rows);
  }
  free_unless_small(few, eq.lost_column);
  return rc;
}

/* The whole decoding matrix: the rows of the lost data devices as above, those of the others are
   rows of the identity.  dm_ids are the survivors. */
static int make_decoding(const code_t *code, const int *erased, int *decoding_matrix, int *dm_ids)
{
  const int k = code->k, width = code->width, cols = k*width, lost = count_lost_data(k, erased);
  int i, n = 0, from = lost*width;

  for (i = 0; n < k; i++) {
    if (!erased[i]) dm_ids[n++] = i;
  }
  if (replace_lost(code, erased, decoding_matrix, 0, 1) < 0) return -1;

  /* Every row to its place, from the bottom up */

  for (i = cols-1; i >= 0; i--) {
    if (!erased[i/width]) {
      memset(decoding_matrix + i*cols, 0, sizeof(int)*cols);
    } else if (--from != i) {
      memcpy(decoding_matrix + i*cols, decoding_matrix + from*cols, sizeof(int)*cols);
    }
  }
  for (i = 0; i < (k-lost)*width; i++) {
    decoding_matrix[(dm_ids[i/width]*width + i%width)*cols + i] = 1;
  }
  return 0;
}

int jerasure_make_decoding_matrix(int k, int m, int w, int *matrix, int *erased, int *decoding_matrix, int *dm_ids)
{
  code_t code = { k, m, w, 1, matrix };

  return make_decoding(&code, erased, decoding_matrix, dm_ids);
}

/* Internal Routine */
int jerasure_make_decoding_bitmatrix(int k, int m, int w, int *matrix, int *erased, int *decoding_matrix, int *dm_ids)
{
  code_t code = { k, m, w, w, matrix };

  return make_decoding(&code, erased, decoding_matrix, dm_ids);
}

/* What jerasure_matrix_decode() and jerasure_bitmatrix_decode() have to compute: up to three steps,
   each a product of the rows of some devices with a list of k regions.  A step may read what an
   earlier one has written. */
typedef struct {
  int devices;
  int *rows;
  char **src, **dest;
} step_t;

typedef struct {
  int steps;
  step_t step[3];
  int *ints, few_ints[FEW_ELEMENTS];      /* the rows of the steps */
  char **ptrs, *few_ptrs[FEW_POINTERS];   /* k data devices, k sources each of the first two steps,
                                             m destinations; NULL where nothing is needed */
  int ptr_count;
} plan_t;

/* The devices that are lost.  The caller wants those of them back that have a pointer. */
typedef struct {
  int *erased, few_marks[FEW_MARKS];
  int data, unwanted_data;
  int last_data;                          /* the last one of the lost data devices */
  int from_parity;                        /* it can be made of coding device 0 and the others */
  int wanted_coding;
} losses_t;

/* Returns -1 if fewer than k devices are left, or if there is no memory */
static int find_losses(losses_t *lost, const code_t *code, int row_k_ones, int *erasures,
                       char **data_ptrs, char **coding_ptrs)
{
  const int k = code->k, m = code->m;
  int i;

  lost->data = lost->unwanted_data = lost->last_data = lost->wanted_coding = 0;
  lost->erased = (int *) small_or_malloc(lost->few_marks, sizeof(lost->few_marks),
                                         sizeof(int)*(k+m));
  if (lost->erased == NULL) return -1;
  if (mark_erased(k, m, erasures, lost->erased) < 0) {
    free_unless_small(lost->few_marks, lost->erased);
    return -1;
  }
  for (i = 0; i < k; i++) {
    if (!lost->erased[i]) continue;
    lost->data++;
    lost->last_data = i;
    if (data_ptrs[i] == NULL) lost->unwanted_data++;
  }
  for (i = 0; i < m; i++) {
    if (lost->erased[k+i] && coding_ptrs[i] != NULL) lost->wanted_coding++;
  }
  lost->from_parity = (row_k_ones && !lost->erased[k] &&
                       lost->data > 0 && lost->unwanted_data == 0);
  return 0;
}

static void free_plan(plan_t *plan)
{
  free_unless_small(plan->few_ints, plan->ints);
  free_unless_small(plan->few_ptrs, plan->ptrs);
}

static int allocate_plan(plan_t *plan, size_t ints, int ptrs)
{
  plan->ints = (int *) small_or_malloc(plan->few_ints, sizeof(plan->few_ints), sizeof(int)*ints);
  plan->ptrs = (char **) small_or_malloc(plan->few_ptrs, sizeof(plan->few_ptrs),
                                         sizeof(char *)*ptrs);
  if (plan->ints == NULL || plan->ptrs == NULL) {
    free_plan(plan);
    return -1;
  }
  memset(plan->ptrs, 0, sizeof(char *)*ptrs);
  plan->ptr_count = ptrs;
  return 0;
}

/* Copies the rows of the lost coding devices that the caller wants, and their pointers */
static int copy_lost_coding(const code_t *code, const int *erased, char **coding_ptrs,
                            int *rows, char **dest)
{
  const size_t elements = row_elements(code);
  int i, n = 0;

  for (i = 0; i < code->m; i++) {
    if (!erased[code->k+i] || coding_ptrs[i] == NULL) continue;
    memcpy(rows + n*elements, code->matrix + i*elements, sizeof(int)*elements);
    dest[n++] = coding_ptrs[i];
  }
  return n;
}

/* Lost data devices are products of the survivors.  If not all of them will be back, the lost
   coding devices are made in this step as well, because the next ones have only the data devices.
   Returns -1 if that is not possible. */
static int plan_lost_data(plan_t *plan, const code_t *code, const losses_t *lost,
                          char **coding_ptrs)
{
  const int k = code->k, *erased = lost->erased;
  const size_t elements = row_elements(code);
  char **data = plan->ptrs, **src = data + k, *dest;
  step_t *step = &plan->step[plan->steps];
  int i, n;

  step->rows = plan->ints;
  step->src = src;
  step->dest = data + 3*k;

  /* The destinations of all rows; NULL if one is not wanted or comes in the next step */

  for (i = n = 0; i < k; i++) {
    if (erased[i]) step->dest[n++] = data[i];
  }
  if (lost->from_parity) step->dest[n-1] = NULL;
  if (lost->unwanted_data > 0) {
    n += copy_lost_coding(code, erased, coding_ptrs, step->rows + n*elements, step->dest + n);
  }
  if (replace_lost(code, erased, step->rows, n - lost->data, 1) < 0) return -1;

  step->devices = 0;
  for (i = 0; i < n; i++) {
    dest = step->dest[i];
    step->dest[i] = NULL;
    if (dest == NULL) continue;
    if (step->devices != i) {
      memcpy(step->rows + step->devices*elements, step->rows + i*elements, sizeof(int)*elements);
    }
    step->dest[step->devices++] = dest;
  }

  for (i = n = 0; n < k; i++) {
    if (!erased[i]) src[n++] = device_ptr(i, k, data, coding_ptrs);
  }
  if (step->devices > 0) plan->steps++;
  return 0;
}

/* The last lost data device is the sum of the others and coding device 0 */
static void plan_last_data(plan_t *plan, const code_t *code, const losses_t *lost,
                           char **coding_ptrs)
{
  const int k = code->k;
  char **data = plan->ptrs;
  step_t *step = &plan->step[plan->steps++];
  int i, n = 0;

  step->devices = 1;
  step->rows = code->matrix;
  step->src = data + 2*k;
  step->dest = data + lost->last_data;
  for (i = 0; i < k; i++) {
    if (i != lost->last_data) step->src[n++] = data[i];
  }
  step->src[n] = coding_ptrs[0];
}

/* Lost coding devices are products of the data devices */
static void plan_lost_coding(plan_t *plan, const code_t *code, const losses_t *lost,
                             char **coding_ptrs)
{
  step_t *step = &plan->step[plan->steps++];

  step->rows = plan->ints + lost->data*row_elements(code);
  step->src = plan->ptrs;
  step->dest = plan->ptrs + 3*code->k + lost->data;
  step->devices = copy_lost_coding(code, lost->erased, coding_ptrs, step->rows, step->dest);
}

static int fill_plan(plan_t *plan, const code_t *code, const losses_t *lost,
                     char **data_ptrs, char **coding_ptrs)
{
  if (lost->data + lost->wanted_coding == 0) return 0;

  memcpy(plan->ptrs, data_ptrs, sizeof(char *)*code->k);
  if (lost->data > lost->from_parity && plan_lost_data(plan, code, lost, coding_ptrs) < 0) {
    return -1;
  }
  if (lost->from_parity) plan_last_data(plan, code, lost, coding_ptrs);
  if (lost->wanted_coding > 0 && lost->unwanted_data == 0) {
    plan_lost_coding(plan, code, lost, coding_ptrs);
  }
  return 0;
}

/* Returns -1 if the lost devices cannot be decoded, or if there is no memory.  Otherwise the caller
   has to free the plan. */
static int plan_decoding(plan_t *plan, const code_t *code, int row_k_ones, int *erasures,
                         char **data_ptrs, char **coding_ptrs)
{
  losses_t lost;
  size_t ints;
  int rc;

  if (find_losses(&lost, code, row_k_ones, erasures, data_ptrs, coding_ptrs) < 0) return -1;

  plan->steps = 0;
  ints = (lost.data + lost.wanted_coding)*row_elements(code);
  rc = allocate_plan(plan, ints, 3*code->k + code->m);
  if (rc == 0) {
    rc = fill_plan(plan, code, &lost, data_ptrs, coding_ptrs);
    if (rc < 0) free_plan(plan);
  }
  free_unless_small(lost.few_marks, lost.erased);
  return rc;
}

/* Decoding in several steps goes in pieces, because then a step finds what an earlier one has
   written in the cache: the L1 cache for w = 8, the L2 cache for larger words, whose kernels take
   longer to set up.  Bytes of a region. */
#define PIECE_W8 8192
#define PIECE_W16_W32 16384

int jerasure_matrix_decode(int k, int m, int w, int *matrix, int row_k_ones, int *erasures,
                          char **data_ptrs, char **coding_ptrs, int size)
{
  const code_t code = { k, m, w, 1, matrix };
  plan_t plan;
  step_t *step;
  int i, n, done, piece = size;

  if (w != 8 && w != 16 && w != 32) return -1;

  if (plan_decoding(&plan, &code, row_k_ones, erasures, data_ptrs, coding_ptrs) < 0) return -1;

  /* If gf-complete goes region by region, every piece would need new tables for every region */

  if (plan.steps > 1 && gf_regions_in_one_pass(galois_field(w))) {
    piece = (w == 8) ? PIECE_W8 : PIECE_W16_W32;
  }

  for (done = 0; done < size; done += n) {
    n = (size-done < piece) ? size-done : piece;
    for (i = 0; i < plan.steps; i++) {
      step = &plan.step[i];
      matrix_products(k, step->devices, w, step->rows, step->src, step->dest, n);
    }
    for (i = 0; i < plan.ptr_count && done+n < size; i++) {
      if (plan.ptrs[i] != NULL) plan.ptrs[i] += n;
    }
  }

  free_plan(&plan);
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

/* Whether the row of a coding device mentions data device i: its element in a matrix (width = 1) or
   its width*width elements in a bitmatrix */
static int is_mentioned(const int *row, int k, int width, int i)
{
  int x, y;

  for (y = 0; y < width; y++) {
    for (x = 0; x < width; x++) {
      if (row[(y*k+i)*width+x] != 0) return 1;
    }
  }
  return 0;
}

/* The regions of k devices by their id's, see jerasure_matrix_dotprod().  NULL for one that the row
   does not mention: its id may be anything. */
static char **source_regions(int k, int width, const int *row, const int *src_ids,
                             char **data_ptrs, char **coding_ptrs, char **src)
{
  int i;

  if (src_ids == NULL) return data_ptrs;
  for (i = 0; i < k; i++) {
    src[i] = NULL;
    if (is_mentioned(row, k, width, i)) src[i] = device_ptr(src_ids[i], k, data_ptrs, coding_ptrs);
  }
  return src;
}

/* The w packets of dest[i] in every w*packetsize bytes = the rows i*w to i*w+w-1 of the
   bitmatrix times the k*w packets of the regions src.  A row of zeros leaves its packet as
   it is. */
static void bitmatrix_products(int k, int m, int w, const int *bitmatrix, char **src, char **dest,
                               int size, int packetsize)
{
  xor_list_t list;
  char *packet, *device, **next, **end;
  int row, x, y;

  if (size%(w*packetsize) != 0) {
    fprintf(stderr, "jerasure_bitmatrix_dotprod - size%c(w*packetsize)) must = 0\n", '%');
    assert(0);
  }

  xor_list_begin(&list, packetsize, w*packetsize, size, m*w, (size_t) m*w*(1+k*w));
  end = list.end;
  for (row = 0; row < m*w; row++) {
    packet = dest[row/w] + (row%w)*packetsize;
    next = xor_group_begin(&list, packet, 0);
    for (x = 0; x < k; x++) {
      device = src[x];
      for (y = 0; y < w; y++) {
        if (*bitmatrix++) next = xor_group_add(&list, next, end, packet, device + y*packetsize);
      }
    }
    xor_group_end(&list, next);
  }
  xor_list_end(&list);
}

void jerasure_bitmatrix_dotprod(int k, int w, int *bitmatrix_row,
                             int *src_ids, int dest_id,
                             char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  char *dest, *few[FEW_DEVICES], **src;

  src = (char **) small_or_malloc(few, sizeof(few), sizeof(char *)*k);
  if (src == NULL) {
    fprintf(stderr, "jerasure_bitmatrix_dotprod - out of memory\n");
    assert(0);
  }
  dest = device_ptr(dest_id, k, data_ptrs, coding_ptrs);
  bitmatrix_products(k, 1, w, bitmatrix_row,
                     source_regions(k, w, bitmatrix_row, src_ids, data_ptrs, coding_ptrs, src),
                     &dest, size, packetsize);
  free_unless_small(few, src);
}

void jerasure_do_parity(int k, char **data_ptrs, char *parity_ptr, int size) 
{
  xor_list_t list;
  char **next;
  int i;

  xor_list_begin(&list, size, size, size, 1, k+1);
  next = xor_group_begin(&list, parity_ptr, 0);
  for (i = 0; i < k; i++) next = xor_group_add(&list, next, list.end, parity_ptr, data_ptrs[i]);
  xor_group_end(&list, next);
  xor_list_end(&list);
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
  int *erased;

  erased = talloc(int, k+m);
  if (erased == NULL) return NULL;
  if (mark_erased(k, m, erasures, erased) < 0) {
    free(erased);
    return NULL;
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
  char *dest, *few[FEW_DEVICES], **src;

  if (w != 1 && w != 8 && w != 16 && w != 32) {
    fprintf(stderr, "ERROR: jerasure_matrix_dotprod() called and w is not 1, 8, 16 or 32\n");
    assert(0);
  }

  src = (char **) small_or_malloc(few, sizeof(few), sizeof(char *)*k);
  if (src == NULL) {
    fprintf(stderr, "ERROR: jerasure_matrix_dotprod() is out of memory\n");
    assert(0);
  }
  dest = device_ptr(dest_id, k, data_ptrs, coding_ptrs);
  matrix_products(k, 1, w, matrix_row,
                  source_regions(k, 1, matrix_row, src_ids, data_ptrs, coding_ptrs, src),
                  &dest, size);
  free_unless_small(few, src);
}


int jerasure_bitmatrix_decode(int k, int m, int w, int *bitmatrix, int row_k_ones, int *erasures,
                            char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  const code_t code = { k, m, w, w, bitmatrix };
  plan_t plan;
  step_t *step;
  int i;

  if (plan_decoding(&plan, &code, row_k_ones == 1, erasures, data_ptrs, coding_ptrs) < 0) return -1;

  for (i = 0; i < plan.steps; i++) {
    step = &plan.step[i];
    bitmatrix_products(k, step->devices, w, step->rows, step->src, step->dest, size, packetsize);
  }

  free_plan(&plan);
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

/* The rows of a bitmatrix, with 64 elements in a word, and for a smart schedule how to make each of
   them: from the row of zeros behind the last one, or from another row that is there already */
typedef struct {
  int rows, words;
  uint64_t *bits;                         /* (rows+1)*words; one block of memory with the rest */
  int *start;                             /* for each row: the one to make it from */
  int *cost;                              /* for each row: the operations that this takes */
  int *left, rows_left;                   /* the rows that are not made yet, in ascending order */
} packed_rows_t;

/* Returns the number of ones, or -1 if there is no memory */
static int pack_rows(packed_rows_t *p, int rows, int cols, const int *bitmatrix)
{
  const int words = (cols+63)/64;
  uint64_t *bits;
  int i, x, cost, ones = 0;

  p->rows = p->rows_left = rows;
  p->words = words;
  p->bits = (uint64_t *) calloc(1, sizeof(uint64_t)*(rows+1)*words + sizeof(int)*3*rows);
  if (p->bits == NULL) return -1;
  p->start = (int *) (p->bits + (rows+1)*words);
  p->cost = p->start + rows;
  p->left = p->cost + rows;

  for (i = 0; i < rows; i++) {
    bits = p->bits + i*words;
    cost = 0;
    for (x = 0; x < cols; x++) {
      if (*bitmatrix++ == 0) continue;
      bits[x/64] |= (uint64_t) 1 << x%64;
      cost++;
    }
    p->start[i] = rows;
    p->cost[i] = cost;
    p->left[i] = i;
    ones += cost;
  }
  return ones;
}

/* Takes the row that needs the fewest operations off the list.  The row `made` is the last one that
   was made, at first the row of zeros: if a row differs from it in few places, it is cheaper to
   copy it and to add the differences. */
static int take_cheapest_row(packed_rows_t *p, int made)
{
  const uint64_t *start = p->bits + made*p->words, *bits;
  int i, x, row, cost, best = 0;

  for (i = 0; i < p->rows_left; i++) {
    row = p->left[i];
    bits = p->bits + row*p->words;
    cost = 1;
    for (x = 0; x < p->words; x++) cost += count_ones(bits[x] ^ start[x]);
    if (cost < p->cost[row]) {
      p->start[row] = made;
      p->cost[row] = cost;
    }
    if (p->cost[row] < p->cost[p->left[best]]) best = i;
  }
  row = p->left[best];
  p->rows_left--;
  memmove(p->left + best, p->left + best + 1, sizeof(int)*(p->rows_left - best));
  return row;
}

/* Writes an operation, see jerasure.h, and returns the place for the next one */
static int *add_operation(int *operation, int from, int from_packet, int to, int to_packet, int add)
{
  operation[0] = from;
  operation[1] = from_packet;
  operation[2] = to;
  operation[3] = to_packet;
  operation[4] = add;
  return operation+5;
}

/* Writes the operations that make a row of the bitmatrix, that is a packet of a coding device */
static int *schedule_row(const packed_rows_t *p, int row, int k, int w, int *operation)
{
  const int start = p->start[row], to = k + row/w, packet = row%w;
  const uint64_t *a = p->bits + row*p->words, *b = p->bits + start*p->words;
  int i, bit, device = 0, first_bit = 0, add = 0;
  uint64_t ones;

  if (start != p->rows) {
    operation = add_operation(operation, k + start/w, start%w, to, packet, 0);
    add = 1;
  }
  for (i = 0; i < p->words; i++) {
    for (ones = a[i] ^ b[i]; ones != 0; ones &= ones-1) {
      bit = i*64 + lowest_one(ones);
      for (; bit >= first_bit+w; first_bit += w) device++;
      operation = add_operation(operation, device, bit-first_bit, to, packet, add);
      add = 1;
    }
  }
  return operation;
}

/* The schedule of a bitmatrix.  A dumb one XORs what the ones of each row stand for, row by row.  A
   smart one always goes on with the row that takes the fewest operations.  It is one block of
   memory, for free(). */
static int **make_schedule(int k, int m, int w, const int *bitmatrix, int smart)
{
  packed_rows_t p;
  int **schedule = NULL, *operations, *end;
  int i, n, row;

  n = pack_rows(&p, m*w, k*w, bitmatrix);
  if (n >= 0) schedule = (int **) malloc((size_t) (n+1)*(sizeof(int *) + 5*sizeof(int)));
  if (schedule != NULL) {
    operations = end = (int *) (schedule+n+1);
    if (smart) {
      for (row = p.rows; p.rows_left > 0; ) {
        row = take_cheapest_row(&p, row);
        end = schedule_row(&p, row, k, w, end);
      }
    } else {
      for (row = 0; row < p.rows; row++) end = schedule_row(&p, row, k, w, end);
    }
    end = add_operation(end, -1, -1, -1, -1, -1);
    for (i = 0; operations+5*i < end; i++) schedule[i] = operations+5*i;
  }
  free(p.bits);
  return schedule;
}

/* The same schedule with memory of its own for every operation, as jerasure_free_schedule() frees
   it.  Frees the other one. */
static int **separate_operations(int **schedule)
{
  int **copy;
  int i, n;

  if (schedule == NULL) return NULL;
  for (n = 1; schedule[n-1][0] >= 0; n++) ;           /* with the one that marks the end */

  copy = talloc(int *, n);
  for (i = 0; copy != NULL && i < n; i++) {
    copy[i] = talloc(int, 5);
    if (copy[i] != NULL) {
      memcpy(copy[i], schedule[i], sizeof(int)*5);
    } else {
      while (i > 0) free(copy[--i]);
      free(copy);
      copy = NULL;
    }
  }
  free(schedule);
  return copy;
}

/* In one block of memory, see make_schedule() */
static int **jerasure_generate_decoding_schedule(int k, int m, int w, int *bitmatrix, int *erasures,
                                                 int smart)
{
  const code_t code = { k, m, w, w, bitmatrix };
  const size_t elements = row_elements(&code);
  int i, lost, coding = 0;
  int *erased, *rows;
  int **schedule = NULL;

  erased = jerasure_erasures_to_erased(k, m, erasures);
  if (erased == NULL) return NULL;
  lost = count_lost_data(k, erased);

  /* We're going to create one decoding matrix which is going to decode everything with one call.
     The hope is that the scheduler will do a good job.  This matrix has w rows for each lost
     data device, then w for each lost coding device. */

  rows = talloc(int, m*elements);
  if (rows != NULL) {
    for (i = 0; i < m; i++) {
      if (!erased[k+i]) continue;
      memcpy(rows + (lost + coding++)*elements, bitmatrix + i*elements, sizeof(int)*elements);
    }
    if (replace_lost(&code, erased, rows, coding, 0) == 0) {
      schedule = make_schedule(k, lost+coding, w, rows, smart);
    }
    free(rows);
  }
  free(erased);
  return schedule;
}

/* Executes a schedule on packetsize bytes per packet, in every stride bytes up to total.
   The packet numbers of the operations count from ptrs.  Consecutive operations on the same
   packet become one XOR of all their sources. */
static void run_schedule(char **ptrs, int **operations, int packetsize, int stride, int total)
{
  xor_list_t list;
  char *dest, *source, **next, **end;
  int n, device, packet, *o;

  for (n = 0; operations[n][0] >= 0; n++) ;

  /* Two operations for a packet, or more, are usual.  A list with fewer runs in several parts. */

  xor_list_begin(&list, packetsize, stride, total, n/2, 2*(size_t) n);
  end = list.end;
  o = *operations;
  while (o[0] >= 0) {
    device = o[2];
    packet = o[3];
    dest = ptrs[device] + packet*packetsize;
    next = xor_group_begin(&list, dest, o[4]);
    do {
      source = ptrs[o[0]] + o[1]*packetsize;
      next = xor_group_add(&list, next, end, dest, source);
      o = *++operations;
    } while (o[0] >= 0 && o[4] && o[2] == device && o[3] == packet);
    xor_group_end(&list, next);
  }
  xor_list_end(&list);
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
      scache[e1*(k+m)+e2] = separate_operations(
          jerasure_generate_decoding_schedule(k, m, w, bitmatrix, erasures, smart));
      scache[e2*(k+m)+e1] = scache[e1*(k+m)+e2];
    }
    erasures[1] = -1;
    scache[e1*(k+m)+e1] = separate_operations(
        jerasure_generate_decoding_schedule(k, m, w, bitmatrix, erasures, smart));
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
  fill_in[0] = JERASURE_LOAD(jerasure_total_xor_bytes);
  fill_in[1] = JERASURE_LOAD(jerasure_total_gf_bytes);
  fill_in[2] = JERASURE_LOAD(jerasure_total_memcpy_bytes);
  JERASURE_STORE(jerasure_total_xor_bytes, 0);
  JERASURE_STORE(jerasure_total_gf_bytes, 0);
  JERASURE_STORE(jerasure_total_memcpy_bytes, 0);
}

void jerasure_do_scheduled_operations(char **ptrs, int **operations, int packetsize)
{
  run_schedule(ptrs, operations, packetsize, packetsize, packetsize);
}

void jerasure_schedule_encode(int k, int m, int w, int **schedule,
                                   char **data_ptrs, char **coding_ptrs, int size, int packetsize)
{
  char *few[FEW_DEVICES], **ptr_copy;
  int i;

  ptr_copy = (char **) small_or_malloc(few, sizeof(few), sizeof(char *)*(k+m));
  if (ptr_copy == NULL) {
    fprintf(stderr, "jerasure_schedule_encode - out of memory\n");
    assert(0);
  }
  for (i = 0; i < k; i++) ptr_copy[i] = data_ptrs[i];
  for (i = 0; i < m; i++) ptr_copy[i+k] = coding_ptrs[i];
  run_schedule(ptr_copy, schedule, packetsize, packetsize*w, size);
  free_unless_small(few, ptr_copy);
}
    
int **jerasure_dumb_bitmatrix_to_schedule(int k, int m, int w, int *bitmatrix)
{
  return separate_operations(make_schedule(k, m, w, bitmatrix, 0));
}

int **jerasure_smart_bitmatrix_to_schedule(int k, int m, int w, int *bitmatrix)
{
  return separate_operations(make_schedule(k, m, w, bitmatrix, 1));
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


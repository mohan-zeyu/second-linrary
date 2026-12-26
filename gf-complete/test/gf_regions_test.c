/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * gf_regions_test [seed] [cases] [case]
 *
 * Calls gf_multiply_regions(), gf_xor_regions(), gf_raid6_regions() and multiply_region() with
 * random arguments, and compares every byte of the regions and around them with a reference that
 * multiplies bit by bit.  Most regions begin or end at a page that cannot be accessed.  With a
 * third argument only this one of the cases runs.  Exit status 1 if a comparison fails.
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#include "gf_complete.h"
#include "gf_cpu.h"

static uint64_t random_state;

static uint32_t random_word(void)
{
  random_state = random_state * 6364136223846793005ULL + 1442695040888963407ULL;
  return (uint32_t) (random_state >> 32);
}

static int below(int n)
{
  return (int) (random_word() % (uint32_t) n);
}

static int one_in(int n)
{
  return below(n) == 0;
}

/* What is being tested, for the message if it fails */
static unsigned long long seed = 1;
static int cases = 1000, this_case;
static char call[200];
static int comparisons, failed;

static void check(int good, const char *problem, int number)
{
  comparisons++;
  if (good) return;
  failed++;
  if (failed > 20) return;
  printf("FAILED %s: %s %d; again: gf_regions_test %llu %d %d\n", call, problem, number, seed,
         cases, this_case);
}

/* Areas of memory between two pages that cannot be accessed, and what should be in them */

#define PAGE 4096
#define LONGEST (20 * 1024)
#define AREA (LONGEST + PAGE)
#define SOURCES 80
#define DESTINATIONS 6
#define AREAS (SOURCES + DESTINATIONS)

static uint8_t *area[AREAS], *expected[AREAS];

static void allocate_areas(void)
{
  int a;

  for (a = 0; a < AREAS; a++) {
    uint8_t *p = mmap(NULL, AREA + 2 * PAGE, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);

    expected[a] = malloc(AREA);
    if (p == MAP_FAILED || expected[a] == NULL ||
        mprotect(p + PAGE, AREA, PROT_READ | PROT_WRITE)) {
      perror("gf_regions_test");
      exit(2);
    }
    area[a] = p + PAGE;
  }
}

/* A region with random contents in an area: often at its end, sometimes at its beginning or
   anywhere.  Its address is offset plus a multiple of align. */
static char *make_region(int a, int bytes, int align, int offset)
{
  const int last = (AREA - bytes - offset) / align;
  int i, at = last;
  uint32_t word;

  if (one_in(4)) at = 0;
  if (one_in(4)) at = below(last + 1);
  for (i = 0; i < AREA; i += 4) {
    word = random_word();
    memcpy(area[a] + i, &word, 4);
  }
  memcpy(expected[a], area[a], AREA);
  return (char *) area[a] + at * align + offset;
}

/* The place where the expected contents of a region are */
static uint8_t *expected_region(const char *region)
{
  int a;

  for (a = 0; a < AREAS; a++) {
    if ((const uint8_t *) region >= area[a] && (const uint8_t *) region <= area[a] + AREA) {
      return expected[a] + ((const uint8_t *) region - area[a]);
    }
  }
  return NULL;
}

static void compare_areas(int n)
{
  int a;

  for (a = 0; a < n; a++) {
    check(memcmp(area[a], expected[a], AREA) == 0, "wrong bytes in region", a);
  }
}

/* The reference */

static uint32_t mask_of(int w)
{
  return (w == 32) ? 0xffffffffu : (1u << w) - 1;
}

static uint32_t multiply(int w, uint32_t poly, uint32_t a, uint32_t b)
{
  uint32_t product = 0;

  for (; b != 0; b >>= 1) {
    if (b & 1) product ^= a;
    a = ((a << 1) ^ ((a >> (w - 1) & 1) ? poly : 0)) & mask_of(w);
  }
  return product;
}

/* dest = factor * src (+ dest if add).  By digits of 4 bits, whose products are calculated once. */
static void multiply_reference(int w, uint32_t poly, uint32_t factor, const uint8_t *src,
                               uint8_t *dest, int bytes, int add)
{
  const int word = (w == 4) ? 1 : w / 8, digits = 2 * word;
  uint32_t product[8][16], value, sum;
  int d, v, at;

  for (d = 0; d < digits; d++) {
    for (v = 0; v < 16; v++) {
      product[d][v] = (w == 4) ? multiply(4, poly, factor, v) << (4 * d)
                               : multiply(w, poly, factor, (uint32_t) v << (4 * d));
    }
  }
  for (at = 0; at < bytes; at += word) {
    value = 0;
    memcpy(&value, src + at, word);
    sum = 0;
    for (d = 0; d < digits; d++) {
      sum ^= product[d][value >> (4 * d) & 15];
    }
    value = 0;
    if (add) memcpy(&value, dest + at, word);
    sum ^= value;
    memcpy(dest + at, &sum, word);
  }
}

static void xor_reference(const uint8_t *src, uint8_t *dest, int bytes, int add)
{
  int i;

  for (i = 0; i < bytes; i++) {
    dest[i] = src[i] ^ (add ? dest[i] : 0);
  }
}

/* The fields */

typedef struct {
  gf_t gf;
  int w;
  uint32_t poly;
  int kernels;       /* gf_multiply_regions() should have kernels for it */
  int any_alignment; /* of words; otherwise the addresses of all regions are the same modulo 16 */
  char name[60];
} field_t;

static field_t field[60];
static int fields;

static void add_field(int w, uint32_t poly, int mult, int region, int arg1, int arg2)
{
  static const uint32_t default_poly[33] = {[4] = 0x3, [8] = 0x1d, [16] = 0x100b, [32] = 0x400007};
  const int split_4 = (mult == GF_MULT_DEFAULT || arg2 == 4), simd = (region != GF_REGION_NOSIMD);
  field_t *f = &field[fields];

  if (!gf_init_hard(&f->gf, w, mult, region, GF_DIVIDE_DEFAULT, poly, arg1, arg2, NULL, NULL)) {
    gf_error();
    exit(2);
  }
  /* Carry-less multiplication on x86 lacks some polynomials */
  if (f->gf.multiply.w32 == NULL) return;
  f->w = w;
  f->poly = (poly ? poly : default_poly[w]) & mask_of(w);
  f->any_alignment = gf_cpu_supports_riscv_rvv && split_4 && simd;
  f->kernels = f->any_alignment && w >= 8;
  sprintf(f->name, "w=%d poly=%x method=%d,%d,%d,%d", w, poly, mult, region, arg1, arg2);
  fields++;
}

static void add_fields(void)
{
  static const uint32_t poly[4][4] = {{0, 0x19},
                                      {0, 0x11b, 0x187, 0x1f5},
                                      {0, 0x1002d, 0x1a801, 0x18005},
                                      {0, 0xc5, 0x04c11db7, 0x80000057}};
  int i, j, w;

  for (i = 0; i < 4; i++) {
    w = 4 << i;
    for (j = 0; j < 4 && (j == 0 || poly[i][j] != 0); j++) {
      add_field(w, poly[i][j], GF_MULT_DEFAULT, GF_REGION_DEFAULT, 0, 0);
      if (w == 4) continue;
      add_field(w, poly[i][j], GF_MULT_SPLIT_TABLE, GF_REGION_DEFAULT, w, 4);
      add_field(w, poly[i][j], GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, w, 4);
      add_field(w, poly[i][j], GF_MULT_BYTWO_b, GF_REGION_DEFAULT, 0, 0);
      if (w > 8) add_field(w, poly[i][j], GF_MULT_SPLIT_TABLE, GF_REGION_DEFAULT, 8, w);
    }
  }
}

/* Whole words, often near the sizes at which the kernels change to something else */
static int random_size(int word)
{
  int n;

  switch (below(6)) {
    case 0:
      n = below(200);
      break;
    case 1:
      n = below(LONGEST);
      break;
    case 2:
      n = 4096 * (1 + below(4)) + below(9) * word - 4 * word;
      break;
    case 3:
      n = 64 * (1 + below(30)) + below(9) * word - 4 * word;
      break;
    default:
      n = below(3000);
      break;
  }
  return n / word * word;
}

/* gf_multiply_regions() */

static int matrix[DESTINATIONS * SOURCES];

/* Zeros and ones in percent; the other elements are often powers of two */
static void random_matrix(int w, int elements, int zeros, int ones)
{
  int i, r;

  for (i = 0; i < elements; i++) {
    r = below(100);
    if (r < zeros) {
      matrix[i] = 0;
    } else if (r < zeros + ones) {
      matrix[i] = 1;
    } else {
      matrix[i] = (int) (one_in(4) ? 1u << below(w) : random_word() & mask_of(w));
    }
  }
}

/* Some of the special cases that a random matrix does not have */
static void change_matrix(int k, int m)
{
  int i, j, row;

  if (one_in(5)) { /* no source in two rows */
    for (j = 0; j < k; j++) {
      row = below(m);
      for (i = 0; i < m; i++) {
        if (i != row) matrix[i * k + j] = 0;
      }
    }
  }
  if (one_in(4)) { /* a source that nobody wants */
    j = below(k);
    for (i = 0; i < m; i++) {
      matrix[i * k + j] = 0;
    }
  }
  if (one_in(8)) { /* a row of zeros */
    row = below(m);
    for (j = 0; j < k; j++) {
      matrix[row * k + j] = 0;
    }
  }
}

/* As gf_complete.h says: row by row, and in each row first the ones */
static void expect_products(const field_t *f, int k, int m, char **src, char **dest, int bytes)
{
  int i, j, products, begun, factor;

  for (i = 0; i < m; i++) {
    begun = 0;
    for (products = 0; products < 2; products++) {
      for (j = 0; j < k; j++) {
        factor = matrix[i * k + j];
        if (factor == 0 || (factor != 1) != products) continue;
        if (products) {
          multiply_reference(f->w, f->poly, factor, expected_region(src[j]),
                             expected_region(dest[i]), bytes, begun);
        } else {
          xor_reference(expected_region(src[j]), expected_region(dest[i]), bytes, begun);
        }
        begun = 1;
      }
    }
  }
}

static void test_multiply_regions(const field_t *f, int k, int m, int bytes)
{
  const int word = (f->w == 4) ? 1 : f->w / 8, align = f->any_alignment ? word : 16;
  const int offset = below(align / word) * word;
  char *src[SOURCES], *dest[DESTINATIONS];
  int i, j, used;

  sprintf(call, "gf_multiply_regions(%s, k=%d, m=%d, bytes=%d)", f->name, k, m, bytes);
  for (i = 0; i < m; i++) {
    dest[i] = make_region(i, bytes, align, offset);
  }
  for (j = 0; j < k; j++) {
    src[j] = make_region(m + j, bytes, align, offset);
    used = 0;
    for (i = 0; i < m; i++) {
      used |= matrix[i * k + j];
    }
    if (!used && one_in(2)) {
      src[j] = NULL;
    } else if (j > 0 && src[j - 1] != NULL && one_in(20)) {
      src[j] = src[j - 1];
    }
  }
  while (one_in(8)) {
    src[below(k)] = dest[below(m)];
  }
  if (one_in(20)) dest[below(m)] = dest[below(m)];

  expect_products(f, k, m, src, dest, bytes);
  gf_multiply_regions(&field[f - field].gf, k, m, matrix, src, dest, bytes);
  compare_areas(m + k);
}

static void random_multiply_regions(void)
{
  const field_t *f = &field[below(fields)];
  int k = 1 + below(one_in(4) ? SOURCES : 12), m = 1 + below(DESTINATIONS), bytes, zeros, ones;

  if (!f->kernels && !one_in(3)) f = &field[below(fields)];
  zeros = below(3) * 40;
  ones = below(3) * 25;
  if (one_in(6)) ones = 100 - zeros;
  bytes = random_size((f->w == 4) ? 1 : f->w / 8);
  if (one_in(15)) bytes = 16384 + below(LONGEST / 4 - 4096) * 4; /* the kernels work in pieces */
  if (k * m > 100) bytes = bytes % 4000 / 4 * 4;
  random_matrix(f->w, k * m, zeros, ones);
  change_matrix(k, m);
  if (zeros + ones == 100 && one_in(2)) bytes = below(3000); /* without products any size will do */
  test_multiply_regions(f, k, m, bytes);
}

/* The kernels take 16 or 32 sources at a time */
static void test_many_sources(void)
{
  static const int parity[] = {32, 33, 64, 65, 80};
  int f, unused, j;
  size_t i;

  for (i = 0; i < sizeof(parity) / sizeof(parity[0]); i++) {
    random_matrix(8, parity[i], 0, 100);
    test_multiply_regions(&field[below(fields)], parity[i], 1, 1000);
  }
  for (unused = 16; unused <= 64; unused += 16) {
    f = below(fields);
    random_matrix(field[f].w, 2 * SOURCES, 0, 40);
    for (j = 0; j < unused; j++) {
      matrix[j] = matrix[SOURCES + j] = 0;
    }
    test_multiply_regions(&field[f], SOURCES, 2, 1000);
  }
}

/* A destination and its sources.  It may be the first one of them, or the first two. */
static void random_group(char **group, int sources, char **regions, int n)
{
  int i, may_be_dest = 1;

  group[0] = regions[below(n)];
  for (i = 1; i <= sources; i++) {
    do {
      group[i] = regions[below(n)];
    } while (group[i] == group[0] && !may_be_dest);
    may_be_dest = (i == 1 && group[1] == group[0]);
  }
}

static void random_xor_regions(void)
{
  enum { REGIONS = 14, GROUPS = 12, MOST = 12 };
  const int n = 2 + below(REGIONS - 1), groups = 1 + below(GROUPS), packets = 1 + below(4);
  const int bytes = 1 + below(one_in(3) ? 300 : LONGEST / 4);
  const int stride = one_in(2) ? bytes : bytes + below(LONGEST / packets - bytes + 1);
  const int total = stride * packets - (one_in(2) ? 0 : below(stride)); /* the same packets */
  int sources[GROUPS], g, i, at;
  char *start[REGIONS], *regions[GROUPS * (1 + MOST)], **group = regions;
  uint8_t sum[LONGEST];

  sprintf(call, "gf_xor_regions(groups=%d, bytes=%d, stride=%d, total=%d)", groups, bytes, stride,
          total);
  for (i = 0; i < n; i++) {
    start[i] = make_region(i, stride * (packets - 1) + bytes, 1, 0);
  }
  for (g = 0; g < groups; g++) {
    sources[g] = 1 + below(MOST);
    random_group(group, sources[g], start, n);
    group += 1 + sources[g];
  }
  for (at = 0; at < total; at += stride) {
    group = regions;
    for (g = 0; g < groups; g++) {
      for (i = 1; i <= sources[g]; i++) {
        xor_reference(expected_region(group[i]) + at, sum, bytes, i > 1);
      }
      memcpy(expected_region(group[0]) + at, sum, bytes);
      group += 1 + sources[g];
    }
  }
  gf_xor_regions(groups, sources, regions, bytes, stride, total);
  compare_areas(n);
}

static void random_raid6_regions(void)
{
  const int w = 8 << below(3), word = w / 8, k = 1 + below(one_in(4) ? 60 : 12);
  const int bytes = random_size(word), align = gf_cpu_supports_riscv_rvv ? word : 16;
  const int offset = below(align / word) * word;
  const uint32_t poly = 1 | (random_word() & mask_of(w));
  char *region[62], **src = region + 2, *p, *q;
  uint8_t *sum_p, *sum_q;
  gf_t times_two;
  int j;

  sprintf(call, "gf_raid6_regions(w=%d, poly=%x, k=%d, bytes=%d)", w, poly, k, bytes);
  if (!gf_init_hard(&times_two, w, GF_MULT_BYTWO_b, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, poly, 0,
                    0, NULL, NULL)) {
    gf_error();
    exit(2);
  }
  for (j = 0; j < k + 2; j++) {
    region[j] = make_region(j, bytes, align, offset);
  }
  if (one_in(8)) region[below(k + 2)] = region[below(k + 2)];
  p = region[0];
  q = region[1];
  sum_p = expected_region(p);
  sum_q = expected_region(q);
  for (j = 0; j < k; j++) {
    xor_reference(expected_region(src[j]), sum_p, bytes, j > 0);
  }
  xor_reference(expected_region(src[k - 1]), sum_q, bytes, 0);
  for (j = k - 2; j >= 0; j--) {
    multiply_reference(w, poly, 2, sum_q, sum_q, bytes, 0);
    xor_reference(expected_region(src[j]), sum_q, bytes, 1);
  }
  gf_raid6_regions(&times_two, k, src, p, q, bytes);
  compare_areas(k + 2);
  gf_free(&times_two, 0);
}

static void random_multiply_region(void)
{
  field_t *f = &field[below(fields)];
  const int word = (f->w == 4) ? 1 : f->w / 8, bytes = random_size(word), add = one_in(2);
  const int align = f->any_alignment ? word : 16, offset = below(align / word) * word;
  char *src = make_region(0, bytes, align, offset), *dest = make_region(1, bytes, align, offset);

  if (one_in(4)) dest = src;
  random_matrix(f->w, 1, 5, 5);
  sprintf(call, "multiply_region(%s, factor=%x, bytes=%d, add=%d)", f->name, matrix[0], bytes, add);
  multiply_reference(f->w, f->poly, matrix[0], expected_region(src), expected_region(dest), bytes,
                     add);
  f->gf.multiply_region.w32(&f->gf, src, dest, matrix[0], bytes, add);
  compare_areas(2);
}

/* With the largest number of the field, which is -1 for w = 32 */
static void test_largest_factor(void)
{
  int f, k;

  for (f = 0; f < fields; f++) {
    for (k = 1; k <= 2; k++) {
      matrix[0] = matrix[1] = (int) mask_of(field[f].w);
      test_multiply_regions(&field[f], k, 1, 1000);
    }
  }
}

static void run_case(int number)
{
  int i;

  this_case = number;
  random_state = seed * 1000003 + (unsigned) number;
  for (i = 0; i < 4; i++) {
    random_word();
  }
  if (number == 0) {
    test_many_sources();
    test_largest_factor();
    return;
  }
  switch (below(5)) {
    case 0:
      random_xor_regions();
      break;
    case 1:
      random_raid6_regions();
      break;
    case 2:
      random_multiply_region();
      break;
    default:
      random_multiply_regions();
      break;
  }
}

int main(int argc, char **argv)
{
  int i, f;

  if (argc > 4 || (argc > 1 && (argv[1][0] < '0' || argv[1][0] > '9'))) {
    printf("usage: gf_regions_test [seed] [cases] [case]\n");
    return 2;
  }
  if (argc > 1) seed = strtoull(argv[1], NULL, 0);
  if (argc > 2) cases = atoi(argv[2]);

  gf_cpu_identify();
  allocate_areas();
  add_fields();
  for (f = 0; f < fields; f++) {
    sprintf(call, "gf_regions_in_one_pass(%s)", field[f].name);
    check(gf_regions_in_one_pass(&field[f].gf) == field[f].kernels, "should return",
          field[f].kernels);
  }
  if (argc > 3) {
    run_case(atoi(argv[3]));
  } else {
    for (i = 0; i < cases; i++) {
      run_case(i);
    }
  }
  printf("gf_regions_test: vector kernels: %s, seed %llu, %d cases, %d comparisons, %d failed\n",
         gf_cpu_supports_riscv_rvv ? "yes" : "no", seed, (argc > 3) ? 1 : cases, comparisons,
         failed);
  return failed != 0;
}

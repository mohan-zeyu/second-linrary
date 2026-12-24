/*
 * regions_check [cases] [seed]
 *
 * gf_multiply_regions(), gf_xor_regions() and gf_raid6_regions() called directly, as gf_complete.h describes them, with random
 * arguments that jerasure never passes: other polynomials, more than 32 sources, rows and columns of zeros, long rows of ones with a
 * product or without one, NULL for a source that is not used, a destination that is also a source, pointers and sizes that are no whole words.  Also multiply_region() of the same
 * fields.  Compared: the return value, and every byte of every region and around it, with a reference that multiplies bit by bit.
 * Most regions end or begin at an inaccessible page.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "gf_complete.h"
#include "gf_cpu.h"

static uint64_t st;
static uint32_t rnd(void) { st = st * 6364136223846793005ULL + 1442695040888963407ULL; return (uint32_t) (st >> 32); }
static int below(int n) { return (int) (rnd() % (uint32_t) n); }

static int checks, failures;
static char what[200];          /* the call under test */
static void check(int good, const char *problem, int number)
{
  checks++;
  if (good) return;
  if (++failures < 30) printf("FAILED %s: %s %d\n", what, problem, number);
}

/* Areas of memory between two inaccessible pages, and what they should contain */
#define PAGE 4096
#define LONGEST (20 * 1024)
#define SPAN (LONGEST + PAGE)
#define AREAS 100
static uint8_t *area[AREAS], *want[AREAS];

static void fill(int a)
{
  for (int i = 0; i < SPAN; i += 4) { uint32_t r = rnd(); memcpy(area[a] + i, &r, 4); }
  memcpy(want[a], area[a], SPAN);
}
/* n bytes in an area: at its end, at its beginning or anywhere */
static uint8_t *place(int a, int n, int align)
{
  int at = below(4);
  at = (at == 0) ? 0 : (at == 1) ? below(SPAN - n + 1) : SPAN - n;
  return area[a] + at / align * align;
}
static uint8_t *wanted(int a, const void *p) { return want[a] + ((const uint8_t *) p - area[a]); }
static void compare(int a) { check(memcmp(area[a], want[a], SPAN) == 0, "wrong bytes in region", a); }

static uint32_t mask(int w) { return (w == 32) ? 0xffffffffu : (1u << w) - 1; }
static uint32_t multiply(int w, uint32_t poly, uint32_t a, uint32_t b)
{
  uint32_t p = 0;
  for (; b != 0; b >>= 1) {
    if (b & 1) p ^= a;
    a = ((a << 1) ^ ((a >> (w-1) & 1) ? poly : 0)) & mask(w);
  }
  return p;
}
/* to ^= c * from */
static void add_product(int w, uint32_t poly, uint32_t c, const uint8_t *from, uint8_t *to, int bytes)
{
  uint32_t product[8][16], a, sum;
  int d, v, i, word = (w == 4) ? 1 : w / 8;

  for (d = 0; d < word * 2; d++) {
    for (v = 0; v < 16; v++) product[d][v] = (w == 4) ? multiply(4, poly, c, v) << (4*d) : multiply(w, poly, c, (uint32_t) v << (4*d));
  }
  for (i = 0; i < bytes; i += word) {
    a = 0;
    memcpy(&a, from + i, word);
    for (sum = 0, d = 0; d < word * 2; d++) sum ^= product[d][a >> (4*d) & 15];
    memcpy(&a, to + i, word);
    a ^= sum;
    memcpy(to + i, &a, word);
  }
}

static struct { int w, kernels, any_alignment; uint32_t poly; gf_t gf; char name[60]; } field[100];
static int fields;
static void add_field(int w, uint32_t poly, int mult, int region, int arg1, int arg2, int kernels)
{
  static const uint32_t standard[33] = { [4] = 0x3, [8] = 0x1d, [16] = 0x100b, [32] = 0x400007 };
  int f = fields++;

  if (!gf_init_hard(&field[f].gf, w, mult, region, GF_DIVIDE_DEFAULT, poly, arg1, arg2, NULL, NULL)) { gf_error(); exit(2); }
  if (field[f].gf.multiply.w32 == NULL) { fields--; return; }          /* on x86, upstream forgot some polynomials with high bits */
  field[f].w = w;
  field[f].poly = (poly ? poly : standard[w]) & mask(w);
  field[f].kernels = kernels && gf_cpu_supports_riscv_rvv;
  field[f].any_alignment = gf_cpu_supports_riscv_rvv && region != GF_REGION_NOSIMD && (mult == GF_MULT_DEFAULT || arg2 == 4);
  sprintf(field[f].name, "w=%d polynomial %x method %d,%d,%d,%d", w, poly, mult, region, arg1, arg2);
}
static void add_fields(int w, int n, const uint32_t *poly)
{
  for (int i = 0; i < n; i++) {
    add_field(w, poly[i], GF_MULT_DEFAULT, GF_REGION_DEFAULT, 0, 0, w >= 8);
    if (w == 4) continue;
    add_field(w, poly[i], GF_MULT_SPLIT_TABLE, GF_REGION_DEFAULT, w, 4, 1);
    add_field(w, poly[i], GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, w, 4, 0);
    add_field(w, poly[i], GF_MULT_BYTWO_b, GF_REGION_DEFAULT, 0, 0, 0);
    if (w > 8) add_field(w, poly[i], GF_MULT_SPLIT_TABLE, GF_REGION_DEFAULT, 8, w, 0);
  }
}

static int random_size(int word)
{
  int n;
  switch (below(6)) {
    case 0: n = below(200); break;
    case 1: n = below(LONGEST); break;
    case 2: n = 4096 * (1 + below(4)) + below(9) * word - 4 * word; break;
    case 3: n = 64 * (1 + below(30)) + below(9) * word - 4 * word; break;
    default: n = below(3000); break;
  }
  return n / word * word;
}

static uint32_t random_coefficient(int w, int zeros, int ones)
{
  int r = below(100);
  return (r < zeros) ? 0 : (r < zeros + ones) ? 1 : (below(4) == 0) ? 1u << below(w) : rnd() & mask(w);
}

/* parity = 0: anything, or the XOR of so many sources; unused: nobody wants so many sources at the beginning */
static void multiply_regions(int parity, int unused)
{
  static int matrix[6 * 80];
  int f, w, k, m, bytes, i, j, c, any, zeros = below(3) * 40, ones = below(3) * 25, own, many, expected, result;
  char *src[80], *dest[6];

  do f = below(fields); while (field[f].w == 4 || (!field[f].kernels && below(3)));
  w = field[f].w;
  m = 1 + below(6);
  k = 1 + below(below(4) ? 12 : 80);
  if (below(6) == 0) { ones = 100 - zeros; if (below(2)) m = 1; }                      /* parity, or zeros and ones */
  own = below(5) == 0;
  many = parity || below(8) == 0;                                                      /* ones, and maybe a few products */
  if (many) { k = parity ? parity : 17 + below(64); m = parity ? 1 : 1 + below(2); zeros = own = 0; ones = 100; }
  if (unused) k = unused + 1 + below(80 - unused);
  bytes = below(15) ? random_size(w / 8) : (16384 + below(LONGEST - 16384)) / 4 * 4;      /* several rows of long regions: in pieces */
  if (k * m > 100) bytes = bytes % 4000 / (w / 8) * (w / 8);
  expected = field[f].kernels;
  if (below(20) == 0 && w > 8) { bytes += 1; expected = 0; }

  for (i = 0; i < k*m; i++) matrix[i] = (int) random_coefficient(w, zeros, ones);
  if (many && !parity) for (i = below(4); i > 0; i--) matrix[below(k*m)] = (int) random_coefficient(w, 0, 0);
  if (own) for (j = 0; j < k; j++) for (c = below(m), i = 0; i < m; i++) if (i != c) matrix[i*k + j] = 0;       /* no source in two rows */
  if (below(4) == 0 && !parity) for (j = below(k), i = 0; i < m; i++) matrix[i*k + j] = 0;
  for (i = 0; i < m; i++) for (j = 0; j < unused; j++) matrix[i*k + j] = 0;
  for (i = 0; i < m; i++) {
    for (any = 0, j = 0; j < k; j++) any |= matrix[i*k + j];
    if (any == 0 && below(8)) any = matrix[i*k + unused + below(k - unused)] = 1;
    if (any == 0) expected = 0;
  }
  sprintf(what, "gf_multiply_regions(%s, k=%d m=%d bytes=%d)", field[f].name, k, m, bytes);
  for (i = 0; i < m; i++) { fill(i); dest[i] = (char *) place(i, bytes, 1); }
  for (j = 0; j < k; j++) {
    for (any = 0, i = 0; i < m; i++) any |= matrix[i*k + j];
    if (any == 0 && below(2)) { src[j] = NULL; continue; }
    if (j > 0 && src[j-1] != NULL && below(20) == 0) { src[j] = src[j-1]; continue; }      /* one buffer for two sources */
    fill(m + j);
    src[j] = (char *) place(m + j, bytes, 1);
  }
  if (below(12) == 0) { src[below(k)] = dest[below(m)]; expected = 0; }

  result = gf_multiply_regions(&field[f].gf, k, m, matrix, src, dest, bytes);
  check(result == expected, "returned", result);
  if (result && expected) {
    for (i = 0; i < m; i++) {
      memset(wanted(i, dest[i]), 0, bytes);
      for (j = 0; j < k; j++) {
        if (matrix[i*k + j]) add_product(w, field[f].poly, (uint32_t) matrix[i*k + j], (uint8_t *) src[j], wanted(i, dest[i]), bytes);
      }
    }
  }
  for (i = 0; i < m + k; i++) if (i < m || src[i-m] != NULL) compare(i);
}

static void xor_regions(void)
{
  int n = 2 + below(12), groups = 1 + below(12), packets = 1 + below(4), bytes = 1 + below(below(3) ? LONGEST / 4 : 300);
  int stride, total, g, i, j, at, c = 0, result;
  int sources[12], number[12 * 12];
  char *regions[12 * 12];
  uint8_t *start[14], sum[LONGEST];

  stride = below(2) ? bytes : bytes + below(LONGEST / packets - bytes + 1);
  total = stride * packets;
  for (i = 0; i < n; i++) { fill(i); start[i] = place(i, total - stride + bytes, 1); }
  for (g = 0; g < groups; g++) {
    sources[g] = 1 + below(11);
    for (i = 0; i <= sources[g]; i++) { number[c] = below(n); regions[c] = (char *) start[number[c]]; c++; }
  }
  sprintf(what, "gf_xor_regions(%d groups, %d regions, bytes=%d stride=%d total=%d)", groups, n, bytes, stride, total);
  result = gf_xor_regions(groups, sources, regions, bytes, stride, total);
  check(result == gf_cpu_supports_riscv_rvv, "returned", result);
  if (result) {
    for (at = 0; at < total; at += stride) {
      for (c = 0, g = 0; g < groups; g++) {
        memset(sum, 0, bytes);
        for (i = 1; i <= sources[g]; i++) for (j = 0; j < bytes; j++) sum[j] ^= wanted(number[c+i], start[number[c+i]])[at + j];
        memcpy(wanted(number[c], start[number[c]]) + at, sum, bytes);
        c += sources[g] + 1;
      }
    }
  }
  for (i = 0; i < n; i++) compare(i);
}

static void raid6_regions(void)
{
  int w = 8 << below(3), k = 1 + below(below(4) ? 12 : 60), word = w / 8, bytes = random_size(word), odd = below(4) == 0;
  int i, j, expected = gf_cpu_supports_riscv_rvv, result;
  uint32_t poly = rnd() & mask(w), power = 1;
  char *region[62];                                                                     /* P, Q and the sources */
  uint8_t *p, *q;

  if (odd && below(2)) bytes += below(word);
  for (j = 0; j < k + 2; j++) {
    fill(j);
    region[j] = (char *) place(j, bytes, (odd && below(3) == 0) ? 1 : word);
    if ((((uintptr_t) region[j] | bytes) % word) != 0) expected = 0;                    /* whole, aligned words only */
  }
  sprintf(what, "gf_raid6_regions(w=%d polynomial %x k=%d bytes=%d)", w, poly, k, bytes);
  result = gf_raid6_regions(w, poly, k, region + 2, region[0], region[1], bytes);
  check(result == expected, "returned", result);
  if (result && expected) {
    p = wanted(0, region[0]);
    q = wanted(1, region[1]);
    memset(p, 0, bytes);
    memset(q, 0, bytes);
    for (j = 2; j < k + 2; j++) {
      for (i = 0; i < bytes; i++) p[i] ^= (uint8_t) region[j][i];
      add_product(w, poly, power, (uint8_t *) region[j], q, bytes);
      power = multiply(w, poly, power, 2);
    }
  }
  for (j = 0; j < k + 2; j++) compare(j);
}

static void multiply_region(void)
{
  int f = below(fields), w = field[f].w, word = (w == 4) ? 1 : w / 8, bytes = random_size(word), xor = below(2), in_place = below(4) == 0;
  uint32_t c = random_coefficient(w, 5, 5);
  uint8_t *from, *to, *source = malloc(bytes + 1);

  fill(0); fill(1);
  if (field[f].any_alignment) {
    from = place(0, bytes, word);
    to = place(1, bytes, word);
  } else {                                  /* the other methods want pointers that are equal modulo 16 */
    int offset = below(16 / word) * word;
    from = place(0, bytes + 16, 16) + offset;
    to = place(1, bytes + 16, 16) + offset;
  }
  if (in_place) to = from;
  memcpy(source, from, bytes);
  sprintf(what, "multiply_region(%s, by %x bytes=%d xor=%d in place=%d)", field[f].name, c, bytes, xor, in_place);
  field[f].gf.multiply_region.w32(&field[f].gf, from, to, c, bytes, xor);
  if (!xor) memset(wanted(!in_place, to), 0, bytes);
  add_product(w, field[f].poly, c, source, wanted(!in_place, to), bytes);
  compare(0);
  compare(1);
  free(source);
}

int main(int argc, char **argv)
{
  static const uint32_t p4[] = { 0, 0x19 }, p8[] = { 0, 0x11b, 0x187, 0x1f5 }, p16[] = { 0, 0x1002d, 0x1a801, 0x18005 },
                        p32[] = { 0, 0xc5, 0x04c11db7, 0x80000057 };
  int cases = (argc > 1) ? atoi(argv[1]) : 1000, c, f;

  st = (argc > 2) ? strtoull(argv[2], NULL, 0) : 1;
  for (c = 0; c < 10; c++) rnd();
  for (c = 0; c < AREAS; c++) {
    uint8_t *p = mmap(NULL, SPAN + 2 * PAGE, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED || mprotect(p + PAGE, SPAN, PROT_READ | PROT_WRITE)) { perror("mmap"); return 2; }
    area[c] = p + PAGE;
    want[c] = malloc(SPAN);
  }
  gf_cpu_identify();
  add_fields(4, 2, p4);
  add_fields(8, 4, p8);
  add_fields(16, 4, p16);
  add_fields(32, 4, p32);
  for (f = 0; f < fields; f++) {
    sprintf(what, "gf_multiply_regions(%s) with k = m = 0", field[f].name);
    c = gf_multiply_regions(&field[f].gf, 0, 0, NULL, NULL, NULL, 0);
    check(c == field[f].kernels, "returned", c);
  }
  multiply_regions(33, 0);                             /* the kernels take lists of 16 or 32 sources */
  multiply_regions(65, 0);
  multiply_regions(80, 0);
  for (c = 0; c < 9; c++) multiply_regions(0, 32 + c * 4);
  for (c = 0; c < cases; c++) {
    switch (below(5)) {
      case 0: xor_regions(); break;
      case 1: raid6_regions(); break;
      case 2: multiply_region(); break;
      default: multiply_regions(0, 0); break;
    }
  }
  printf("regions_check: %d cases, %d checks, %d failed, vector kernels: %s\n", cases, checks, failures, gf_cpu_supports_riscv_rvv ? "yes" : "no");
  return failures != 0;
}

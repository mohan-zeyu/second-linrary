/*
 * ec_setup: the functions of jerasure that prepare encoding and decoding, and the small region functions that ec_shapes does not call, one
 * kind per run, repeated.  They have no vector code; bench/counts.py upstream compares them with upstream's.
 *
 *   ec_setup <function> <k> <m> <w> <bytes> <repetitions>
 *
 *   vandermonde, cauchy     reed_sol_vandermonde_coding_matrix, cauchy_good_general_coding_matrix
 *   invert                  jerasure_invert_matrix of a k x k Cauchy matrix
 *   smart, dumb             the schedule of the bit matrix of cauchy_good
 *   cache                   jerasure_generate_schedule_cache of the same (m = 2)
 *   parity                  jerasure_do_parity over k regions
 *   double                  reed_sol_galois_wNN_region_multby_2
 *
 * Prints a number made of the results of one more call: two versions of the library must agree on it.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "jerasure.h"
#include "reed_sol.h"
#include "cauchy.h"
#include "galois.h"

#define MAXDEV 64

static int k, m, w, bytes, *matrix, *bitmatrix, square[MAXDEV * MAXDEV], work[MAXDEV * MAXDEV], inverse[MAXDEV * MAXDEV];
static char *dev[MAXDEV];
static uint32_t sum;
static int check;         /* not while the calls are counted */

static void add(const int *a, int n) { if (check) for (int i = 0; i < n; i++) sum = sum * 31 + (uint32_t) a[i]; }
static void add_matrix(int *a) { add(a, k * m); free(a); }
static void add_schedule(int **s) { if (check) for (int i = 0; s[i][0] >= 0; i++) add(s[i], 5); jerasure_free_schedule(s); }

static void vandermonde(void) { add_matrix(reed_sol_vandermonde_coding_matrix(k, m, w)); }
static void cauchy(void) { add_matrix(cauchy_good_general_coding_matrix(k, m, w)); }
static void invert(void)
{
  int rc;
  memcpy(work, square, sizeof(int) * k * k);
  rc = jerasure_invert_matrix(work, inverse, k, w);
  add(&rc, 1); add(inverse, k * k);
}
static void smart(void) { add_schedule(jerasure_smart_bitmatrix_to_schedule(k, m, w, bitmatrix)); }
static void dumb(void) { add_schedule(jerasure_dumb_bitmatrix_to_schedule(k, m, w, bitmatrix)); }
static void cache(void)
{
  int ***c = jerasure_generate_schedule_cache(k, m, w, bitmatrix, 1), i;
  for (i = 0; check && c[1][i][0] >= 0; i++) add(c[1][i], 5);          /* devices 0 and 1 are lost */
  jerasure_free_schedule_cache(k, m, c);
}
static void parity(void) { jerasure_do_parity(k, dev, dev[k], bytes); }
static void times_2(void)
{
  if (w == 8) reed_sol_galois_w08_region_multby_2(dev[0], bytes);
  else if (w == 16) reed_sol_galois_w16_region_multby_2(dev[0], bytes);
  else reed_sol_galois_w32_region_multby_2(dev[0], bytes);
}

static const struct { const char *name; void (*call)(void); } functions[] = {
  { "vandermonde", vandermonde }, { "cauchy", cauchy }, { "invert", invert }, { "smart", smart }, { "dumb", dumb }, { "cache", cache },
  { "parity", parity }, { "double", times_2 } };

int main(int argc, char **argv)
{
  size_t f, i;
  int d, j;

  if (argc != 7) { fprintf(stderr, "usage: %s function k m w bytes repetitions\n", argv[0]); return 2; }
  k = atoi(argv[2]); m = atoi(argv[3]); w = atoi(argv[4]); bytes = atoi(argv[5]);
  for (f = 0; f < sizeof functions / sizeof *functions && strcmp(argv[1], functions[f].name); f++) ;
  if (f == sizeof functions / sizeof *functions || k + m > MAXDEV) { fprintf(stderr, "unknown function or bad shape\n"); return 2; }

  matrix = cauchy_good_general_coding_matrix(k, m, w);
  bitmatrix = jerasure_matrix_to_bitmatrix(k, m, w, matrix);
  for (d = 0; d < k * k; d++) square[d] = galois_single_divide(1, (d / k) ^ (k + d % k), w);
  for (d = 0; d < k + m; d++) {
    void *p;
    uint32_t x = d * 2654435761u + 1;
    if (posix_memalign(&p, 4096, (size_t) bytes + 1)) return 3;
    for (dev[d] = p, j = 0; j < bytes; j++) { x = x * 1103515245u + 12345; dev[d][j] = (char) (x >> 16); }
  }
  for (i = strtoul(argv[6], NULL, 10); i > 0; i--) functions[f].call();
  check = 1;
  functions[f].call();
  for (d = 0; d < k + m; d++) for (j = 0; j < bytes; j++) sum = sum * 31 + (uint32_t) dev[d][j];
  printf("%s k=%d m=%d w=%d bytes=%d: %08x\n", argv[1], k, m, w, bytes, (unsigned) sum);
  return 0;
}

/* alloc_check.c - jerasure when memory runs out.

   Every function that allocates is called again and again, and each time another one of its allocations fails.  It has to report the
   error, or to do without that memory and give the right result.  Nothing may leak, and nothing may crash.

     alloc_check [cases [seed]]        exit status 1 if something is wrong

   Linked with -Wl,--wrap=malloc,--wrap=calloc,--wrap=free. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "jerasure.h"
#include "reed_sol.h"
#include "cauchy.h"
#include "liberation.h"
#include "galois.h"

#define MAX 120                          /* devices */
#define SIZE 8192

void *__real_malloc(size_t n);
void *__real_calloc(size_t n, size_t s);
void __real_free(void *p);
static long left = -1;                   /* the allocation that fails, counted from the next one; -1: none */
static long calls, live;                 /* allocations since the start of the call, blocks in use */

static void *watch(void *p) { if (p != NULL) live++; return p; }
static int fails(void) { calls++; return left >= 0 && left-- == 0; }
void *__wrap_malloc(size_t n) { return fails() ? NULL : watch(__real_malloc(n)); }
void *__wrap_calloc(size_t n, size_t s) { return fails() ? NULL : watch(__real_calloc(n, s)); }
void __wrap_free(void *p) { if (p != NULL) live--; __real_free(p); }

static int k, m, w, size, packetsize, rowk, *matrix, *bits, **operations, erasures[MAX+1], ids[MAX];
static char *dev[MAX], *want[MAX];

/* 1: done, 0: the function has reported an error */
static int freed(void *p) { int done = p != NULL; free(p); return done; }
static int schedule(int **s) { if (s == NULL) return 0; jerasure_free_schedule(s); return 1; }
static int dumb(void) { return schedule(jerasure_dumb_bitmatrix_to_schedule(k, m, w, bits)); }
static int smart(void) { return schedule(jerasure_smart_bitmatrix_to_schedule(k, m, w, bits)); }
static int cache(void)
{
  int ***c = jerasure_generate_schedule_cache(k, m, w, bits, 1), done = 1;

  if (c == NULL) return 0;
  /* a schedule for which there was no memory is missing: the decoder must say so */
  if (jerasure_schedule_decode_cache(k, m, w, c, erasures, dev, dev+k, size, packetsize) != 0) done = 0;
  jerasure_free_schedule_cache(k, m, c);
  return done;
}
static int lazy_dumb(void) { return jerasure_schedule_decode_lazy(k, m, w, bits, erasures, dev, dev+k, size, packetsize, 0) == 0; }
static int lazy_smart(void) { return jerasure_schedule_decode_lazy(k, m, w, bits, erasures, dev, dev+k, size, packetsize, 1) == 0; }
static int bitmatrix_decode(void) { return jerasure_bitmatrix_decode(k, m, w, bits, 0, erasures, dev, dev+k, size, packetsize) == 0; }
static int matrix_decode(void) { return jerasure_matrix_decode(k, m, w, matrix, rowk, erasures, dev, dev+k, size) == 0; }
static int parity(void) { jerasure_do_parity(k, dev, dev[k], size); return 1; }
static int bitmatrix_encode(void) { jerasure_bitmatrix_encode(k, m, w, bits, dev, dev+k, size, packetsize); return 1; }
static int matrix_encode(void) { jerasure_matrix_encode(k, m, w, matrix, dev, dev+k, size); return 1; }
static int schedule_encode(void) { jerasure_schedule_encode(k, m, w, operations, dev, dev+k, size, packetsize); return 1; }
static int matrix_dotprod(void)
{ int i; for (i = 0; i < m; i++) jerasure_matrix_dotprod(k, w, matrix+i*k, ids, k+i, dev, dev+k, size); return 1; }
static int bitmatrix_dotprod(void)
{ int i; for (i = 0; i < m; i++) jerasure_bitmatrix_dotprod(k, w, bits+i*k*w*w, ids, k+i, dev, dev+k, size, packetsize); return 1; }
static int product(void) { return freed(jerasure_matrix_multiply(matrix, matrix, m, k, k < m ? k : m, k, w)); }
static int bitmatrix(void) { return freed(jerasure_matrix_to_bitmatrix(k, m, w, matrix)); }
static int vandermonde(void) { return freed(reed_sol_vandermonde_coding_matrix(k, m, w)); }
static int r6(void) { return freed(reed_sol_r6_coding_matrix(k, w)); }
static int cauchy_good(void) { return freed(cauchy_good_general_coding_matrix(k, m, w)); }
static int cauchy_original(void) { return freed(cauchy_original_coding_matrix(k, m, w)); }
static int liberation(void) { return freed(liberation_coding_bitmatrix(k < 7 ? k : 7, 7)); }
static int blaum_roth(void) { return freed(blaum_roth_coding_bitmatrix(k < 6 ? k : 6, 6)); }
static int liber8tion(void) { return freed(liber8tion_coding_bitmatrix(k < 8 ? k : 8)); }

#define WORDS 1                          /* only for w = 8, 16 and 32 */
#define RAID6 2                          /* only for m = 2 */
static struct { const char *name; int (*call)(void); int needs; char code; long refused, managed; } what[] = {
  /* code: the regions are those of 'm' matrix, 'b' bit matrix, 'p' parity; capitals: of a decoder */
  { "dumb schedule", dumb, 0, 0, 0, 0 }, { "smart schedule", smart, 0, 0, 0, 0 }, { "schedule cache", cache, RAID6, 'B', 0, 0 },
  { "schedule_decode_lazy, dumb", lazy_dumb, 0, 'B', 0, 0 }, { "schedule_decode_lazy, smart", lazy_smart, 0, 'B', 0, 0 },
  { "bitmatrix_decode", bitmatrix_decode, 0, 'B', 0, 0 }, { "matrix_decode", matrix_decode, WORDS, 'M', 0, 0 },
  { "do_parity", parity, 0, 'p', 0, 0 }, { "bitmatrix_encode", bitmatrix_encode, 0, 'b', 0, 0 }, { "matrix_encode", matrix_encode, WORDS, 'm', 0, 0 },
  { "bitmatrix_dotprod", bitmatrix_dotprod, 0, 'b', 0, 0 }, { "matrix_dotprod", matrix_dotprod, WORDS, 'm', 0, 0 },
  { "schedule_encode", schedule_encode, 0, 'b', 0, 0 },
  { "matrix_multiply", product, 0, 0, 0, 0 }, { "matrix_to_bitmatrix", bitmatrix, 0, 0, 0, 0 }, { "vandermonde", vandermonde, 0, 0, 0, 0 },
  { "r6 matrix", r6, WORDS|RAID6, 0, 0, 0 }, { "cauchy_good", cauchy_good, 0, 0, 0, 0 }, { "cauchy_original", cauchy_original, 0, 0, 0, 0 },
  { "liberation", liberation, 0, 0, 0, 0 }, { "blaum_roth", blaum_roth, 0, 0, 0, 0 }, { "liber8tion", liber8tion, 0, 0, 0, 0 } };
#define N ((int) (sizeof what/sizeof *what))

static long checks, failed;
static void check(int ok, const char *text, int f, long n)
{
  checks++;
  if (ok) return;
  if (failed++ < 20) printf("FAILED %s: %s, allocation %ld, k=%d m=%d w=%d size=%d\n", what[f].name, text, n, k, m, w, size);
}

/* The right content of all devices, in want[]; those that the function has to make are destroyed in dev[] */
static void set_up(char code)
{
  int i, j;

  for (i = 0; i < k; i++) for (j = 0; j < size; j++) dev[i][j] = (char) rand();
  if (code == 'm' || code == 'M') jerasure_matrix_encode(k, m, w, matrix, dev, dev+k, size);
  if (code == 'b' || code == 'B') jerasure_bitmatrix_encode(k, m, w, bits, dev, dev+k, size, packetsize);
  if (code == 'p') for (j = 0; j < size; j++) for (dev[k][j] = 0, i = 0; i < k; i++) dev[k][j] ^= dev[i][j];
  for (i = 0; i < k+m; i++) memcpy(want[i], dev[i], size);
  if (code == 'M' || code == 'B') for (i = 0; erasures[i] >= 0; i++) memset(dev[erasures[i]], 0x55, size);
  if (code == 'm' || code == 'b') for (i = k; i < k+m; i++) memset(dev[i], 0x55, size);
  if (code == 'p') memset(dev[k], 0x55, size);
}

static void run(int f)
{
  long n, before;
  int i, done, missed;

  /* each of the first 40 allocations, then some of them: a schedule has one per operation */
  for (n = 0; ; n += (n < 40) ? 1 : 1+n/6+rand()%7) {
    if (what[f].code) set_up(what[f].code);
    before = live;
    calls = 0;
    left = n;
    done = what[f].call();
    missed = left < 0;
    left = -1;
    check(live == before, "blocks left behind", f, n);
    check(done || missed, "an error without a failure", f, n);
    if (done && what[f].code) {
      for (i = 0; i < k+m; i++) if (memcmp(dev[i], want[i], size) != 0) break;
      check(i == k+m, "wrong data", f, n);
    }
    if (!missed) return;
    if (done) what[f].managed++; else what[f].refused++;
  }
}

int main(int argc, char **argv)
{
  static const int widths[] = { 8, 8, 16, 32, 4, 3, 5, 7 };
  int cases = argc > 1 ? atoi(argv[1]) : 40, c, f, i, lost;

  srand(argc > 2 ? atoi(argv[2]) : 1);
  for (i = 0; i < MAX; i++) {
    ids[i] = i;
    dev[i] = (char *) malloc(SIZE);
    want[i] = (char *) malloc(SIZE);
    if (dev[i] == NULL || want[i] == NULL) return 2;
  }
  for (i = 0; i < 8; i++) if (galois_init_default_field(widths[i]) != 0) return 2;      /* without memory for a field, jerasure gives up */
  reed_sol_galois_w08_region_multby_2(dev[0], 64);

  for (c = 0; c < cases; c++) {
    w = widths[rand()%8];
    m = (c%3) ? 2 : 1+rand()%4;
    k = (c%5 == 4) ? 65+rand()%40 : 1+rand()%12;                    /* 65 and more: the lists do not fit on the stack */
    if (w < 8 && k+m > (1<<w)) k = (1<<w)-m;
    packetsize = 8*(1+rand()%4);
    size = packetsize*w*(1+rand()%3);
    if (size > SIZE) size = packetsize*w;
    rowk = 1;
    matrix = reed_sol_vandermonde_coding_matrix(k, m, w);
    if (matrix == NULL) return 2;
    bits = jerasure_matrix_to_bitmatrix(k, m, w, matrix);
    if (bits == NULL) return 2;
    operations = jerasure_smart_bitmatrix_to_schedule(k, m, w, bits);
    if (operations == NULL) return 2;
    lost = 1+rand()%m;
    for (i = 0; i < lost; ) {
      erasures[i] = rand()%(k+m);
      for (f = 0; erasures[f] != erasures[i]; f++) ;
      if (f == i) i++;
    }
    erasures[lost] = -1;
    for (f = 0; f < N; f++) {
      if ((what[f].needs & WORDS) && w != 8 && w != 16 && w != 32) continue;
      if ((what[f].needs & RAID6) && m != 2) continue;
      if (what[f].call == cache && k*w > 200) continue;                                  /* (k+m)^2/2 schedules */
      run(f);
    }
    free(matrix);
    free(bits);
    jerasure_free_schedule(operations);
  }
  for (f = 0; f < N; f++) printf("%-28s %6ld errors reported, %5ld times right without the memory\n", what[f].name, what[f].refused, what[f].managed);
  printf("alloc_check: %d cases, %ld checks, %ld failed\n", cases, checks, failed);
  return failed != 0;
}

/*
 * jerasure_check [cases] [seed]
 *
 * Every public function of jerasure that touches regions, against the unmodified upstream jerasure on scalar gf-complete code in
 * the same process (scripts/build.sh links that copy with all its symbols renamed to ref_*).  Random k, m, w, sizes, buffer
 * offsets, matrices (Vandermonde, Cauchy, RAID-6, random ones with zeros, ones and singular blocks) and erasures.  Compared: all
 * buffers with 64 guard bytes on both sides (or none on one side, where an inaccessible page begins), return values, decoding matrices,
 * statistics.
 * The functions that make coding matrices: the same matrices for every word size.
 * Buffers that serve for two devices, among them destinations that are also sources: the same results, right or wrong.
 * Devices that no row of the matrix mentions: their pointers may be NULL.
 * New behaviour, checked against a complete decode: the pointer of an erased device may be NULL, then it is not computed.
 */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "jerasure.h"
#include "reed_sol.h"
#include "cauchy.h"
#include "liberation.h"
#include "galois.h"
#include "gf_complete.h"
#include "gf_cpu.h"

#define R(type, name, args) extern type name args; extern type ref_##name args;
R(int, jerasure_make_decoding_bitmatrix, (int, int, int, int *, int *, int *, int *))
extern void ref_jerasure_matrix_encode(int, int, int, int *, char **, char **, int);
extern void ref_jerasure_bitmatrix_encode(int, int, int, int *, char **, char **, int, int);
extern void ref_jerasure_schedule_encode(int, int, int, int **, char **, char **, int, int);
extern int ref_jerasure_matrix_decode(int, int, int, int *, int, int *, char **, char **, int);
extern int ref_jerasure_bitmatrix_decode(int, int, int, int *, int, int *, char **, char **, int, int);
extern int ref_jerasure_schedule_decode_lazy(int, int, int, int *, int *, char **, char **, int, int, int);
extern int ref_jerasure_schedule_decode_cache(int, int, int, int ***, int *, char **, char **, int, int);
extern int ref_jerasure_make_decoding_matrix(int, int, int, int *, int *, int *, int *);
extern void ref_jerasure_matrix_dotprod(int, int, int *, int *, int, char **, char **, int);
extern void ref_jerasure_bitmatrix_dotprod(int, int, int *, int *, int, char **, char **, int, int);
extern void ref_jerasure_do_scheduled_operations(char **, int **, int);
extern void ref_jerasure_do_parity(int, char **, char *, int);
extern void ref_jerasure_get_stats(double *);
extern int ref_reed_sol_r6_encode(int, int, char **, char **, int);
extern void ref_galois_region_xor(char *, char *, int);
extern void ref_galois_w08_region_multiply(char *, int, int, char *, int);
extern void ref_galois_w16_region_multiply(char *, int, int, char *, int);
extern void ref_galois_w32_region_multiply(char *, int, int, char *, int);
extern void ref_reed_sol_galois_w08_region_multby_2(char *, int);
extern void ref_reed_sol_galois_w16_region_multby_2(char *, int);
extern void ref_reed_sol_galois_w32_region_multby_2(char *, int);

extern int ref_cauchy_n_ones(int, int);
extern int *ref_cauchy_original_coding_matrix(int, int, int);
extern int *ref_cauchy_good_general_coding_matrix(int, int, int);
extern int *ref_reed_sol_vandermonde_coding_matrix(int, int, int);
extern int *ref_reed_sol_r6_coding_matrix(int, int);

extern int gf_cpu_supports_riscv_rvv;
#pragma weak gf_cpu_supports_riscv_rvv

static uint64_t st;
static uint32_t rnd(void) { st = st * 6364136223846793005ULL + 1442695040888963407ULL; return (uint32_t) (st >> 33); }
static int below(int n) { return (int) (rnd() % (uint32_t) n); }

#define GUARD 64
#define MAXDEV 80
static int failures, checks;

/* n regions of the given size.  The new library gets them at random offsets that are multiples of the word size, with GUARD bytes on
   both sides, or right behind or right before an inaccessible page; the copies for upstream, whose table loops demand equal alignment,
   start on cache lines. */
typedef struct { int n, size, before, after; size_t pages; char *mem[MAXDEV]; char *p[MAXDEV]; } set_t;
static int any_alignment;       /* the RVV kernels take any mix; the table loops, SSE and NEON only pointers that are equal modulo 16 */
#define PAGE 4096
static void place(set_t *s, int n, int size, int align)
{
  int where = align ? below(6) : 5;

  if (align && !any_alignment) align = 16;
  s->n = n; s->size = size; s->before = s->after = GUARD; s->pages = 0;
  if (where < 2) {
    s->pages = ((size_t) size + GUARD + PAGE - 1) / PAGE + 2;
    if (where) s->after = 0; else s->before = 0;
  }
  for (int i = 0; i < n; i++) {
    if (s->pages) {
      size_t bytes = s->pages * PAGE;
      s->mem[i] = mmap(NULL, bytes, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
      if (s->mem[i] == MAP_FAILED || mprotect(s->mem[i] + PAGE, bytes - 2 * PAGE, PROT_READ | PROT_WRITE)) { perror("mmap"); exit(2); }
      s->p[i] = where ? s->mem[i] + bytes - PAGE - size : s->mem[i] + PAGE;
    } else {
      s->mem[i] = malloc((size_t) size + 2 * GUARD + 128);
      s->p[i] = (char *) (((uintptr_t) s->mem[i] + 63) / 64 * 64) + GUARD + (align ? below(64 / align) * align : 0);
    }
  }
}
static void make(set_t *s, int n, int size, int align)
{
  place(s, n, size, align);
  for (int i = 0; i < n; i++) for (int j = -s->before; j < size + s->after; j++) s->p[i][j] = (char) rnd();
}
static void copy(set_t *to, const set_t *from)
{
  place(to, from->n, from->size, 0);
  to->before = from->before; to->after = from->after;
  for (int i = 0; i < from->n; i++) memcpy(to->p[i] - from->before, from->p[i] - from->before, (size_t) from->before + from->size + from->after);
}
static void drop(set_t *s) { for (int i = 0; i < s->n; i++) if (s->pages) munmap(s->mem[i], s->pages * PAGE); else free(s->mem[i]); }
static int same(const set_t *a, const set_t *b)
{
  for (int i = 0; i < a->n; i++) if (memcmp(a->p[i] - a->before, b->p[i] - a->before, (size_t) a->before + a->size + a->after)) return i + 1;
  return 0;
}
static void check(int bad, const char *what, int k, int m, int w, int size, int extra)
{
  checks++;
  if (bad) { failures++; if (failures < 30) printf("FAILED %s: k=%d m=%d w=%d size=%d extra=%d (region %d)\n", what, k, m, w, size, extra, bad - 1); }
}
static void stats(const char *what, int k, int m, int w, int size)
{
  double a[3], b[3];
  jerasure_get_stats(a); ref_jerasure_get_stats(b);
  check(memcmp(a, b, sizeof a) != 0, what, k, m, w, size, -1);
}

static int random_size(int unit)
{
  static const int typical[] = { 1024, 2048, 4096, 8192, 1400, 104858, 65536 };
  int n;
  switch (below(6)) {
    case 0: n = typical[below(7)]; break;
    case 1: n = 1 + below(16); n *= unit; break;
    case 2: n = 1 + below(20000); break;
    default: n = 1 + below(3000); break;
  }
  n = n / unit * unit;
  return n ? n : unit;
}

static int *random_matrix(int k, int m, int w)
{
  int *a = malloc(sizeof(int) * k * m), kind = below(6);
  uint32_t mask = w == 32 ? 0xffffffffu : (1u << w) - 1;
  for (int i = 0; i < k * m; i++) {
    int d = below(10);
    a[i] = kind == 0 ? 1 : (d < 2) ? 0 : (d < 5) ? 1 : (kind == 1) ? 1 + below(3) : (int) (rnd() * 2u & mask);
  }
  if (kind == 2) for (int j = 0; j < k; j++) a[j] = 1;
  if (kind == 3 && m > 1) for (int j = 0; j < k; j++) a[k + j] = 0;            /* a row of zeros */
  if (kind == 4 && m > 1) memcpy(a + k, a, sizeof(int) * k);                   /* singular blocks */
  return a;
}

/* a random list of 1..m erased devices */
static int random_erasures(int k, int m, int *e)
{
  int n = 1 + below(m), all[MAXDEV];
  for (int i = 0; i < k + m; i++) all[i] = i;
  for (int i = 0; i < n; i++) { int j = i + below(k + m - i), t = all[i]; all[i] = all[j]; all[j] = t; e[i] = all[i]; }
  e[n] = -1;
  return n;
}

static void matrix_case(void)
{
  static const int ws[3] = { 8, 16, 32 };
  int w = ws[below(8) == 0 ? 2 : below(2)], k = 1 + (below(12) == 0 ? below(70) : below(12)), m = 1 + below(6), n, *a, ones = 0;
  int size = random_size(w / 8), align = w / 8, e[MAXDEV], *D, *RD, ids[MAXDEV], rids[MAXDEV], *erased, ra, rb;
  set_t x, y;

  if (k + m > MAXDEV - 2) m = 1;
  switch (below(4)) {
    case 0: a = random_matrix(k, m, w); break;
    case 1: a = cauchy_original_coding_matrix(k, m, w); break;
    default: a = reed_sol_vandermonde_coding_matrix(k, m, w); break;
  }
  for (int j = 0; j < k; j++) ones += a[j] == 1;
  ones = ones == k;

  make(&x, k + m, size, align); copy(&y, &x);
  jerasure_matrix_encode(k, m, w, a, x.p, x.p + k, size); ref_jerasure_matrix_encode(k, m, w, a, y.p, y.p + k, size);
  check(same(&x, &y), "matrix_encode", k, m, w, size, 0); stats("statistics of matrix_encode", k, m, w, size);

  for (int rep = 0; rep < 3; rep++) {
    int row_k_ones = ones && below(3);
    n = random_erasures(k, m, e);
    D = malloc(sizeof(int) * k * k); RD = malloc(sizeof(int) * k * k);
    erased = jerasure_erasures_to_erased(k, m, e);
    ra = jerasure_make_decoding_matrix(k, m, w, a, erased, D, ids); rb = ref_jerasure_make_decoding_matrix(k, m, w, a, erased, RD, rids);
    check(ra != rb || (ra == 0 && memcmp(D, RD, sizeof(int) * k * k)) || memcmp(ids, rids, sizeof(int) * k), "make_decoding_matrix", k, m, w, n, e[0]);

    /* the shape of liberasurecode's fragment reconstruction */
    if (ra == 0) {
      int d = below(k);
      jerasure_matrix_dotprod(k, w, D + d * k, ids, d, x.p, x.p + k, size); ref_jerasure_matrix_dotprod(k, w, D + d * k, ids, d, y.p, y.p + k, size);
      check(same(&x, &y), "matrix_dotprod", k, m, w, size, d); stats("statistics of matrix_dotprod", k, m, w, size);
    }
    for (int i = 0; i < n; i++) for (int j = 0; j < size; j++) x.p[e[i]][j] = y.p[e[i]][j] = (char) rnd();
    set_t z; copy(&z, &x);
    ra = jerasure_matrix_decode(k, m, w, a, row_k_ones, e, x.p, x.p + k, size); rb = ref_jerasure_matrix_decode(k, m, w, a, row_k_ones, e, y.p, y.p + k, size);
    check(ra != rb ? 1 : ra < 0 ? 0 : same(&x, &y), "matrix_decode", k, m, w, size, n); stats("statistics of matrix_decode", k, m, w, size);

    /* not wanted: the same decode with some of the pointers gone; the others must be the same, nothing else touched */
    if (ra == 0) {
      char *q[MAXDEV]; int left = 0;
      memcpy(q, z.p, sizeof q);
      for (int i = 0; i < n; i++) if (below(2)) q[e[i]] = NULL; else left++;
      set_t u; copy(&u, &z);
      for (int i = 0; i < k + m; i++) if (q[i]) memcpy(u.p[i], x.p[i], size);
      ra = jerasure_matrix_decode(k, m, w, a, row_k_ones, e, q, q + k, size);
      check(ra != 0 ? 1 : same(&z, &u), "matrix_decode with unwanted devices", k, m, w, size, left);
      { double s[3]; jerasure_get_stats(s); }
      drop(&u);
    }
    drop(&z); free(D); free(RD); free(erased);
    if (rb < 0) { drop(&y); copy(&y, &x); }
  }
  drop(&x); drop(&y); free(a);
}

/* Two or more devices in one buffer: absent data devices and coding devices that nobody wants in a buffer of zeros, or lost ones in a
   spare buffer (Ceph does both), a dot product into one of its own sources, any other pair.  p[i] and q[i] are the pointers of the
   k+m devices in x and y; buffer k+m of the sets is the additional one. */
static void share(set_t *x, int k, int m, int size, int *map)
{
  int how = below(3), z = k + m;

  for (int i = 0; i < k + m; i++) map[i] = i;
  if (how < 2) {
    int data = below(3), last = below(k + 1);
    for (int i = 0; i < k; i++) if (data == 0 ? i >= last : below(3) < data) map[i] = z;          /* often the last ones: a short object */
    for (int i = 0; i < m; i++) if (below(2)) map[k + i] = z;
    if (how == 0) memset(x->p[z], 0, size);
  } else for (int i = 1 + below(3); i > 0; i--) map[below(k + m)] = below(k + m);
}
static void sharing_case(void)
{
  static const int ws[3] = { 8, 16, 32 };
  int w = ws[below(3)], k = 1 + (below(3) == 0 ? below(60) : below(12)), m = 1 + below(6), size = random_size(w / 8), *a, map[MAXDEV], e[MAXDEV], ones = 1;
  char *p[MAXDEV], *q[MAXDEV];
  set_t x, y;

  if (size > 3000) size = 3000 / (w / 8) * (w / 8);
  if (k + m > MAXDEV - 2) m = 1;
  a = below(2) ? random_matrix(k, m, w) : reed_sol_vandermonde_coding_matrix(k, m, w);
  for (int j = 0; j < k; j++) ones &= a[j] == 1;
  make(&x, k + m + 1, size, w / 8);
  share(&x, k, m, size, map);
  copy(&y, &x);
  for (int i = 0; i < k + m; i++) { p[i] = x.p[map[i]]; q[i] = y.p[map[i]]; }
  jerasure_matrix_encode(k, m, w, a, p, p + k, size); ref_jerasure_matrix_encode(k, m, w, a, q, q + k, size);
  check(same(&x, &y), "matrix_encode with shared buffers", k, m, w, size, map[k]);

  random_erasures(k, m, e);
  for (int i = 0; e[i] >= 0; i++) if (below(2)) { p[e[i]] = x.p[k+m]; q[e[i]] = y.p[k+m]; }
  if (jerasure_matrix_decode(k, m, w, a, ones, e, p, p + k, size) != ref_jerasure_matrix_decode(k, m, w, a, ones, e, q, q + k, size))
    check(1, "return value of matrix_decode with shared buffers", k, m, w, size, 0);
  check(same(&x, &y), "matrix_decode with shared buffers", k, m, w, size, e[0]);

  jerasure_do_parity(k, p, p[k], size); ref_jerasure_do_parity(k, q, q[k], size);
  check(same(&x, &y), "do_parity with shared buffers", k, 1, w, size, map[k]);
  if (m > 1) {
    reed_sol_r6_encode(k, w, p, p + k, size); ref_reed_sol_r6_encode(k, w, q, q + k, size);
    check(same(&x, &y), "reed_sol_r6_encode with shared buffers", k, 2, w, size, map[k]);
  }

  /* no row wants the devices in the columns of zeros */
  for (int i = 0; i < k + m; i++) { p[i] = x.p[i]; q[i] = y.p[i]; }
  for (int j = 0; j < k; j++) {
    if (below(3)) continue;
    for (int i = 0; i < m; i++) a[i*k+j] = 0;
    p[j] = q[j] = NULL;
  }
  jerasure_matrix_encode(k, m, w, a, p, p + k, size); ref_jerasure_matrix_encode(k, m, w, a, q, q + k, size);
  check(same(&x, &y), "matrix_encode without the devices that nobody needs", k, m, w, size, 0);
  stats("statistics with shared buffers", k, m, w, size);
  drop(&x); drop(&y); free(a);
}

static void bitmatrix_case(void)
{
  static const int ws[4] = { 4, 8, 7, 5 };
  int w = ws[below(4)], k = 2 + below(w == 4 ? 9 : 6), m = 1 + below(4), kind = below(4), e[MAXDEV], n, *a = NULL, *b, ra, rb;
  int ps = 8 * (1 + below(below(3) ? 40 : 300)), size, **s;
  set_t x, y;

  if (below(4) == 0) ps = 1024;
  if (kind == 0) { m = 2; w = below(2) ? 7 : 5; if (k > w) k = w; b = liberation_coding_bitmatrix(k, w); }
  else if (kind == 1) { a = random_matrix(k, m, w); b = jerasure_matrix_to_bitmatrix(k, m, w, a); }
  else { a = kind == 2 ? cauchy_original_coding_matrix(k, m, w) : cauchy_good_general_coding_matrix(k, m, w); b = jerasure_matrix_to_bitmatrix(k, m, w, a); }
  size = ps * w * (1 + below(4));

  make(&x, k + m, size, 8); copy(&y, &x);
  jerasure_bitmatrix_encode(k, m, w, b, x.p, x.p + k, size, ps); ref_jerasure_bitmatrix_encode(k, m, w, b, y.p, y.p + k, size, ps);
  check(same(&x, &y), "bitmatrix_encode", k, m, w, size, ps); stats("statistics of bitmatrix_encode", k, m, w, size);

  s = below(2) ? jerasure_smart_bitmatrix_to_schedule(k, m, w, b) : jerasure_dumb_bitmatrix_to_schedule(k, m, w, b);
  for (int i = 0; i < m; i++) for (int j = 0; j < size; j++) x.p[k+i][j] = y.p[k+i][j] = (char) rnd();
  jerasure_schedule_encode(k, m, w, s, x.p, x.p + k, size, ps); ref_jerasure_schedule_encode(k, m, w, s, y.p, y.p + k, size, ps);
  check(same(&x, &y), "schedule_encode", k, m, w, size, ps); stats("statistics of schedule_encode", k, m, w, size);
  jerasure_do_scheduled_operations(x.p, s, ps); ref_jerasure_do_scheduled_operations(y.p, s, ps);
  check(same(&x, &y), "do_scheduled_operations", k, m, w, size, ps); stats("statistics of do_scheduled_operations", k, m, w, size);
  jerasure_free_schedule(s);

  for (int rep = 0; rep < 2; rep++) {
    int row_k_ones = kind == 0 ? below(2) : 0, *erased, *D, ids[MAXDEV];
    n = random_erasures(k, m, e);
    for (int i = 0; i < n; i++) for (int j = 0; j < size; j++) x.p[e[i]][j] = y.p[e[i]][j] = (char) rnd();
    set_t z; copy(&z, &x);
    ra = jerasure_bitmatrix_decode(k, m, w, b, row_k_ones, e, x.p, x.p + k, size, ps); rb = ref_jerasure_bitmatrix_decode(k, m, w, b, row_k_ones, e, y.p, y.p + k, size, ps);
    check(ra != rb ? 1 : ra < 0 ? 0 : same(&x, &y), "bitmatrix_decode", k, m, w, size, n); stats("statistics of bitmatrix_decode", k, m, w, size);
    if (ra == 0) {
      char *q[MAXDEV];
      memcpy(q, z.p, sizeof q);
      for (int i = 0; i < n; i++) if (below(2)) q[e[i]] = NULL;
      set_t u; copy(&u, &z);
      for (int i = 0; i < k + m; i++) if (q[i]) memcpy(u.p[i], x.p[i], size);
      ra = jerasure_bitmatrix_decode(k, m, w, b, row_k_ones, e, q, q + k, size, ps);
      check(ra != 0 ? 1 : same(&z, &u), "bitmatrix_decode with unwanted devices", k, m, w, size, n);
      { double t[3]; jerasure_get_stats(t); }
      drop(&u);
    }
    drop(&z);
    if (rb < 0) { drop(&y); copy(&y, &x); continue; }

    ra = jerasure_schedule_decode_lazy(k, m, w, b, e, x.p, x.p + k, size, ps, 1); rb = ref_jerasure_schedule_decode_lazy(k, m, w, b, e, y.p, y.p + k, size, ps, 1);
    check(ra != rb ? 1 : same(&x, &y), "schedule_decode_lazy", k, m, w, size, n); stats("statistics of schedule_decode_lazy", k, m, w, size);

    erased = jerasure_erasures_to_erased(k, m, e);
    D = malloc(sizeof(int) * k * k * w * w);
    if (jerasure_make_decoding_bitmatrix(k, m, w, b, erased, D, ids) == 0) {
      int d = below(k);
      jerasure_bitmatrix_dotprod(k, w, D + d * k * w * w, ids, d, x.p, x.p + k, size, ps); ref_jerasure_bitmatrix_dotprod(k, w, D + d * k * w * w, ids, d, y.p, y.p + k, size, ps);
      check(same(&x, &y), "bitmatrix_dotprod", k, m, w, size, d); stats("statistics of bitmatrix_dotprod", k, m, w, size);
    }
    free(D); free(erased);
  }
  {
    char *p[MAXDEV], *q[MAXDEV];
    int map[MAXDEV];
    set_t u, v;
    make(&u, k + m + 1, size, 8);
    share(&u, k, m, size, map);
    copy(&v, &u);
    for (int i = 0; i < k + m; i++) { p[i] = u.p[map[i]]; q[i] = v.p[map[i]]; }
    jerasure_bitmatrix_encode(k, m, w, b, p, p + k, size, ps); ref_jerasure_bitmatrix_encode(k, m, w, b, q, q + k, size, ps);
    check(same(&u, &v), "bitmatrix_encode with shared buffers", k, m, w, size, ps);
    s = below(2) ? jerasure_smart_bitmatrix_to_schedule(k, m, w, b) : jerasure_dumb_bitmatrix_to_schedule(k, m, w, b);
    jerasure_schedule_encode(k, m, w, s, p, p + k, size, ps); ref_jerasure_schedule_encode(k, m, w, s, q, q + k, size, ps);
    check(same(&u, &v), "schedule_encode with shared buffers", k, m, w, size, ps);
    jerasure_free_schedule(s);
    n = random_erasures(k, m, e);
    for (int i = 0; i < n; i++) if (below(2)) { p[e[i]] = u.p[k+m]; q[e[i]] = v.p[k+m]; }
    jerasure_bitmatrix_decode(k, m, w, b, 0, e, p, p + k, size, ps); ref_jerasure_bitmatrix_decode(k, m, w, b, 0, e, q, q + k, size, ps);
    check(same(&u, &v), "bitmatrix_decode with shared buffers", k, m, w, size, ps);
    if (kind != 1) {
      jerasure_schedule_decode_lazy(k, m, w, b, e, p, p + k, size, ps, 1); ref_jerasure_schedule_decode_lazy(k, m, w, b, e, q, q + k, size, ps, 1);
      check(same(&u, &v), "schedule_decode_lazy with shared buffers", k, m, w, size, ps);
    }
    stats("statistics with shared buffers", k, m, w, size);
    drop(&u); drop(&v);
  }
  if (m == 2 && k <= 5 && kind != 1) {
    int ***c = jerasure_generate_schedule_cache(k, m, w, b, 1);
    n = random_erasures(k, m, e);
    ra = jerasure_schedule_decode_cache(k, m, w, c, e, x.p, x.p + k, size, ps); rb = ref_jerasure_schedule_decode_cache(k, m, w, c, e, y.p, y.p + k, size, ps);
    check(ra != rb ? 1 : same(&x, &y), "schedule_decode_cache", k, m, w, size, n); stats("statistics of schedule_decode_cache", k, m, w, size);
    jerasure_free_schedule_cache(k, m, c);
  }
  drop(&x); drop(&y); free(a); free(b);
}

static void other_case(void)
{
  static const int ws[3] = { 8, 16, 32 };
  int i = below(3), w = ws[i], k = 1 + (below(10) == 0 ? below(75) : below(14)), size = random_size(w / 8), xr = below(2), val, ra, rb;
  set_t x, y;

  make(&x, k + 2, size, w / 8); copy(&y, &x);
  ra = reed_sol_r6_encode(k, w, x.p, x.p + k, size); rb = ref_reed_sol_r6_encode(k, w, y.p, y.p + k, size);
  check(ra != rb ? 1 : same(&x, &y), "reed_sol_r6_encode", k, 2, w, size, 0);
  jerasure_do_parity(k, x.p, x.p[k], size); ref_jerasure_do_parity(k, y.p, y.p[k], size);
  check(same(&x, &y), "do_parity", k, 1, w, size, 0); stats("statistics of do_parity", k, 1, w, size);
  galois_region_xor(x.p[0], x.p[k], size); ref_galois_region_xor(y.p[0], y.p[k], size);
  check(same(&x, &y), "region_xor", k, 1, w, size, 0);
  val = below(4) ? (int) (rnd() * 2u) : below(3);
  if (w < 32) val &= (1 << w) - 1;
  switch (w) {
    case 8:  galois_w08_region_multiply(x.p[0], val, size, x.p[k+1], xr); ref_galois_w08_region_multiply(y.p[0], val, size, y.p[k+1], xr);
             reed_sol_galois_w08_region_multby_2(x.p[k], size); ref_reed_sol_galois_w08_region_multby_2(y.p[k], size); break;
    case 16: galois_w16_region_multiply(x.p[0], val, size, x.p[k+1], xr); ref_galois_w16_region_multiply(y.p[0], val, size, y.p[k+1], xr);
             reed_sol_galois_w16_region_multby_2(x.p[k], size); ref_reed_sol_galois_w16_region_multby_2(y.p[k], size); break;
    case 32: galois_w32_region_multiply(x.p[0], val, size, x.p[k+1], xr); ref_galois_w32_region_multiply(y.p[0], val, size, y.p[k+1], xr);
             reed_sol_galois_w32_region_multby_2(x.p[k], size); ref_reed_sol_galois_w32_region_multby_2(y.p[k], size); break;
  }
  check(same(&x, &y), "region_multiply, multby_2", k, 1, w, size, val);
  drop(&x); drop(&y);
}

/* RAID-6 encoding must use the same field as everything else, also after a change of the polynomial */
static void other_polynomial(int w, uint64_t poly)
{
  int k = 5, size = 1000, *a;
  set_t x, y;

  make(&x, k + 2, size, w / 8); copy(&y, &x);
  reed_sol_r6_encode(k, w, x.p, x.p + k, size);
  galois_change_technique(galois_init_field(w, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, poly, 0, 0), w);
  reed_sol_r6_encode(k, w, x.p, x.p + k, size);
  a = reed_sol_r6_coding_matrix(k, w);
  jerasure_matrix_encode(k, 2, w, a, y.p, y.p + k, size);
  check(same(&x, &y), "reed_sol_r6_encode with another polynomial", k, 2, w, size, 0);
  drop(&x); drop(&y); free(a);
}

/* the functions that make coding matrices, for every word size they know */
static void same_matrix(int *a, int *b, const char *what, int k, int m, int w)
{
  check((a == NULL) != (b == NULL) || (a != NULL && memcmp(a, b, sizeof(int) * k * m) != 0), what, k, m, w, 0, 0);
  free(a); free(b);
}
static void matrices(void)
{
  int k, m, w, i, n;

  for (w = 2; w <= 32; w++) {
    for (i = n = 0; i < 2000; i++) {
      int value = (int) ((i < 1000 ? (uint32_t) i : rnd()) & (0xffffffffu >> (32 - w)));
      n += cauchy_n_ones(value, w) != ref_cauchy_n_ones(value, w);
    }
    check(n, "cauchy_n_ones", 0, 0, w, 0, 0);
    for (m = 1; m <= 4; m++) {
      for (k = 1; k <= 12; k += 1 + below(3)) {
        same_matrix(cauchy_original_coding_matrix(k, m, w), ref_cauchy_original_coding_matrix(k, m, w), "cauchy_original", k, m, w);
        same_matrix(cauchy_good_general_coding_matrix(k, m, w), ref_cauchy_good_general_coding_matrix(k, m, w), "cauchy_good", k, m, w);
        if (w != 8 && w != 16 && w != 32) continue;
        same_matrix(reed_sol_vandermonde_coding_matrix(k, m, w), ref_reed_sol_vandermonde_coding_matrix(k, m, w), "vandermonde", k, m, w);
        same_matrix(reed_sol_r6_coding_matrix(k, w), ref_reed_sol_r6_coding_matrix(k, w), "r6 matrix", k, 2, w);
      }
    }
    for (k = 100; k <= 1023; k += 923) if (w >= 8)
      same_matrix(cauchy_good_general_coding_matrix(k, 2, w), ref_cauchy_good_general_coding_matrix(k, 2, w), "cauchy_good", k, 2, w);
  }
}

int main(int argc, char **argv)
{
  int cases = argc > 1 ? atoi(argv[1]) : 300;
  galois_init_default_field(8);
  any_alignment = galois_multiply_regions(0, 0, 8, NULL, NULL, NULL, 0);
  st = argc > 2 ? strtoull(argv[2], 0, 0) * 7919 + 1 : 1;
  matrices();
  for (int i = 0; i < cases; i++) { matrix_case(); sharing_case(); bitmatrix_case(); other_case(); }
  other_polynomial(8, 0x169); other_polynomial(16, 0x1002d); other_polynomial(32, 0x1000000c5ULL);
  printf("jerasure_check: %d cases of 4 kinds, %d checks, %d failed, one-pass kernels: %s\n", cases, checks, failures,
         any_alignment ? "RVV" : "none (region by region)");
  return failures != 0;
}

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
 * Unusual calls: every word size (bit matrices: also 1 and 67), any bits in a row, no data and no buffers, incomplete stripes, any schedule, strange lists of erasures, own fields.
 * New behaviour, checked against a complete decode: the pointer of an erased device may be NULL, then it is not computed.
 */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <sys/mman.h>
#include <unistd.h>
#include "jerasure.h"
#include "reed_sol.h"
#include "cauchy.h"
#include "liberation.h"
#include "galois.h"
#include "gf_complete.h"
#include "gf_cpu.h"

#define R(type, name, args) extern type name args; extern type ref_##name args;
R(int, jerasure_make_decoding_bitmatrix, (int, int, int, int *, int *, int *, int *))
extern int **ref_jerasure_smart_bitmatrix_to_schedule(int, int, int, int *);
extern int **ref_jerasure_dumb_bitmatrix_to_schedule(int, int, int, int *);
extern int ***ref_jerasure_generate_schedule_cache(int, int, int, int *, int);
extern void ref_jerasure_free_schedule(int **);
extern void ref_jerasure_free_schedule_cache(int, int, int ***);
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
extern gf_t *ref_galois_init_field(int, int, int, int, uint64_t, int, int);
extern void ref_galois_change_technique(gf_t *, int);
extern int ref_galois_uninit_field(int);
extern int *ref_reed_sol_vandermonde_coding_matrix(int, int, int);
extern int *ref_reed_sol_r6_coding_matrix(int, int);

R(int, jerasure_invert_matrix, (int *, int *, int, int))
R(int, jerasure_invertible_matrix, (int *, int, int))
R(int, jerasure_invert_bitmatrix, (int *, int *, int))
R(int, jerasure_invertible_bitmatrix, (int *, int))
R(int, galois_inverse, (int, int))
R(int, galois_single_divide, (int, int, int))
R(void, galois_w8_region_xor, (void *, void *, int))
R(void, galois_w16_region_xor, (void *, void *, int))
R(void, galois_w32_region_xor, (void *, void *, int))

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
  int *a = malloc(sizeof(int) * k * m), kind = below(8);
  uint32_t mask = w == 32 ? 0xffffffffu : (1u << w) - 1;
  for (int i = 0; i < k * m; i++) {
    int d = below(10);
    a[i] = kind == 0 ? 1 : (d < 2) ? 0 : (d < 5) ? 1 : (kind == 1) ? 1 + below(3) : (int) (rnd() * 2u & mask);
  }
  if (kind == 2) for (int j = 0; j < k; j++) a[j] = 1;
  if (kind == 3 && m > 1) for (int j = 0; j < k; j++) a[k + j] = 0;            /* a row of zeros */
  if (kind == 4 && m > 1) memcpy(a + k, a, sizeof(int) * k);                   /* singular blocks */
  if (kind >= 6) for (int j = 0; j < k; j++) {                                 /* local parities: a device is in one row, or in some rows as it is */
    int own = below(m);
    for (int i = 0; i < m; i++) if (kind == 7) a[i*k+j] = a[i*k+j] != 0; else if (i != own) a[i*k+j] = 0; else if (below(9)) a[i*k+j] = 1;
  }
  return a;
}

/* n different ones of so many devices, -1 */
static void random_order(int devices, int n, int *e)
{
  int all[devices];
  for (int i = 0; i < devices; i++) all[i] = i;
  for (int i = 0; i < n; i++) { int j = i + below(devices - i), t = all[i]; all[i] = all[j]; all[j] = t; e[i] = all[i]; }
  e[n] = -1;
}

/* a random list of 1..m erased devices */
static int random_erasures(int k, int m, int *e)
{
  int n = 1 + below(m);
  random_order(k + m, n, e);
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
/* the same for every pair of devices of a small code */
static void every_pair(int k, int w, int size)
{
  char *p[MAXDEV], *q[MAXDEV];
  int *a = reed_sol_r6_coding_matrix(k, w);

  for (int i = 0; i < k + 2; i++) for (int j = 0; j < i; j++) {
    set_t x, y;
    make(&x, k + 2, size, w / 8); copy(&y, &x);
    memcpy(p, x.p, sizeof p); memcpy(q, y.p, sizeof q);
    p[i] = p[j]; q[i] = q[j];
    reed_sol_r6_encode(k, w, p, p + k, size); ref_reed_sol_r6_encode(k, w, q, q + k, size);
    check(same(&x, &y), "reed_sol_r6_encode, two devices in one buffer", k, 2, w, size, i);
    jerasure_matrix_encode(k, 2, w, a, p, p + k, size); ref_jerasure_matrix_encode(k, 2, w, a, q, q + k, size);
    check(same(&x, &y), "matrix_encode, two devices in one buffer", k, 2, w, size, i);
    jerasure_do_parity(k, p, p[k], size); ref_jerasure_do_parity(k, q, q[k], size);
    check(same(&x, &y), "do_parity, two devices in one buffer", k, 1, w, size, i);
    drop(&x); drop(&y);
  }
  free(a);
}

/* Schedules are public: applications may keep, print or change them */
static int same_schedule(int **a, int **b)
{
  int i;
  for (i = 0; a[i][0] >= 0 && b[i][0] >= 0; i++) if (memcmp(a[i], b[i], sizeof(int) * 5)) return 1;
  return a[i][0] != b[i][0];
}

static void bitmatrix_case(void)
{
  static const int ws[4] = { 4, 8, 7, 5 };
  int w = below(20) ? ws[below(4)] : 16 << below(2), k = 2 + below(w == 4 ? 9 : 6), m = 1 + below(4), kind = below(12) ? below(4) : 4 + below(2);
  int e[MAXDEV], n, *a = NULL, *b, ra, rb, ps = 8 * (1 + below(below(3) ? 40 : 300)), size, **s, singular = kind == 1 || kind == 4;
  set_t x, y;

  if (below(4) == 0) ps = 1024;
  if (kind == 0) { m = 2; w = below(2) ? 7 : 5; if (k > w) k = w; b = liberation_coding_bitmatrix(k, w); }
  else if (kind == 1) { a = random_matrix(k, m, w); b = jerasure_matrix_to_bitmatrix(k, m, w, a); }
  else if (kind == 4) { w = 1; k = 2 + below(60); b = malloc(sizeof(int) * k * m); for (int i = 0; i < k * m; i++) b[i] = i < k || below(2); }       /* a parity, any sums */
  else if (kind == 5) { m = 2; w = 67; k = 2 + below(3); ps = 8 * (1 + below(9)); b = liberation_coding_bitmatrix(k, w); }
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
  for (int smart = 0; smart < 2; smart++) {
    int **t = (smart ? ref_jerasure_smart_bitmatrix_to_schedule : ref_jerasure_dumb_bitmatrix_to_schedule)(k, m, w, b);
    s = (smart ? jerasure_smart_bitmatrix_to_schedule : jerasure_dumb_bitmatrix_to_schedule)(k, m, w, b);
    check(same_schedule(s, t), smart ? "smart schedule" : "dumb schedule", k, m, w, 0, kind);
    jerasure_free_schedule(s); ref_jerasure_free_schedule(t);
  }

  for (int rep = 0; rep < 2; rep++) {
    int row_k_ones = (kind == 0 || kind > 3) ? below(2) : 0, *erased, *D, ids[MAXDEV];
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
    if (rb < 0) {                                   /* devices that cannot be decoded: an error (upstream: wrong data), and nothing is written */
      drop(&y); copy(&y, &x);
      ra = jerasure_schedule_decode_lazy(k, m, w, b, e, x.p, x.p + k, size, ps, below(2));
      check(ra != -1 ? 1 : same(&x, &y), "schedule_decode_lazy of a singular matrix", k, m, w, size, n);
      continue;
    }

    ra = jerasure_schedule_decode_lazy(k, m, w, b, e, x.p, x.p + k, size, ps, 1); rb = ref_jerasure_schedule_decode_lazy(k, m, w, b, e, y.p, y.p + k, size, ps, 1);
    check(ra != rb ? 1 : same(&x, &y), "schedule_decode_lazy", k, m, w, size, n); stats("statistics of schedule_decode_lazy", k, m, w, size);

    erased = jerasure_erasures_to_erased(k, m, e);
    D = malloc(sizeof(int) * k * k * w * w);
    ra = jerasure_make_decoding_bitmatrix(k, m, w, b, erased, D, ids);
    {
      int *RD = malloc(sizeof(int) * k * k * w * w), rids[MAXDEV];
      rb = ref_jerasure_make_decoding_bitmatrix(k, m, w, b, erased, RD, rids);
      check(ra != rb || (ra == 0 && memcmp(D, RD, sizeof(int) * k * k * w * w)) || memcmp(ids, rids, sizeof(int) * k), "make_decoding_bitmatrix", k, m, w, n, e[0]);
      free(RD);
    }
    if (ra == 0) {
      int d = below(k);
      jerasure_bitmatrix_dotprod(k, w, D + d * k * w * w, ids, d, x.p, x.p + k, size, ps); ref_jerasure_bitmatrix_dotprod(k, w, D + d * k * w * w, ids, d, y.p, y.p + k, size, ps);
      check(same(&x, &y), "bitmatrix_dotprod", k, m, w, size, d); stats("statistics of bitmatrix_dotprod", k, m, w, size);
    }
    free(D); free(erased);
  }
  {
    int *rows = calloc(k * w * w, sizeof(int)), ids[MAXDEV], *from = below(3) ? ids : NULL, d = below(k + m);       /* any bits: also none in a row or a column */
    for (int i = 0; i < w; i++) if (below(8)) for (int j = 0; j < k * w; j++) rows[i*k*w+j] = below(4) == 0;
    for (int i = 0; i < k; i++) ids[i] = below(k + m);
    jerasure_bitmatrix_dotprod(k, w, rows, from, d, x.p, x.p + k, size, ps); ref_jerasure_bitmatrix_dotprod(k, w, rows, from, d, y.p, y.p + k, size, ps);
    check(same(&x, &y), "bitmatrix_dotprod with any bits", k, m, w, size, d); stats("statistics of bitmatrix_dotprod", k, m, w, size);
    free(rows);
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
    if (!singular) {
      jerasure_schedule_decode_lazy(k, m, w, b, e, p, p + k, size, ps, 1); ref_jerasure_schedule_decode_lazy(k, m, w, b, e, q, q + k, size, ps, 1);
      check(same(&u, &v), "schedule_decode_lazy with shared buffers", k, m, w, size, ps);
    }
    stats("statistics with shared buffers", k, m, w, size);
    drop(&u); drop(&v);
  }
  if (m == 2 && k <= 5 && !singular) {
    int smart = below(2), ***c = jerasure_generate_schedule_cache(k, m, w, b, smart), ***d = ref_jerasure_generate_schedule_cache(k, m, w, b, smart), bad = 0;
    for (int i = 0; i < (k + m) * (k + m); i++) bad |= same_schedule(c[i], d[i]);
    check(bad, "schedule cache", k, m, w, 0, smart);
    ref_jerasure_free_schedule_cache(k, m, d);
    n = random_erasures(k, m, e);
    ra = jerasure_schedule_decode_cache(k, m, w, c, e, x.p, x.p + k, size, ps); rb = ref_jerasure_schedule_decode_cache(k, m, w, c, e, y.p, y.p + k, size, ps);
    check(ra != rb ? 1 : same(&x, &y), "schedule_decode_cache", k, m, w, size, n); stats("statistics of schedule_decode_cache", k, m, w, size);
    jerasure_free_schedule_cache(k, m, c);
  }
  drop(&x); drop(&y); free(a); free(b);
}

typedef void multiply_t(char *, int, int, char *, int);
typedef void by_two_t(char *, int);
static multiply_t *const multiply[3] = { galois_w08_region_multiply, galois_w16_region_multiply, galois_w32_region_multiply };
static multiply_t *const ref_multiply[3] = { ref_galois_w08_region_multiply, ref_galois_w16_region_multiply, ref_galois_w32_region_multiply };
static by_two_t *const by_two[3] = { reed_sol_galois_w08_region_multby_2, reed_sol_galois_w16_region_multby_2, reed_sol_galois_w32_region_multby_2 };
static by_two_t *const ref_by_two[3] = { ref_reed_sol_galois_w08_region_multby_2, ref_reed_sol_galois_w16_region_multby_2, ref_reed_sol_galois_w32_region_multby_2 };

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
  multiply[i](x.p[0], val, size, x.p[k+1], xr); ref_multiply[i](y.p[0], val, size, y.p[k+1], xr);
  by_two[i](x.p[k], size); ref_by_two[i](y.p[k], size);
  check(same(&x, &y), "region_multiply, multby_2", k, 1, w, size, val);
  multiply[i](x.p[0], val, size, NULL, xr); ref_multiply[i](y.p[0], val, size, y.p[0], 0);           /* in place, whatever add says */
  check(same(&x, &y), "region_multiply without a destination", k, 1, w, size, val);
  drop(&x); drop(&y);
}

/* What upstream cannot do: decode when nothing is lost (it loops over uninitialized memory), or with a schedule when a device is named twice */
static void odd_erasures(void)
{
  static const int ws[4] = { 4, 8, 7, 5 };
  int w = ws[below(4)], k = 2 + below(4), m = 2, ps = 64, size = ps * w * 2, none[1] = { -1 }, twice[4], bad;
  int *a = cauchy_original_coding_matrix(k, m, w), *b = jerasure_matrix_to_bitmatrix(k, m, w, a), ***c = jerasure_generate_schedule_cache(k, m, w, b, 1);
  set_t x, y;

  make(&x, k + m, size, 8);
  jerasure_bitmatrix_encode(k, m, w, b, x.p, x.p + k, size, ps);
  copy(&y, &x);
  bad = jerasure_schedule_decode_lazy(k, m, w, b, none, x.p, x.p + k, size, ps, below(2)) || jerasure_schedule_decode_cache(k, m, w, c, none, x.p, x.p + k, size, ps) ||
        jerasure_bitmatrix_decode(k, m, w, b, 0, none, x.p, x.p + k, size, ps);
  check(bad ? 1 : same(&x, &y), "decoders with nothing erased", k, m, w, size, 0);
  twice[0] = twice[2] = below(k + m); twice[1] = (twice[0] + 1 + below(k + m - 1)) % (k + m); twice[3] = -1;
  memset(x.p[twice[0]], 1, size); memset(x.p[twice[1]], 2, size);
  bad = jerasure_schedule_decode_lazy(k, m, w, b, twice, x.p, x.p + k, size, ps, below(2));
  check(bad ? 1 : same(&x, &y), "schedule_decode_lazy with a device named twice", k, m, w, size, twice[0]);
  jerasure_free_schedule_cache(k, m, c);
  memcpy(b + k * w * w, b, sizeof(int) * k * w * w);                                /* two equal coding devices: some pairs cannot be decoded */
  c = jerasure_generate_schedule_cache(k, m, w, b, 1);
  bad = jerasure_schedule_decode_cache(k, m, w, c, twice, x.p, x.p + k, size, ps);   /* three entries: not in a cache */
  twice[0] = 0; twice[1] = 1; twice[2] = -1;
  check(bad != -1 || jerasure_schedule_decode_cache(k, m, w, c, twice, x.p, x.p + k, size, ps) != -1 ? 1 : same(&x, &y), "schedule_decode_cache of a singular matrix", k, m, w, size, 0);
  { double t[3]; jerasure_get_stats(t); }
  jerasure_free_schedule_cache(k, m, c);
  drop(&x); drop(&y); free(a); free(b);
}

/* Blaum-Roth codes need w + 1 to be a prime.  Ceph accepts w = 7 all the same, and then some pairs of devices cannot be recovered:
   either the data are right or the return value is not 0 */
static void blaum_roth_7(void)
{
  for (int k = 2; k <= 7; k++) {
    int w = 7, ps = 64, size = ps * w, *b = blaum_roth_coding_bitmatrix(k, w), lost = 0;
    for (int p = 0; p < k + 2; p++) for (int q = p + 1; q < k + 2; q++) {
      int erasures[3] = { p, q, -1 }, r;
      set_t x, y;
      make(&x, k + 2, size, 8);
      jerasure_bitmatrix_encode(k, 2, w, b, x.p, x.p + k, size, ps);
      copy(&y, &x);
      memset(x.p[p], 1, size); memset(x.p[q], 2, size);
      r = jerasure_schedule_decode_lazy(k, 2, w, b, erasures, x.p, x.p + k, size, ps, below(2));
      check(r == 0 ? same(&x, &y) : 0, "schedule_decode_lazy, Blaum-Roth with w = 7", k, 2, w, size, p * 100 + q);
      lost += r != 0;
      drop(&x); drop(&y);
    }
    check(lost != (int[]) { 0, 1, 1, 4, 6, 9 }[k - 2], "losses that Blaum-Roth with w = 7 cannot repair", k, 2, w, size, lost);
    { double t[3]; jerasure_get_stats(t); }
    free(b);
  }
}

/* What the cases above do not do */
static void rare_case(void)
{
  int w = 2 + below(31), k = 1 + below(12), m = 1 + below(4), n, ra, rb, ps, stripe, size, ids[MAXDEV], rids[MAXDEV], e[MAXDEV+1];
  int *a = random_matrix(k, m, w), *b, *erased, *one = malloc(sizeof(int) * k * k), *two = malloc(sizeof(int) * k * k);
  int *inverse = calloc(k * k, sizeof(int)), *rinverse = calloc(k * k, sizeof(int)), operation[60][5], *schedule[61], end[5] = { -1, -1, -1, -1, -1 };
  char *none[MAXDEV] = { NULL };
  const size_t bytes = sizeof(int) * k * k;
  set_t x, y;

  n = random_erasures(k, m, e);
  if (below(3) == 0) { e[n] = e[below(n)]; e[++n] = -1; }                      /* one twice */
  if (below(8) == 0) { for (n = 0; n <= m && n < k + m; n++) e[n] = n; e[n] = -1; }                     /* too many */

  /* matrices, for every word size */
  erased = jerasure_erasures_to_erased(k, m, e);
  if (erased != NULL) {
    ra = jerasure_make_decoding_matrix(k, m, w, a, erased, one, ids); rb = ref_jerasure_make_decoding_matrix(k, m, w, a, erased, two, rids);
    check(ra != rb || (ra == 0 && memcmp(one, two, bytes)) || memcmp(ids, rids, sizeof(int) * k), "make_decoding_matrix, any w", k, m, w, n, e[0]);
    free(erased);
  }
  for (int bits = 0; bits < 2; bits++) {
    int *before = malloc(bytes);
    for (int i = 0; i < k * k; i++) before[i] = below(2) ? 0 : bits ? 1 : (int) (rnd() & (0xffffffffu >> (32 - w)));
    memcpy(one, before, bytes); memcpy(two, before, bytes);
    check((bits ? jerasure_invertible_bitmatrix(one, k) : jerasure_invertible_matrix(one, k, w)) !=
          (bits ? ref_jerasure_invertible_bitmatrix(two, k) : ref_jerasure_invertible_matrix(two, k, w)), "can a matrix be inverted", k, 0, w, 0, bits);
    memcpy(one, before, bytes); memcpy(two, before, bytes);
    ra = bits ? jerasure_invert_bitmatrix(one, inverse, k) : jerasure_invert_matrix(one, inverse, k, w);
    rb = bits ? ref_jerasure_invert_bitmatrix(two, rinverse, k) : ref_jerasure_invert_matrix(two, rinverse, k, w);
    check(ra != rb || (ra == 0 && memcmp(inverse, rinverse, bytes)), "invert a matrix", k, 0, w, 0, bits);
    free(before);
  }
  check(galois_inverse(0, w) != ref_galois_inverse(0, w), "inverse of 0", 0, 0, w, 0, 0);
  for (int i = 0; i < 4; i++) {
    int dividend = i & 1 ? 0 : (int) (rnd() & (0xffffffffu >> (32 - w))), divisor = i & 2 ? 0 : (int) (rnd() & (0xffffffffu >> (32 - w)));
    check(galois_single_divide(dividend, divisor, w) != ref_galois_single_divide(dividend, divisor, w), "single_divide", 0, 0, w, 0, i);
  }
  free(one); free(two); free(inverse); free(rinverse); free(a);

  /* only the question whether these losses can be repaired; size 0 with buffers */
  w = 8 << below(3); a = random_matrix(k, m, w);
  ra = jerasure_matrix_decode(k, m, w, a, 0, e, none, none, 0); rb = ref_jerasure_matrix_decode(k, m, w, a, 0, e, none, none, 0);
  check(ra != rb, "matrix_decode without data", k, m, w, 0, n);
  make(&x, k + m, w, w / 8); copy(&y, &x);
  jerasure_matrix_encode(k, m, w, a, x.p, x.p + k, 0); ref_jerasure_matrix_encode(k, m, w, a, y.p, y.p + k, 0);
  ra = jerasure_matrix_decode(k, m, w, a, 0, e, x.p, x.p + k, 0); rb = ref_jerasure_matrix_decode(k, m, w, a, 0, e, y.p, y.p + k, 0);
  check(ra != rb ? 1 : same(&x, &y), "matrix_encode and matrix_decode, size 0", k, m, w, 0, n); stats("statistics, size 0", k, m, w, 0);
  drop(&x); drop(&y); free(a);

  w = 2 + below(9); a = random_matrix(k, m, w); b = jerasure_matrix_to_bitmatrix(k, m, w, a);
  ps = 8 * (1 + below(20)); stripe = ps * w; size = stripe * (1 + below(4));
  ra = jerasure_bitmatrix_decode(k, m, w, b, 0, e, none, none, 0, ps); rb = ref_jerasure_bitmatrix_decode(k, m, w, b, 0, e, none, none, 0, ps);
  check(ra != rb, "bitmatrix_decode without data", k, m, w, 0, n);
  make(&x, k + m, size, 8); copy(&y, &x);
  ra = jerasure_bitmatrix_decode(k, m, w, b, 2, e, x.p, x.p + k, size, ps); rb = ref_jerasure_bitmatrix_decode(k, m, w, b, 2, e, y.p, y.p + k, size, ps);
  check(ra != rb ? 1 : ra < 0 ? 0 : same(&x, &y), "bitmatrix_decode, row_k_ones = 2", k, m, w, size, n); stats("statistics of bitmatrix_decode", k, m, w, size);
  drop(&x); drop(&y);

  /* a schedule of the application's own; the last stripe may be incomplete.  Often the next operation is for the same device, or for the
     same packet of another one. */
  make(&x, k + m, size, 8); copy(&y, &x);
  n = below(60);
  for (int i = 0; i < n; i++) {
    int *o = operation[i], again = i > 0 && below(3);
    o[0] = below(k + m); o[1] = below(w);
    o[2] = (again && below(2)) ? o[2-5] : below(k + m); o[3] = (again && below(2)) ? o[3-5] : below(w);
    o[4] = (o[0] == o[2] && o[1] == o[3]) || below(4);
    schedule[i] = o;
  }
  schedule[n] = end;
  size -= below(stripe);
  jerasure_schedule_encode(k, m, w, schedule, x.p, x.p + k, size, ps); ref_jerasure_schedule_encode(k, m, w, schedule, y.p, y.p + k, size, ps);
  check(same(&x, &y), "schedule_encode, any schedule", k, m, w, size, ps); stats("statistics of any schedule", k, m, w, size);
  drop(&x); drop(&y); free(a); free(b);

  /* parity into one of the sources; functions that no header declares; a word size that is not known */
  k = 2 + below(75); size = random_size(8);
  make(&x, k + 1, size, 8); copy(&y, &x);
  n = (k > 64 && below(2)) ? 64 : below(k);
  jerasure_do_parity(k, x.p, x.p[n], size); ref_jerasure_do_parity(k, y.p, y.p[n], size);
  check(same(&x, &y), "do_parity into a source", k, 1, w, size, n); stats("statistics of do_parity into a source", k, 1, w, size);
  switch (below(3)) {
    case 0: galois_w8_region_xor(x.p[0], x.p[k], size); ref_galois_w8_region_xor(y.p[0], y.p[k], size); break;
    case 1: galois_w16_region_xor(x.p[0], x.p[k], size); ref_galois_w16_region_xor(y.p[0], y.p[k], size); break;
    case 2: galois_w32_region_xor(x.p[0], x.p[k], size); ref_galois_w32_region_xor(y.p[0], y.p[k], size); break;
  }
  check(same(&x, &y), "wNN_region_xor", k, 1, w, size, 0);
  if (k > 2) check(reed_sol_r6_encode(k - 1, 7, x.p, x.p + k - 1, 0) != ref_reed_sol_r6_encode(k - 1, 7, y.p, y.p + k - 1, 0), "reed_sol_r6_encode, w = 7", k - 1, 2, 7, 0, 0);
  drop(&x); drop(&y);
}

/* More devices than the arrays on the stack have room for: 300 in all, nearly all of them with data or a third of them with parity */
static void many_devices(void)
{
  enum { N = 300, SIZE = 192, OPS = 500 };
  char *mem[3], *x[N], *y[N];
  int operation[OPS+1][5], *schedule[OPS+1];

  for (int i = 0; i < 3; i++) mem[i] = malloc(N * SIZE);
  for (int i = 0; i < N; i++) { x[i] = mem[0] + i * SIZE; y[i] = mem[1] + i * SIZE; }
  for (int round = 0; round < 4; round++) {
    int k = round & 1 ? N - 4 : 200, m = N - k, w = round & 2 ? 8 : 16, e[5], *a = random_matrix(k, m, w), *b = malloc(sizeof(int) * k * m * 16), bad;

    for (int i = 0; i < N * SIZE; i++) mem[0][i] = mem[1][i] = (char) rnd();
    for (int i = 0; i < m; i++) a[i*k] |= 1;                                  /* a device whose row is all zeros is never written, so it cannot be restored */
    jerasure_matrix_encode(k, m, w, a, x, x + k, SIZE); ref_jerasure_matrix_encode(k, m, w, a, y, y + k, SIZE);
    check(memcmp(mem[0], mem[1], N * SIZE) != 0, "matrix_encode, 300 devices", k, m, w, SIZE, 0);
    memcpy(mem[2], mem[0], N * SIZE);
    random_order(N, m < 4 ? m : 4, e);
    for (int i = 0; e[i] >= 0; i++) memset(x[e[i]], i, SIZE);
    bad = jerasure_matrix_decode(k, m, w, a, 0, e, x, x + k, SIZE);
    check(bad == 0 && memcmp(mem[0], mem[2], N * SIZE), "matrix_decode, 300 devices", k, m, w, SIZE, 0);

    w = 4;
    memcpy(mem[0], mem[1], N * SIZE);
    for (int i = 0; i < k * m * w * w; i++) b[i] = below(8) == 0;
    jerasure_bitmatrix_encode(k, m, w, b, x, x + k, SIZE, 16); ref_jerasure_bitmatrix_encode(k, m, w, b, y, y + k, SIZE, 16);
    check(memcmp(mem[0], mem[1], N * SIZE) != 0, "bitmatrix_encode, 300 devices", k, m, w, SIZE, 16);
    memcpy(mem[2], mem[0], N * SIZE);
    for (int way = 0; way < 2; way++) {
      memcpy(mem[0], mem[2], N * SIZE);
      for (int i = 0; e[i] >= 0; i++) memset(x[e[i]], i, SIZE);
      bad = way ? jerasure_schedule_decode_lazy(k, m, w, b, e, x, x + k, SIZE, 16, 1) : jerasure_bitmatrix_decode(k, m, w, b, 0, e, x, x + k, SIZE, 16);
      check(bad == 0 && memcmp(mem[0], mem[2], N * SIZE), "bitmatrix_decode and schedule_decode_lazy, 300 devices", k, m, w, SIZE, way);
    }

    memcpy(mem[0], mem[1], N * SIZE);
    for (int i = 0; i <= OPS; i++) {
      for (int j = 0; j < 5; j++) operation[i][j] = i == OPS ? -1 : below(j == 4 ? 2 : j & 1 ? w : N);
      schedule[i] = operation[i];
      if (operation[i][0] == operation[i][2] && operation[i][1] == operation[i][3]) operation[i][4] = 1;
    }
    jerasure_schedule_encode(k, m, w, schedule, x, x + k, SIZE, 16); ref_jerasure_schedule_encode(k, m, w, schedule, y, y + k, SIZE, 16);
    check(memcmp(mem[0], mem[1], N * SIZE) != 0, "schedule_encode, 300 devices", k, m, w, SIZE, 16);
    jerasure_do_parity(N - 1, x, x[N-1], SIZE); ref_jerasure_do_parity(N - 1, y, y[N-1], SIZE);
    check(memcmp(mem[0], mem[1], N * SIZE) != 0, "do_parity, 300 devices", N - 1, 1, 0, SIZE, 0);
    { double t[3]; jerasure_get_stats(t); ref_jerasure_get_stats(t); }
    free(a); free(b);
  }
  for (int i = 0; i < 3; i++) free(mem[i]);
}

/* Arrays and pointers that nothing is read from need not be there */
static void nothing_there(void)
{
  int matrix[8] = { 1, 1, 1, 1, 1, 2, 4, 8 }, *b = jerasure_matrix_to_bitmatrix(4, 2, 8, matrix), nobody[1] = { -1 }, bad;
  int row[4] = { 0, 1, 1, 0 }, ids[4] = { 4, 1, 2, 1 << 28 };
  set_t x, y;

  make(&x, 4, 4096, 8); copy(&y, &x);
  jerasure_matrix_dotprod(4, 8, row, ids, 0, x.p, NULL, 4096); ref_jerasure_matrix_dotprod(4, 8, row, ids, 0, y.p, NULL, 4096);
  check(same(&x, &y), "matrix_dotprod without coding devices", 4, 0, 8, 4096, 0);
  jerasure_matrix_encode(4, 0, 8, matrix, x.p, NULL, 4096); jerasure_bitmatrix_encode(4, 0, 8, b, x.p, NULL, 4096, 512);
  bad = jerasure_matrix_decode(4, 2, 8, matrix, 1, nobody, NULL, NULL, 4096) || jerasure_bitmatrix_decode(4, 2, 8, b, 1, nobody, NULL, NULL, 4096, 512);
  check(bad ? 1 : same(&x, &y), "nothing to encode or to decode", 4, 0, 8, 4096, 0); stats("statistics of that", 4, 0, 8, 4096);
  check(jerasure_generate_schedule_cache(2, 1, 8, b, 1) != NULL, "schedule cache for m = 1", 2, 1, 8, 0, 0);
  drop(&x); drop(&y); free(b);
}

/* RAID-6 encoding must use the same field as everything else, also after a change of the polynomial.  cauchy_good must still choose the matrix
   that upstream chooses then: data may have been encoded with it. */
static void same_matrix(int *a, int *b, const char *what, int k, int m, int w);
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
  by_two[w/16](x.p[0], size); multiply[w/16](y.p[0], 2, size, NULL, 0);
  check(same(&x, &y), "multby_2 with another polynomial", 1, 0, w, size, 0);
  drop(&x); drop(&y); free(a);
  ref_galois_change_technique(ref_galois_init_field(w, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, poly, 0, 0), w);
  same_matrix(cauchy_good_general_coding_matrix(4, 3, w), ref_cauchy_good_general_coding_matrix(4, 3, w), "cauchy_good with another polynomial", 4, 3, w);

  ref_galois_uninit_field(w);
  galois_uninit_field(w);                                                      /* the next call makes the default field again */
  make(&x, k + 2, size, w / 8); copy(&y, &x);
  by_two[w/16](x.p[0], size); ref_by_two[w/16](y.p[0], size);
  reed_sol_r6_encode(k, w, x.p, x.p + k, size); ref_reed_sol_r6_encode(k, w, y.p, y.p + k, size);
  check(same(&x, &y), "multby_2 and reed_sol_r6_encode with the default field again", k, 2, w, size, 0);
  drop(&x); drop(&y);
}

/* A field of the application's own: galois_change_technique() only wants to see five functions.  It stays installed. */
static gf_val_32_t own_multiply(gf_t *gf, gf_val_32_t a, gf_val_32_t b)
{
  gf_val_32_t p = 0;
  for (; b != 0; b >>= 1) { if (b & 1) p ^= a; a = (a << 1) ^ ((a & 0x80) ? 0x11d : 0); }
  return p;
}
static gf_val_32_t own_inverse(gf_t *gf, gf_val_32_t a) { gf_val_32_t i = 1; while (own_multiply(gf, a, i) != 1) i++; return i; }
static gf_val_32_t own_divide(gf_t *gf, gf_val_32_t a, gf_val_32_t b) { return own_multiply(gf, a, own_inverse(gf, b)); }
static gf_val_32_t own_word(gf_t *gf, void *start, int bytes, int index) { return ((uint8_t *) start)[index]; }
static void own_region(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int add)
{
  uint8_t *s = src, *d = dest;
  for (int i = 0; i < bytes; i++) d[i] = (add ? d[i] : 0) ^ own_multiply(gf, s[i], val);
}
static void own_field(void)
{
  static gf_t gf = { .multiply.w32 = own_multiply, .divide.w32 = own_divide, .inverse.w32 = own_inverse, .multiply_region.w32 = own_region, .extract_word.w32 = own_word };
  int k = 4, m = 3, size = 1000, *a = ref_reed_sol_vandermonde_coding_matrix(k, m, 8), lost[3] = { 1, 4, -1 }, ra, rb;
  set_t x, y;

  galois_change_technique(&gf, 8);
  make(&x, k + m, size, 8); copy(&y, &x);
  jerasure_matrix_encode(k, m, 8, a, x.p, x.p + k, size); ref_jerasure_matrix_encode(k, m, 8, a, y.p, y.p + k, size);
  memset(x.p[1], 0, size); memset(y.p[1], 0, size);
  ra = jerasure_matrix_decode(k, m, 8, a, 1, lost, x.p, x.p + k, size); rb = ref_jerasure_matrix_decode(k, m, 8, a, 1, lost, y.p, y.p + k, size);
  check(ra != rb ? 1 : same(&x, &y), "encode and decode with an own field", k, m, 8, size, 0);
  reed_sol_r6_encode(k, 8, x.p, x.p + k, size); ref_reed_sol_r6_encode(k, 8, y.p, y.p + k, size);
  check(same(&x, &y), "reed_sol_r6_encode with an own field", k, 2, 8, size, 0);
  drop(&x); drop(&y); free(a);
}

/* in a thread with the smallest stack that the system allows: buffers of the library must not be larger than the call needs */
typedef struct { int k, m, w, *matrix, *lost, size, result; char **dev; } small_t;
static void *encode_and_decode(void *x)
{
  small_t *t = (small_t *) x;
  jerasure_matrix_encode(t->k, t->m, t->w, t->matrix, t->dev, t->dev + t->k, t->size);
  memset(t->dev[t->lost[0]], 0, t->size);
  t->result = jerasure_matrix_decode(t->k, t->m, t->w, t->matrix, 1, t->lost, t->dev, t->dev + t->k, t->size);
  return NULL;
}
static void small_stack(void)
{
  int k = 12, m = 4, size = 4096, lost[4] = { 1, 2, 13, -1 }, w;

  for (w = 8; w <= 32; w *= 2) {
    small_t t = { k, m, w, ref_reed_sol_vandermonde_coding_matrix(k, m, w), lost, size, -1, NULL };
    set_t x, y; pthread_attr_t attributes; pthread_t id;
    make(&x, k + m, size, w / 8); copy(&y, &x); t.dev = x.p;
    ref_jerasure_matrix_encode(k, m, w, t.matrix, y.p, y.p + k, size);
    pthread_attr_init(&attributes);
    pthread_attr_setstacksize(&attributes, sysconf(_SC_THREAD_STACK_MIN));
    if (pthread_create(&id, &attributes, encode_and_decode, &t) == 0) {
      pthread_join(id, NULL);
      check(t.result != 0 ? 1 : same(&x, &y), "a thread with a small stack", k, m, w, size, 0);
    }
    pthread_attr_destroy(&attributes);
    drop(&x); drop(&y); free(t.matrix);
  }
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
  for (int i = 0; i < cases; i++) { matrix_case(); sharing_case(); bitmatrix_case(); other_case(); rare_case(); }
  for (int i = 0; i < 9; i++) every_pair(2 + i % 3, 8 << i / 3, 480);
  nothing_there();
  many_devices();
  small_stack();
  for (int i = 0; i < 50; i++) odd_erasures();
  blaum_roth_7();
  other_polynomial(8, 0x169); other_polynomial(16, 0x1002d); other_polynomial(32, 0x1000000c5ULL);
  own_field();
  printf("jerasure_check: %d cases of 5 kinds, %d checks, %d failed, one-pass kernels: %s\n", cases, checks, failures,
         any_alignment ? "RVV" : "none (region by region)");
  return failures != 0;
}

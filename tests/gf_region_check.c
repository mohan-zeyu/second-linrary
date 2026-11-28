/*
 * C1: region-multiply correctness through gf-complete's public API.
 *
 *   gf_region_check <w> [quick|full|exhaustive] [seed]
 *
 *   exhaustive (w=16/32, DEFAULT method only, PLAN.md section 7 C1 multiplier coverage):
 *     w=16: all 65,536 multipliers at one length (1000 bytes, offset 0), then 4,096 random multipliers
 *           at every length of the full list and every word offset
 *     w=32: 65,536 random multipliers (+ the 8 edge values) at one length (1000 bytes, offset 0)
 *
 * For every method below (the DEFAULT path that jerasure/Ceph/Swift use plus the
 * explicit SIMD-capable methods), for a set of multipliers x lengths x src/dest
 * offsets x {xor=0, xor=1}:
 *   dest_test = multiply_region(src, val)            (whatever kernel the library picked)
 *   dest_ref  = element-wise product from an oracle built with GF_MULT_SHIFT
 *               (bit-serial shift-and-add multiply: independent of every table/SIMD path)
 * and compares the full buffer including 64 guard bytes on each side (catches
 * out-of-bounds stores).  Prints one CSV line per method:
 *   w,method,region_fn,multipliers,cases,bytes_compared,mismatches,hash
 * "hash" is an FNV-1a hash of all produced outputs: it must be identical between
 * the scalar build, the RVV build, GF_COMPLETE_DISABLE_RVV=1, and every VLEN.
 * Exit status 1 on any mismatch.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "gf_complete.h"
#include "gf_int.h"
#include "gf_cpu.h"

#define GUARD 64

/* weak: lets the same test link against the pristine upstream library (no RVV symbol) */
extern int gf_cpu_supports_riscv_rvv;
#pragma weak gf_cpu_supports_riscv_rvv
static int rvv_flag(void) { return &gf_cpu_supports_riscv_rvv ? gf_cpu_supports_riscv_rvv : -1; }

typedef struct { const char *name; int mult, region, arg1, arg2; } method_t;

static uint64_t fnv = 1469598103934665603ULL;
static void hash_bytes(const uint8_t *p, size_t n) { for (size_t i = 0; i < n; i++) { fnv ^= p[i]; fnv *= 1099511628211ULL; } }

static uint32_t rng_state = 1;
static uint32_t rnd32(void) { rng_state ^= rng_state << 13; rng_state ^= rng_state >> 17; rng_state ^= rng_state << 5; return rng_state; }

/* ---- oracle ---------------------------------------------------------- */
static gf_t ref;
static uint8_t  mul4[16][16];
static uint8_t  mul8[256][256];
static uint16_t log16[65536], alog16[3 * 65536];
static int w_g;

static void oracle_init(int w)
{
  w_g = w;
  if (!gf_init_hard(&ref, w, GF_MULT_SHIFT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, 0, 0, NULL, NULL)) {
    fprintf(stderr, "cannot create SHIFT oracle for w=%d\n", w); exit(2);
  }
  if (w == 4) for (int a = 0; a < 16; a++) for (int b = 0; b < 16; b++) mul4[a][b] = ref.multiply.w32(&ref, a, b);
  if (w == 8) for (int a = 0; a < 256; a++) for (int b = 0; b < 256; b++) mul8[a][b] = ref.multiply.w32(&ref, a, b);
  if (w == 16) {               /* 2 generates GF(2^16)* for the default poly 0x1100b */
    uint32_t x = 1;
    for (int i = 0; i < 65535; i++) { alog16[i] = alog16[i + 65535] = (uint16_t) x; log16[x] = i; x = ref.multiply.w32(&ref, x, 2); }
    if (x != 1) { fprintf(stderr, "w=16 oracle: 2 is not a generator\n"); exit(2); }
  }
}

static inline uint32_t omul(uint32_t a, uint32_t b)
{
  switch (w_g) {
    case 4:  return mul4[a][b];
    case 8:  return mul8[a][b];
    case 16: return (a && b) ? alog16[log16[a] + log16[b]] : 0;
    default: return ref.multiply.w32(&ref, a, b);
  }
}

static void oracle_region(const uint8_t *s, uint8_t *d, uint32_t val, int bytes, int xr)
{
  int i;
  if (w_g == 4) {
    for (i = 0; i < bytes; i++) {
      uint8_t r = omul(val, s[i] & 15) | (omul(val, s[i] >> 4) << 4);
      d[i] = xr ? d[i] ^ r : r;
    }
  } else if (w_g == 8) {
    for (i = 0; i < bytes; i++) { uint8_t r = omul(val, s[i]); d[i] = xr ? d[i] ^ r : r; }
  } else if (w_g == 16) {
    for (i = 0; i < bytes; i += 2) {
      uint16_t x, r; memcpy(&x, s + i, 2); r = omul(val, x);
      if (xr) { uint16_t o; memcpy(&o, d + i, 2); r ^= o; }
      memcpy(d + i, &r, 2);
    }
  } else {
    for (i = 0; i < bytes; i += 4) {
      uint32_t x, r; memcpy(&x, s + i, 4); r = omul(val, x);
      if (xr) { uint32_t o; memcpy(&o, d + i, 4); r ^= o; }
      memcpy(d + i, &r, 4);
    }
  }
}

/* ---- driver ---------------------------------------------------------- */
static const int lens_full[] = { 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,
  31,32,33,34,35,36,37,38,39,40, 63,64,65, 127,128,129, 255,256,257, 1000, 4095,4096,4097, 65536+13 };
static const int lens_quick[] = { 1,2,3,4,7,8,15,16,17,31,32,33,63,64,65,127,128,129,255,256,257,1000,4096,4097 };

int main(int argc, char **argv)
{
  if (argc < 2) { fprintf(stderr, "usage: %s w [quick|full|exhaustive] [seed]\n", argv[0]); return 2; }
  int w = atoi(argv[1]);
  int exh = argc > 2 && !strcmp(argv[2], "exhaustive");
  int full = exh || (argc > 2 && !strcmp(argv[2], "full"));
  rng_state = argc > 3 ? (uint32_t) strtoul(argv[3], 0, 0) : 12345u;
  int wb = w / 8 ? w / 8 : 1;

  method_t m4[]  = { {"DEFAULT", GF_MULT_DEFAULT, 0, 0, 0}, {"TABLE", GF_MULT_TABLE, 0, 0, 0},
                     {"TABLE-NOSIMD", GF_MULT_TABLE, GF_REGION_NOSIMD, 0, 0} };
  method_t m8[]  = { {"DEFAULT", GF_MULT_DEFAULT, 0, 0, 0}, {"SPLIT-8-4", GF_MULT_SPLIT_TABLE, 0, 8, 4},
                     {"SPLIT-8-4-NOSIMD", GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, 8, 4},
                     {"TABLE", GF_MULT_TABLE, 0, 0, 0}, {"LOG", GF_MULT_LOG_TABLE, 0, 0, 0},
                     {"BYTWO_b", GF_MULT_BYTWO_b, 0, 0, 0}, {"BYTWO_b-NOSIMD", GF_MULT_BYTWO_b, GF_REGION_NOSIMD, 0, 0} };
  method_t m16[] = { {"DEFAULT", GF_MULT_DEFAULT, 0, 0, 0}, {"SPLIT-16-4", GF_MULT_SPLIT_TABLE, 0, 16, 4},
                     {"SPLIT-16-4-NOSIMD", GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, 16, 4},
                     {"SPLIT-16-8", GF_MULT_SPLIT_TABLE, 0, 16, 8} };
  method_t m32[] = { {"DEFAULT", GF_MULT_DEFAULT, 0, 0, 0}, {"SPLIT-32-4", GF_MULT_SPLIT_TABLE, 0, 32, 4},
                     {"SPLIT-32-4-NOSIMD", GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, 32, 4},
                     {"SPLIT-32-8", GF_MULT_SPLIT_TABLE, 0, 32, 8} };
  method_t *ms; int nm;
  switch (w) {
    case 4:  ms = m4;  nm = sizeof m4 / sizeof *m4;   break;
    case 8:  ms = m8;  nm = sizeof m8 / sizeof *m8;   break;
    case 16: ms = m16; nm = sizeof m16 / sizeof *m16; break;
    case 32: ms = m32; nm = sizeof m32 / sizeof *m32; break;
    default: fprintf(stderr, "w must be 4, 8, 16 or 32\n"); return 2;
  }
  if (exh && w != 16 && w != 32) { fprintf(stderr, "exhaustive mode is for w=16 and w=32 (w<=8 is always exhaustive)\n"); return 2; }
  if (exh) nm = 1;   /* DEFAULT: the path jerasure, Ceph and Swift use */
  const int *lens = full ? lens_full : lens_quick;
  int nlens = full ? (int) (sizeof lens_full / sizeof *lens_full) : (int) (sizeof lens_quick / sizeof *lens_quick);

  /* multipliers: all of them for w <= 8; edge values + random otherwise */
  int nvals_rand = (w == 16) ? (full ? 2048 : 256) : (full ? 512 : 64);
  int nv = (w <= 8) ? (1 << w) : 8 + nvals_rand;
  uint32_t *vals = malloc(sizeof(uint32_t) * nv);
  uint32_t fmask = (w == 32) ? 0xffffffffu : ((1u << w) - 1);
  if (w <= 8) for (int i = 0; i < nv; i++) vals[i] = i;
  else {
    uint32_t edge[8] = { 0, 1, 2, 3, fmask, fmask - 1, 1u << (w - 1), 0x5a5a5a5au & fmask };
    for (int i = 0; i < 8; i++) vals[i] = edge[i];
    for (int i = 8; i < nv; i++) vals[i] = rnd32() & fmask;
  }

  /* phases: the normal modes have exactly one; exhaustive adds the PLAN section 7 multiplier sets */
  struct phase { const char *tag; uint32_t *vals; int nv; const int *lens; int nlens; int offmax; } ph[2];
  static const int len1000[] = { 1000 };
  int nph = 1;
  ph[0] = (struct phase) { "", vals, nv, lens, nlens, 16 };
  if (exh) {
    int na = (w == 16) ? 65536 : 8 + 65536;
    uint32_t *va = malloc(sizeof(uint32_t) * na);
    if (w == 16) for (int i = 0; i < na; i++) va[i] = (uint32_t) i;
    else { for (int i = 0; i < 8; i++) va[i] = vals[i]; for (int i = 8; i < na; i++) va[i] = rnd32(); }
    ph[0] = (struct phase) { w == 16 ? "/all-65536-multipliers" : "/65536-random-multipliers", va, na, len1000, 1, 1 };
    if (w == 16) {
      int nb = 8 + 4096;
      uint32_t *vb = malloc(sizeof(uint32_t) * nb);
      for (int i = 0; i < 8; i++) vb[i] = vals[i];
      for (int i = 8; i < nb; i++) vb[i] = rnd32() & fmask;
      ph[1] = (struct phase) { "/4096-random-all-lengths", vb, nb, lens_full, (int) (sizeof lens_full / sizeof *lens_full), 16 };
      nph = 2;
    }
  }

  oracle_init(w);
  size_t cap = 65536 + 13 + 64 + 2 * GUARD;
  uint8_t *S = aligned_alloc(64, cap + 64), *D1 = aligned_alloc(64, cap + 64), *D2 = aligned_alloc(64, cap + 64);
  for (size_t i = 0; i < cap; i++) S[i] = (uint8_t) rnd32();

  int total_bad = 0;
  printf("w,method,region_fn,multipliers,cases,bytes_compared,mismatches,hash\n");
  for (int pi = 0; pi < nph; pi++)
  for (int mi = 0; mi < nm; mi++) {
    uint32_t *vals = ph[pi].vals; int nv = ph[pi].nv; const int *lens = ph[pi].lens; int nlens = ph[pi].nlens;
    char mname[96]; snprintf(mname, sizeof mname, "%s%s", ms[mi].name, ph[pi].tag);
    gf_t gf;
    if (!gf_init_hard(&gf, w, ms[mi].mult, ms[mi].region, GF_DIVIDE_DEFAULT, 0, ms[mi].arg1, ms[mi].arg2, NULL, NULL)) {
      printf("%d,%s,unavailable,0,0,0,0,0\n", w, mname);
      continue;
    }
    const char *fn = "?";
#ifdef DEBUG_FUNCTIONS
    fn = ((gf_internal_t *) gf.scratch)->multiply_region;
#endif
    /* set by gf_init_hard's CPU detection; see the comment at doff_list below */
    int congruent_only = getenv("GF_REGION_CHECK_CONGRUENT_ONLY") != NULL || gf_cpu_supports_intel_sse2 ||
                         gf_cpu_supports_intel_ssse3 || gf_cpu_supports_arm_neon;
    fnv = 1469598103934665603ULL;
    long cases = 0, bad = 0; double compared = 0;
    for (int vi = 0; vi < nv; vi++) {
      uint32_t val = vals[vi];
      for (int li = 0; li < nlens; li++) {
        int n = lens[li] - lens[li] % wb;
        if (n <= 0) continue;
        /* all large lengths only for a subset of multipliers, to bound run time */
        if (n > 4097 && (vi % 16) != 1) continue;
        for (int off = 0; off < ph[pi].offmax; off += wb) {
          /* congruent src/dest; for w=8 also one non-congruent pair: the scalar
             w=8 paths do no alignment checks and the RVV kernel keeps that contract
             (SSE/NEON assert on it, so this is skipped when the library selected them, and
             when GF_REGION_CHECK_CONGRUENT_ONLY is set, which makes the hashes of an SSE/NEON
             build comparable with those of a scalar build) */
          int doff_list[2] = { off, (off + 5 * wb) & 15 };
          int ndoff = 1;
          if (!congruent_only && w == 8 && ms[mi].mult != GF_MULT_LOG_TABLE && ms[mi].mult != GF_MULT_BYTWO_b) ndoff = 2;
          for (int di = 0; di < ndoff; di++) {
            int doff = doff_list[di];
            for (int xr = 0; xr < 2; xr++) {
              size_t span = (size_t) n + 2 * GUARD + 16;
              for (size_t i = 0; i < span; i++) D1[i] = D2[i] = (uint8_t) (i * 131 + val + xr);
              const uint8_t *src = S + GUARD + off;
              gf.multiply_region.w32(&gf, (void *) src, D1 + GUARD + doff, val, n, xr);
              oracle_region(src, D2 + GUARD + doff, val, n, xr);
              cases++; compared += span;
              if (memcmp(D1, D2, span)) {
                if (bad < 5) fprintf(stderr, "MISMATCH w=%d %s val=%u n=%d soff=%d doff=%d xor=%d\n",
                                     w, mname, val, n, off, doff, xr);
                bad++;
              }
              hash_bytes(D1 + GUARD + doff, n);
            }
          }
        }
      }
    }
    printf("%d,%s,%s,%d,%ld,%.0f,%ld,%016llx\n", w, mname, fn, nv, cases, compared, bad, (unsigned long long) fnv);
    total_bad += bad;
    gf_free(&gf, 1);
  }
  fprintf(stderr, "rvv=%d total mismatches=%d\n", rvv_flag(), total_bad);
  return total_bad ? 1 : 0;
}

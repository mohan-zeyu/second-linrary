/*
 * C7 interop / Swift-path check, written against liberasurecode's PUBLIC API only (the API pyeclib, and thus
 * OpenStack Swift's ECStoragePolicy, calls). liberasurecode dlopen()s libJerasure.so.2, which pulls in our
 * libgf_complete.so.1, so the RVV kernels run here without any change to liberasurecode or its callers.
 *
 *   lec_interop check <backend> <k> <m> <w> <bytes> <seed>
 *        encode a deterministic object; print a hash of all k+m fragments (must be identical across scalar/RVV
 *        builds, GF_COMPLETE_DISABLE_RVV=0/1, every VLEN and every compiler); then, for erasure patterns of
 *        1..m fragments, liberasurecode_decode() must return the object and liberasurecode_reconstruct_fragment()
 *        must return every missing fragment byte-for-byte.
 *   lec_interop write <backend> <k> <m> <w> <bytes> <seed> <dir>     encode, write dir/frag_<i>
 *   lec_interop read  <backend> <k> <m> <w> <bytes> <seed> <dir>     read fragments written by ANOTHER build and
 *        run the same decode/reconstruct checks against them (mixed-cluster interop: fragments written by an
 *        RVV node are decoded by a scalar node and vice versa).
 *
 *   lec_interop enc|dec <backend> <k> <m> <w> <bytes> <seed> <reps>
 *        instruction-count mode (run twice with different reps under the libinsn plugin and difference):
 *        enc = reps × liberasurecode_encode(+cleanup); dec = encode once, then reps × liberasurecode_decode with
 *        the first min(m,k) DATA fragments missing (the expensive case: every missing byte is recomputed).
 *        Also prints wall-clock MB/s of object data (meaningful on hardware only, never under QEMU TCG).
 *
 * Output (one line, CSV-friendly):  RESULT backend,k,m,w,bytes,frag_len,frag_hash,patterns,decode_bad,recon_bad
 * Exit status 0 iff decode_bad == recon_bad == 0.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <errno.h>
#include <time.h>
#include "erasurecode.h"

static const struct { const char *name; ec_backend_id_t id; } BE[] = {
  {"jerasure_rs_vand", EC_BACKEND_JERASURE_RS_VAND},
  {"jerasure_rs_cauchy", EC_BACKEND_JERASURE_RS_CAUCHY},
  {"liberasurecode_rs_vand", EC_BACKEND_LIBERASURECODE_RS_VAND},
  {"flat_xor_hd", EC_BACKEND_FLAT_XOR_HD},
  {"isa_l_rs_vand", EC_BACKEND_ISA_L_RS_VAND},
};

static uint64_t fnv(uint64_t h, const unsigned char *p, uint64_t n) {
  for (uint64_t i = 0; i < n; i++) { h ^= p[i]; h *= 0x100000001b3ULL; }
  return h;
}

static void gen(char *buf, uint64_t n, uint64_t seed) {
  uint64_t x = seed * 0x9E3779B97F4A7C15ULL + 1;
  for (uint64_t i = 0; i < n; i++) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; buf[i] = (char)(x >> 24); }
}

/* next k-subset of {0..n-1} in lexicographic order; returns 0 when exhausted */
static int next_comb(int *c, int r, int n) {
  int i = r - 1;
  while (i >= 0 && c[i] == n - r + i) i--;
  if (i < 0) return 0;
  c[i]++;
  for (int j = i + 1; j < r; j++) c[j] = c[j - 1] + 1;
  return 1;
}

int main(int argc, char **argv) {
  if (argc < 8) { fprintf(stderr, "usage: %s check|write|read backend k m w bytes seed [dir]\n", argv[0]); return 2; }
  const char *mode = argv[1], *bename = argv[2];
  int k = atoi(argv[3]), m = atoi(argv[4]), w = atoi(argv[5]);
  uint64_t bytes = strtoull(argv[6], NULL, 0), seed = strtoull(argv[7], NULL, 0);
  const char *dir = argc > 8 ? argv[8] : NULL;
  int bench = !strcmp(mode, "enc") || !strcmp(mode, "dec");
  if (strcmp(mode, "check") && !dir) { fprintf(stderr, "%s needs a last argument\n", mode); return 2; }

  int beid = -1;
  for (size_t i = 0; i < sizeof BE / sizeof BE[0]; i++) if (!strcmp(BE[i].name, bename)) beid = BE[i].id;
  if (beid < 0) { fprintf(stderr, "unknown backend %s\n", bename); return 2; }

  struct ec_args args;
  memset(&args, 0, sizeof args);
  args.k = k; args.m = m; args.w = w; args.hd = (beid == EC_BACKEND_FLAT_XOR_HD) ? 3 : m + 1;
  args.ct = CHKSUM_NONE;
  int desc = liberasurecode_instance_create((ec_backend_id_t)beid, &args);
  if (desc <= 0) { fprintf(stderr, "instance_create(%s) failed: %d\n", bename, desc); return 3; }

  char *obj = malloc(bytes);
  gen(obj, bytes, seed);
  int n = k + m;

  if (bench) {
    long reps = atol(dir);
    char **ed = NULL, **ep = NULL; uint64_t fl = 0;
    struct timespec t0, t1;
    if (!strcmp(mode, "enc")) {
      clock_gettime(CLOCK_MONOTONIC, &t0);
      for (long r = 0; r < reps; r++) {
        if (liberasurecode_encode(desc, obj, bytes, &ed, &ep, &fl)) { fprintf(stderr, "encode failed\n"); return 5; }
        liberasurecode_encode_cleanup(desc, ed, ep);
      }
      clock_gettime(CLOCK_MONOTONIC, &t1);
    } else {
      if (liberasurecode_encode(desc, obj, bytes, &ed, &ep, &fl)) { fprintf(stderr, "encode failed\n"); return 5; }
      int miss = m < k ? m : k, na = 0;
      char **av = calloc(n, sizeof *av);
      for (int i = miss; i < k; i++) av[na++] = ed[i];
      for (int i = 0; i < m; i++) av[na++] = ep[i];
      clock_gettime(CLOCK_MONOTONIC, &t0);
      for (long r = 0; r < reps; r++) {
        char *out = NULL; uint64_t ol = 0;
        if (liberasurecode_decode(desc, av, na, fl, 0, &out, &ol) || ol != bytes || memcmp(out, obj, bytes)) {
          fprintf(stderr, "decode failed\n"); return 5;
        }
        liberasurecode_decode_cleanup(desc, out);
      }
      clock_gettime(CLOCK_MONOTONIC, &t1);
      liberasurecode_encode_cleanup(desc, ed, ep);
    }
    double sec = (t1.tv_sec - t0.tv_sec) + 1e-9 * (t1.tv_nsec - t0.tv_nsec);
    printf("BENCH %s,%s,%d,%d,%d,%llu,%ld,%.3f MB/s\n", mode, bename, k, m, w, (unsigned long long)bytes, reps,
           sec > 0 ? (double)bytes * reps / sec / 1e6 : 0.0);
    liberasurecode_instance_destroy(desc);
    return 0;
  }
  char **frag = calloc(n, sizeof *frag);
  char **edata = NULL, **eparity = NULL;
  uint64_t flen = 0;

  if (!strcmp(mode, "read")) {
    for (int i = 0; i < n; i++) {
      char p[4096]; snprintf(p, sizeof p, "%s/frag_%d", dir, i);
      FILE *f = fopen(p, "rb");
      if (!f) { perror(p); return 4; }
      fseek(f, 0, SEEK_END); long len = ftell(f); fseek(f, 0, SEEK_SET);
      if (flen && (uint64_t)len != flen) { fprintf(stderr, "fragment length mismatch\n"); return 4; }
      flen = (uint64_t)len; frag[i] = malloc(flen);
      if (fread(frag[i], 1, flen, f) != flen) { perror("fread"); return 4; }
      fclose(f);
    }
  } else {
    int rc = liberasurecode_encode(desc, obj, bytes, &edata, &eparity, &flen);
    if (rc) { fprintf(stderr, "encode failed: %d\n", rc); return 5; }
    for (int i = 0; i < k; i++) frag[i] = edata[i];
    for (int i = 0; i < m; i++) frag[k + i] = eparity[i];
  }

  uint64_t h = 0xcbf29ce484222325ULL;
  for (int i = 0; i < n; i++) h = fnv(h, (unsigned char *)frag[i], flen);

  if (!strcmp(mode, "write")) {
    for (int i = 0; i < n; i++) {
      char p[4096]; snprintf(p, sizeof p, "%s/frag_%d", dir, i);
      FILE *f = fopen(p, "wb");
      if (!f || fwrite(frag[i], 1, flen, f) != flen) { perror(p); return 4; }
      fclose(f);
    }
  }

  /* erasure patterns: every pattern of size 1 and 2, then up to 48 lexicographically-spread patterns of each
   * larger size up to m (all of them when there are fewer) */
  long patterns = 0, decode_bad = 0, recon_bad = 0;
  char **avail = calloc(n, sizeof *avail);
  char *rec = malloc(flen);
  for (int r = 1; r <= m && r <= n - k; r++) {
    int c[64]; for (int i = 0; i < r; i++) c[i] = i;
    long total = 1; for (int i = 0; i < r; i++) total = total * (n - i) / (i + 1);
    long stride = (r <= 2 || total <= 48) ? 1 : total / 48, idx = 0;
    do {
      if (idx++ % stride) continue;
      char miss[64] = {0};
      for (int i = 0; i < r; i++) miss[c[i]] = 1;
      int na = 0;
      for (int i = 0; i < n; i++) if (!miss[i]) avail[na++] = frag[i];
      char *out = NULL; uint64_t outlen = 0;
      int rc = liberasurecode_decode(desc, avail, na, flen, 0, &out, &outlen);
      if (rc || outlen != bytes || memcmp(out, obj, bytes)) {
        decode_bad++;
        if (decode_bad <= 3) fprintf(stderr, "decode mismatch r=%d first=%d rc=%d\n", r, c[0], rc);
      }
      if (out) liberasurecode_decode_cleanup(desc, out);
      for (int i = 0; i < r; i++) {
        memset(rec, 0, flen);
        rc = liberasurecode_reconstruct_fragment(desc, avail, na, flen, c[i], rec);
        if (rc || memcmp(rec, frag[c[i]], flen)) {
          recon_bad++;
          if (recon_bad <= 3) fprintf(stderr, "reconstruct mismatch r=%d idx=%d rc=%d\n", r, c[i], rc);
        }
      }
      patterns++;
    } while (next_comb(c, r, n));
  }

  printf("RESULT %s,%d,%d,%d,%llu,%llu,%016llx,%ld,%ld,%ld\n", bename, k, m, w, (unsigned long long)bytes,
         (unsigned long long)flen, (unsigned long long)h, patterns, decode_bad, recon_bad);
  if (edata) liberasurecode_encode_cleanup(desc, edata, eparity);
  liberasurecode_instance_destroy(desc);
  return (decode_bad || recon_bad) ? 1 : 0;
}

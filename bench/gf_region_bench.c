/*
 * P1: region-kernel benchmark.
 *
 *   gf_region_bench <count|time> <w> <method> <bytes> <reps> <xor>
 *
 *   method: DEFAULT     gf_init_easy(w)                      (what jerasure / Ceph / Swift use)
 *           SPLIT       explicit split method (8,4 / 16,4 / 32,4), library-selected kernel
 *           NOSIMD      the same split method with GF_REGION_NOSIMD (scalar split kernel)
 *           XOR         gf_multby_one(src, dest, bytes, 1)   (region XOR; w ignored)
 *
 * count: performs <reps> region operations on one buffer pair (multiplier changes every rep and is
 *        never 0/1) and prints a checksum; instruction counts are taken under QEMU with the insn
 *        plugin as (insns(reps=N) - insns(reps=1)) / (N-1), which cancels setup, table builds done
 *        once and process start-up.
 * time:  wall-clock MB/s (source bytes processed per second) over <reps> operations, for hardware.
 *
 * Buffers are 64-byte aligned, as Ceph's chunk buffers are (>= LARGEST_VECTOR_WORDSIZE).
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "gf_complete.h"
#include "gf_int.h"     /* gf_multby_one() */

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

int main(int argc, char **argv)
{
  if (argc < 7) {
    fprintf(stderr, "usage: %s count|time w DEFAULT|SPLIT|NOSIMD|XOR bytes reps xor\n", argv[0]);
    return 2;
  }
  int timing = !strcmp(argv[1], "time");
  int w = atoi(argv[2]);
  const char *method = argv[3];
  size_t bytes = strtoul(argv[4], 0, 0);
  long reps = atol(argv[5]);
  int xr = atoi(argv[6]);
  gf_t gf;
  int is_xor = !strcmp(method, "XOR");

  if (is_xor) {
    /* gf_multby_one() dispatches on the CPU flags that gf_cpu_identify() sets during field creation;
       jerasure's galois_region_xor() always has a field (galois_init) before it XORs, so do the same. */
    if (!gf_init_easy(&gf, 8)) { fprintf(stderr, "gf init failed\n"); return 3; }
  } else {
    int ok;
    int a2 = 4, a1 = w;
    if (!strcmp(method, "DEFAULT")) ok = gf_init_easy(&gf, w);
    else if (!strcmp(method, "SPLIT")) ok = gf_init_hard(&gf, w, GF_MULT_SPLIT_TABLE, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, a1, a2, NULL, NULL);
    else if (!strcmp(method, "NOSIMD")) ok = gf_init_hard(&gf, w, GF_MULT_SPLIT_TABLE, GF_REGION_NOSIMD, GF_DIVIDE_DEFAULT, 0, a1, a2, NULL, NULL);
    else { fprintf(stderr, "unknown method %s\n", method); return 2; }
    if (!ok) { fprintf(stderr, "gf init failed for w=%d %s\n", w, method); return 3; }
  }

  uint8_t *S = aligned_alloc(64, bytes + 64), *D = aligned_alloc(64, bytes + 64);
  for (size_t i = 0; i < bytes; i++) { S[i] = (uint8_t) (i * 7 + 3); D[i] = (uint8_t) i; }
  uint32_t mask = (w == 32) ? 0xffffffffu : ((1u << w) - 1);

  double t0 = now();
  for (long r = 0; r < reps; r++) {
    if (is_xor) {
      gf_multby_one(S, D, (int) bytes, 1);
    } else {
      uint32_t val = (uint32_t) (0x9e3779b9u * (uint32_t) (r + 1)) & mask;
      if (val < 2) val += 2;
      gf.multiply_region.w32(&gf, S, D, val, (int) bytes, xr);
    }
  }
  double t1 = now();

  unsigned long h = 0;
  for (size_t i = 0; i < bytes; i += 61) h = h * 131 + D[i];
  if (timing)
    printf("w=%d method=%s bytes=%zu reps=%ld xor=%d MB/s=%.1f hash=%lx\n", w, method, bytes, reps, xr,
           (double) bytes * reps / (t1 - t0) / 1e6, h);
  else
    printf("w=%d method=%s bytes=%zu reps=%ld xor=%d hash=%lx\n", w, method, bytes, reps, xr, h);
  return 0;
}

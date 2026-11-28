/*
 * ISA-L Reed-Solomon encode with the call pattern of Ceph's "isa" plugin (technique reed_sol_van:
 * gf_gen_rs_matrix -> ec_init_tables -> ec_encode_data), in the shape of bench/jerasure_bench.c, so that
 * ISA-L's hand-written RVV assembly and jerasure on the RVV gf-complete can be counted on the same k, m and
 * chunk size (docs/performance-report.md, T11).
 *
 *   isal_bench <k> <m> <chunk> <iters>
 *
 * Each iteration encodes k data chunks into m coding chunks. Prints a hash of the coding chunks.
 * Note: the generator matrix is ISA-L's, not jerasure's, so the coding chunks differ from jerasure's for
 * the same data; the two libraries are compared on cost here and on arithmetic in tests/isal_oracle.c (C5).
 */
#include <stdio.h>
#include <stdlib.h>
#include "erasure_code.h"

int main(int argc, char **argv)
{
  if (argc < 5) { fprintf(stderr, "usage: %s k m chunk iters\n", argv[0]); return 2; }
  int k = atoi(argv[1]), m = atoi(argv[2]), chunk = atoi(argv[3]);
  long iters = atol(argv[4]);
  if (k < 1 || m < 1 || k + m > 255 || chunk < 1) return 2;
  unsigned char *a = malloc((size_t) (k + m) * k), *g = malloc((size_t) 32 * k * m), **bufs = malloc(sizeof(*bufs) * (k + m));
  for (int i = 0; i < k + m; i++) {
    bufs[i] = aligned_alloc(64, ((size_t) chunk + 63) & ~(size_t) 63);
    for (int j = 0; j < chunk; j++) bufs[i][j] = (unsigned char) (j * 31 + i * 7 + (j >> 9));   /* as jerasure_bench */
  }
  gf_gen_rs_matrix(a, k + m, k);
  ec_init_tables(k, m, a + k * k, g);
  for (long it = 0; it < iters; it++) ec_encode_data(chunk, k, m, g, bufs, bufs + k);
  unsigned long h = 1469598103934665603UL;
  for (int i = 0; i < m; i++) for (int j = 0; j < chunk; j++) h = (h ^ bufs[k + i][j]) * 1099511628211UL;
  printf("coding_hash=%016lx\n", h);
  return 0;
}

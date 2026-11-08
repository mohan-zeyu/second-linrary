/*
 * P1: jerasure encode/decode benchmark with Ceph's call pattern
 * (src/erasure-code/jerasure/ErasureCodeJerasure.cc):
 *
 *   jerasure_bench <count|time> <technique> <k> <m> <w> <chunk> <iters> [packetsize]
 *
 *   technique: reed_sol_van   jerasure_matrix_encode / jerasure_matrix_decode(row_k_ones=1)
 *                             with reed_sol_vandermonde_coding_matrix (Ceph's default technique)
 *              reed_sol_r6_op reed_sol_r6_encode (m must be 2) / jerasure_matrix_decode
 *              cauchy_good    cauchy_good_general_coding_matrix -> bitmatrix ->
 *                             jerasure_smart_bitmatrix_to_schedule, jerasure_schedule_encode /
 *                             jerasure_schedule_decode_lazy(smart=1)   (pure region XOR)
 *
 * Each iteration = one encode of k data chunks into m coding chunks, then erasure of m chunks
 * (the first m data chunks: full data reconstruction, the expensive case) and one decode.
 * Encode and decode are timed/counted together; mode "count" also accepts technique suffixes
 * ":enc" / ":dec" to run only one phase per iteration (decode iterations re-decode the same erasures).
 * The decoded data are compared with the original after the last iteration: "verify=OK".
 * Chunks are 64-byte aligned (Ceph aligns to LARGEST_VECTOR_WORDSIZE or more).
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "jerasure.h"
#include "reed_sol.h"
#include "cauchy.h"
#include "galois.h"

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

int main(int argc, char **argv)
{
  if (argc < 8) {
    fprintf(stderr, "usage: %s count|time reed_sol_van|reed_sol_r6_op|cauchy_good[:enc|:dec] k m w chunk iters [packetsize]\n", argv[0]);
    return 2;
  }
  int timing = !strcmp(argv[1], "time");
  char tech[64]; snprintf(tech, sizeof tech, "%s", argv[2]);
  int do_enc = 1, do_dec = 1;
  char *colon = strchr(tech, ':');
  if (colon) { if (!strcmp(colon, ":enc")) do_dec = 0; else if (!strcmp(colon, ":dec")) do_enc = 0; *colon = 0; }
  int k = atoi(argv[3]), m = atoi(argv[4]), w = atoi(argv[5]);
  int chunk = atoi(argv[6]);
  long iters = atol(argv[7]);
  int packetsize = argc > 8 ? atoi(argv[8]) : 2048;
  int cauchy = !strcmp(tech, "cauchy_good");
  int r6 = !strcmp(tech, "reed_sol_r6_op");
  if (cauchy && chunk % (w * packetsize)) { fprintf(stderr, "chunk must be a multiple of w*packetsize\n"); return 2; }
  if (r6 && m != 2) { fprintf(stderr, "reed_sol_r6_op needs m=2\n"); return 2; }

  char **data = malloc(sizeof(char *) * k), **coding = malloc(sizeof(char *) * m), **orig = malloc(sizeof(char *) * k);
  for (int i = 0; i < k; i++) {
    data[i] = aligned_alloc(64, chunk); orig[i] = aligned_alloc(64, chunk);
    for (int j = 0; j < chunk; j++) orig[i][j] = data[i][j] = (char) (j * 31 + i * 7 + (j >> 9));
  }
  for (int i = 0; i < m; i++) coding[i] = aligned_alloc(64, chunk);

  int *matrix = NULL, *bitmatrix = NULL, **schedule = NULL;
  if (cauchy) {
    matrix = cauchy_good_general_coding_matrix(k, m, w);
    bitmatrix = jerasure_matrix_to_bitmatrix(k, m, w, matrix);
    schedule = jerasure_smart_bitmatrix_to_schedule(k, m, w, bitmatrix);
  } else if (r6) {
    matrix = reed_sol_r6_coding_matrix(k, w);
  } else {
    matrix = reed_sol_vandermonde_coding_matrix(k, m, w);
  }
  if (!matrix) { fprintf(stderr, "coding matrix creation failed\n"); return 3; }

  int *erasures = malloc(sizeof(int) * (m + 1));
  for (int i = 0; i < m; i++) erasures[i] = i;
  erasures[m] = -1;

  /* decode-only runs need valid coding chunks first */
  if (!do_enc) {
    if (cauchy) jerasure_schedule_encode(k, m, w, schedule, data, coding, chunk, packetsize);
    else if (r6) reed_sol_r6_encode(k, w, data, coding, chunk);
    else jerasure_matrix_encode(k, m, w, matrix, data, coding, chunk);
  }

  double t_enc = 0, t_dec = 0;
  int rc = 0;
  for (long it = 0; it < iters; it++) {
    double t0 = now();
    if (do_enc) {
      if (cauchy) jerasure_schedule_encode(k, m, w, schedule, data, coding, chunk, packetsize);
      else if (r6) reed_sol_r6_encode(k, w, data, coding, chunk);
      else jerasure_matrix_encode(k, m, w, matrix, data, coding, chunk);
    }
    double t1 = now();
    if (do_dec) {
      for (int i = 0; i < m; i++) memset(data[erasures[i]], 0, chunk);
      if (cauchy) rc |= jerasure_schedule_decode_lazy(k, m, w, bitmatrix, erasures, data, coding, chunk, packetsize, 1);
      else rc |= jerasure_matrix_decode(k, m, w, matrix, 1, erasures, data, coding, chunk);
    }
    double t2 = now();
    t_enc += t1 - t0; t_dec += t2 - t1;
  }

  int ok = (rc == 0);
  for (int i = 0; i < k; i++) if (memcmp(data[i], orig[i], chunk)) ok = 0;
  unsigned long h = 0;
  for (int i = 0; i < m; i++) for (int j = 0; j < chunk; j += 61) h = h * 131 + (unsigned char) coding[i][j];

  double mb = (double) k * chunk * iters / 1e6;
  if (timing)
    printf("tech=%s k=%d m=%d w=%d chunk=%d iters=%ld encode_MB/s=%.1f decode_MB/s=%.1f verify=%s coding_hash=%lx\n",
           argv[2], k, m, w, chunk, iters, do_enc ? mb / t_enc : 0, do_dec ? mb / t_dec : 0, ok ? "OK" : "FAIL", h);
  else
    printf("tech=%s k=%d m=%d w=%d chunk=%d iters=%ld verify=%s coding_hash=%lx\n",
           argv[2], k, m, w, chunk, iters, ok ? "OK" : "FAIL", h);
  return ok ? 0 : 1;
}

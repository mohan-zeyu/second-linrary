/*
 * ec_shapes: the calls that Ceph and liberasurecode (OpenStack Swift) make into jerasure, one kind per run, repeated.
 *
 *   ec_shapes <operation> <k> <m> <w> <bytes> <repetitions> [devices [packet [offset]]]
 *
 *   encode       jerasure_matrix_encode                         Ceph reed_sol_van, liberasurecode jerasure_rs_vand
 *   decode       jerasure_matrix_decode(row_k_ones = 1)         both; every device of the list is computed
 *   clay         the same as decode; the calls of Ceph's clay plugin, see bench/clay_calls.py
 *   repair       the same, but only the first device of the list is wanted: the pointers of the others are NULL.  A library that
 *                has no such rule (up to the second round) gets buffers for them, as its callers have to do.
 *   reconstruct  jerasure_make_decoding_matrix + jerasure_matrix_dotprod for the first device of the list    liberasurecode
 *   delta        one data chunk (first of the list) changes: XOR of old and new, then every coding chunk is updated
 *                                                               Ceph encode_delta + apply_delta
 *   raid6        reed_sol_r6_encode (m = 2)                     Ceph reed_sol_r6_op
 *   local        jerasure_matrix_encode, but every coding chunk is the XOR of its own k/m data chunks       locally repairable codes
 *   unlocal      jerasure_matrix_decode(row_k_ones = 0) of that
 *   schedule     jerasure_schedule_encode                       Ceph cauchy_good
 *   unschedule   jerasure_schedule_decode_lazy(smart = 1)       Ceph cauchy_good
 *   bits         jerasure_bitmatrix_encode                      liberasurecode jerasure_rs_cauchy
 *   unbits       jerasure_bitmatrix_decode(row_k_ones = 0)      liberasurecode jerasure_rs_cauchy
 *   multiply     galois_wNN_region_multiply, added to the destination
 *   xor          galois_region_xor
 *
 * devices is a comma-separated list, data 0..k-1, coding k..k+m-1.  Every buffer starts offset bytes behind a page boundary: Ceph's
 * buffers are page aligned, those of liberasurecode start behind an 80-byte header.  The results are compared with those of a separate
 * encode at the end: "ok".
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

extern int galois_multiply_regions(int k, int m, int w, int *matrix, char **src, char **dest, int bytes);
#pragma weak galois_multiply_regions      /* new in the third round, as is the rule about NULL */

#define MAXDEV 64

static const char *const names[] = { "encode", "decode", "clay", "repair", "reconstruct", "delta", "raid6", "local", "unlocal", "schedule",
                                     "unschedule", "bits", "unbits", "multiply", "xor" };
enum { ENCODE, DECODE, CLAY, REPAIR, RECONSTRUCT, DELTA, RAID6, LOCAL, UNLOCAL, SCHEDULE, UNSCHEDULE, BITS, UNBITS, MULTIPLY, XOR, OPERATIONS };

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

static char *buffer(int bytes, int offset)
{
  void *p;
  if (posix_memalign(&p, 4096, (size_t) bytes + offset + 64)) exit(3);
  return (char *) p + offset;
}

static void region_multiply(int w, char *src, int by, int bytes, char *dest)
{
  if (w == 8) galois_w08_region_multiply(src, by, bytes, dest, 1);
  else if (w == 16) galois_w16_region_multiply(src, by, bytes, dest, 1);
  else galois_w32_region_multiply(src, by, bytes, dest, 1);
}

int main(int argc, char **argv)
{
  if (argc < 7) { fprintf(stderr, "usage: %s operation k m w bytes repetitions [devices [packet [offset]]]\n", argv[0]); return 2; }
  int op;      /* a number: comparing names in the loop would take longer than some of the calls */
  for (op = 0; op < OPERATIONS && strcmp(argv[1], names[op]); op++) ;
  if (op == OPERATIONS) { fprintf(stderr, "unknown operation %s\n", argv[1]); return 2; }
  const int k = atoi(argv[2]), m = atoi(argv[3]), w = atoi(argv[4]), bytes = atoi(argv[5]);
  const long repetitions = atol(argv[6]);
  const int packet = argc > 8 ? atoi(argv[8]) : 2048, offset = argc > 9 ? atoi(argv[9]) : 0;
  const int packets = op == SCHEDULE || op == UNSCHEDULE, bits = op == BITS || op == UNBITS, r6 = op == RAID6;
  const int local = op == LOCAL || op == UNLOCAL;
  char *dev[MAXDEV], *truth[MAXDEV], *wanted[MAXDEV], *fresh = buffer(bytes, 0), *change = buffer(bytes, 0);
  int erased[MAXDEV + 1], n = 0, i, j, d, rc = 0, bad = 0, *matrix, *bitmatrix = NULL, **schedule = NULL;
  uint32_t x;

  if (k + m > MAXDEV || (r6 && m != 2) || ((packets || bits) && bytes % (w * packet))) { fprintf(stderr, "bad shape\n"); return 2; }
  for (char *t = strtok(strdup(argc > 7 ? argv[7] : "0"), ","); t && n < MAXDEV; t = strtok(NULL, ",")) erased[n++] = atoi(t);
  erased[n] = -1;

  for (i = 0; i < k + m; i++) {
    dev[i] = buffer(bytes, offset); truth[i] = buffer(bytes, offset);
    for (x = i * 2654435761u + 1, j = 0; j < bytes; j++) { x = x * 1103515245u + 12345; dev[i][j] = (char) (x >> 16); }
  }
  for (j = 0; j < bytes; j++) fresh[j] = (char) (j * 7);

  if (packets) matrix = cauchy_good_general_coding_matrix(k, m, w);
  else if (bits) matrix = cauchy_original_coding_matrix(k, m, w);
  else if (r6) matrix = reed_sol_r6_coding_matrix(k, w);
  else if (local) for (matrix = malloc(sizeof(int) * k * m), i = 0; i < k * m; i++) matrix[i] = (i % k * m / k == i / k);
  else matrix = reed_sol_vandermonde_coding_matrix(k, m, w);
  if (packets || bits) bitmatrix = jerasure_matrix_to_bitmatrix(k, m, w, matrix);
  if (packets) schedule = jerasure_smart_bitmatrix_to_schedule(k, m, w, bitmatrix);

  if (packets) jerasure_schedule_encode(k, m, w, schedule, dev, dev + k, bytes, packet);
  else if (bits) jerasure_bitmatrix_encode(k, m, w, bitmatrix, dev, dev + k, bytes, packet);
  else jerasure_matrix_encode(k, m, w, matrix, dev, dev + k, bytes);
  for (i = 0; i < k + m; i++) memcpy(truth[i], dev[i], bytes);
  memcpy(wanted, dev, sizeof wanted);
  if (op == REPAIR) for (i = 1; i < n; i++) if (galois_multiply_regions) wanted[erased[i]] = NULL;

  double start = now();
  for (long r = 0; r < repetitions; r++) {
    if (op == ENCODE || op == LOCAL) jerasure_matrix_encode(k, m, w, matrix, dev, dev + k, bytes);
    else if (op == DECODE || op == CLAY || op == UNLOCAL) rc |= jerasure_matrix_decode(k, m, w, matrix, !local, erased, dev, dev + k, bytes);
    else if (op == REPAIR) rc |= jerasure_matrix_decode(k, m, w, matrix, 1, erased, wanted, wanted + k, bytes);
    else if (op == RECONSTRUCT) {
      int *ids = malloc(sizeof(int) * k), *decoding = malloc(sizeof(int) * k * k), *lost = jerasure_erasures_to_erased(k, m, erased);
      rc |= jerasure_make_decoding_matrix(k, m, w, matrix, lost, decoding, ids);
      jerasure_matrix_dotprod(k, w, decoding + erased[0] * k, ids, erased[0], dev, dev + k, bytes);
      free(ids); free(decoding); free(lost);
    }
    else if (op == DELTA) {
      d = erased[0];
      memcpy(change, dev[d], bytes);
      galois_region_xor(fresh, change, bytes);
      for (i = 0; i < m; i++) {
        if (matrix[i * k + d] == 1) galois_region_xor(change, dev[k + i], bytes);
        else region_multiply(w, change, matrix[i * k + d], bytes, dev[k + i]);
      }
    }
    else if (r6) rc |= !reed_sol_r6_encode(k, w, dev, dev + k, bytes);
    else if (op == SCHEDULE) jerasure_schedule_encode(k, m, w, schedule, dev, dev + k, bytes, packet);
    else if (op == UNSCHEDULE) rc |= jerasure_schedule_decode_lazy(k, m, w, bitmatrix, erased, dev, dev + k, bytes, packet, 1);
    else if (op == BITS) jerasure_bitmatrix_encode(k, m, w, bitmatrix, dev, dev + k, bytes, packet);
    else if (op == UNBITS) rc |= jerasure_bitmatrix_decode(k, m, w, bitmatrix, 0, erased, dev, dev + k, bytes, packet);
    else if (op == MULTIPLY) region_multiply(w, dev[0], (int) (2 + r % 100), bytes, dev[1]);
    else if (op == XOR) galois_region_xor(dev[0], dev[1], bytes);
  }
  double seconds = now() - start;

  if (op != DELTA && op != MULTIPLY && op != XOR) for (i = 0; i < k + m; i++) bad += memcmp(dev[i], truth[i], bytes) != 0;
  printf("%s k=%d m=%d w=%d bytes=%d devices=%s: %s, %.1f MB/s of data\n", names[op], k, m, w, bytes, argc > 7 ? argv[7] : "-",
         rc || bad ? "WRONG RESULT" : "ok", (double) k * bytes * repetitions / seconds / 1e6);
  return rc || bad;
}

/*
 * jerasure_threads [threads] [rounds]
 *
 * Several threads use jerasure at the same moment, from the first call on: fields that do not exist yet, the tables behind Cauchy
 * matrices, the shared 2x field of RAID-6, the XOR path, the statistics.  Every thread checks its own results against those of thread 0 computed alone at the end.
 * Built with -fsanitize=thread it also shows data races (tests/run_correctness.sh c11).
 */
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "jerasure.h"
#include "reed_sol.h"
#include "cauchy.h"
#include "galois.h"

#define K 4
#define M 3
#define SIZE 3072

typedef struct { char mem[3][K+M][SIZE] __attribute__((aligned(64))); int cauchy[2][K*M]; int rounds, failed; } job_t;
static int *matrix[3], *bits, **schedule;
static pthread_barrier_t barrier;

static void work(job_t *j)
{
  static const int w[3] = { 8, 16, 32 };
  char *p[3][K+M], old[SIZE];
  int e[4] = { 1, K, 3, -1 }, v, i, r, *c;   /* two data devices, coding device 0 */

  for (i = 0; i < 2; i++) {
    c = cauchy_good_general_coding_matrix(K, M - i, 8);
    memcpy(j->cauchy[i], c, sizeof(int) * K * (M - i));
    free(c);
  }
  for (v = 0; v < 3; v++) for (i = 0; i < K+M; i++) p[v][i] = j->mem[v][i];
  for (r = 0; r < j->rounds; r++) {
    galois_region_xor(p[0][0], p[0][K], SIZE);
    for (v = 0; v < 3; v++) {
      jerasure_matrix_encode(K, M, w[v], matrix[v], p[v], p[v] + K, SIZE);
      memcpy(old, p[v][1], SIZE);
      memset(p[v][1], 0, SIZE); memset(p[v][K], 0, SIZE); memset(p[v][3], 0, SIZE);
      if (jerasure_matrix_decode(K, M, w[v], matrix[v], 1, e, p[v], p[v] + K, SIZE) != 0 || memcmp(old, p[v][1], SIZE)) j->failed++;
    }
    reed_sol_r6_encode(K, w[r % 3], p[r % 3], p[r % 3] + K, SIZE);
    jerasure_schedule_encode(K, M, 8, schedule, p[0], p[0] + K, SIZE, 128);
    jerasure_bitmatrix_encode(K, M, 8, bits, p[1], p[1] + K, SIZE, 128);
  }
}

static void *thread(void *a) { pthread_barrier_wait(&barrier); work((job_t *) a); return NULL; }

int main(int argc, char **argv)
{
  int n = argc > 1 ? atoi(argv[1]) : 4, rounds = argc > 2 ? atoi(argv[2]) : 3, i, v, d, b, failed = 0;
  pthread_t id[64];
  job_t *job = NULL;
  double stats[3];

  if (n > 63) n = 63;
  if (posix_memalign((void **) &job, 64, sizeof(job_t) * (n + 1))) return 2;
  /* rows 1, 2^j, 4^j, without the library's arithmetic: that would create the fields before the threads start */
  for (v = 0; v < 3; v++) {
    matrix[v] = malloc(sizeof(int) * K * M);
    for (i = 0; i < K * M; i++) matrix[v][i] = 1 << (i % K) * (i / K);
  }
  bits = malloc(sizeof(int) * K * 8 * M * 8);
  for (i = 0; i < K * 8 * M * 8; i++) bits[i] = (i * 7 + i / 5) % 3 == 0;
  schedule = jerasure_dumb_bitmatrix_to_schedule(K, M, 8, bits);
  for (i = 0; i <= n; i++) {
    job[i].rounds = rounds; job[i].failed = 0;
    memset(job[i].cauchy, 0, sizeof(job[i].cauchy));
    for (v = 0; v < 3; v++) for (d = 0; d < K+M; d++) for (b = 0; b < SIZE; b++) job[i].mem[v][d][b] = (char) (v * 31 + d * 7 + b * (d + 3));
  }
  pthread_barrier_init(&barrier, NULL, n);
  for (i = 1; i <= n; i++) pthread_create(&id[i], NULL, thread, &job[i]);
  for (i = 1; i <= n; i++) pthread_join(id[i], NULL);
  work(&job[0]);
  for (i = 1; i <= n; i++) failed += job[i].failed + (memcmp(job[i].mem, job[0].mem, sizeof(job[0].mem)) != 0) + (memcmp(job[i].cauchy, job[0].cauchy, sizeof(job[0].cauchy)) != 0);
  jerasure_get_stats(stats);
  printf("jerasure_threads: %d threads, %d rounds, %d failed\n", n, rounds, failed + job[0].failed);
  return failed + job[0].failed != 0;
}

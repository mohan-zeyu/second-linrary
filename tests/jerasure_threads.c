/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * jerasure_threads [threads] [rounds]
 *
 * Several threads make their first calls of jerasure at the same moment: fields that do not exist
 * yet, tables for Cauchy matrices, the field for RAID-6, XOR, statistics.  All of them have the
 * same work.  In the end the main thread does it once more, alone, and the results must be the
 * same.  With -fsanitize=thread the program also shows data races.  Exit status 1 if a result
 * differs.
 *
 * Linked with -Wl,--wrap=getenv.
 */

#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "cauchy.h"
#include "galois.h"
#include "jerasure.h"
#include "reed_sol.h"

#define MAX_THREADS 63
#define K 4
#define M 3
#define SIZE 3072  /* bytes of a region */
#define PACKET 128 /* bytes, with 8 packets for a word */

static const int widths[3] = {8, 16, 32};

typedef struct {
  char regions[3][K + M][SIZE] __attribute__((aligned(64))); /* a stripe for each width */
  int cauchy[2][K * M];
  int failed;
} job_t;

/* The arguments for all threads */
static int threads = 4, rounds = 3;
static int *matrices[3], *bitmatrix, **schedule;
static pthread_barrier_t barrier;

/* gf-complete looks for its environment variables while it finds out about the processor.  In the
   middle of that the threads wait for each other, because by chance they hardly ever are there at
   the same time.  Nobody waits for ever: another version may let a single thread find out. */

#define LONGEST_WAIT 2 /* seconds */

char *__real_getenv(const char *name);

static int waiting; /* threads that have come here */
static __thread int has_waited;

char *__wrap_getenv(const char *name)
{
  const time_t begin = time(NULL);

  if (strncmp(name, "GF_COMPLETE_", 12) == 0 && !has_waited) {
    has_waited = 1;
    __atomic_add_fetch(&waiting, 1, __ATOMIC_RELAXED);
    while (__atomic_load_n(&waiting, __ATOMIC_RELAXED) < threads &&
           time(NULL) - begin <= LONGEST_WAIT) {
      sched_yield();
    }
  }
  return __real_getenv(name);
}

/* Made without the arithmetic of the library, because that would make the fields before the threads
   start */
static void make_arguments(void)
{
  const int elements = K * M;
  int i, v;

  for (v = 0; v < 3; v++) {
    matrices[v] = malloc(sizeof(int) * elements);
    for (i = 0; i < elements; i++) {
      matrices[v][i] = 1 << (i % K) * (i / K); /* the rows 1, 2^j and 4^j */
    }
  }
  bitmatrix = malloc(sizeof(int) * elements * 8 * 8);
  for (i = 0; i < elements * 8 * 8; i++) {
    bitmatrix[i] = ((i * 7 + i / 5) % 3 == 0);
  }
  schedule = jerasure_dumb_bitmatrix_to_schedule(K, M, 8, bitmatrix);
}

static void fill(job_t *job)
{
  int v, i, j;

  memset(job, 0, sizeof(*job));
  for (v = 0; v < 3; v++) {
    for (i = 0; i < K + M; i++) {
      for (j = 0; j < SIZE; j++) {
        job->regions[v][i][j] = (char) (v * 31 + i * 7 + j * (i + 3));
      }
    }
  }
}

static void make_cauchy_matrices(job_t *job)
{
  int i, *matrix;

  for (i = 0; i < 2; i++) {
    matrix = cauchy_good_general_coding_matrix(K, M - i, 8);
    memcpy(job->cauchy[i], matrix, sizeof(int) * K * (M - i));
    free(matrix);
  }
}

/* Loses two data devices and the first coding device, and restores them */
static void encode_and_decode(job_t *job, int v, char **ptrs)
{
  int erasures[] = {1, K, 3, -1}, i;
  char before[SIZE];

  jerasure_matrix_encode(K, M, widths[v], matrices[v], ptrs, ptrs + K, SIZE);
  memcpy(before, ptrs[1], SIZE);
  for (i = 0; i < 3; i++) {
    memset(ptrs[erasures[i]], 0, SIZE);
  }
  if (jerasure_matrix_decode(K, M, widths[v], matrices[v], 1, erasures, ptrs, ptrs + K, SIZE) !=
          0 ||
      memcmp(before, ptrs[1], SIZE) != 0) {
    job->failed++;
  }
}

static void work(job_t *job)
{
  char *ptrs[3][K + M];
  int v, i, round;

  for (v = 0; v < 3; v++) {
    for (i = 0; i < K + M; i++) {
      ptrs[v][i] = job->regions[v][i];
    }
  }
  make_cauchy_matrices(job);
  for (round = 0; round < rounds; round++) {
    galois_region_xor(ptrs[0][0], ptrs[0][K], SIZE);
    for (v = 0; v < 3; v++) {
      encode_and_decode(job, v, ptrs[v]);
    }
    v = round % 3;
    reed_sol_r6_encode(K, widths[v], ptrs[v], ptrs[v] + K, SIZE);
    jerasure_schedule_encode(K, M, 8, schedule, ptrs[0], ptrs[0] + K, SIZE, PACKET);
    jerasure_bitmatrix_encode(K, M, 8, bitmatrix, ptrs[1], ptrs[1] + K, SIZE, PACKET);
  }
}

/* The first call is an XOR, which needs no field but has to find out about the processor.  Nobody
   goes on before all have done that: ThreadSanitizer remembers only the last few accesses to a
   variable, so the others would hide those of the thread that has stored it. */
static void *start(void *argument)
{
  job_t *job = argument;

  pthread_barrier_wait(&barrier);
  galois_region_xor(job->regions[0][0], job->regions[0][K], SIZE);
  pthread_barrier_wait(&barrier);
  work(job);
  return NULL;
}

int main(int argc, char **argv)
{
  pthread_t id[MAX_THREADS];
  job_t *jobs, *alone;
  double statistics[3];
  int i, failed;

  if (argc > 1) threads = atoi(argv[1]);
  if (argc > 2) rounds = atoi(argv[2]);
  if (threads < 1 || threads > MAX_THREADS || rounds < 1) {
    printf("usage: jerasure_threads [threads, up to %d] [rounds]\n", MAX_THREADS);
    return 2;
  }
  jobs = aligned_alloc(64, sizeof(job_t) * (threads + 1));
  if (jobs == NULL) return 2;
  alone = &jobs[threads];
  make_arguments();
  for (i = 0; i <= threads; i++) {
    fill(&jobs[i]);
  }

  pthread_barrier_init(&barrier, NULL, threads);
  for (i = 0; i < threads; i++) {
    if (pthread_create(&id[i], NULL, start, &jobs[i]) != 0) return 2;
  }
  for (i = 0; i < threads; i++) {
    pthread_join(id[i], NULL);
  }

  work(alone);
  failed = alone->failed;
  for (i = 0; i < threads; i++) {
    failed += jobs[i].failed;
    failed += (memcmp(jobs[i].regions, alone->regions, sizeof(alone->regions)) != 0);
    failed += (memcmp(jobs[i].cauchy, alone->cauchy, sizeof(alone->cauchy)) != 0);
  }
  jerasure_get_stats(statistics); /* counted by all threads: called, but not compared */
  printf("jerasure_threads: %d threads, %d rounds, %d failed\n", threads, rounds, failed);
  return failed != 0;
}

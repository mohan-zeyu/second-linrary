/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * Calls each function of the two libraries that can be the first one of a process, in a process of
 * its own.  gf-complete finds out about the CPU when it is asked for the first time.  A function
 * that forgets to ask runs scalar code, or calculates the size of a field without the tables that
 * the field gets afterwards, and which then overwrite what is behind it.
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "galois.h"
#include "gf_complete.h"
#include "gf_cpu.h"
#include "jerasure.h"
#include "liberation.h"
#include "reed_sol.h"

#define K 6
#define W 7
#define PACKET 512 /* bytes */
#define SIZE (W * PACKET)
#define TIME_LIMIT 60 /* seconds for a process, which may never end if its heap is overwritten */

static char memory[K + 2][SIZE];
static char *data[K + 2], **coding = data + K;

/* ---- the first calls; the parameter is w or not used ---- */

static void region_xor(int w)
{
  (void) w;
  galois_region_xor(data[0], data[1], SIZE);
}

static void parity(int w)
{
  (void) w;
  jerasure_do_parity(K, data, coding[0], SIZE);
}

static void bitmatrix(int w)
{
  (void) w;
  jerasure_bitmatrix_encode(K, 2, W, liberation_coding_bitmatrix(K, W), data, coding, SIZE, PACKET);
}

static void schedule(int w)
{
  int *bits = liberation_coding_bitmatrix(K, W);

  (void) w;
  jerasure_schedule_encode(K, 2, W, jerasure_smart_bitmatrix_to_schedule(K, 2, W, bits), data,
                           coding, SIZE, PACKET);
}

static void raid6(int w)
{
  reed_sol_r6_encode(K, w, data, coding, SIZE);
}

static void single_multiply(int w)
{
  galois_single_multiply(1, 1, w);
}

static void default_field(int w)
{
  galois_init_default_field(w);
}

/* An application makes a field: its memory has the size that gf_scratch_size() says */
static void own_field(int w)
{
  gf_t *gf = galois_init_field(w, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, 0, 0);

  galois_change_technique(gf, w);
  galois_single_multiply(1, 1, w);
}

static void scratch_size(int w)
{
  const int size = gf_scratch_size(w, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, 0);
  gf_t gf;

  gf_init_easy(&gf, w);
  if (size != gf_scratch_size(w, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, 0)) {
    printf("the first call of gf_scratch_size() returns another size\n");
    exit(1);
  }
}

/* ---- a process for each of them ---- */

static int processes, failed;

static int known_features(void)
{
  return gf_cpu_supports_intel_sse2 + 2 * gf_cpu_supports_intel_ssse3 +
         4 * gf_cpu_supports_intel_sse4 + 8 * gf_cpu_supports_intel_pclmul +
         16 * gf_cpu_supports_arm_neon + 32 * gf_cpu_supports_riscv_rvv;
}

/* Returns whether everything was right */
static int try_first(const char *name, void (*call)(int), int w)
{
  int status, features;

  fflush(stdout);
  processes++;
  if (fork() == 0) {
    alarm(TIME_LIMIT);
    call(w);
    features = known_features();
    gf_cpu_identify();
    if (features == known_features()) exit(0);
    printf("the CPU is not known\n");
    exit(1);
  }
  if (wait(&status) >= 0 && status == 0) return 1;
  failed++;
  printf("FAILED %s, w = %d, as the first call: status %#x\n", name, w, (unsigned) status);
  return 0;
}

int main(void)
{
  int i, w;

  for (i = 0; i < K + 2; i++) {
    data[i] = memory[i];
  }
  try_first("galois_region_xor", region_xor, 0);
  try_first("jerasure_do_parity", parity, 0);
  try_first("jerasure_bitmatrix_encode", bitmatrix, W);
  try_first("jerasure_schedule_encode", schedule, W);
  for (w = 8; w <= 32; w *= 2) {
    try_first("reed_sol_r6_encode", raid6, w);
  }
  for (w = 1; w <= 32; w++) {
    /* Without the right size the others would overwrite what is behind the field */
    if (!try_first("gf_scratch_size", scratch_size, w)) continue;
    try_first("galois_init_field", own_field, w);
    try_first("galois_init_default_field", default_field, w);
    try_first("galois_single_multiply", single_multiply, w);
  }
  printf("first_call: %d first calls, %d failed\n", processes, failed);
  return failed != 0;
}

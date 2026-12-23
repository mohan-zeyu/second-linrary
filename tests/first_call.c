/*
 * first_call
 *
 * Every entry point of the two libraries that can be the first one of a process, each in a process of its own.  GF-Complete finds out
 * about the CPU when it is first asked something: whoever does without that runs scalar code for good, or asks for the scratch memory of
 * a field too early and gets too little.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
#include "gf_complete.h"
#include "gf_cpu.h"
#include "jerasure.h"
#include "liberation.h"
#include "galois.h"
#include "reed_sol.h"

#define K 6
#define W 7
#define PACKET 512
static char memory[K+2][W*PACKET], *p[K+2];

static int identified(void)
{
  return gf_cpu_supports_intel_sse2 + 2 * gf_cpu_supports_intel_ssse3 + 4 * gf_cpu_supports_arm_neon + 8 * gf_cpu_supports_riscv_rvv;
}

static void region_xor(void) { galois_region_xor(p[0], p[1], W*PACKET); }
static void parity(void) { jerasure_do_parity(K, p, p[K], W*PACKET); }
static void bitmatrix(void) { jerasure_bitmatrix_encode(K, 2, W, liberation_coding_bitmatrix(K, W), p, p + K, W*PACKET, PACKET); }
static void schedule(void)
{
  jerasure_schedule_encode(K, 2, W, jerasure_smart_bitmatrix_to_schedule(K, 2, W, liberation_coding_bitmatrix(K, W)), p, p + K, W*PACKET, PACKET);
}
static void raid6(void) { reed_sol_r6_encode(K, 8, p, p + K, W*PACKET); }
static void own_field(void)
{
  galois_change_technique(galois_init_field(8, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, 0, 0), 8);
  galois_w08_region_multiply(p[0], 7, W*PACKET, p[1], 1);
}
static void own_memory(void)
{
  int size = gf_scratch_size(8, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, 0);
  gf_t gf;
  gf_init_easy(&gf, 8);
  if (size != gf_scratch_size(8, GF_MULT_DEFAULT, GF_REGION_DEFAULT, GF_DIVIDE_DEFAULT, 0, 0)) { printf("the size of the scratch memory changes\n"); exit(1); }
}

int main(void)
{
  static const struct { const char *name; void (*call)(void); } first[] = {
    { "galois_region_xor", region_xor }, { "jerasure_do_parity", parity }, { "jerasure_bitmatrix_encode", bitmatrix },
    { "jerasure_schedule_encode", schedule }, { "reed_sol_r6_encode", raid6 }, { "galois_init_field", own_field }, { "gf_scratch_size", own_memory } };
  int failed = 0, n = sizeof first / sizeof first[0], status, i;

  for (i = 0; i < K+2; i++) p[i] = memory[i];
  for (i = 0; i < n; i++) {
    fflush(stdout);
    if (fork() == 0) {
      gf_t gf;
      int before;
      first[i].call();
      before = identified();
      gf_init_easy(&gf, 8);
      if (before != identified()) printf("the CPU is not identified\n");
      fflush(stdout);
      _exit(before != identified());
    }
    if (wait(&status) < 0 || status != 0) { failed++; printf("FAILED: %s as the first call (status %x)\n", first[i].name, (unsigned) status); }
  }
  printf("first_call: %d entry points, %d failed\n", n, failed);
  return failed != 0;
}

/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * The devices of a stripe for both libraries, and the comparison after each call.
 */

#include "gf_cpu.h"
#include "jerasure_check.h"

void make_stripe(stripe_t *s, int devices, int size, int word)
{
  int i;

  /* The RVV kernels take every address of a word.  The table loops, SSE and NEON want regions whose
     addresses are the same modulo 16. */
  make_regions(&s->ours, devices, size, gf_cpu_supports_riscv_rvv ? word : 16);
  copy_regions(&s->theirs, &s->ours);
  for (i = 0; i < devices; i++) {
    put_device(s, i, i);
  }
}

void free_stripe(stripe_t *s)
{
  free_regions(&s->ours);
  free_regions(&s->theirs);
}

void put_device(stripe_t *s, int device, int region)
{
  s->ptrs[device] = (region < 0) ? NULL : s->ours.region[region];
  s->ref_ptrs[device] = (region < 0) ? NULL : s->theirs.region[region];
}

void lose_devices(stripe_t *s, const int *ids)
{
  int i;

  for (i = 0; ids[i] >= 0; i++) {
    random_bytes(s->ours.region[ids[i]], s->ours.size);
    memcpy(s->theirs.region[ids[i]], s->ours.region[ids[i]], s->ours.size);
  }
}

void compare(const stripe_t *s, const char *function)
{
  const int region = different_region(&s->ours, &s->theirs);
  double statistics[3], ref_statistics[3];

  check(region < 0, "%s: region %d differs", function, region);
  jerasure_get_stats(statistics);
  ref_jerasure_get_stats(ref_statistics);
  check(memcmp(statistics, ref_statistics, sizeof(statistics)) == 0, "%s: other statistics",
        function);
}

void forget_statistics(void)
{
  double unused[3];

  jerasure_get_stats(unused);
  ref_jerasure_get_stats(unused);
}

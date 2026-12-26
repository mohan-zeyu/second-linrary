/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * jerasure_check [seed] [cases] [test[:number]]
 *
 * Every function of jerasure that touches regions or calculates matrices and schedules, against the
 * same function of upstream's jerasure on scalar code.  All bytes in and around the regions, return
 * values and statistics have to be the same.  Where upstream crashes or returns wrong data, the
 * tests say what they expect instead.  Exit status 1 if a comparison fails.
 */

#include "jerasure_check.h"

int main(int argc, char **argv)
{
  static const test_t tests[] = {
      /* with random cases */
      {"matrix-codes", matrix_codes, 0},
      {"bitmatrix-codes", bitmatrix_codes, 0},
      {"region-functions", region_functions, 0},
      {"any-matrices", any_matrices, 0},
      {"shared-buffers", shared_buffers, 0},
      {"shared-packets", shared_packets, 0},
      {"no-data", no_data, 0},
      {"any-schedule", any_schedule, 0},
      {"parity-into-source", parity_into_source, 0},
      /* always the same number of them */
      {"coding-matrices", coding_matrices, 31}, /* w = 2 to 32 */
      {"every-pair", every_pair, 9},            /* three codes, three widths */
      {"unusual-erasures", unusual_erasures, 50},
      {"blaum-roth-7", blaum_roth_7, 6}, /* k = 2 to 7 */
      {"null-pointers", null_pointers, 1},
      {"many-devices", many_devices, 4},
      {"small-stack", small_stack, 3},           /* w = 8, 16, 32 */
      {"other-polynomial", other_polynomial, 3}, /* w = 8, 16, 32 */
      {"own-field", own_field, 1},
      {NULL, NULL, 0},
  };

  return run_tests(argc, argv, "jerasure_check", 300, tests);
}

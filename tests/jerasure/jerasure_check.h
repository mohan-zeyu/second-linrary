/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * jerasure_check calls the functions of jerasure and those of upstream's version with the same
 * arguments and compares everything that they write and return.  This header is for its files: one
 * for each subject, codes.c with random codes, and stripe.c with the regions of both libraries.
 */

#ifndef TESTS_JERASURE_CHECK_H
#define TESTS_JERASURE_CHECK_H

#include <gf_complete.h>
#include <stdlib.h>
#include <string.h>

#include "cauchy.h"
#include "common.h"
#include "galois.h"
#include "jerasure.h"
#include "liberation.h"
#include "reed_sol.h"

/* ---- upstream's functions ---- */

/* tests/reference/jerasure with this gf-complete, but without vector kernels.  The build adds the
   prefix ref_ to all of its symbols. */
#define UPSTREAM(function) extern __typeof__(function) ref_##function

/* No header declares these four */
extern int jerasure_make_decoding_bitmatrix(int, int, int, int *, int *, int *, int *);
extern void galois_w8_region_xor(void *, void *, int);
extern void galois_w16_region_xor(void *, void *, int);
extern void galois_w32_region_xor(void *, void *, int);
UPSTREAM(jerasure_make_decoding_bitmatrix);
UPSTREAM(galois_w8_region_xor);
UPSTREAM(galois_w16_region_xor);
UPSTREAM(galois_w32_region_xor);

UPSTREAM(blaum_roth_coding_bitmatrix);
UPSTREAM(cauchy_good_general_coding_matrix);
UPSTREAM(cauchy_n_ones);
UPSTREAM(cauchy_original_coding_matrix);
UPSTREAM(cauchy_xy_coding_matrix);
UPSTREAM(galois_change_technique);
UPSTREAM(galois_init_field);
UPSTREAM(galois_inverse);
UPSTREAM(galois_region_xor);
UPSTREAM(galois_single_divide);
UPSTREAM(galois_uninit_field);
UPSTREAM(galois_w08_region_multiply);
UPSTREAM(galois_w16_region_multiply);
UPSTREAM(galois_w32_region_multiply);
UPSTREAM(jerasure_bitmatrix_decode);
UPSTREAM(jerasure_bitmatrix_dotprod);
UPSTREAM(jerasure_bitmatrix_encode);
UPSTREAM(jerasure_do_parity);
UPSTREAM(jerasure_do_scheduled_operations);
UPSTREAM(jerasure_dumb_bitmatrix_to_schedule);
UPSTREAM(jerasure_free_schedule);
UPSTREAM(jerasure_free_schedule_cache);
UPSTREAM(jerasure_generate_schedule_cache);
UPSTREAM(jerasure_get_stats);
UPSTREAM(jerasure_invert_bitmatrix);
UPSTREAM(jerasure_invert_matrix);
UPSTREAM(jerasure_invertible_bitmatrix);
UPSTREAM(jerasure_invertible_matrix);
UPSTREAM(jerasure_make_decoding_matrix);
UPSTREAM(jerasure_matrix_decode);
UPSTREAM(jerasure_matrix_dotprod);
UPSTREAM(jerasure_matrix_encode);
UPSTREAM(jerasure_schedule_decode_cache);
UPSTREAM(jerasure_schedule_decode_lazy);
UPSTREAM(jerasure_schedule_encode);
UPSTREAM(jerasure_smart_bitmatrix_to_schedule);
UPSTREAM(liber8tion_coding_bitmatrix);
UPSTREAM(liberation_coding_bitmatrix);
UPSTREAM(reed_sol_galois_w08_region_multby_2);
UPSTREAM(reed_sol_galois_w16_region_multby_2);
UPSTREAM(reed_sol_galois_w32_region_multby_2);
UPSTREAM(reed_sol_r6_coding_matrix);
UPSTREAM(reed_sol_r6_encode);
UPSTREAM(reed_sol_vandermonde_coding_matrix);

/* ---- the regions of both libraries (stripe.c) ---- */

#define MAX_DEVICES 80

/* The devices of a stripe, once for this library and once for upstream's */
typedef struct {
  regions_t ours, theirs;
  char *ptrs[MAX_REGIONS]; /* what the functions get: at first, device i is region i */
  char *ref_ptrs[MAX_REGIONS];
  int result; /* what the last function returned, see TEST_RESULT */
} stripe_t;

/* Random contents, the same for both; word: bytes of a word of the field */
void make_stripe(stripe_t *s, int devices, int size, int word);
void free_stripe(stripe_t *s);

/* Lets the device be this region, or NULL if the region is -1 */
void put_device(stripe_t *s, int device, int region);

/* Other random contents for these devices; the list ends with -1 */
void lose_devices(stripe_t *s, const int *ids);

/* After a call of both libraries: compares the regions, the bytes around them and the statistics */
void compare(const stripe_t *s, const char *function);

/* After a call of one of the libraries */
void forget_statistics(void);

/* Call a function of both libraries and compare what they have done.  In the arguments, which are
   in parentheses, p stands for the pointers to the devices. */
#define TEST(stripe, p, function, arguments) \
  do {                                       \
    char **p = (stripe)->ptrs;               \
                                             \
    function arguments;                      \
    p = (stripe)->ref_ptrs;                  \
    ref_##function arguments;                \
    compare(stripe, #function);              \
  } while (0)

/* The same for a function that returns an int, which stripe->result has afterwards */
#define TEST_RESULT(stripe, p, function, arguments)                                 \
  do {                                                                              \
    char **p = (stripe)->ptrs;                                                      \
    int ref_result;                                                                 \
                                                                                    \
    (stripe)->result = function arguments;                                          \
    p = (stripe)->ref_ptrs;                                                         \
    ref_result = ref_##function arguments;                                          \
    check((stripe)->result == ref_result, "%s returns %d instead of %d", #function, \
          (stripe)->result, ref_result);                                            \
    compare(stripe, #function);                                                     \
  } while (0)

/* The functions for one region in GF(2^w), at the index w / 16 for w = 8, 16 and 32 */
typedef void region_multiply_t(char *region, int multby, int nbytes, char *r2, int add);
typedef void region_multby_2_t(char *region, int nbytes);
extern region_multiply_t *const region_multiply[3], *const ref_region_multiply[3];
extern region_multby_2_t *const region_multby_2[3], *const ref_region_multby_2[3];

/* ---- random codes (codes.c) ---- */

typedef enum {
  RANDOM_MATRIX, /* some losses cannot be repaired */
  VANDERMONDE,
  CAUCHY_ORIGINAL,
  CAUCHY_GOOD,
  LIBERATION,
  WIDE_LIBERATION, /* w = 67, more than a word of 64 bits */
  RANDOM_BITS      /* w = 1: a parity and any other sums */
} kind_t;

typedef struct {
  kind_t kind;
  int k, m, w;
  int *matrix, *bitmatrix; /* NULL if the code has only the other one */
  int size, packetsize;    /* of a region, bytes */
} code_t;

/* A code with a matrix for w = 8, 16 or 32, or one with a bitmatrix for these and other widths */
void random_matrix_code(code_t *c);
void random_bitmatrix_code(code_t *c);
void free_code(code_t *c);

/* With zeros, ones, rows of ones or zeros, equal rows, and so on */
int *random_matrix(int k, int m, int w);

/* A multiple of unit, often a typical size of a region or a small one */
int random_size(int unit);

/* n different ones of the ids 0 to devices-1, and -1 behind them */
void random_ids(int devices, int n, int *ids);

/* 1 to m of the devices; returns how many */
int random_erasures(int k, int m, int *erasures);

/* The first coding device is the XOR of the data devices: the parameter row_k_ones may be 1 */
int has_parity(const code_t *c);

/* The decoding matrix (or bitmatrix) of both libraries, which must be the same, and the ids of the
   devices that it needs.  NULL if the lost devices cannot be restored. */
int *make_decoding_matrix(const code_t *c, int is_bitmatrix, int *erasures, int *ids);

/* Decodes the regions `lost` for a caller who passes NULL for some of the lost devices.  The others
   must become what they are in `repaired`, and nothing else may change. */
typedef int decoder_t(const code_t *c, int row_k_ones, int *erasures, char **ptrs);
void decode_some(const code_t *c, decoder_t *decode, int row_k_ones, int *erasures, regions_t *lost,
                 const regions_t *repaired);

/* ---- the tests, see main.c ---- */

void coding_matrices(int number);
void any_matrices(int number);
void matrix_codes(int number);
void region_functions(int number);
void bitmatrix_codes(int number);
void unusual_erasures(int number);
void blaum_roth_7(int number);
void shared_buffers(int number);
void shared_packets(int number);
void every_pair(int number);
void no_data(int number);
void any_schedule(int number);
void parity_into_source(int number);
void null_pointers(int number);
void many_devices(int number);
void small_stack(int number);
void other_polynomial(int number);
void own_field(int number);

#endif /* TESTS_JERASURE_CHECK_H */

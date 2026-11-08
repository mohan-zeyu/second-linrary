/*
 * C5: Intel ISA-L as the "mainstream library" oracle for GF(2^8) (same field: poly 0x11D).
 *
 *   isal_oracle            (built by tests/run_oracles.sh; links ISA-L's erasure_code sources,
 *                           including its own riscv64 RVV assembly and dispatcher)
 *
 *  (a) ISA-L gf_mul(a,b) == gf-complete w=8 multiply (galois_single_multiply) for all 65,536 pairs.
 *  (b) For Ceph/Swift shapes and chunk sizes: jerasure's RS-Vandermonde coding matrix is fed to
 *      ISA-L's ec_init_tables(); coding chunks from
 *        - jerasure_matrix_encode()            (gf-complete: RVV kernel when available)
 *        - ISA-L ec_encode_data_base()          (portable C)
 *        - ISA-L ec_encode_data()               (dispatcher: ISA-L's RVV assembly when V present)
 *      must be byte-identical.
 *  (c) ISA-L's own Cauchy matrix (gf_gen_cauchy1_matrix) through jerasure_matrix_encode vs ISA-L.
 *  (d) Interop: data chunks erased, recovered by jerasure_matrix_decode() from ISA-L-made coding chunks.
 * CSV on stdout: check,k,m,chunk,bytes_compared,mismatches
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "erasure_code.h"   /* ISA-L */
#include "jerasure.h"
#include "reed_sol.h"
#include "galois.h"

void ec_encode_data_base(int len, int srcs, int dests, unsigned char *v, unsigned char **src, unsigned char **dest);

static uint32_t st = 0x2545f491u;
static uint8_t rnd8(void) { st ^= st << 13; st ^= st >> 17; st ^= st << 5; return (uint8_t) st; }

int main(void)
{
  long bad_total = 0;
  printf("check,k,m,chunk,bytes_compared,mismatches\n");

  /* (a) */
  long bad = 0;
  for (int a = 0; a < 256; a++)
    for (int b = 0; b < 256; b++)
      if (gf_mul((unsigned char) a, (unsigned char) b) != (unsigned char) galois_single_multiply(a, b, 8)) bad++;
  printf("gf_mul_all_pairs,-,-,-,65536,%ld\n", bad);
  bad_total += bad;

  int shapes[][2] = { {2, 2}, {4, 2}, {6, 3}, {7, 3}, {8, 3}, {10, 4}, {12, 4} };
  int chunks[] = { 4096, 4096 + 64, 65536, 1 << 20 };
  for (unsigned si = 0; si < sizeof shapes / sizeof *shapes; si++) {
    int k = shapes[si][0], m = shapes[si][1];
    for (unsigned ci = 0; ci < sizeof chunks / sizeof *chunks; ci++) {
      int len = chunks[ci];
      unsigned char **data = malloc(sizeof(char *) * k), **orig = malloc(sizeof(char *) * k);
      unsigned char **cj = malloc(sizeof(char *) * m), **cb = malloc(sizeof(char *) * m), **cr = malloc(sizeof(char *) * m);
      for (int i = 0; i < k; i++) {
        data[i] = aligned_alloc(64, len); orig[i] = aligned_alloc(64, len);
        for (int j = 0; j < len; j++) orig[i][j] = data[i][j] = rnd8();
      }
      for (int i = 0; i < m; i++) { cj[i] = aligned_alloc(64, len); cb[i] = aligned_alloc(64, len); cr[i] = aligned_alloc(64, len); }
      unsigned char *a = malloc(m * k), *g = malloc(32 * k * m);

      /* (b) jerasure RS-Vandermonde matrix in all three encoders */
      int *mat = reed_sol_vandermonde_coding_matrix(k, m, 8);
      for (int i = 0; i < m * k; i++) a[i] = (unsigned char) mat[i];
      ec_init_tables(k, m, a, g);
      jerasure_matrix_encode(k, m, 8, mat, (char **) data, (char **) cj, len);
      ec_encode_data_base(len, k, m, g, data, cb);
      ec_encode_data(len, k, m, g, data, cr);
      long b1 = 0, b2 = 0;
      for (int i = 0; i < m; i++) for (int j = 0; j < len; j++) { b1 += cj[i][j] != cb[i][j]; b2 += cj[i][j] != cr[i][j]; }
      printf("rs_vand_jerasure_vs_isal_base,%d,%d,%d,%ld,%ld\n", k, m, len, (long) m * len, b1);
      printf("rs_vand_jerasure_vs_isal_dispatch,%d,%d,%d,%ld,%ld\n", k, m, len, (long) m * len, b2);
      bad_total += b1 + b2;

      /* (d) interop: decode with jerasure from ISA-L coding chunks (erase the first m data chunks) */
      int *er = malloc(sizeof(int) * (m + 1));
      for (int i = 0; i < m; i++) { er[i] = i; memset(data[i], 0, len); }
      er[m] = -1;
      int rc = jerasure_matrix_decode(k, m, 8, mat, 1, er, (char **) data, (char **) cr, len);
      long b3 = rc ? 1 : 0;
      for (int i = 0; i < k; i++) b3 += memcmp(data[i], orig[i], len) != 0;
      printf("decode_jerasure_from_isal_parity,%d,%d,%d,%ld,%ld\n", k, m, len, (long) k * len, b3);
      bad_total += b3;

      /* (c) ISA-L's Cauchy matrix through jerasure */
      unsigned char *full = malloc((k + m) * k);
      gf_gen_cauchy1_matrix(full, k + m, k);
      int *imat = malloc(sizeof(int) * m * k);
      for (int i = 0; i < m * k; i++) imat[i] = full[k * k + i];
      ec_init_tables(k, m, full + k * k, g);
      jerasure_matrix_encode(k, m, 8, imat, (char **) data, (char **) cj, len);
      ec_encode_data(len, k, m, g, data, cr);
      long b4 = 0;
      for (int i = 0; i < m; i++) for (int j = 0; j < len; j++) b4 += cj[i][j] != cr[i][j];
      printf("isal_cauchy_matrix_jerasure_vs_isal,%d,%d,%d,%ld,%ld\n", k, m, len, (long) m * len, b4);
      bad_total += b4;

      for (int i = 0; i < k; i++) { free(data[i]); free(orig[i]); }
      for (int i = 0; i < m; i++) { free(cj[i]); free(cb[i]); free(cr[i]); }
      free(data); free(orig); free(cj); free(cb); free(cr); free(a); free(g); free(mat); free(er); free(full); free(imat);
    }
  }
  fprintf(stderr, "isal_oracle: total mismatches %ld\n", bad_total);
  return bad_total ? 1 : 0;
}

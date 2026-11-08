/*
 * C6: liberasurecode's built-in GF(2^16) (src/builtin/rs_vand/rs_galois.c, poly 0x1100b: the
 * arithmetic of OpenStack Swift's "liberasurecode_rs_vand" backend) as oracle for gf-complete w=16,
 * which Swift's "jerasure_rs_vand" backend uses.
 *
 *  (a) rs_galois_mult(a,b) == galois_single_multiply(a,b,16) for 2^20 random pairs + all a with b in {0,1,2,0xffff}
 *  (b) galois_w16_region_multiply() (gf-complete w=16 default: the RVV split 4,16 kernel when V is
 *      present) vs element-wise rs_galois_mult for 512 multipliers x several lengths, xor on/off.
 * CSV on stdout: check,cases,elements_compared,mismatches
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "rs_galois.h"
#include "galois.h"

static uint32_t st = 0x9e3779b9u;
static uint32_t rnd(void) { st ^= st << 13; st ^= st >> 17; st ^= st << 5; return st; }

int main(void)
{
  long bad_total = 0, bad = 0, n = 0;
  rs_galois_init_tables();
  printf("check,cases,elements_compared,mismatches\n");
  for (long i = 0; i < (1L << 20); i++) {
    int a = rnd() & 0xffff, b = rnd() & 0xffff;
    bad += rs_galois_mult(a, b) != galois_single_multiply(a, b, 16); n++;
  }
  int fixed[] = { 0, 1, 2, 0xffff };
  for (int a = 0; a < 65536; a++) for (int j = 0; j < 4; j++) { bad += rs_galois_mult(a, fixed[j]) != galois_single_multiply(a, fixed[j], 16); n++; }
  printf("single_multiply,%ld,%ld,%ld\n", n, n, bad);
  bad_total += bad;

  int lens[] = { 2, 30, 64, 1000, 4096, 65536 + 32 };
  uint16_t *src = aligned_alloc(64, 65536 + 64), *dst = aligned_alloc(64, 65536 + 64), *ref = aligned_alloc(64, 65536 + 64);
  bad = 0; n = 0; long cases = 0;
  for (int v = 0; v < 512; v++) {
    int val = v < 4 ? fixed[v] : (int) (rnd() & 0xffff);
    for (unsigned li = 0; li < sizeof lens / sizeof *lens; li++) {
      int bytes = lens[li], words = bytes / 2;
      for (int add = 0; add < 2; add++) {
        for (int i = 0; i < words; i++) { src[i] = rnd(); dst[i] = ref[i] = rnd(); }
        galois_w16_region_multiply((char *) src, val, bytes, (char *) dst, add);
        for (int i = 0; i < words; i++) {
          uint16_t r = (uint16_t) rs_galois_mult(src[i], val);
          ref[i] = add ? ref[i] ^ r : r;
        }
        for (int i = 0; i < words; i++) bad += dst[i] != ref[i];
        n += words; cases++;
      }
    }
  }
  printf("region_multiply_w16,%ld,%ld,%ld\n", cases, n, bad);
  bad_total += bad;
  fprintf(stderr, "rsvand16_oracle: total mismatches %ld\n", bad_total);
  return bad_total ? 1 : 0;
}

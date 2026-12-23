/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_w16_rvv.c
 *
 * RISC-V Vector (RVV 1.0) kernels for GF(2^16), split 4,16 lazy method, standard memory layout (ALTMAP stays on the scalar path,
 * see gf_w16.c).  A two-field segment access separates the low and the high byte of every word; the product with a multiplier is
 * then eight look-ups per word, one for every 4-bit digit of the word and byte of the product:
 *
 *   low  byte = L0[lo & 15] ^ L1[lo >> 4] ^ L2[hi & 15] ^ L3[hi >> 4]
 *   high byte = H0[lo & 15] ^ H1[lo >> 4] ^ H2[hi & 15] ^ H3[hi >> 4]
 *
 * - multiply_region: one source, one destination; the RVV twin of gf_w16_split_4_16_lazy_sse_multiply_region() and
 *   neon_w16_split_4_multiply_region().
 * - gf_multiply_regions(): k sources, m destinations, one pass over the memory (see gf_w8_rvv.c).  Every segment access is made once
 *   instead of once per pair.
 */

#include "gf_int.h"
#include "gf_w16.h"
#include "gf_rvv_common.h"

#define TABLES 128       /* bytes of the tables L0 H0 L1 H1 L2 H2 L3 H3 of one multiplier */

/* see gf_rvv_common.h; registers 0, 1 of x and of a sum hold low bytes, 2, 3 high bytes */
GF_RVV_INLINE void
sum_of_products(const int M, int k, const uint8_t *actions, const uint8_t *tables, uint8_t *const *src, uint8_t *const *dest,
                size_t bytes, int add)
{
  const size_t h = __riscv_vsetvlmax_e8m1();
  size_t p, vl, n;
  int s;

  for (p = 0; p < bytes; p += 2 * vl) {
    const uint8_t *how = actions, *t = tables, *next;
    vuint8m2x2_t planes;
    GF_RVV_DECLARE(x);
    GF_RVV_DECLARE(sumA); GF_RVV_DECLARE(sumB); GF_RVV_DECLARE(sumC); GF_RVV_DECLARE(sumD);

    vl = __riscv_vsetvl_e8m2((bytes - p) / 2);
#define PART(b, q) __riscv_vget_v_u8m2_u8m1(__riscv_vget_v_u8m2x2_u8m2(planes, b), q)
#define SPLIT(s) s##0 = PART(0, 0); s##1 = PART(0, 1); s##2 = PART(1, 0); s##3 = PART(1, 1)
#define LOAD(i, sum) if (M > i && add) { planes = __riscv_vlseg2e8_v_u8m2x2(dest[i] + p, vl); SPLIT(sum); } else GF_RVV_ZERO(sum);
#define STORE(i, sum) if (M > i) {                                                                                           \
      __riscv_vsseg2e8_v_u8m1x2(dest[i] + p, __riscv_vcreate_v_u8m1x2(sum##0, sum##2), n);                                   \
      __riscv_vsseg2e8_v_u8m1x2(dest[i] + p + 2 * n, __riscv_vcreate_v_u8m1x2(sum##1, sum##3), vl - n); }
/* add what digit d of the words, the index of the bytes in a and b, contributes to the products */
#define DIGIT(d, index, a, b) {                                                                                              \
      vuint8m1_t digit0 = index(a), digit1 = index(b);                                                                       \
      next = t + 32 * d;                                                                                                     \
      TIMES(0, sumA) TIMES(1, sumB) TIMES(2, sumC) TIMES(3, sumD)                                                            \
    }
#define TIMES(i, sum) if (M > i && how[i] == GF_RVV_PRODUCT) {                                                               \
      vuint8m1_t low = __riscv_vle8_v_u8m1(next, h), high = __riscv_vle8_v_u8m1(next + 16, h);                               \
      next += TABLES;                                                                                                        \
      GF_RVV_XOR_TO(sum##0, GF_RVV_LOOK_UP(low, digit0)); GF_RVV_XOR_TO(sum##1, GF_RVV_LOOK_UP(low, digit1));                \
      GF_RVV_XOR_TO(sum##2, GF_RVV_LOOK_UP(high, digit0)); GF_RVV_XOR_TO(sum##3, GF_RVV_LOOK_UP(high, digit1));              \
    }

    LOAD(0, sumA) LOAD(1, sumB) LOAD(2, sumC) LOAD(3, sumD)
    for (s = 0; s < k; s++, how += M + 1) {
      planes = __riscv_vlseg2e8_v_u8m2x2(src[s] + p, vl);
      SPLIT(x);
      GF_RVV_PLAIN(0, sumA) GF_RVV_PLAIN(1, sumB) GF_RVV_PLAIN(2, sumC) GF_RVV_PLAIN(3, sumD)
      if (how[M] == 0) continue;
      DIGIT(0, GF_RVV_LOW_DIGIT, x0, x1)
      DIGIT(1, GF_RVV_HIGH_DIGIT, x0, x1)
      DIGIT(2, GF_RVV_LOW_DIGIT, x2, x3)
      DIGIT(3, GF_RVV_HIGH_DIGIT, x2, x3)
      t = next - 32 * 3;
    }
    n = (vl < h) ? vl : h;
    STORE(0, sumA) STORE(1, sumB) STORE(2, sumC) STORE(3, sumD)
  }
#undef PART
#undef SPLIT
#undef LOAD
#undef STORE
#undef DIGIT
#undef TIMES
}

/* d = a s (+ d).  With one source and one destination there are registers for all eight tables. */
static void
split_region(const uint8_t *s, uint8_t *d, size_t bytes, const uint8_t *tables, int xor)
{
  size_t words = bytes / 2;
  size_t h = __riscv_vsetvlmax_e8m1();
#define TABLE(n) const vuint8m1_t t##n = __riscv_vle8_v_u8m1(tables + 16 * n, h);
  TABLE(0) TABLE(1) TABLE(2) TABLE(3) TABLE(4) TABLE(5) TABLE(6) TABLE(7)
#undef TABLE

  for (; words > 0; words -= h, s += 2 * h, d += 2 * h) {
    vuint8m1x2_t planes;
    vuint8m1_t x, digit, low, high;

    h = __riscv_vsetvl_e8m1(words);              /* from here on also the length in the macros */
    planes = __riscv_vlseg2e8_v_u8m1x2(s, h);
    x = __riscv_vget_v_u8m1x2_u8m1(planes, 0);
    digit = GF_RVV_LOW_DIGIT(x);
    low = GF_RVV_LOOK_UP(t0, digit); high = GF_RVV_LOOK_UP(t1, digit);
    digit = GF_RVV_HIGH_DIGIT(x);
    GF_RVV_XOR_TO(low, GF_RVV_LOOK_UP(t2, digit)); GF_RVV_XOR_TO(high, GF_RVV_LOOK_UP(t3, digit));
    x = __riscv_vget_v_u8m1x2_u8m1(planes, 1);
    digit = GF_RVV_LOW_DIGIT(x);
    GF_RVV_XOR_TO(low, GF_RVV_LOOK_UP(t4, digit)); GF_RVV_XOR_TO(high, GF_RVV_LOOK_UP(t5, digit));
    digit = GF_RVV_HIGH_DIGIT(x);
    GF_RVV_XOR_TO(low, GF_RVV_LOOK_UP(t6, digit)); GF_RVV_XOR_TO(high, GF_RVV_LOOK_UP(t7, digit));
    if (xor) {
      planes = __riscv_vlseg2e8_v_u8m1x2(d, h);
      GF_RVV_XOR_TO(low, __riscv_vget_v_u8m1x2_u8m1(planes, 0));
      GF_RVV_XOR_TO(high, __riscv_vget_v_u8m1x2_u8m1(planes, 1));
    }
    __riscv_vsseg2e8_v_u8m1x2(d, __riscv_vcreate_v_u8m1x2(low, high), h);
  }
}

static
void
gf_w16_split_4_16_lazy_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int xor)
{
  uint8_t tables[TABLES + __riscv_vlenb()];
  gf_region_data rd;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  /* The checks of the scalar split 8,16 path (2-byte words); RVV needs no aligned part, so the kernel gets the whole region. */
  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 2);
  gf_rvv_digit_tables(gf, val, tables);
  split_region((const uint8_t *) src, (uint8_t *) dest, bytes, tables, xor);
}

static void
one_destination(int k, const uint8_t *how, const uint8_t *tables, uint8_t *const *src, uint8_t *const *dest, size_t bytes, int add)
{
  gf_rvv_one_destination(k, how, tables, src, dest[0], bytes, add, split_region, TABLES);
}
GF_RVV_KERNELS(sum_of_products, one_destination)

int gf_w16_rvv_multiply_regions(gf_t *gf, int k, int m, const int *matrix, uint8_t *const *src, uint8_t *const *dest, size_t bytes)
{
  if (gf->multiply_region.w32 != gf_w16_split_4_16_lazy_multiply_region_rvv || bytes % 2 != 0) return 0;
  gf_rvv_multiply_regions(gf, k, m, matrix, src, dest, bytes, sum_of_products_kernels, gf_rvv_digit_tables, TABLES);
  return 1;
}

void gf_w16_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w16_split_4_16_lazy_multiply_region_rvv)
}

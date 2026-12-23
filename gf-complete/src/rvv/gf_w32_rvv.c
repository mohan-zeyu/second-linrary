/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_w32_rvv.c
 *
 * RISC-V Vector (RVV 1.0) kernels for GF(2^32), split 4,32 lazy method, standard memory layout (ALTMAP is not offered on RVV, see
 * gf.c).  A four-field segment access separates the bytes of every word; the product with a multiplier is then 32 look-ups per word,
 * one for every 4-bit digit d of the word and byte b of the product:
 *
 *   byte b = sum over d of T[d][b][digit d]
 *
 * - multiply_region: one source, one destination; the RVV twin of gf_w32_split_4_32_lazy_sse_multiply_region() and
 *   neon_w32_split_4_32_multiply_region().
 * - gf_multiply_regions(): k sources, m destinations, one pass over the memory (see gf_w8_rvv.c).
 *
 * The 32 tables of a multiplier cannot all stay in registers beside the data; those that do not are loaded where they are used.
 */

#include "gf_int.h"
#include "gf_w32.h"
#include "gf_rvv_common.h"

#define TABLES 512       /* bytes of the tables T of one multiplier */

/* see gf_rvv_common.h; register b of x and of a sum holds byte b of every word */
GF_RVV_INLINE void
sum_of_products(const int M, int k, const uint8_t *actions, const uint8_t *tables, uint8_t *const *src, uint8_t *const *dest,
                size_t bytes, int add)
{
  const size_t h = __riscv_vsetvlmax_e8m1();
  size_t p, vl;
  int s;

  for (p = 0; p < bytes; p += 4 * vl) {
    const uint8_t *how = actions, *t = tables, *next;
    vuint8m1x4_t planes;
    GF_RVV_DECLARE(x);
    GF_RVV_DECLARE(sumA); GF_RVV_DECLARE(sumB); GF_RVV_DECLARE(sumC); GF_RVV_DECLARE(sumD);

    vl = __riscv_vsetvl_e8m1((bytes - p) / 4);
#define PART(b) __riscv_vget_v_u8m1x4_u8m1(planes, b)
#define SPLIT(s) s##0 = PART(0); s##1 = PART(1); s##2 = PART(2); s##3 = PART(3)
#define LOAD(i, sum) if (M > i && add) { planes = __riscv_vlseg4e8_v_u8m1x4(dest[i] + p, vl); SPLIT(sum); } else GF_RVV_ZERO(sum);
#define STORE(i, sum) if (M > i) __riscv_vsseg4e8_v_u8m1x4(dest[i] + p, __riscv_vcreate_v_u8m1x4(sum##0, sum##1, sum##2, sum##3), vl);
/* add what digit d of the words, the index of the bytes in x, contributes to the products */
#define DIGIT(d, index, x) {                                                                                                 \
      vuint8m1_t digit = index(x);                                                                                           \
      next = t + 64 * d;                                                                                                     \
      TIMES(0, sumA) TIMES(1, sumB) TIMES(2, sumC) TIMES(3, sumD)                                                            \
    }
#define TIMES(i, sum) if (M > i && how[i] == GF_RVV_PRODUCT) {                                                               \
      GF_RVV_XOR_TO(sum##0, ENTRY(0)); GF_RVV_XOR_TO(sum##1, ENTRY(1));                                                      \
      GF_RVV_XOR_TO(sum##2, ENTRY(2)); GF_RVV_XOR_TO(sum##3, ENTRY(3));                                                      \
      next += TABLES;                                                                                                        \
    }
#define ENTRY(b) GF_RVV_LOOK_UP(__riscv_vle8_v_u8m1(next + 16 * b, h), digit)

    LOAD(0, sumA) LOAD(1, sumB) LOAD(2, sumC) LOAD(3, sumD)
    for (s = 0; s < k; s++, how += M + 1) {
      planes = __riscv_vlseg4e8_v_u8m1x4(src[s] + p, vl);
      SPLIT(x);
      GF_RVV_PLAIN(0, sumA) GF_RVV_PLAIN(1, sumB) GF_RVV_PLAIN(2, sumC) GF_RVV_PLAIN(3, sumD)
      if (how[M] == 0) continue;
      DIGIT(0, GF_RVV_LOW_DIGIT, x0)    DIGIT(1, GF_RVV_HIGH_DIGIT, x0)
      DIGIT(2, GF_RVV_LOW_DIGIT, x1)    DIGIT(3, GF_RVV_HIGH_DIGIT, x1)
      DIGIT(4, GF_RVV_LOW_DIGIT, x2)    DIGIT(5, GF_RVV_HIGH_DIGIT, x2)
      DIGIT(6, GF_RVV_LOW_DIGIT, x3)    DIGIT(7, GF_RVV_HIGH_DIGIT, x3)
      t = next - 64 * 7;
    }
    STORE(0, sumA) STORE(1, sumB) STORE(2, sumC) STORE(3, sumD)
  }
#undef PART
#undef SPLIT
#undef LOAD
#undef STORE
#undef DIGIT
#undef TIMES
#undef ENTRY
}

/* d = a s (+ d).  With one source and one destination there are registers for half of the tables, those of the digits 0..3. */
static void
split_region(const uint8_t *s, uint8_t *d, size_t bytes, const uint8_t *tables, int xor)
{
  size_t words = bytes / 4;
  const size_t h = __riscv_vsetvlmax_e8m1();
#define TABLE(d, b) __riscv_vle8_v_u8m1(tables + 64 * d + 16 * b, h)
#define KEEP(d) const vuint8m1_t t##d##0 = TABLE(d, 0), t##d##1 = TABLE(d, 1), t##d##2 = TABLE(d, 2), t##d##3 = TABLE(d, 3);
  KEEP(0) KEEP(1) KEEP(2) KEEP(3)
#undef KEEP
  size_t vl;

  for (; words > 0; words -= vl, s += 4 * vl, d += 4 * vl) {
    vuint8m1x4_t planes;
    vuint8m1_t x, digit, sum0, sum1, sum2, sum3;

    vl = __riscv_vsetvl_e8m1(words);
    planes = __riscv_vlseg4e8_v_u8m1x4(s, vl);
#define PART(b) __riscv_vget_v_u8m1x4_u8m1(planes, b)
#define LOOK_UPS(t0, t1, t2, t3)                                                                                             \
    GF_RVV_XOR_TO(sum0, GF_RVV_LOOK_UP(t0, digit)); GF_RVV_XOR_TO(sum1, GF_RVV_LOOK_UP(t1, digit));                          \
    GF_RVV_XOR_TO(sum2, GF_RVV_LOOK_UP(t2, digit)); GF_RVV_XOR_TO(sum3, GF_RVV_LOOK_UP(t3, digit));
#define KEPT(d) LOOK_UPS(t##d##0, t##d##1, t##d##2, t##d##3)
#define LOADED(d) LOOK_UPS(TABLE(d, 0), TABLE(d, 1), TABLE(d, 2), TABLE(d, 3))
    x = PART(0);
    digit = GF_RVV_LOW_DIGIT(x);
    sum0 = GF_RVV_LOOK_UP(t00, digit); sum1 = GF_RVV_LOOK_UP(t01, digit);
    sum2 = GF_RVV_LOOK_UP(t02, digit); sum3 = GF_RVV_LOOK_UP(t03, digit);
    digit = GF_RVV_HIGH_DIGIT(x); KEPT(1)
    x = PART(1); digit = GF_RVV_LOW_DIGIT(x); KEPT(2) digit = GF_RVV_HIGH_DIGIT(x); KEPT(3)
    x = PART(2); digit = GF_RVV_LOW_DIGIT(x); LOADED(4) digit = GF_RVV_HIGH_DIGIT(x); LOADED(5)
    x = PART(3); digit = GF_RVV_LOW_DIGIT(x); LOADED(6) digit = GF_RVV_HIGH_DIGIT(x); LOADED(7)
    if (xor) {
      planes = __riscv_vlseg4e8_v_u8m1x4(d, vl);
      GF_RVV_XOR_TO(sum0, PART(0)); GF_RVV_XOR_TO(sum1, PART(1)); GF_RVV_XOR_TO(sum2, PART(2)); GF_RVV_XOR_TO(sum3, PART(3));
    }
    __riscv_vsseg4e8_v_u8m1x4(d, __riscv_vcreate_v_u8m1x4(sum0, sum1, sum2, sum3), vl);
  }
#undef TABLE
#undef PART
#undef LOOK_UPS
#undef KEPT
#undef LOADED
}

static
void
gf_w32_split_4_32_lazy_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int xor)
{
  uint8_t tables[TABLES + __riscv_vlenb()];
  gf_region_data rd;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  /* The checks of the scalar split paths (4-byte words); RVV needs no aligned part, so the kernel gets the whole region. */
  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 4);
  gf_rvv_digit_tables(gf, val, tables);
  split_region((const uint8_t *) src, (uint8_t *) dest, bytes, tables, xor);
}

static void
one_destination(int k, const uint8_t *how, const uint8_t *tables, uint8_t *const *src, uint8_t *const *dest, size_t bytes, int add)
{
  gf_rvv_one_destination(k, how, tables, src, dest[0], bytes, add, split_region, TABLES);
}
GF_RVV_KERNELS(sum_of_products, one_destination)

int gf_w32_rvv_multiply_regions(gf_t *gf, int k, int m, const int *matrix, uint8_t *const *src, uint8_t *const *dest, size_t bytes)
{
  if (gf->multiply_region.w32 != gf_w32_split_4_32_lazy_multiply_region_rvv || bytes % 4 != 0) return 0;
  gf_rvv_multiply_regions(gf, k, m, matrix, src, dest, bytes, sum_of_products_kernels, gf_rvv_digit_tables, TABLES);
  return 1;
}

void gf_w32_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w32_split_4_32_lazy_multiply_region_rvv)
}

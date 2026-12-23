/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 *
 * gf_w8_rvv.c
 *
 * RISC-V Vector (RVV 1.0) kernels for GF(2^8) with the split 8,4 tables of Plank et al. (FAST'13):
 *
 *   a * x = low[a][x & 0x0f] ^ high[a][x >> 4]
 *
 * - multiply_region: one source, one destination; the RVV twin of gf_w8_split_multiply_region_sse() (pshufb) and
 *   gf_w8_split_multiply_region_neon() (tbl).  For GF_MULT_DEFAULT (hybrid gf_w8_default_data) and explicit SPLIT 8 4.
 * - gf_multiply_regions(): k sources, m destinations, one pass over the memory.  The sums stay in registers while the sources go by,
 *   so every source is read once and every destination written once, where region by region a (k, m) code reads the sources m times
 *   and reads and writes the destinations k times.
 * - multiply_region of GF_MULT_BYTWO_b, which has no tables.
 */

#include "gf_int.h"
#include "gf_w8.h"
#include "gf_rvv_common.h"

#define TABLES 32        /* bytes of the tables low, high of one multiplier */

/* the digits of x0..x3 */
#define LOW_DIGITS                                                                                                           \
  lo0 = GF_RVV_LOW_DIGIT(x0); lo1 = GF_RVV_LOW_DIGIT(x1); lo2 = GF_RVV_LOW_DIGIT(x2); lo3 = GF_RVV_LOW_DIGIT(x3)
#define HIGH_DIGITS                                                                                                          \
  hi0 = GF_RVV_HIGH_DIGIT(x0); hi1 = GF_RVV_HIGH_DIGIT(x1); hi2 = GF_RVV_HIGH_DIGIT(x2); hi3 = GF_RVV_HIGH_DIGIT(x3)
/* r = the product with the multiplier of the tables low, high */
#define SET_PRODUCT(r)                                                                                                       \
  r##0 = __riscv_vxor_vv_u8m1(GF_RVV_LOOK_UP(low, lo0), GF_RVV_LOOK_UP(high, hi0), h);                                       \
  r##1 = __riscv_vxor_vv_u8m1(GF_RVV_LOOK_UP(low, lo1), GF_RVV_LOOK_UP(high, hi1), h);                                       \
  r##2 = __riscv_vxor_vv_u8m1(GF_RVV_LOOK_UP(low, lo2), GF_RVV_LOOK_UP(high, hi2), h);                                       \
  r##3 = __riscv_vxor_vv_u8m1(GF_RVV_LOOK_UP(low, lo3), GF_RVV_LOOK_UP(high, hi3), h)

/* d = a s (+ d); also GF(2^4), whose bytes hold two words (gf_w4_rvv.c) */
void gf_rvv_split_region(const uint8_t *s, uint8_t *d, size_t bytes, const uint8_t *low_table, const uint8_t *high_table, int xor)
{
  const size_t h = __riscv_vsetvlmax_e8m1();
  vuint8m1_t low = __riscv_vle8_v_u8m1(low_table, 16), high = __riscv_vle8_v_u8m1(high_table, 16);  /* lanes >= 16: never indexed */
  size_t vl;

  for (; bytes >= 4 * h; bytes -= 4 * h, s += 4 * h, d += 4 * h) {
    GF_RVV_DECLARE(x); GF_RVV_DECLARE(lo); GF_RVV_DECLARE(hi); GF_RVV_DECLARE(r);
    vuint8m4_t group = __riscv_vle8_v_u8m4(s, 4 * h);
    GF_RVV_SPLIT(x, group);
    LOW_DIGITS;
    HIGH_DIGITS;
    SET_PRODUCT(r);
    if (xor) {
      group = __riscv_vle8_v_u8m4(d, 4 * h);
      GF_RVV_SPLIT(x, group);
      GF_RVV_ADD(r, x);
    }
    GF_RVV_STORE(d, r, 4 * h);
  }
  for (; bytes > 0; bytes -= vl, s += vl, d += vl) {
    vl = __riscv_vsetvl_e8m1(bytes);
    vuint8m1_t x = __riscv_vle8_v_u8m1(s, vl);
    vuint8m1_t r = __riscv_vxor_vv_u8m1(GF_RVV_LOOK_UP(low, GF_RVV_LOW_DIGIT(x)), GF_RVV_LOOK_UP(high, GF_RVV_HIGH_DIGIT(x)), h);
    if (xor) GF_RVV_XOR_TO(r, __riscv_vle8_v_u8m1(d, vl));
    __riscv_vse8_v_u8m1(d, r, vl);
  }
}

/* see gf_rvv_common.h */
GF_RVV_INLINE void
sum_of_products(const int M, int k, const uint8_t *actions, const uint8_t *tables, uint8_t *const *src, uint8_t *const *dest,
                size_t bytes, int add)
{
  const size_t h = __riscv_vsetvlmax_e8m1();
  size_t p, vl;
  int s;

  for (p = 0; p < bytes; p += vl) {
    const uint8_t *how = actions, *t = tables;
    vuint8m4_t group;
    GF_RVV_DECLARE(x); GF_RVV_DECLARE(lo); GF_RVV_DECLARE(hi);
    GF_RVV_DECLARE(sumA); GF_RVV_DECLARE(sumB); GF_RVV_DECLARE(sumC); GF_RVV_DECLARE(sumD);

    vl = __riscv_vsetvl_e8m4(bytes - p);
#define TABLE_PAIR                                                                                                           \
    vuint8m1_t low = __riscv_vle8_v_u8m1(t, h), high = __riscv_vle8_v_u8m1(t + 16, h);                                       \
    t += TABLES;
#define TIMES(i, sum) if (M > i && how[i] == GF_RVV_PRODUCT) {                                                               \
      TABLE_PAIR                                                                                                             \
      GF_RVV_XOR_TO(sum##0, GF_RVV_LOOK_UP(low, lo0)); GF_RVV_XOR_TO(sum##1, GF_RVV_LOOK_UP(low, lo1));                      \
      GF_RVV_XOR_TO(sum##2, GF_RVV_LOOK_UP(low, lo2)); GF_RVV_XOR_TO(sum##3, GF_RVV_LOOK_UP(low, lo3));                      \
      GF_RVV_XOR_TO(sum##0, GF_RVV_LOOK_UP(high, hi0)); GF_RVV_XOR_TO(sum##1, GF_RVV_LOOK_UP(high, hi1));                    \
      GF_RVV_XOR_TO(sum##2, GF_RVV_LOOK_UP(high, hi2)); GF_RVV_XOR_TO(sum##3, GF_RVV_LOOK_UP(high, hi3));                    \
    }
/* begin a sum with the first source: its coefficients are only 0 and 1, or there are products among them */
#define BEGIN_PLAIN(i, sum) if (M > i) {                                                                                     \
      if (how[i] == GF_RVV_ITSELF) { sum##0 = x0; sum##1 = x1; sum##2 = x2; sum##3 = x3; } else { GF_RVV_ZERO(sum); } }
#define BEGIN(i, sum) if (M > i && how[i] == GF_RVV_PRODUCT) { TABLE_PAIR SET_PRODUCT(sum); } else BEGIN_PLAIN(i, sum)
#define LOAD(i, sum) if (M > i) { group = __riscv_vle8_v_u8m4(dest[i] + p, vl); GF_RVV_SPLIT(sum, group); }
#define STORE(i, sum) if (M > i) { GF_RVV_STORE(dest[i] + p, sum, vl); }

    s = 0;
    if (add) {
      LOAD(0, sumA) LOAD(1, sumB) LOAD(2, sumC) LOAD(3, sumD)
    } else {
      group = __riscv_vle8_v_u8m4(src[0] + p, vl);
      GF_RVV_SPLIT(x, group);
      if (how[M] == 0) {
        BEGIN_PLAIN(0, sumA) BEGIN_PLAIN(1, sumB) BEGIN_PLAIN(2, sumC) BEGIN_PLAIN(3, sumD)
      } else {
        LOW_DIGITS;
        HIGH_DIGITS;
        BEGIN(0, sumA) BEGIN(1, sumB) BEGIN(2, sumC) BEGIN(3, sumD)
      }
      how += M + 1;
      s = 1;
    }
    for (; s < k; s++, how += M + 1) {
      group = __riscv_vle8_v_u8m4(src[s] + p, vl);
      GF_RVV_SPLIT(x, group);
      GF_RVV_PLAIN(0, sumA) GF_RVV_PLAIN(1, sumB) GF_RVV_PLAIN(2, sumC) GF_RVV_PLAIN(3, sumD)
      if (how[M] == 0) continue;
      LOW_DIGITS;
      HIGH_DIGITS;                /* from here on x is dead: M = 4 has no register to spare */
      TIMES(0, sumA) TIMES(1, sumB) TIMES(2, sumC) TIMES(3, sumD)
    }
    STORE(0, sumA) STORE(1, sumB) STORE(2, sumC) STORE(3, sumD)
  }
#undef TABLE_PAIR
#undef TIMES
#undef BEGIN_PLAIN
#undef BEGIN
#undef LOAD
#undef STORE
}
static __attribute__((noinline)) gf_rvv_kernel sum_of_products_1;
GF_RVV_KERNEL(sum_of_products, 1)
GF_RVV_KERNELS(sum_of_products, sum_of_products_1)

static
void
gf_w8_split_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int xor)
{
  struct gf_w8_half_table_data *htd;
  gf_region_data rd;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  /* gf_w8_half_table_data is the prefix of gf_w8_default_data (gf_w8.h), so this serves both the DEFAULT hybrid and SPLIT 8 4. */
  htd = (struct gf_w8_half_table_data *) ((gf_internal_t *) (gf->scratch))->private;

  /* The argument checks of the scalar table path (align 1); RVV needs no aligned part, so the kernel gets the whole region. */
  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 1);
  gf_rvv_split_region((const uint8_t *) src, (uint8_t *) dest, bytes, htd->low[val], htd->high[val], xor);
}

static void copy_tables(gf_t *gf, uint32_t val, uint8_t *tables)
{
  struct gf_w8_half_table_data *htd = (struct gf_w8_half_table_data *) ((gf_internal_t *) (gf->scratch))->private;

  memcpy(tables, htd->low[val], 16);
  memcpy(tables + 16, htd->high[val], 16);
}

int gf_w8_rvv_multiply_regions(gf_t *gf, int k, int m, const int *matrix, uint8_t *const *src, uint8_t *const *dest, size_t bytes)
{
  if (gf->multiply_region.w32 != gf_w8_split_multiply_region_rvv) return 0;
  gf_rvv_multiply_regions(gf, k, m, matrix, src, dest, bytes, sum_of_products_kernels, copy_tables, TABLES);
  return 1;
}

void gf_w8_rvv_split_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w8_split_multiply_region_rvv)
}

/* GF_MULT_BYTWO_b, shift and add: the RVV twin of gf_w8_bytwo_b_sse_multiply_region().  For programs that ask for this method or call
   jerasure's reed_sol_galois_w08_region_multby_2(), which does; reed_sol_r6_encode() uses gf_raid6_regions() instead. */
GF_RVV_INLINE vuint8m8_t
times_two(vuint8m8_t a, uint8_t poly, size_t vl)
{
  vbool1_t top = __riscv_vmslt_vx_i8m8_b1(__riscv_vreinterpret_v_u8m8_i8m8(a), 0, vl);

  a = __riscv_vadd_vv_u8m8(a, a, vl);
  return __riscv_vxor_vx_u8m8_mu(top, a, a, poly, vl);
}

static
void
gf_w8_bytwo_b_multiply_region_rvv(gf_t *gf, void *src, void *dest, gf_val_32_t val, int bytes, int xor)
{
  const uint8_t poly = (uint8_t) ((gf_internal_t *) gf->scratch)->prim_poly, *s = (const uint8_t *) src;
  uint8_t *d = (uint8_t *) dest;
  gf_region_data rd;
  size_t n, vl;
  uint32_t v;

  if (val == 0) { gf_multby_zero(dest, bytes, xor); return; }
  if (val == 1) { gf_multby_one(src, dest, bytes, xor); return; }

  gf_set_region_data(&rd, gf, src, dest, bytes, val, xor, 1);
  for (n = bytes; n > 0; n -= vl, s += vl, d += vl) {
    vl = __riscv_vsetvl_e8m8(n);
    vuint8m8_t a = __riscv_vle8_v_u8m8(s, vl), sum;
    for (v = val; (v & 1) == 0; v >>= 1) a = times_two(a, poly, vl);
    sum = xor ? __riscv_vxor_vv_u8m8(a, __riscv_vle8_v_u8m8(d, vl), vl) : a;
    while (v >>= 1) {
      a = times_two(a, poly, vl);
      if (v & 1) sum = __riscv_vxor_vv_u8m8(sum, a, vl);
    }
    __riscv_vse8_v_u8m8(d, sum, vl);
  }
}

void gf_w8_rvv_bytwo_b_init(gf_t *gf)
{
  SET_FUNCTION(gf,multiply_region,w32,gf_w8_bytwo_b_multiply_region_rvv)
}

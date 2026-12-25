/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * lec_interop: objects through the public interface of liberasurecode, as PyECLib and with it
 * OpenStack Swift use it.  liberasurecode loads libJerasure.so.2, and that libgf_complete.so.1.
 *
 *   lec_interop check <backend> <k> <m> <w> <bytes> <seed>
 *        Encode an object, then lose fragments: every pattern of one and of two, and up to about 48
 *        patterns of each larger number up to m.  liberasurecode_decode() has to return the object,
 *        liberasurecode_reconstruct_fragment() each missing fragment.
 *   lec_interop write <backend> <k> <m> <w> <bytes> <seed> <directory>
 *        Encode, and write the fragments to <directory>/frag_<i>.
 *   lec_interop read <backend> <k> <m> <w> <bytes> <seed> <directory>
 *        The checks of "check" with the fragments that another build has written.
 *   lec_interop enc|dec <backend> <k> <m> <w> <bytes> <seed> <repetitions>
 *        Encode so many times, or decode without the first m data fragments, the most expensive
 *        case; to count instructions, or for the time on hardware.
 *
 * check, write and read print
 *   RESULT backend,k,m,w,bytes,fragment_bytes,hash,patterns,bad_decodes,bad_rebuilds
 * The hash is that of all fragments.  It has to be the same for every build, vector length and
 * architecture.  Exit status 1 if something was wrong.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "erasurecode.h"

#define MAX_FRAGMENTS 64
#define PATTERNS_OF_EACH_SIZE 48

static const struct {
  const char *name;
  ec_backend_id_t id;
} backends[] = {{"jerasure_rs_vand", EC_BACKEND_JERASURE_RS_VAND},
                {"jerasure_rs_cauchy", EC_BACKEND_JERASURE_RS_CAUCHY},
                {"liberasurecode_rs_vand", EC_BACKEND_LIBERASURECODE_RS_VAND},
                {"flat_xor_hd", EC_BACKEND_FLAT_XOR_HD},
                {"isa_l_rs_vand", EC_BACKEND_ISA_L_RS_VAND}};

typedef struct {
  const char *backend;
  int k, m, w;
  int handle; /* of liberasurecode */
  char *object;
  uint64_t bytes;
  char *fragment[MAX_FRAGMENTS]; /* data, then coding */
  uint64_t fragment_bytes;
} Stripe;

static void fail(const char *what, int error)
{
  fprintf(stderr, "%s: error %d\n", what, error);
  exit(4);
}

static ec_backend_id_t find_backend(const char *name)
{
  for (size_t i = 0; i < sizeof backends / sizeof *backends; i++)
    if (strcmp(backends[i].name, name) == 0) return backends[i].id;
  fprintf(stderr, "unknown backend %s\n", name);
  exit(2);
}

static void open_backend(Stripe *s)
{
  ec_backend_id_t id = find_backend(s->backend);
  struct ec_args args;

  memset(&args, 0, sizeof args);
  args.k = s->k;
  args.m = s->m;
  args.w = s->w;
  args.hd = id == EC_BACKEND_FLAT_XOR_HD ? 3 : s->m + 1;
  args.ct = CHKSUM_NONE;
  s->handle = liberasurecode_instance_create(id, &args);
  if (s->handle <= 0) fail("liberasurecode_instance_create", s->handle);
}

static void make_object(Stripe *s, uint64_t seed)
{
  uint64_t x = seed * 0x9E3779B97F4A7C15ULL + 1;

  s->object = malloc(s->bytes);
  for (uint64_t i = 0; i < s->bytes; i++) {
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    s->object[i] = (char) (x >> 24);
  }
}

static void encode(Stripe *s)
{
  char **data, **coding;
  int error =
      liberasurecode_encode(s->handle, s->object, s->bytes, &data, &coding, &s->fragment_bytes);

  if (error != 0) fail("liberasurecode_encode", error);
  for (int i = 0; i < s->k; i++)
    s->fragment[i] = data[i];
  for (int i = 0; i < s->m; i++)
    s->fragment[s->k + i] = coding[i];
}

static FILE *open_fragment(const char *directory, int i, const char *mode)
{
  char path[4096];
  FILE *f;

  snprintf(path, sizeof path, "%s/frag_%d", directory, i);
  f = fopen(path, mode);
  if (f == NULL) {
    perror(path);
    exit(4);
  }
  return f;
}

static void read_fragments(Stripe *s, const char *directory)
{
  for (int i = 0; i < s->k + s->m; i++) {
    FILE *f = open_fragment(directory, i, "rb");
    long bytes;

    fseek(f, 0, SEEK_END);
    bytes = ftell(f);
    rewind(f);
    if (i > 0 && (uint64_t) bytes != s->fragment_bytes) fail("fragments of different sizes", i);
    s->fragment_bytes = bytes;
    s->fragment[i] = malloc(bytes);
    if (fread(s->fragment[i], 1, bytes, f) != (size_t) bytes) fail("fread", i);
    fclose(f);
  }
}

static void write_fragments(const Stripe *s, const char *directory)
{
  for (int i = 0; i < s->k + s->m; i++) {
    FILE *f = open_fragment(directory, i, "wb");

    if (fwrite(s->fragment[i], 1, s->fragment_bytes, f) != s->fragment_bytes || fclose(f) != 0)
      fail("fwrite", i);
  }
}

/* FNV-1a over all fragments */
static uint64_t hash(const Stripe *s)
{
  uint64_t h = 0xcbf29ce484222325ULL;

  for (int i = 0; i < s->k + s->m; i++)
    for (uint64_t j = 0; j < s->fragment_bytes; j++)
      h = (h ^ (unsigned char) s->fragment[i][j]) * 0x100000001b3ULL;
  return h;
}

/* The next choice of r out of n numbers in lexicographic order; 0 after the last one. */
static int next_choice(int *chosen, int r, int n)
{
  int i = r - 1;

  while (i >= 0 && chosen[i] == n - r + i)
    i--;
  if (i < 0) return 0;
  chosen[i]++;
  for (i++; i < r; i++)
    chosen[i] = chosen[i - 1] + 1;
  return 1;
}

/* Decode and rebuild without the fragments lost[0..r-1]; counts what is wrong. */
static void try_loss(const Stripe *s, const int *lost, int r, long *bad_decodes, long *bad_rebuilds)
{
  char *left[MAX_FRAGMENTS], *object = NULL, *rebuilt = malloc(s->fragment_bytes);
  uint64_t bytes = 0;
  int n = 0, error;

  for (int i = 0, next = 0; i < s->k + s->m; i++) {
    if (next < r && lost[next] == i)
      next++;
    else
      left[n++] = s->fragment[i];
  }
  error = liberasurecode_decode(s->handle, left, n, s->fragment_bytes, 0, &object, &bytes);
  if (error != 0 || bytes != s->bytes || memcmp(object, s->object, bytes) != 0) {
    if (++*bad_decodes <= 3)
      fprintf(stderr, "wrong object: %d fragments lost, the first is %d, error %d\n", r, lost[0],
              error);
  }
  if (object != NULL) liberasurecode_decode_cleanup(s->handle, object);
  for (int i = 0; i < r; i++) {
    memset(rebuilt, 0, s->fragment_bytes);
    error = liberasurecode_reconstruct_fragment(s->handle, left, n, s->fragment_bytes, lost[i],
                                                rebuilt);
    if (error != 0 || memcmp(rebuilt, s->fragment[lost[i]], s->fragment_bytes) != 0) {
      if (++*bad_rebuilds <= 3)
        fprintf(stderr, "wrong fragment %d: %d fragments lost, error %d\n", lost[i], r, error);
    }
  }
  free(rebuilt);
}

static int check(const Stripe *s)
{
  long patterns = 0, bad_decodes = 0, bad_rebuilds = 0;
  int n = s->k + s->m;

  for (int r = 1; r <= s->m; r++) {
    int lost[MAX_FRAGMENTS];
    long choices = 1, stride, i = 0;

    for (int j = 0; j < r; j++) {
      lost[j] = j;
      choices = choices * (n - j) / (j + 1);
    }
    stride = r <= 2 || choices <= PATTERNS_OF_EACH_SIZE ? 1 : choices / PATTERNS_OF_EACH_SIZE;
    do {
      if (i++ % stride == 0) {
        try_loss(s, lost, r, &bad_decodes, &bad_rebuilds);
        patterns++;
      }
    } while (next_choice(lost, r, n));
  }
  printf("RESULT %s,%d,%d,%d,%llu,%llu,%016llx,%ld,%ld,%ld\n", s->backend, s->k, s->m, s->w,
         (unsigned long long) s->bytes, (unsigned long long) s->fragment_bytes,
         (unsigned long long) hash(s), patterns, bad_decodes, bad_rebuilds);
  return bad_decodes != 0 || bad_rebuilds != 0;
}

static double seconds(void)
{
  struct timespec t;

  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec + 1e-9 * t.tv_nsec;
}

static double repeat_encode(const Stripe *s, long repetitions)
{
  double start = seconds();

  while (repetitions-- > 0) {
    char **data, **coding;
    uint64_t bytes;
    int error = liberasurecode_encode(s->handle, s->object, s->bytes, &data, &coding, &bytes);

    if (error != 0) fail("liberasurecode_encode", error);
    liberasurecode_encode_cleanup(s->handle, data, coding);
  }
  return seconds() - start;
}

static double repeat_decode(Stripe *s, long repetitions)
{
  int lost = s->m < s->k ? s->m : s->k;
  double start;

  encode(s);
  start = seconds();
  while (repetitions-- > 0) {
    char *object = NULL;
    uint64_t bytes = 0;
    int error = liberasurecode_decode(s->handle, s->fragment + lost, s->k + s->m - lost,
                                      s->fragment_bytes, 0, &object, &bytes);

    if (error != 0 || bytes != s->bytes || memcmp(object, s->object, bytes) != 0)
      fail("liberasurecode_decode", error);
    liberasurecode_decode_cleanup(s->handle, object);
  }
  return seconds() - start;
}

static void measure(Stripe *s, const char *mode, long repetitions)
{
  int encodes = strcmp(mode, "enc") == 0;
  double elapsed = encodes ? repeat_encode(s, repetitions) : repeat_decode(s, repetitions);

  printf("BENCH %s,%s,%d,%d,%d,%llu,%ld,%.3f MB/s\n", mode, s->backend, s->k, s->m, s->w,
         (unsigned long long) s->bytes, repetitions,
         elapsed > 0 ? (double) s->bytes * repetitions / elapsed / 1e6 : 0.0);
}

int main(int argc, char **argv)
{
  const char *mode = argc > 1 ? argv[1] : "", *last = argc > 8 ? argv[8] : NULL;
  int measures = strcmp(mode, "enc") == 0 || strcmp(mode, "dec") == 0;
  int uses_files = strcmp(mode, "write") == 0 || strcmp(mode, "read") == 0;
  Stripe s = {0};
  int wrong = 0;

  if (argc != (measures || uses_files ? 9 : 8) ||
      (!measures && !uses_files && strcmp(mode, "check") != 0)) {
    fprintf(stderr,
            "usage: %s check|write|read|enc|dec backend k m w bytes seed "
            "[directory|repetitions]\n",
            argv[0]);
    return 2;
  }
  s.backend = argv[2];
  s.k = atoi(argv[3]);
  s.m = atoi(argv[4]);
  s.w = atoi(argv[5]);
  s.bytes = strtoull(argv[6], NULL, 0);
  if (s.k < 1 || s.m < 1 || s.k + s.m > MAX_FRAGMENTS || s.bytes == 0) {
    fprintf(stderr, "not possible with these numbers\n");
    return 2;
  }

  open_backend(&s);
  make_object(&s, strtoull(argv[7], NULL, 0));
  if (measures) {
    measure(&s, mode, atol(last));
  } else {
    if (strcmp(mode, "read") == 0)
      read_fragments(&s, last);
    else
      encode(&s);
    if (strcmp(mode, "write") == 0) write_fragments(&s, last);
    wrong = check(&s);
  }
  liberasurecode_instance_destroy(s.handle);
  return wrong;
}

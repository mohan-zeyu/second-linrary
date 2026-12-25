/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * See common.h.
 */

#include "common.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#include "gf_cpu.h"

/* ---- random numbers ---- */

static uint64_t random_state;

/* A linear congruential generator.  Those that shift and XOR are linear in GF(2), like the codes
   that are tested here. */
uint32_t random_word(void)
{
  random_state = random_state * 6364136223846793005ULL + 1442695040888963407ULL;
  return (uint32_t) (random_state >> 32);
}

void start_random(uint64_t seed)
{
  int i;

  random_state = seed;
  for (i = 0; i < 4; i++) {
    random_word(); /* the first ones are similar for similar seeds */
  }
}

int below(int n)
{
  return (int) (random_word() % (uint32_t) n);
}

int one_in(int n)
{
  return below(n) == 0;
}

void random_bytes(void *to, size_t bytes)
{
  char *p = to;
  uint32_t word;
  size_t n;

  for (; bytes > 0; bytes -= n, p += n) {
    word = random_word();
    n = (bytes < sizeof(word)) ? bytes : sizeof(word);
    memcpy(p, &word, n);
  }
}

/* ---- checks ---- */

#define MESSAGES 20 /* the most failures that are printed */

/* What is running, and the command line that repeats it */
static const char *program;
static unsigned long long seed = 1;
static int cases;
static const char *this_test;
static int this_number;

static char situation[300];
static long comparisons, failed;

void describe(const char *format, ...)
{
  va_list arguments;

  va_start(arguments, format);
  vsnprintf(situation, sizeof(situation), format, arguments);
  va_end(arguments);
}

void check(int is_right, const char *format, ...)
{
  va_list arguments;

  comparisons++;
  if (is_right) return;
  failed++;
  if (failed > MESSAGES) return;
  printf("FAILED ");
  va_start(arguments, format);
  vprintf(format, arguments);
  va_end(arguments);
  printf("; %s; again: %s %llu %d %s:%d\n", situation, program, seed, cases, this_test,
         this_number);
}

/* ---- programs with random cases ---- */

static int usage(const test_t *tests)
{
  int i;

  printf("usage: %s [seed] [cases] [test[:number]]\n"
         "Runs all tests, those with random cases as often as cases says, or only one of them:\n",
         program);
  for (i = 0; tests[i].name != NULL; i++) {
    printf("  %s\n", tests[i].name);
  }
  return 2;
}

/* Whether the command line names this test.  With a number, that is the first and the last one. */
static int is_named(const char *argument, const char *test, int *first, int *last)
{
  const size_t length = strlen(test);

  if (strncmp(argument, test, length) != 0) return 0;
  if (argument[length] == ':') *first = *last = atoi(argument + length + 1);
  return argument[length] == ':' || argument[length] == '\0';
}

int run_tests(int argc, char **argv, const char *name, int default_cases, const test_t *tests)
{
  int i, number, first, last, wanted = 0;

  program = name;
  if (argc > 4 || (argc > 1 && (argv[1][0] < '0' || argv[1][0] > '9'))) return usage(tests);
  if (argc > 1) seed = strtoull(argv[1], NULL, 0);
  cases = (argc > 2) ? atoi(argv[2]) : default_cases;
  gf_cpu_identify();

  for (i = 0; tests[i].name != NULL; i++) {
    first = 0;
    last = (tests[i].times ? tests[i].times : cases) - 1;
    if (argc > 3 && !is_named(argv[3], tests[i].name, &first, &last)) continue;
    wanted++;
    this_test = tests[i].name;
    for (number = first; number <= last; number++) {
      this_number = number;
      situation[0] = '\0';
      start_random((seed * 1000003 + (unsigned) i) * 1000003 + (unsigned) number);
      tests[i].run(number);
    }
  }

  if (wanted == 0) return usage(tests);
  printf("%s: vector kernels: %s, seed %llu, %d cases, %ld comparisons, %ld failed\n", program,
         gf_cpu_supports_riscv_rvv ? "yes" : "no", seed, cases, comparisons, failed);
  return failed > 0 || comparisons == 0;
}

/* ---- regions with guards ---- */

#define GUARD 64 /* bytes */
#define LINE 64  /* bytes of a cache line */

typedef enum { GUARD_BYTES, PAGE_IN_FRONT, PAGE_BEHIND } fence_t;

static void out_of_memory(void)
{
  perror(program);
  exit(2);
}

/* An area of memory whose first and last page cannot be accessed */
static char *map_area(size_t bytes, size_t page)
{
  char *area = mmap(NULL, bytes, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);

  if (area == MAP_FAILED || mprotect(area + page, bytes - 2 * page, PROT_READ | PROT_WRITE) != 0) {
    out_of_memory();
  }
  return area;
}

static void allocate_regions(regions_t *r, int n, int size, int align, fence_t fence)
{
  const size_t page = sysconf(_SC_PAGESIZE);
  uintptr_t line;
  int i;

  r->n = n;
  r->size = size;
  r->before = (fence == PAGE_IN_FRONT) ? 0 : GUARD;
  r->after = (fence == PAGE_BEHIND) ? 0 : GUARD;
  r->mapped = (fence == GUARD_BYTES) ? 0 : (size + GUARD + page - 1) / page * page + 2 * page;
  for (i = 0; i < n; i++) {
    if (fence == GUARD_BYTES) {
      r->memory[i] = malloc((size_t) size + 2 * GUARD + 2 * LINE);
      if (r->memory[i] == NULL) out_of_memory();
      line = ((uintptr_t) r->memory[i] + LINE - 1) / LINE * LINE;
      r->region[i] = (char *) line + GUARD + (align < LINE ? below(LINE / align) * align : 0);
    } else {
      r->memory[i] = map_area(r->mapped, page);
      r->region[i] = r->memory[i] + page;
      if (fence == PAGE_BEHIND) r->region[i] += r->mapped - 2 * page - size;
    }
  }
}

void make_regions(regions_t *r, int n, int size, int align)
{
  static const fence_t fences[] = {PAGE_IN_FRONT, PAGE_BEHIND, GUARD_BYTES, GUARD_BYTES};
  int i;

  allocate_regions(r, n, size, align, fences[below(4)]);
  for (i = 0; i < n; i++) {
    random_bytes(r->region[i] - r->before, (size_t) r->before + size + r->after);
  }
}

void copy_regions(regions_t *to, const regions_t *from)
{
  int i;

  allocate_regions(to, from->n, from->size, LINE, GUARD_BYTES);
  to->before = from->before;
  to->after = from->after;
  for (i = 0; i < from->n; i++) {
    memcpy(to->region[i] - from->before, from->region[i] - from->before,
           (size_t) from->before + from->size + from->after);
  }
}

void free_regions(regions_t *r)
{
  int i;

  for (i = 0; i < r->n; i++) {
    if (r->mapped > 0) {
      munmap(r->memory[i], r->mapped);
    } else {
      free(r->memory[i]);
    }
  }
}

int different_region(const regions_t *a, const regions_t *b)
{
  int i;

  for (i = 0; i < a->n; i++) {
    if (memcmp(a->region[i] - a->before, b->region[i] - a->before,
               (size_t) a->before + a->size + a->after) != 0) {
      return i;
    }
  }
  return -1;
}

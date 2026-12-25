/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * What the benchmarks share: arguments, time, buffers and the numbers in them.
 */
#ifndef BENCH_COMMON_H
#define BENCH_COMMON_H

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define PAGE_BYTES 4096

/* An argument that has to be a number of at least so much. */
static inline long number(const char *text, long least)
{
  char *end;
  long value = strtol(text, &end, 10);

  if (end == text || *end != '\0' || value < least) {
    fprintf(stderr, "%s: not a number of at least %ld\n", text, least);
    exit(2);
  }
  return value;
}

static inline double seconds(void)
{
  struct timespec t;

  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec + t.tv_nsec * 1e-9;
}

/* A buffer that begins so many bytes behind a page boundary. */
static inline char *new_buffer(size_t bytes, size_t offset)
{
  void *p;

  if (posix_memalign(&p, PAGE_BYTES, offset + bytes + 64) != 0) {
    fprintf(stderr, "no memory\n");
    exit(3);
  }
  return (char *) p + offset;
}

/* Fill a region with numbers that depend only on the number of the device. */
static inline void fill(char *region, int bytes, int device)
{
  uint32_t x = (uint32_t) device * 2654435761u + 1;

  for (int i = 0; i < bytes; i++) {
    x = x * 1103515245u + 12345;
    region[i] = (char) (x >> 16);
  }
}

#endif

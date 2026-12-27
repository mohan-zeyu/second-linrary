/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * cpu_check
 *
 * On which systems gf-complete uses its vector kernels.  It asks the kernel of the system for
 * AT_HWCAP and with riscv_hwprobe, and the processor for the length of a register.  The linker
 * wraps these three questions, so that a processor with V 1.0 can play the others, each in a
 * process of its own.  tests/v071_check.c plays one with a draft of V.
 *
 * Linked with -Wl,--wrap=getauxval,--wrap=syscall,--wrap=gf_rvv_vlenb.
 */

#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/auxv.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
#if __has_include(<asm/hwprobe.h>)
#  include <asm/hwprobe.h>
#endif

#include "gf_complete.h"
#include "gf_cpu.h"
#include "gf_rvv.h"

/* ---- the systems ---- */

/* riscv_hwprobe came with Linux 6.4.  For a key that it does not know it returns the key -1. */
typedef enum { NO_CALL, NO_KEY, WITHOUT_V, WITH_V } hwprobe_t;

typedef struct {
  const char *name;
  int hwcap; /* whether AT_HWCAP has the bit of V */
  hwprobe_t hwprobe;
  unsigned long vlenb;  /* bytes of a register; 0: as many as the processor has */
  const char *variable; /* GF_COMPLETE_DISABLE_RVV; NULL: it is not set */
  int uses_kernels;
} system_t;

static const system_t systems[] = {
    {"V 1.0, before riscv_hwprobe", 1, NO_CALL, 0, NULL, 1},
    {"no V, before riscv_hwprobe", 0, NO_CALL, 0, NULL, 0},
    {"registers of 64 bits", 1, NO_CALL, 8, NULL, 0},
    {"GF_COMPLETE_DISABLE_RVV is set", 1, NO_CALL, 0, "1", 0},
#ifdef RISCV_HWPROBE_IMA_V /* otherwise gf-complete was compiled without this call, too */
    {"V 1.0", 1, WITH_V, 0, NULL, 1},
    {"V 1.0, riscv_hwprobe does not know the key", 1, NO_KEY, 0, NULL, 1},
    {"another V than 1.0", 1, WITHOUT_V, 0, NULL, 0},
    {"V is switched off for the process", 0, WITH_V, 0, NULL, 0},
#endif
};
#define SYSTEMS (int) (sizeof(systems) / sizeof(systems[0]))

static const system_t *present;

/* ---- their answers ---- */

unsigned long __real_getauxval(unsigned long type);
unsigned long __real_gf_rvv_vlenb(void);

unsigned long __wrap_getauxval(unsigned long type)
{
  const unsigned long v = 1UL << ('V' - 'A');

  if (type != AT_HWCAP) return __real_getauxval(type);
  return (__real_getauxval(type) & ~v) | (present->hwcap ? v : 0);
}

long __wrap_syscall(long number, ...)
{
#ifdef RISCV_HWPROBE_IMA_V
  struct riscv_hwprobe *pair;
  va_list arguments;

  if (number == __NR_riscv_hwprobe && present->hwprobe != NO_CALL) {
    va_start(arguments, number);
    pair = va_arg(arguments, struct riscv_hwprobe *);
    va_end(arguments);
    pair->value = RISCV_HWPROBE_IMA_FD | (present->hwprobe == WITH_V ? RISCV_HWPROBE_IMA_V : 0);
    if (present->hwprobe == NO_KEY || pair->key != RISCV_HWPROBE_KEY_IMA_EXT_0) {
      pair->key = -1;
      pair->value = 0;
    }
    return 0;
  }
#else
  (void) number;
#endif
  errno = ENOSYS;
  return -1;
}

unsigned long __wrap_gf_rvv_vlenb(void)
{
  return present->vlenb ? present->vlenb : __real_gf_rvv_vlenb();
}

/* ---- the test ---- */

int main(void)
{
  int i, status, expected, failed = 0;

  for (i = 0; i < SYSTEMS; i++) {
    present = &systems[i];
    fflush(stdout);
    if (fork() == 0) {
      unsetenv("GF_COMPLETE_DISABLE_RVV");
      if (present->variable != NULL) setenv("GF_COMPLETE_DISABLE_RVV", present->variable, 1);
      gf_cpu_identify();
      _exit(gf_cpu_supports_riscv_rvv != 0);
    }
    expected = present->uses_kernels;
    if (wait(&status) >= 0 && WIFEXITED(status) && WEXITSTATUS(status) == expected) continue;
    failed++;
    printf("FAILED %s: the kernels should%s be used; status %#x\n", present->name,
           expected ? "" : " not", (unsigned) status);
  }
  printf("cpu_check: %d systems, %d failed\n", SYSTEMS, failed);
  return failed != 0;
}

/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * v071_check
 *
 * A CPU with the draft V 0.7.1 (C906, C910, C920 of the SG2042) under a kernel of its vendor:
 * AT_HWCAP reports V, and there is no system call riscv_hwprobe.  gf-complete has to find out by
 * itself and run its scalar code.
 *
 * QEMU does not emulate such a CPU, so one without V plays it.  The linker wraps getauxval() and
 * syscall(), and a handler of SIGILL executes what V 0.7.1 has as well: vsetvli and reading vl and
 * vtype.  Any other vector instruction ends the program.
 *
 * Linked with -Wl,--wrap=getauxval,--wrap=syscall.
 */

#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/auxv.h>
#include <ucontext.h>
#include <unistd.h>

#include "gf_complete.h"
#include "gf_cpu.h"

/* ---- the kernel ---- */

unsigned long __real_getauxval(unsigned long type);

unsigned long __wrap_getauxval(unsigned long type)
{
  const unsigned long v = 1UL << ('V' - 'A');

  return __real_getauxval(type) | (type == AT_HWCAP ? v : 0);
}

long __wrap_syscall(long number, ...)
{
  (void) number;
  errno = ENOSYS;
  return -1;
}

/* ---- the CPU ---- */

#define VLENB 16                  /* bytes of a register */
#define ILLEGAL_VTYPE (1UL << 63) /* the bit vill */

static unsigned long vl, vtype;
static int executed;

/* The fields of vtype in V 0.7.1: vediv(6:5) vsew(4:2) vlmul(1:0) */
static void set_vtype(unsigned long setting, unsigned long wanted)
{
  const unsigned long lmul = 1UL << (setting & 3), bytes = 1UL << (setting >> 2 & 7);
  const unsigned long most = VLENB * lmul / bytes;

  vtype = setting;
  vl = (wanted < most) ? wanted : most;
  if (setting > 0x1f) { /* a setting that it does not have, such as "ta, ma" */
    vtype = ILLEGAL_VTYPE;
    vl = 0;
  }
}

static void on_illegal_instruction(int signal, siginfo_t *info, void *context)
{
  static const char message[] = "v071_check: an instruction that V 0.7.1 does not have\n";
  unsigned long *x = ((ucontext_t *) context)->uc_mcontext.__gregs; /* x[0] is the pc */
  unsigned long result;
  uint32_t code, rd, rs1;

  (void) signal;
  (void) info;
  memcpy(&code, (void *) x[0], 4);
  rd = code >> 7 & 31;
  rs1 = code >> 15 & 31;
  if ((code & 0x8000707f) == 0x00007057) { /* vsetvli rd, rs1, vtypei */
    set_vtype(code >> 20 & 0x7ff, rs1 ? x[rs1] : ~0UL);
    result = vl;
  } else if ((code & 0xfffff07f) == 0xc2002073) { /* csrr rd, vl */
    result = vl;
  } else if ((code & 0xfffff07f) == 0xc2102073) { /* csrr rd, vtype */
    result = vtype;
  } else {
    if (write(STDOUT_FILENO, message, sizeof(message) - 1) < 0) _exit(2);
    _exit(1);
  }
  executed++;
  if (rd != 0) x[rd] = result;
  x[0] += 4;
}

/* ---- the test ---- */

/* The default method against one that shifts and adds */
static int is_right(int w)
{
  static uint8_t src[4096], dest[4096], expected[4096];
  gf_t gf, reference;
  int i;

  for (i = 0; i < 4096; i++) {
    src[i] = i * 37 ^ i >> 4;
  }
  if (!gf_init_easy(&gf, w) ||
      !gf_init_hard(&reference, w, GF_MULT_SHIFT, 0, 0, 0, 0, 0, NULL, NULL)) {
    return 0;
  }
  gf.multiply_region.w32(&gf, src, dest, 7, sizeof(dest), 0);
  reference.multiply_region.w32(&reference, src, expected, 7, sizeof(dest), 0);
  return memcmp(dest, expected, sizeof(dest)) == 0;
}

int main(void)
{
  struct sigaction action;
  int w, wrong = 0;

  memset(&action, 0, sizeof(action));
  action.sa_sigaction = on_illegal_instruction;
  action.sa_flags = SA_SIGINFO;
  sigaction(SIGILL, &action, NULL);
  for (w = 4; w <= 32; w *= 2) {
    wrong += !is_right(w);
  }
  printf("v071_check: %d vector instructions executed, vector kernels: %s, %d of 4 fields wrong\n",
         executed, gf_cpu_supports_riscv_rvv ? "yes" : "no", wrong);
  return wrong != 0 || gf_cpu_supports_riscv_rvv || executed == 0;
}

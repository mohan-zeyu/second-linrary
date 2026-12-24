/*
 * v071_check
 *
 * A CPU with the draft V 0.7.1 (C906, C910, the C920 of the SG2042) under a kernel of its vendor: AT_HWCAP has the bit 'V', and there
 * is no system call riscv_hwprobe.  GF-Complete must find out by itself and run its scalar code.  QEMU does not emulate such a CPU, so
 * one without V plays it: the linker wraps getauxval() and syscall() (scripts/build.sh), and a handler of SIGILL executes the
 * instructions that V 0.7.1 has as well, vsetvli and the reading of vl and vtype.  Any other vector instruction ends the program.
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

unsigned long __real_getauxval(unsigned long type);
unsigned long __wrap_getauxval(unsigned long type)
{
  return __real_getauxval(type) | (type == AT_HWCAP ? 1UL << ('V' - 'A') : 0);
}
long __wrap_syscall(long number, ...) { (void) number; errno = ENOSYS; return -1; }

static int executed;
static void illegal_instruction(int signal, siginfo_t *info, void *context)
{
  static const char message[] = "v071_check: an instruction that V 0.7.1 does not have\n";
  static unsigned long vl, vtype;
  unsigned long *x = ((ucontext_t *) context)->uc_mcontext.__gregs, avl, most, result;
  uint32_t code;

  (void) signal; (void) info;
  memcpy(&code, (void *) x[0], 4);
  if ((code & 0x8000707f) == 0x00007057) {                /* vsetvli rd, rs1, vtypei with vtypei = vediv(6:5) vsew(4:2) vlmul(1:0) */
    vtype = code >> 20 & 0x7ff;
    most = 16UL << (vtype & 3) >> (vtype >> 2 & 7);
    avl = (code >> 15 & 31) ? x[code >> 15 & 31] : ~0UL;
    vl = (avl < most) ? avl : most;
    if (vtype > 0x1f) { vtype = 1UL << 63; vl = 0; }      /* vill: a setting that it does not have */
    result = vl;
  } else if ((code & 0xfffff07f) == 0xc2002073) {         /* csrr rd, vl */
    result = vl;
  } else if ((code & 0xfffff07f) == 0xc2102073) {         /* csrr rd, vtype */
    result = vtype;
  } else {
    if (write(1, message, sizeof message - 1)) {}
    _exit(1);
  }
  executed++;
  if (code >> 7 & 31) x[code >> 7 & 31] = result;
  x[0] += 4;
}

int main(void)
{
  static uint8_t from[4096], to[4096], wanted[4096];
  struct sigaction action;
  gf_t gf, reference;
  int w, i, failed = 0;

  memset(&action, 0, sizeof action);
  action.sa_sigaction = illegal_instruction;
  action.sa_flags = SA_SIGINFO;
  sigaction(SIGILL, &action, NULL);
  for (i = 0; i < 4096; i++) from[i] = (uint8_t) (i * 37 ^ i >> 4);
  for (w = 4; w <= 32; w *= 2) {
    if (!gf_init_easy(&gf, w) || !gf_init_hard(&reference, w, GF_MULT_SHIFT, 0, 0, 0, 0, 0, NULL, NULL)) return 2;
    gf.multiply_region.w32(&gf, from, to, 7, sizeof to, 0);
    reference.multiply_region.w32(&reference, from, wanted, 7, sizeof to, 0);
    failed += memcmp(to, wanted, sizeof to) != 0;
  }
  printf("v071_check: %d vector instructions executed, vector kernels: %s, %d of 4 fields wrong\n", executed,
         gf_cpu_supports_riscv_rvv ? "yes" : "no", failed);
  return failed != 0 || gf_cpu_supports_riscv_rvv || executed == 0;
}

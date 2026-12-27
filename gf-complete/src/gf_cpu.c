/*
 * GF-Complete: A Comprehensive Open Source Library for Galois Field Arithmetic
 * James S. Plank, Ethan L. Miller, Kevin M. Greenan,
 * Benjamin A. Arnold, John A. Burnum, Adam W. Disney, Allen C. McBride.
 *
 * gf_cpu.h
 *
 * Identifies whether the CPU supports SIMD instructions at runtime.
 */

#include <stdio.h>
#include <stdlib.h>
#if defined(__GNUC__)
#include <sched.h>
#endif

#include "gf_cpu.h"

int gf_cpu_identified = 0;

int gf_cpu_supports_intel_pclmul = 0;
int gf_cpu_supports_intel_sse4 = 0;
int gf_cpu_supports_intel_ssse3 = 0;
int gf_cpu_supports_intel_sse3 = 0;
int gf_cpu_supports_intel_sse2 = 0;
int gf_cpu_supports_arm_neon = 0;
int gf_cpu_supports_riscv_rvv = 0;

/* What gf_cpu_find() finds.  There is one for each architecture; it need not find anything in a
   build without vector code. */
typedef struct {
  int intel_pclmul;
  int intel_sse4;
  int intel_ssse3;
  int intel_sse3;
  int intel_sse2;
  int arm_neon;
  int riscv_rvv;
} gf_cpu_answers_t;

#if defined(__x86_64__)

/* CPUID Feature Bits */

/* ECX */
#define GF_CPU_SSE3     (1 << 0)
#define GF_CPU_PCLMUL   (1 << 1)
#define GF_CPU_SSSE3    (1 << 9)
#define GF_CPU_SSE41    (1 << 19)
#define GF_CPU_SSE42    (1 << 20)

/* EDX */
#define GF_CPU_SSE2     (1 << 26)

#if defined(_MSC_VER)

#define cpuid(info, x)    __cpuidex(info, x, 0)

#elif defined(__GNUC__)

#include <cpuid.h>
void cpuid(int info[4], int InfoType){
    __cpuid_count(InfoType, 0, info[0], info[1], info[2], info[3]);
}

#else

#error please add a way to detect CPU SIMD support at runtime 

#endif

static void gf_cpu_find(gf_cpu_answers_t *cpu)
{
  int reg[4];

  (void) cpu;
  cpuid(reg, 1);

#if defined(INTEL_SSE4_PCLMUL)
  if ((reg[2] & GF_CPU_PCLMUL) != 0 && !getenv("GF_COMPLETE_DISABLE_SSE4_PCLMUL")) {
      cpu->intel_pclmul = 1;
#ifdef DEBUG_CPU_DETECTION
      printf("#gf_cpu_supports_intel_pclmul\n");
#endif
  }
#endif

#if defined(INTEL_SSE4)
  if (((reg[2] & GF_CPU_SSE42) != 0 || (reg[2] & GF_CPU_SSE41) != 0) && !getenv("GF_COMPLETE_DISABLE_SSE4")) {
      cpu->intel_sse4 = 1;
#ifdef DEBUG_CPU_DETECTION
      printf("#gf_cpu_supports_intel_sse4\n");
#endif
  }
#endif

#if defined(INTEL_SSSE3)
  if ((reg[2] & GF_CPU_SSSE3) != 0 && !getenv("GF_COMPLETE_DISABLE_SSSE3")) {
      cpu->intel_ssse3 = 1;
#ifdef DEBUG_CPU_DETECTION
      printf("#gf_cpu_supports_intel_ssse3\n");
#endif
  }
#endif

#if defined(INTEL_SSE3)
  if ((reg[2] & GF_CPU_SSE3) != 0 && !getenv("GF_COMPLETE_DISABLE_SSE3")) {
      cpu->intel_sse3 = 1;
#ifdef DEBUG_CPU_DETECTION
      printf("#gf_cpu_supports_intel_sse3\n");
#endif
  }
#endif

#if defined(INTEL_SSE2)
  if ((reg[3] & GF_CPU_SSE2) != 0 && !getenv("GF_COMPLETE_DISABLE_SSE2")) {
      cpu->intel_sse2 = 1;
#ifdef DEBUG_CPU_DETECTION
      printf("#gf_cpu_supports_intel_sse2\n");
#endif
  }
#endif
}

#elif defined(__arm__) || defined(__aarch64__)

#ifdef __linux__

#include <stdio.h>
#include <unistd.h>
#include <elf.h>
#include <linux/auxvec.h>
#include <asm/hwcap.h>
#include <fcntl.h>

unsigned long get_hwcap(unsigned long type) {
    unsigned long hwcap = 0; 
    int fd = open("/proc/self/auxv", O_RDONLY);
    if (fd > 0) {
        Elf32_auxv_t auxv;
        while (read(fd, &auxv, sizeof(Elf32_auxv_t))) {
            if (auxv.a_type == type) {
                hwcap = auxv.a_un.a_val;
                break;
            }
        }
        close(fd);
    }

    return hwcap;
}

#endif // linux

static void gf_cpu_find(gf_cpu_answers_t *cpu)
{
  (void) cpu;
#if defined(ARM_NEON)
  if (!getenv("GF_COMPLETE_DISABLE_NEON")) {
#if __linux__ && __arm__
	  cpu->arm_neon = (get_hwcap(AT_HWCAP) & HWCAP_NEON) > 0;
#elif __aarch64__
    // ASIMD is supported on all aarch64 architectures
	  cpu->arm_neon = 1;
#else
    // we assume that NEON is supported if the compiler supports
    // NEON and we dont have a reliable way to detect runtime support.
	  cpu->arm_neon = 1;
#endif

#ifdef DEBUG_CPU_DETECTION
    if (cpu->arm_neon) {
      printf("#gf_cpu_supports_arm_neon\n");
    }
#endif
  }
#endif // defined(ARM_NEON)
}

#elif defined(__riscv) && (__riscv_xlen == 64)

#if defined(RISCV_RVV)

#include <string.h>
#if defined(__linux__)
#include <sys/auxv.h>
#include <sys/syscall.h>
#include <unistd.h>
#if defined(__has_include)
#if __has_include(<asm/hwprobe.h>)
#include <asm/hwprobe.h>
#endif
#endif
#endif

#include "gf_rvv.h"

/* May this process use the V extension?  The 'V' bit of AT_HWCAP answers "may
   this process": Linux clears it when vector use is switched off
   (PR_RISCV_V_SET_CONTROL, abi.riscv_v_default_allow), and then any vector
   instruction is a SIGILL.  riscv_hwprobe (Linux >= 6.4) describes the CPU and
   knows nothing of that, so it gets the second word: it reports only the
   ratified V 1.0.  Older vendor kernels set the bit for V 0.7.1, too, and have
   no riscv_hwprobe; gf_rvv_vlenb() recognises that. */
static int gf_cpu_riscv_kernel_has_v(void)
{
#if defined(__linux__) && defined(AT_HWCAP)
  if ((getauxval(AT_HWCAP) & (1UL << ('V' - 'A'))) == 0) return 0;
#if defined(__NR_riscv_hwprobe) && defined(RISCV_HWPROBE_KEY_IMA_EXT_0) && \
    defined(RISCV_HWPROBE_IMA_V)
  struct riscv_hwprobe pair;
  memset(&pair, 0, sizeof(pair));
  pair.key = RISCV_HWPROBE_KEY_IMA_EXT_0;
  if (syscall(__NR_riscv_hwprobe, &pair, 1, 0, NULL, 0) == 0 &&
      pair.key == RISCV_HWPROBE_KEY_IMA_EXT_0) {
    return (pair.value & RISCV_HWPROBE_IMA_V) != 0;
  }
#endif
  return 1;
#else
  return 0;
#endif
}

#endif // defined(RISCV_RVV)

static void gf_cpu_find(gf_cpu_answers_t *cpu)
{
  (void) cpu;
#if defined(RISCV_RVV)
  if (!getenv("GF_COMPLETE_DISABLE_RVV") && gf_cpu_riscv_kernel_has_v()) {
    /* The kernels index 16-entry tables held in one vector register: they
       need VLEN >= 128, which the V extension mandates (Zvl128b); checked
       anyway so that Zve*-only parts reported as V never get mis-used.  For
       V 0.7.1 the answer is 0. */
    cpu->riscv_rvv = gf_rvv_vlenb() >= 16;
  }
#ifdef DEBUG_CPU_DETECTION
  if (cpu->riscv_rvv) {
    printf("#gf_cpu_supports_riscv_rvv (VLEN=%lu)\n", gf_rvv_vlenb() * 8);
  }
#endif
#endif // defined(RISCV_RVV)
}

#else // defined(__arm__) || defined(__aarch64__) || defined(__riscv)

static void gf_cpu_find(gf_cpu_answers_t *cpu)
{
  (void) cpu;
}

#endif

/* Threads whose first calls coincide all come here, with the same answers.  The
   first one stores them, the others wait for these few stores.  So every flag is
   stored once, before anybody reads it.  (pthread_once() would need one more
   library with glibc before 2.34.) */
static void gf_cpu_publish(const gf_cpu_answers_t *cpu)
{
#if defined(__GNUC__)
  static int claimed = 0;

  if (__atomic_exchange_n(&claimed, 1, __ATOMIC_RELAXED) != 0) {
    while (!GF_CPU_IDENTIFIED) sched_yield();
    return;
  }
#endif

  gf_cpu_supports_intel_pclmul = cpu->intel_pclmul;
  gf_cpu_supports_intel_sse4 = cpu->intel_sse4;
  gf_cpu_supports_intel_ssse3 = cpu->intel_ssse3;
  gf_cpu_supports_intel_sse3 = cpu->intel_sse3;
  gf_cpu_supports_intel_sse2 = cpu->intel_sse2;
  gf_cpu_supports_arm_neon = cpu->arm_neon;
  gf_cpu_supports_riscv_rvv = cpu->riscv_rvv;

#if defined(__GNUC__)
  __atomic_store_n(&gf_cpu_identified, 1, __ATOMIC_RELEASE);
#else
  gf_cpu_identified = 1;
#endif
}

void gf_cpu_identify(void)
{
  gf_cpu_answers_t answers = { 0 };

  if (GF_CPU_IDENTIFIED) {
      return;
  }
  gf_cpu_find(&answers);
  gf_cpu_publish(&answers);
}

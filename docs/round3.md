# Third round: what was still wrong, and what changed

The question for this round was whether anything worth doing was left. The second round had ended with encoders that execute 25 times fewer instructions than scalar code, bit-exact,
tested against four other implementations. By that number the work looked finished.

It was not. This page says what was found and what was done about it, with links to the details.

## How we looked

* **With the cost of instructions instead of their number.** `plugins/rvvcost.c` charges each vector instruction what rvv-bench measured for it on four real cores, and simulates their caches
  ([performance-report.md](performance-report.md), section 1).
* **From the side of the callers.** We read how Ceph, liberasurecode, QFS and chiaki call jerasure: which functions, which sizes, which buffers, from how many threads.
* **Through what the tests did not do**: threads, a process in which vectors are switched off, a CPU without V under load, functions of jerasure other than those of the benchmark.
* **For optimizations that should not be there.** The first two rounds had no exotic tricks, only options that nobody used: build macros for LMUL and unrolling, and a compiler pragma that had
  become necessary because of the way the wide kernels were written. Both are gone.
* **With reviewers who wanted to prove us wrong.** When the first version of this round had passed all tests, one group looked for mistakes and for cases that had become slower, in every shape and on every architecture, and another one tried
  to refute what the first had found. What remained is in the [correctness report](correctness-report.md) ("Defects found by these tests"), and it is fixed.

## What was wrong

| Finding | Evidence | Now |
|---|---|---|
| **k·m passes over the memory.** Every data region was read m times, every coding region read k-1 times and written k times. 40 to 55 % of the estimated time of a 7+3 encoder went into moving data, without counting cache misses | performance report, E4: for 7+3 and 1 MiB, 9 bytes from and to DRAM per byte of data on the X60 | one pass for up to four coding regions: 1.9 bytes. For w = 8 and chunks from 4 KiB on, 1.5 to 2 times faster with three or four coding devices and 1.1 to 1.5 times with two; for w = 16 up to 1.55 times, for w = 32 hardly (3 to 12 %) |
| **RAID-6 doubled the Q region in memory** once per data region, and did it with a table-free but separate pass | E1 | P and Q in one pass: 3 to 5 times faster |
| **XOR schedules and bit matrices** wrote each destination once per source | E1, E2 | one XOR of all sources: 2 to 2.9 times faster |
| **Decoding inverted a k by k matrix** although only a few devices were lost, and made separate passes for each step | E2, small regions | one elimination step for each lost device; the steps share the cache |
| **Decoding with an XOR schedule spent up to two thirds of its time on making the schedule**: it inverted a bit matrix with (k·w)² elements, compared rows element by element and called `malloc()` for every operation | E2, "Cauchy schedule" with 16 KiB, the usual chunk of these codes in Ceph | the same schedule for a sixth of the cost: 3.2 to 4.7 times faster with 16 KiB, 2.4 to 2.7 times with 1 MiB |
| **Repairing one block calculated all missing ones** | E2, "only the first one wanted" | a `NULL` pointer says "not wanted" (`jerasure_matrix_decode`, `jerasure_bitmatrix_decode`): 3 to 29 times faster than the second round, which calculated all of them (4.6 to 7 times faster than calculating all of them now, for 7+3 with D0, C1, C2 lost) |
| **Wrong parity when two threads make their first calls at the same time** (upstream's bug, all architectures) | `results/c11_threads.csv`: up to 60 of 60 processes | 0; ThreadSanitizer finds nothing else than threads that store the same CPU flags at the same time, which is harmless (`tests/tsan.supp`) |
| **Wrong parity with threads for w = 32 on a CPU without SIMD** (upstream's bug): the look-up tables were in the shared field | the same file, rows "no V" and "x86-64 scalar" | tables on the stack |
| **SIGILL when vectors are switched off for the process** (`prctl`, sysctl): the CPU was asked, not the process | [design.md](design.md), section 4 | `AT_HWCAP` decides |
| **Processors with the draft V 0.7.1** (SG2042, TH1520, D1): kernels of their vendors report it as V, although the instructions mean something else | the same section | `vtype` tells them apart; they stay scalar |
| **Builds**: `--disable-sse` switched off RVV as well; compilers without the segment intrinsics (GCC 13) ended in an error, in Ceph, too; a fixed vector length in `CFLAGS` went into the kernels | `scripts/check_autotools.sh` for all three; Ceph's build has the same test of the compiler and the same flags, but `ceph/run_emulation.sh` tries it only with GCC 14 and clang 18 | fixed |

The correctness of the results was never the problem in a single thread: old and new versions give the same bytes in every test.

## What did not change

* The interface: all existing functions, the sonames, the format of the data. The three new functions of gf-complete are optional, in both directions: a new jerasure works with an old gf-complete, and an old jerasure
  with a new one.
* x86-64 and AArch64 use the kernels they had. Encoding takes as many instructions there as with upstream's library, decoding as many or fewer from 4 KiB on ([performance-report.md](performance-report.md), table T14).
* One source and one destination (the kernels of the first two rounds) are as fast as before, within about 15 % in either direction.

## What was tried and left out

| Idea | Result |
|---|---|
| Half registers for `vrgather.vv` | 4 to 33 % faster on the X60, 50 % slower on the X100, which has the same VLEN: needs a list of CPU models and hardware |
| Smaller register groups for loads | 1 to 4 % slower on the X60 and the C920v2, no difference on the X100, 6 to 12 % faster on the P870 (products of many regions) |
| One general kernel for w = 16 and 32, without the separate loop for one destination | up to 22 % slower |
| Kernels for two to four destinations with w = 32 | no faster than one destination after the other; removed again |
| One pass over the memory whenever there are several coding devices | slower if they have no sources in common (local parities), and for w = 16 with two of them; now row by row |
| Avoiding the register copies that GCC 14 makes around segment loads | 0 to 2 % |
| Kernels for VLEN 512 and more, where `vrgather.vv` is slow | no such server runs this software today; the code is correct there |
| Better XOR schedules (common subexpressions) | schedules belong to the application |

## What nobody knows yet

How fast it is on a board. The estimates agree in direction on four very different cores, with and without overlap of the units, and the largest part of the gain is memory traffic that no longer happens.
But they are estimates. [hardware-run-guide.md](hardware-run-guide.md), section 6.0, is the shortest way to find out: it needs an hour on a Banana Pi BPI-F3 or an SG2044.

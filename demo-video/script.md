# Demo video script

Narration as spoken (the captions show the same text). Times are from `build/timeline.json`.


## 0:00 – 0:17  Title

- **0:00** This video demonstrates RISC-V Vector acceleration for two foundation libraries.
- **0:05** pocketfft is the Fast Fourier Transform inside NumPy and PyTorch. gf-complete with jerasure is the erasure-coding arithmetic under Ceph and OpenStack Swift.

## 0:17 – 0:51  Starting point

- **0:18** On RISC-V, every single one-dimensional transform in pocketfft ran scalar code, and gf-complete had no RISC-V code at all: each Galois-field multiply was a byte-at-a-time table loop.
- **0:30** Both ports follow the same four rules: vector-length agnostic, selected at run time, no API change, and results verified against mainstream libraries.
- **0:41** No RISC-V hardware was available. Everything you will see runs under QEMU, and performance is reported as exact dynamic instruction counts.

## 0:51 – 1:35  pocketfft: what was added

- **0:51** Part one: pocketfft. NumPy, PyTorch on CPU, and ITK all vendor this single header.
- **0:58** Every pass now has an RVV kernel: complex radix 2, 3, 4, 5, 7, 8, 11 and generic; real radix 2 to 5 and generic; and the Bluestein multiplications for large prime factors.
- **1:12** Complex data stays interleaved in memory: a segment load splits real and imaginary parts into registers, with no gather and no shuffle.
- **1:21** A plain rv64gc build carries the kernels under a target attribute and selects them at run time: one binary for CPUs with and without V. This needs clang 19 or GCC 14.

## 1:35 – 2:26  pocketfft: live run

- **1:35** A live run. One build with clang 19 for plain rv64gc: no V in the binary's architecture tag.
- **1:44** It runs at vector lengths of 128 to 1024 bits and without V. A 44,100-point transform, a length with the factor 7, matches NumPy to rounding error.
- **1:56** A prime length, 4,099, goes through Bluestein's algorithm, and passes too.
- **2:03** Instruction counts for the kernel NumPy runs per row: 6.1 million with the scalar build, the same without V. With RVV: 2.6 times fewer at 128 bits, 4.3 at 256, 7.0 at 512.
- **2:19** The real-to-complex transform: 7.1 times fewer at 256 bits.

## 2:26 – 3:06  pocketfft: results (second round: factors 7, 11, primes; first round: powers of two)

- **2:27** The second round targeted lengths with a factor 7, 11 or a larger prime. Kernel at 256 bits, clang 19: 7⁴ used to need more instructions than scalar code; now 4.1 times fewer.
- **2:41** 11³ gains 5.0 times, 13·17·19 13 times, the prime 4,099 3.9 times, and 44,100 went from 2.1 to 4.3 times.
- **2:54** Powers of two, from the first round with clang 23, are unchanged: at 65,536 points 2.4, 4.8 and 9.6 times fewer.

## 3:06 – 3:50  pocketfft: batches, correctness, NumPy from Ubuntu

- **3:07** Batched and two-dimensional calls now also go row by row through the kernels: 1.5 to 5.1 times ahead of upstream's generic vector path in all 24 cases.
- **3:17** 15,136 transforms over 86 lengths match NumPy: both build modes, VLEN 128 to 1024, no V, and guard pages.
- **3:30** In Ubuntu 25.04's own riscv64 NumPy, with only its FFT module rebuilt, all 156 FFT tests pass. A whole numpy.fft call needs 1.69, 2.42 and 3.23 times fewer instructions: geometric mean of 19 calls.

## 3:50 – 4:33  gf-complete / jerasure: what was added

- **3:50** Part two: gf-complete and jerasure. Ceph's erasure-code plugins, and OpenStack Swift through liberasurecode, all end in two functions: multiply a region by a Galois-field constant, and XOR two regions.
- **4:04** The key technique is the split table. Multiplying a byte by a constant becomes two 16-entry table lookups, one per nibble. The RVV instruction vrgather performs that lookup for every byte of a vector register at once.
- **4:19** There are kernels for field widths 4, 8, 16 and 32, for jerasure's RAID-6 path, and for region XOR. Only these files are compiled for the vector extension, so the library still loads on cores without it.

## 4:33 – 5:27  gf-complete / jerasure: live run

- **4:33** Live again. A debug build prints what run-time detection chose: RVV at 256 bits. With the environment switch, or without V, it prints nothing and runs scalar code.
- **4:46** Region multiply is checked against a bit-serial oracle in seven situations: four vector lengths, RVV disabled, no V, and the scalar build. Zero mismatches, one identical hash.
- **4:58** Ceph's default profile, Reed-Solomon 7+3: 21.5 instructions per data byte scalar; 1.54, 0.87 and 0.53 at the three vector lengths. Twenty-five times fewer at 256 bits.
- **5:15** And Swift's default policy through the unmodified liberasurecode: the same fragment hash as the pristine upstream library, and all 208 erasure patterns decode.

## 5:27 – 6:01  gf-complete / jerasure: results

- **5:27** The headline numbers. The GF(2⁸) multiply drops from 12 instructions per byte to 0.375 at 256 bits: 32 times fewer. Ceph's Reed-Solomon encode drops 25 times, and Swift's default policy 7 times through the whole library stack.
- **5:45** The x86 SSSE3 build needs 2.24 instructions per data byte, ARM NEON 1.66; RVV 1.54 at 128 bits and 0.87 at 256.

## 6:01 – 6:56  gf-complete / jerasure: ISA-L comparison, Ubuntu Swift stack

- **6:02** New: Intel ISA-L's hand-written RVV assembly on the same 7+3 encode, 1 MiB chunks. Per data byte, ISA-L needs 2.29, 1.15 and 0.57 instructions; this work 1.54, 0.87 and 0.53.
- **6:20** That is an instruction count, not a like-for-like timing: jerasure's matrix has more ones, and ISA-L touches memory far less.
- **6:28** In Ubuntu 25.04's own riscv64 Swift stack only libgf_complete.so.1 was replaced: identical fragments in 12 situations, and PyECLib's own tests pass.
- **6:39** A whole encode call drops from 24.6 to 2.36 instructions per data byte at 256 bits: a factor 1.33 from Ubuntu's -O1 build, 7.85 from RVV itself.

## 6:56 – 7:40  Verification, integration, CI

- **6:56** Verification of gf-complete covers more than a hundred billion compared bytes with zero mismatches, including Intel ISA-L as an oracle, together with ISA-L's own RVV assembly.
- **7:08** Integration needs no caller changes. For Ceph, a small CMake patch builds the new files; it was validated with Ceph's own build logic. For Swift, replacing the gf-complete library is enough.
- **7:19** Both repositories now run their correctness tiers under QEMU in continuous integration on GitHub, on every push.
- **7:27** Three existing defects were fixed: an out-of-bounds bug in gf-complete, a heap overflow in a jerasure example, and a Ceph build setting that crashes today's RISC-V plugin on cores without vectors.

## 7:40 – 8:06  What the demo does not show

- **7:40** What is not shown: timing on real RISC-V hardware. Instruction counts are exact and repeatable, but they are a trend, not a time.
- **7:48** On the x86 host, the equivalent SSSE3 kernel is about 12 times faster in time for 7.5 times fewer instructions. Both repositories include a step-by-step procedure for RISC-V boards: the same binaries, switched between vector and scalar code.

## 8:06 – 8:16  Deliverables

- **8:07** Each library ships with source code and patches, a design document, a correctness report and a performance report. Thank you for watching.

# Demo video script

Narration as spoken (the captions show the same text). Times are from `build/timeline.json`.


## 0:00 – 0:17  Title

- **0:00** This video demonstrates RISC-V Vector acceleration for two foundation libraries.
- **0:05** pocketfft is the Fast Fourier Transform inside NumPy and PyTorch. gf-complete with jerasure is the erasure-coding arithmetic under Ceph and OpenStack Swift.

## 0:17 – 0:51  Starting point

- **0:18** On RISC-V, every single one-dimensional transform in pocketfft ran scalar code, and gf-complete had no RISC-V code at all: each Galois-field multiply was a byte-at-a-time table loop.
- **0:30** Both ports follow the same four rules: vector-length agnostic, selected at run time, no API change, and results verified against mainstream libraries.
- **0:41** No RISC-V hardware was available. Everything you will see runs under QEMU, and performance is reported as exact dynamic instruction counts.

## 0:51 – 1:22  pocketfft: what was added

- **0:51** Part one: pocketfft. NumPy, PyTorch on CPU, and ITK all vendor this single header.
- **0:58** We added an RVV backend for the complex passes of radix 2, 3, 4, 5 and 8, the real passes of radix 2 to 5, twiddle generation, and the buffer copies.
- **1:09** Complex data stays interleaved in memory. A two-field segment load splits real and imaginary parts into separate registers, and the butterflies run across the lanes, with no gather and no shuffle.

## 1:22 – 2:09  pocketfft: live run

- **1:22** A live run. We cross-compile the test program with the vector extension enabled.
- **1:28** The same binary runs at vector lengths of 128, 256 and 512 bits, and each output is compared with NumPy. The relative error is about ten to the minus seventeen: floating-point rounding only.
- **1:42** Instruction counts for the kernel NumPy executes per row, 4,096 points: 306 thousand scalar instructions; RVV needs 2.2 times fewer at 128 bits, 4.4 times at 256, and 8.5 times at 512.
- **2:00** For a real-to-complex transform of 65,536 points, the reduction at 256 bits is more than eight times.

## 2:09 – 2:56  pocketfft: results

- **2:10** Across the full measurement matrix, complex transforms need 2.2 to 2.6 times fewer instructions at 128 bits, four to five times at 256, and up to ten times at 512.
- **2:23** Compiled for x86 with AVX2, or for ARM with NEON, the same library still runs its scalar path. The RVV build at 256 bits executes about 3.9 times fewer instructions than the x86 build.
- **2:37** Correctness: maximum relative error 1.5e-16 against NumPy and 1.3e-15 against FFTW, over 1,080 test cases per configuration, at every vector length, with both compilers.

## 2:56 – 3:42  gf-complete / jerasure: what was added

- **2:57** Part two: gf-complete and jerasure. Ceph's jerasure, shec, lrc and clay plugins, and OpenStack Swift through liberasurecode, all end in two functions: multiply a region by a constant in a Galois field, and XOR two regions.
- **3:13** The key technique is the split table. Multiplying a byte by a constant becomes two 16-entry table lookups, one per nibble. The RVV instruction vrgather performs that lookup for every byte of a vector register at once.
- **3:27** There are kernels for field widths 4, 8, 16 and 32, for jerasure's RAID-6 path, and for region XOR. Only these five files are compiled for the vector extension, so the library still loads on cores without it.

## 3:42 – 4:49  gf-complete / jerasure: live run

- **3:43** Live again. A debug build prints what run-time detection decided: RVV at 256 bits. With the environment switch set, or on a CPU without vectors, the same binary prints nothing and runs the scalar code.
- **3:57** Next, region multiply is checked against an independent bit-serial oracle in seven situations: four vector lengths, RVV disabled, a CPU without vectors, and the plain scalar build. Zero mismatches, and one identical output hash in every row.
- **4:13** Ceph's default profile, Reed-Solomon with seven data and three coding chunks: 21.5 instructions per data byte with the scalar path; 1.5 at 128 bits, 0.87 at 256 and 0.53 at 512. Twenty-five times fewer at 256 bits.
- **4:33** And OpenStack Swift's default policy through the unmodified liberasurecode library: fragments from the RVV build and from the pristine upstream library have the same hash, and all 208 erasure patterns decode.

## 4:49 – 5:26  gf-complete / jerasure: results

- **4:49** The headline numbers. The GF(2^8) multiply drops from 12 instructions per byte to 0.375 at 256 bits: 32 times fewer. Ceph's Reed-Solomon encode drops 25 times, and Swift's default policy 7 times through the whole library stack.
- **5:07** On the same benchmark the x86 SSSE3 build needs 2.24 instructions per data byte and the ARM NEON build 1.66. RVV needs 1.54 at 128 bits and 0.87 at 256.

## 5:26 – 6:05  Verification and integration

- **5:26** Verification of gf-complete covers more than a hundred billion compared bytes with zero mismatches, including Intel ISA-L as an oracle, together with ISA-L's own RVV assembly.
- **5:38** Integration needs no caller changes. For Ceph, a small CMake patch builds the new files; it was validated with Ceph's own build logic. For Swift, replacing the gf-complete package is enough.
- **5:49** Along the way three existing defects were fixed: an out-of-bounds bug in gf-complete on all architectures, a heap overflow in a jerasure example, and a Ceph build setting that makes today's RISC-V plugin crash on cores without vectors.

## 6:05 – 6:28  What the demo does not show

- **6:06** What is not shown: timing on real RISC-V hardware. Instruction counts are exact and repeatable, but they are a trend, not a time.
- **6:13** On the x86 host, the equivalent SSSE3 kernel is about 12 times faster in time for 7.5 times fewer instructions. Both repositories include a step-by-step procedure for RISC-V boards.

## 6:28 – 6:38  Deliverables

- **6:29** Each library ships with source code and patches, a design document, a correctness report and a performance report. Thank you for watching.

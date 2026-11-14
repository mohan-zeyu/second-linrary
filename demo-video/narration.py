"""Narration of the demo video: scenes -> segments (caption text, text for the speech synthesiser).

`say` is what the voice reads (product names spelled so the synthesiser pronounces them); `cap` is what the
burned-in caption and the .srt show. `hold` adds silence after a segment (room for on-screen action).
"""

SCENES = [
    ("title", [
        dict(cap="This video demonstrates RISC-V Vector acceleration for two foundation libraries.",
             say="This video demonstrates risk five vector acceleration for two foundation libraries."),
        dict(cap="pocketfft is the Fast Fourier Transform inside NumPy and PyTorch. gf-complete with jerasure is the "
                 "erasure-coding arithmetic under Ceph and OpenStack Swift.",
             say="Pocket F F T is the fast Fourier transform inside num pie and pie torch. G F complete, with jay erasure, "
                 "is the erasure coding arithmetic under seff and open stack swift."),
    ]),
    ("problem", [
        dict(cap="On RISC-V, every single one-dimensional transform in pocketfft ran scalar code, and gf-complete had "
                 "no RISC-V code at all: each Galois-field multiply was a byte-at-a-time table loop.",
             say="On risk five, every single one dimensional transform in pocket F F T ran scalar code, and G F complete "
                 "had no risk five code at all: each Galois field multiply was a byte at a time table loop."),
        dict(cap="Both ports follow the same four rules: vector-length agnostic, selected at run time, no API change, "
                 "and results verified against mainstream libraries.",
             say="Both ports follow the same four rules: vector length agnostic, selected at run time, no API change, "
                 "and results verified against mainstream libraries."),
        dict(cap="No RISC-V hardware was available. Everything you will see runs under QEMU, and performance is "
                 "reported as exact dynamic instruction counts.",
             say="No risk five hardware was available. Everything you will see runs under Q E M U, and performance is "
                 "reported as exact dynamic instruction counts.", hold=0.3),
    ]),
    ("fft_what", [
        dict(cap="Part one: pocketfft. NumPy, PyTorch on CPU, and ITK all vendor this single header.",
             say="Part one: pocket F F T. Num pie, pie torch on C P U, and I T K, all vendor this single header."),
        dict(cap="We added an RVV backend for the complex passes of radix 2, 3, 4, 5 and 8, the real passes of radix "
                 "2 to 5, twiddle generation, and the buffer copies.",
             say="We added an R V V backend for the complex passes of radix two, three, four, five and eight, the real "
                 "passes of radix two to five, twiddle generation, and the buffer copies."),
        dict(cap="Complex data stays interleaved in memory. A two-field segment load splits real and imaginary parts "
                 "into separate registers, and the butterflies run across the lanes, with no gather and no shuffle.",
             say="Complex data stays interleaved in memory. A two field segment load splits real and imaginary parts "
                 "into separate registers, and the butterflies run across the lanes, with no gather and no shuffle.",
             hold=0.4),
    ]),
    ("fft_demo", [
        dict(cap="A live run. We cross-compile the test program with the vector extension enabled.",
             say="A live run. We cross compile the test program with the vector extension enabled.", hold=1.2),
        dict(cap="The same binary runs at vector lengths of 128, 256 and 512 bits, and each output is compared with "
                 "NumPy. The relative error is about ten to the minus seventeen: floating-point rounding only.",
             say="The same binary runs at vector lengths of one twenty eight, two fifty six, and five twelve bits, and "
                 "each output is compared with num pie. The relative error is about ten to the minus seventeen: "
                 "floating point rounding only.", hold=0.6),
        dict(cap="Instruction counts for the kernel NumPy executes per row, 4,096 points: 306 thousand scalar "
                 "instructions; RVV needs 2.2 times fewer at 128 bits, 4.4 times at 256, and 8.5 times at 512.",
             say="Instruction counts for the kernel num pie executes per row, with four thousand ninety six points: "
                 "three hundred six thousand scalar instructions. R V V needs two point two times fewer at one twenty "
                 "eight bits, four point four times at two fifty six, and eight point five times at five twelve.",
             hold=0.5),
        dict(cap="For a real-to-complex transform of 65,536 points, the reduction at 256 bits is more than eight times.",
             say="For a real to complex transform of sixty five thousand points, the reduction at two fifty six bits "
                 "is more than eight times.", hold=0.8),
    ]),
    ("fft_results", [
        dict(cap="Across the full measurement matrix, complex transforms need 2.2 to 2.6 times fewer instructions at "
                 "128 bits, four to five times at 256, and up to ten times at 512.",
             say="Across the full measurement matrix, complex transforms need two point two to two point six times fewer "
                 "instructions at one twenty eight bits, four to five times at two fifty six, and up to ten times at "
                 "five twelve."),
        dict(cap="Compiled for x86 with AVX2, or for ARM with NEON, the same library still runs its scalar path. The "
                 "RVV build at 256 bits executes about 3.9 times fewer instructions than the x86 build.",
             say="Compiled for x eighty six with AVX two, or for arm with neon, the same library still runs its scalar "
                 "path. The R V V build at two fifty six bits executes about three point nine times fewer instructions "
                 "than the x eighty six build."),
        dict(cap="Correctness: maximum relative error 1.5e-16 against NumPy and 1.3e-15 against FFTW, over 1,080 test "
                 "cases per configuration, at every vector length, with both compilers.",
             say="Correctness: the maximum relative error is one point five times ten to the minus sixteen against "
                 "num pie, and one point three times ten to the minus fifteen against F F T W, over one thousand eighty "
                 "test cases per configuration, at every vector length, with both compilers.", hold=0.5),
    ]),
    ("ec_what", [
        dict(cap="Part two: gf-complete and jerasure. Ceph's jerasure, shec, lrc and clay plugins, and OpenStack Swift "
                 "through liberasurecode, all end in two functions: multiply a region by a constant in a Galois field, "
                 "and XOR two regions.",
             say="Part two: G F complete and jay erasure. Seff's jay erasure, sheck, L R C and clay plugins, and open "
                 "stack swift through lib erasure code, all end in two functions: multiply a region by a constant in a "
                 "Galois field, and ex or two regions."),
        dict(cap="The key technique is the split table. Multiplying a byte by a constant becomes two 16-entry table "
                 "lookups, one per nibble. The RVV instruction vrgather performs that lookup for every byte of a "
                 "vector register at once.",
             say="The key technique is the split table. Multiplying a byte by a constant becomes two sixteen entry table "
                 "lookups, one per nibble. The R V V instruction, V R gather, performs that lookup for every byte of a "
                 "vector register at once.", hold=0.3),
        dict(cap="There are kernels for field widths 4, 8, 16 and 32, for jerasure's RAID-6 path, and for region XOR. "
                 "Only these five files are compiled for the vector extension, so the library still loads on cores "
                 "without it.",
             say="There are kernels for field widths four, eight, sixteen and thirty two, for jay erasure's raid six "
                 "path, and for region ex or. Only these five files are compiled for the vector extension, so the "
                 "library still loads on cores without it.", hold=0.3),
    ]),
    ("ec_demo", [
        dict(cap="Live again. A debug build prints what run-time detection decided: RVV at 256 bits. With the "
                 "environment switch set, or on a CPU without vectors, the same binary prints nothing and runs the "
                 "scalar code.",
             say="Live again. A debug build prints what run time detection decided: R V V at two fifty six bits. With "
                 "the environment switch set, or on a C P U without vectors, the same binary prints nothing and runs "
                 "the scalar code.", hold=0.5),
        dict(cap="Next, region multiply is checked against an independent bit-serial oracle in seven situations: four "
                 "vector lengths, RVV disabled, a CPU without vectors, and the plain scalar build. Zero mismatches, "
                 "and one identical output hash in every row.",
             say="Next, region multiply is checked against an independent bit serial oracle in seven situations: four "
                 "vector lengths, R V V disabled, a C P U without vectors, and the plain scalar build. Zero "
                 "mismatches, and one identical output hash in every row.", hold=0.5),
        dict(cap="Ceph's default profile, Reed-Solomon with seven data and three coding chunks: 21.5 instructions per "
                 "data byte with the scalar path; 1.5 at 128 bits, 0.87 at 256 and 0.53 at 512. Twenty-five times "
                 "fewer at 256 bits.",
             say="Seff's default profile, Reed Solomon with seven data and three coding chunks: twenty one point five "
                 "instructions per data byte with the scalar path; one point five at one twenty eight bits, zero point "
                 "eight seven at two fifty six, and zero point five three at five twelve. Twenty five times fewer at "
                 "two fifty six bits.", hold=0.5),
        dict(cap="And OpenStack Swift's default policy through the unmodified liberasurecode library: fragments from "
                 "the RVV build and from the pristine upstream library have the same hash, and all 208 erasure "
                 "patterns decode.",
             say="And open stack swift's default policy, through the unmodified lib erasure code library: fragments "
                 "from the R V V build and from the pristine upstream library have the same hash, and all two hundred "
                 "eight erasure patterns decode.", hold=0.8),
    ]),
    ("ec_results", [
        dict(cap="The headline numbers. The GF(2^8) multiply drops from 12 instructions per byte to 0.375 at 256 bits: "
                 "32 times fewer. Ceph's Reed-Solomon encode drops 25 times, and Swift's default policy 7 times "
                 "through the whole library stack.",
             say="The headline numbers. The eight bit Galois field multiply drops from twelve instructions per byte to "
                 "zero point three seven five at two fifty six bits: thirty two times fewer. Seff's Reed Solomon encode "
                 "drops twenty five times, and swift's default policy seven times, through the whole library stack."),
        dict(cap="On the same benchmark the x86 SSSE3 build needs 2.24 instructions per data byte and the ARM NEON "
                 "build 1.66. RVV needs 1.54 at 128 bits and 0.87 at 256.",
             say="On the same benchmark, the x eighty six S S S E three build needs two point two four instructions per "
                 "data byte, and the arm neon build one point six six. R V V needs one point five four at one twenty "
                 "eight bits, and zero point eight seven at two fifty six.", hold=0.5),
    ]),
    ("verify", [
        dict(cap="Verification of gf-complete covers more than a hundred billion compared bytes with zero mismatches, "
                 "including Intel ISA-L as an oracle, together with ISA-L's own RVV assembly.",
             say="Verification of G F complete covers more than a hundred billion compared bytes with zero mismatches, "
                 "including Intel I.S.A.L. as an oracle, together with I.S.A.L.'s own R V V assembly."),
        dict(cap="Integration needs no caller changes. For Ceph, a small CMake patch builds the new files; it was "
                 "validated with Ceph's own build logic. For Swift, replacing the gf-complete package is enough.",
             say="Integration needs no caller changes. For seff, a small C make patch builds the new files; it was "
                 "validated with seff's own build logic. For swift, replacing the G F complete package is enough."),
        dict(cap="Along the way three existing defects were fixed: an out-of-bounds bug in gf-complete on all "
                 "architectures, a heap overflow in a jerasure example, and a Ceph build setting that makes today's "
                 "RISC-V plugin crash on cores without vectors.",
             say="Along the way, three existing defects were fixed: an out of bounds bug in G F complete on all "
                 "architectures, a heap overflow in a jay erasure example, and a seff build setting that makes today's "
                 "risk five plugin crash on cores without vectors.", hold=0.4),
    ]),
    ("limits", [
        dict(cap="What is not shown: timing on real RISC-V hardware. Instruction counts are exact and repeatable, but "
                 "they are a trend, not a time.",
             say="What is not shown: timing on real risk five hardware. Instruction counts are exact and repeatable, "
                 "but they are a trend, not a time."),
        dict(cap="On the x86 host, the equivalent SSSE3 kernel is about 12 times faster in time for 7.5 times fewer "
                 "instructions. Both repositories include a step-by-step procedure for RISC-V boards.",
             say="On the x eighty six host, the equivalent S S S E three kernel is about twelve times faster in time, "
                 "for seven point five times fewer instructions. Both repositories include a step by step procedure "
                 "for risk five boards.", hold=0.4),
    ]),
    ("close", [
        dict(cap="Each library ships with source code and patches, a design document, a correctness report and a "
                 "performance report. Thank you for watching.",
             say="Each library ships with source code and patches, a design document, a correctness report, and a "
                 "performance report. Thank you for watching.", hold=1.5),
    ]),
]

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
        dict(cap="Every pass now has an RVV kernel: complex radix 2, 3, 4, 5, 7, 8, 11 and generic; real radix 2 to 5 "
                 "and generic; and the Bluestein multiplications for large prime factors.",
             say="Every pass now has an R V V kernel: complex radix two, three, four, five, seven, eight, eleven, and "
                 "generic; real radix two to five, and generic; and the Bluestein multiplications for large prime "
                 "factors."),
        dict(cap="Complex data stays interleaved in memory: a segment load splits real and imaginary parts into "
                 "registers, with no gather and no shuffle.",
             say="Complex data stays interleaved in memory: a segment load splits real and imaginary parts into "
                 "registers, with no gather and no shuffle."),
        dict(cap="A plain rv64gc build carries the kernels under a target attribute and selects them at run time: one "
                 "binary for CPUs with and without V. This needs clang 19 or GCC 14.",
             say="A plain R V sixty four G C build carries the kernels under a target attribute, and selects them at "
                 "run time: one binary for C P Us with and without vectors. This needs clang nineteen, or G C C "
                 "fourteen.", hold=0.4),
    ]),
    ("fft_demo", [
        dict(cap="A live run. One build with clang 19 for plain rv64gc: no V in the binary's architecture tag.",
             say="A live run. One build with clang nineteen, for plain R V sixty four G C: no vector extension in the "
                 "binary's architecture tag.", hold=0.8),
        dict(cap="It runs at vector lengths of 128 to 1024 bits and without V. A 44,100-point transform, a length with "
                 "the factor 7, matches NumPy to rounding error.",
             say="It runs at vector lengths from one twenty eight to ten twenty four bits, and without vectors. A forty "
                 "four thousand one hundred point transform, a length with the factor seven, matches num pie to "
                 "rounding error.", hold=0.4),
        dict(cap="A prime length, 4,099, goes through Bluestein's algorithm, and passes too.",
             say="A prime length, four thousand ninety nine, goes through Bluestein's algorithm, and passes too.",
             hold=0.4),
        dict(cap="Instruction counts for the kernel NumPy runs per row: 6.1 million with the scalar build, the same "
                 "without V. With RVV: 2.6 times fewer at 128 bits, 4.3 at 256, 7.0 at 512.",
             say="Instruction counts, for the kernel num pie runs per row: six point one million with the scalar build, "
                 "and the same without vectors. With R V V: two point six times fewer at one twenty eight bits, four "
                 "point three at two fifty six, and seven at five twelve.", hold=0.5),
        dict(cap="The real-to-complex transform: 7.1 times fewer at 256 bits.",
             say="The real to complex transform: seven point one times fewer at two fifty six bits.", hold=0.9),
    ]),
    ("fft_results", [
        dict(cap="The second round targeted lengths with a factor 7, 11 or a larger prime. Kernel at 256 bits, clang 19: "
                 "7⁴ used to need more instructions than scalar code; now 4.1 times fewer.",
             say="The second round targeted lengths with a factor of seven, eleven, or a larger prime. Kernel at two "
                 "fifty six bits, clang nineteen: seven to the fourth used to need more instructions than scalar code. "
                 "Now, four point one times fewer."),
        dict(cap="11³ gains 5.0 times, 13·17·19 13 times, the prime 4,099 3.9 times, and 44,100 went from 2.1 to 4.3 "
                 "times.",
             say="Eleven cubed gains five times, thirteen times seventeen times nineteen, thirteen times, the prime four "
                 "thousand ninety nine, three point nine, and forty four thousand one hundred went from two point one "
                 "to four point three."),
        dict(cap="Powers of two, from the first round with clang 23, are unchanged: at 65,536 points 2.4, 4.8 and 9.6 "
                 "times fewer.",
             say="Powers of two, from the first round with clang twenty three, are unchanged: at sixty five thousand "
                 "points, two point four, four point eight, and nine point six times fewer.", hold=0.5),
    ]),
    ("fft_more", [
        dict(cap="Batched and two-dimensional calls now also go row by row through the kernels: 1.5 to 5.1 times ahead "
                 "of upstream's generic vector path in all 24 cases.",
             say="Batched and two dimensional calls now also go row by row through the kernels: one point five to five "
                 "point one times ahead of upstream's generic vector path, in all twenty four cases."),
        dict(cap="15,136 transforms over 86 lengths match NumPy: both build modes, VLEN 128 to 1024, no V, and guard "
                 "pages.",
             say="Fifteen thousand one hundred thirty six transforms, over eighty six lengths, match num pie: both build "
                 "modes, vector lengths one twenty eight to ten twenty four, no vectors, and guard pages."),
        dict(cap="In Ubuntu 25.04's own riscv64 NumPy, with only its FFT module rebuilt, all 156 FFT tests pass. A "
                 "whole numpy.fft call needs 1.69, 2.42 and 3.23 times fewer instructions: geometric mean of 19 calls.",
             say="And in Ubuntu twenty five oh four's own risk five num pie, with only its F F T module rebuilt, all one "
                 "hundred fifty six F F T tests pass. A whole call needs one point six nine, two point four two, and "
                 "three point two three times fewer instructions: the geometric mean of nineteen calls.", hold=0.5),
    ]),
    ("ec_what", [
        dict(cap="Part two: gf-complete and jerasure. Ceph's erasure-code plugins, and OpenStack Swift through "
                 "liberasurecode, all end in two functions: multiply a region by a Galois-field constant, and XOR two "
                 "regions.",
             say="Part two: G F complete and jay erasure. Seff's erasure code plugins, and open stack swift through lib "
                 "erasure code, all end in two functions: multiply a region by a Galois field constant, and ex or two "
                 "regions."),
        dict(cap="The key technique is the split table. Multiplying a byte by a constant becomes two 16-entry table "
                 "lookups, one per nibble. The RVV instruction vrgather performs that lookup for every byte of a "
                 "vector register at once.",
             say="The key technique is the split table. Multiplying a byte by a constant becomes two sixteen entry table "
                 "lookups, one per nibble. The R V V instruction, V R gather, performs that lookup for every byte of a "
                 "vector register at once.", hold=0.3),
        dict(cap="There are kernels for field widths 4, 8, 16 and 32, for jerasure's RAID-6 path, and for region XOR. "
                 "Only these files are compiled for the vector extension, so the library still loads on cores "
                 "without it.",
             say="There are kernels for field widths four, eight, sixteen and thirty two, for jay erasure's raid six "
                 "path, and for region ex or. Only these files are compiled for the vector extension, so the "
                 "library still loads on cores without it.", hold=0.3),
    ]),
    ("ec_demo", [
        dict(cap="Live again. A debug build prints what run-time detection chose: RVV at 256 bits. With the environment "
                 "switch, or without V, it prints nothing and runs scalar code.",
             say="Live again. A debug build prints what run time detection chose: R V V at two fifty six bits. With the "
                 "environment switch, or without vectors, it prints nothing, and runs scalar code.", hold=0.5),
        dict(cap="Region multiply is checked against a bit-serial oracle in seven situations: four vector lengths, RVV "
                 "disabled, no V, and the scalar build. Zero mismatches, one identical hash.",
             say="Region multiply is checked against a bit serial oracle in seven situations: four vector lengths, R V V "
                 "disabled, no vectors, and the scalar build. Zero mismatches, and one identical hash.", hold=0.5),
        dict(cap="Ceph's default profile, Reed-Solomon 7+3: 21.5 instructions per data byte scalar; 1.54, 0.87 and 0.53 "
                 "at the three vector lengths. Twenty-five times fewer at 256 bits.",
             say="Seff's default profile, Reed Solomon seven plus three: twenty one point five instructions per data "
                 "byte, scalar; one point five four, zero point eight seven, and zero point five three at the three "
                 "vector lengths. Twenty five times fewer at two fifty six bits.", hold=0.5),
        dict(cap="And Swift's default policy through the unmodified liberasurecode: the same fragment hash as the "
                 "pristine upstream library, and all 208 erasure patterns decode.",
             say="And swift's default policy, through the unmodified lib erasure code: the same fragment hash as the "
                 "pristine upstream library, and all two hundred eight erasure patterns decode.", hold=0.8),
    ]),
    ("ec_results", [
        dict(cap="The headline numbers. The GF(2⁸) multiply drops from 12 instructions per byte to 0.375 at 256 bits: "
                 "32 times fewer. Ceph's Reed-Solomon encode drops 25 times, and Swift's default policy 7 times "
                 "through the whole library stack.",
             say="The headline numbers. The eight bit Galois field multiply drops from twelve instructions per byte to "
                 "zero point three seven five at two fifty six bits: thirty two times fewer. Seff's Reed Solomon encode "
                 "drops twenty five times, and swift's default policy seven times, through the whole library stack."),
        dict(cap="The x86 SSSE3 build needs 2.24 instructions per data byte, ARM NEON 1.66; RVV 1.54 at 128 bits and "
                 "0.87 at 256.",
             say="The x eighty six S S S E three build needs two point two four instructions per data byte, and arm "
                 "neon one point six six. R V V needs one point five four at one twenty eight bits, and zero point "
                 "eight seven at two fifty six.", hold=0.5),
    ]),
    ("ec_more", [
        dict(cap="New: Intel ISA-L's hand-written RVV assembly on the same 7+3 encode, 1 MiB chunks. Per data byte, ISA-L "
                 "needs 2.29, 1.15 and 0.57 instructions; this work 1.54, 0.87 and 0.53.",
             say="New: Intel I.S.A.L.'s hand written R V V assembly, on the same seven plus three encode. Per data byte, "
                 "I.S.A.L. needs two point two nine, one point one five, and zero point five seven instructions. This "
                 "work: one point five four, zero point eight seven, and zero point five three."),
        dict(cap="That is an instruction count, not a like-for-like timing: jerasure's matrix has more ones, and ISA-L "
                 "touches memory far less.",
             say="That is an instruction count, not a like for like timing: jay erasure's matrix has more ones, and "
                 "I.S.A.L. touches memory far less.", hold=0.3),
        dict(cap="In Ubuntu 25.04's own riscv64 Swift stack only libgf_complete.so.1 was replaced: identical fragments "
                 "in 12 situations, and PyECLib's own tests pass.",
             say="In Ubuntu twenty five oh four's own risk five swift stack, only the G F complete library was "
                 "replaced: identical fragments in twelve situations, and pie E C lib's own tests pass."),
        dict(cap="A whole encode call drops from 24.6 to 2.36 instructions per data byte at 256 bits: a factor 1.33 from "
                 "Ubuntu's -O1 build, 7.85 from RVV itself.",
             say="A whole encode call drops from twenty four point six to two point three six instructions per data "
                 "byte, at two fifty six bits: a factor of one point three three comes from Ubuntu's optimization "
                 "level one, and seven point eight five from R V V itself.", hold=0.5),
    ]),
    ("verify", [
        dict(cap="Verification of gf-complete covers more than a hundred billion compared bytes with zero mismatches, "
                 "including Intel ISA-L as an oracle, together with ISA-L's own RVV assembly.",
             say="Verification of G F complete covers more than a hundred billion compared bytes with zero mismatches, "
                 "including Intel I.S.A.L. as an oracle, together with I.S.A.L.'s own R V V assembly."),
        dict(cap="Integration needs no caller changes. For Ceph, a small CMake patch builds the new files; it was "
                 "validated with Ceph's own build logic. For Swift, replacing the gf-complete library is enough.",
             say="Integration needs no caller changes. For seff, a small C make patch builds the new files; it was "
                 "validated with seff's own build logic. For swift, replacing the G F complete library is enough."),
        dict(cap="Both repositories now run their correctness tiers under QEMU in continuous integration on GitHub, on "
                 "every push.",
             say="Both repositories now run their correctness tiers under Q E M U, in continuous integration on git "
                 "hub, on every push."),
        dict(cap="Three existing defects were fixed: an out-of-bounds bug in gf-complete, a heap overflow in a jerasure "
                 "example, and a Ceph build setting that crashes today's RISC-V plugin on cores without vectors.",
             say="Three existing defects were fixed: an out of bounds bug in G F complete, a heap overflow in a jay "
                 "erasure example, and a seff build setting that crashes today's risk five plugin on cores without "
                 "vectors.", hold=0.4),
    ]),
    ("limits", [
        dict(cap="What is not shown: timing on real RISC-V hardware. Instruction counts are exact and repeatable, but "
                 "they are a trend, not a time.",
             say="What is not shown: timing on real risk five hardware. Instruction counts are exact and repeatable, "
                 "but they are a trend, not a time."),
        dict(cap="On the x86 host, the equivalent SSSE3 kernel is about 12 times faster in time for 7.5 times fewer "
                 "instructions. Both repositories include a step-by-step procedure for RISC-V boards: the same binaries, switched "
                 "between vector and scalar code.",
             say="On the x eighty six host, the equivalent S S S E three kernel is about twelve times faster in time, "
                 "for seven point five times fewer instructions. Both repositories include a step by step procedure "
                 "for risk five boards: the same binaries, switched between vector and scalar code.", hold=0.4),
    ]),
    ("close", [
        dict(cap="Each library ships with source code and patches, a design document, a correctness report and a "
                 "performance report. Thank you for watching.",
             say="Each library ships with source code and patches, a design document, a correctness report, and a "
                 "performance report. Thank you for watching.", hold=1.5),
    ]),
]

# Performance report

On four RISC-V cores, the vector kernels make jerasure faster than its scalar code by these
estimated factors:

* **Reed-Solomon codes, w = 8**, regions from 4 KiB on: 4 to 15 times for encoding, 5 to 14 times
  for decoding with several lost devices.
* **RAID-6**: 2.4 to 7.8 times. **Cauchy codes**: 1.7 to 5.6 times for encoding.
* **Wider fields**: 1.4 to 4.1 times for w = 16, 0.9 to 1.8 times for w = 32.
* **Not faster:** a product of 16 bytes is slower on all four cores, by up to 1.7 times, and the
  XOR of one region is slower on the P870 (section 4).

These numbers are estimates. No RISC-V board was available, and
[hardware-run-guide.md](hardware-run-guide.md) says how to replace them by measurements.
[design.md](design.md), section 2, explains k, m, w and the other words.

## 1. How the estimate works, and how far to trust it

**Method.** `bench/ec_shapes.c` makes the calls of Ceph, of Swift and of programs with small
packets. It runs in QEMU, and a plugin ([plugins/](../plugins)) charges every vector instruction
what [rvv-bench](https://camel-cdr.github.io/rvv-bench-results/) measured for it on a real core. The
cost depends on the instruction, the width of the elements and the size of the register group. The
number in this report is the sum of all costs, as if one instruction followed the other. The plugin
also simulates the caches with the addresses of the program. Encoders and decoders compare their
results with the right ones before their numbers count.

<!-- gen:cores -->
| core | execution | vector register | L1 data cache | L2 cache | scalar integer, memory, branch: cycles |
| :--- | :--- | ---: | ---: | ---: | ---: |
| SpacemiT X60 (K1) | in order | 256 bits | 32 KiB, 4 ways | 512 KiB, 16 ways | 0.5, 1, 1 |
| XuanTie C920v2 (SG2044) | out of order | 128 bits | 64 KiB, 2 ways | 2 MiB, 16 ways | 0.33, 0.5, 1 |
| SpacemiT X100 (K3) | out of order | 256 bits | 64 KiB, 4 ways | 4 MiB, 16 ways | 0.25, 0.5, 1 |
| SiFive P870 | out of order | 128 bits | 64 KiB, 8 ways | 2 MiB, 16 ways | 0.17, 0.33, 0.5 |
<!-- /gen -->

rvv-bench measures vector instructions only, so the costs of scalar ones are assumptions. The caches
of the P870 are assumed, too, because this core has no board. "Scalar code" is the same library
built without the kernels. It runs upstream's loops. For regions from 4 KiB on it executes at most
4 % more instructions than upstream's library, for smaller ones up to 34 % more, because decoding
begins with a plan.

**What makes the estimate uncertain:**

* **Scalar instructions.** All cycles of scalar code rest on assumed costs, but only 17 to 31 % of
  the kernels' cycles (the median on each core). If scalar instructions took 20 % fewer cycles than
  assumed, the mean gain would shrink by 14 to 16 %.
* **Overlap.** Memory, vector and scalar units of a core can work at the same time. If they
  overlapped perfectly, the mean gain over the 63 calls that encode or decode would be 4.6, 5.1, 4.6
  and 2.4 times on the four cores. Without any overlap it is 4.9, 4.3, 4.6 and 2.6 times. Perfect
  overlap would change the factor of a single call by 0.6 to 1.8.
* **Cache misses.** They are counted, but their time is not in the numbers. An encoder 7+3 with
  regions of 1 MiB moves 1.9 bytes from and to main memory per byte of data. Scalar code moves 2.1
  to 4.9 times as many bytes, but its cycles are 7.9 to 13.3 times as many. So time for the memory
  brings the two closer together: for regions beyond the caches, the real gain is smaller than the
  estimate.
* **Latencies.** An instruction may have to wait for the result of another one. Scalar code waits
  for the byte that it looks up, the kernels for their registers, most of all on the X60, which
  works in order. So both can be slower than estimated. Section 5 has a case where the time could be
  measured.

The compiler matters little: a call costs between 12 % less and 12 % more with clang 18 than with
GCC 14, in the mean the same.

**So how far?** The four cores differ a lot, and still 44 of the 63 calls gain more than 20 % on all
of them, with perfect overlap as well as without any. That should hold on a board. A factor near 1
says nothing.

## 2. Encoding

In the tables of sections 2 and 3, the first number says how many times as fast as scalar code a
call is. The number in brackets is its cost in cycles per byte of data.

<!-- gen:encoding -->
| code | k+m | w | region | X60 | C920v2 | X100 | P870 |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| Reed-Solomon | 4+2 | 8 | 4 KiB | 9.3 (0.76) | 7.7 (0.57) | 8.6 (0.47) | 5.3 (0.48) |
| Reed-Solomon | 7+3 | 8 | 128 bytes | 6.8 (2.48) | 6.7 (1.60) | 6.6 (1.47) | 5.3 (1.17) |
| Reed-Solomon | 7+3 | 8 | 512 bytes | 10.6 (1.48) | 10.3 (0.96) | 10.2 (0.86) | 7.0 (0.81) |
| Reed-Solomon | 7+3 | 8 | 4 KiB | 12.9 (1.19) | 12.5 (0.77) | 12.5 (0.69) | 7.8 (0.70) |
| Reed-Solomon | 7+3 | 8 | 1 MiB | 13.3 (1.15) | 12.9 (0.74) | 13.0 (0.66) | 7.9 (0.69) |
| Reed-Solomon | 10+4 | 8 | 4 KiB | 14.5 (1.64) | 15.0 (0.99) | 14.4 (0.92) | 8.9 (0.94) |
| Reed-Solomon | 4+2 | 16 | 4 KiB | 3.0 (1.34) | 3.0 (0.83) | 2.6 (0.83) | 1.7 (0.82) |
| Reed-Solomon | 10+4 | 16 | 4 KiB | 3.7 (3.38) | 4.1 (1.94) | 3.7 (1.83) | 2.4 (1.87) |
| Reed-Solomon | 7+3 | 32 | 4 KiB | 1.7 (5.20) | 1.8 (3.18) | 1.7 (2.88) | 1.1 (3.02) |
| RAID-6 | 4+2 | 8 | 4 KiB | 7.0 (0.34) | 5.1 (0.29) | 5.8 (0.23) | 2.4 (0.35) |
| RAID-6 | 8+2 | 8 | 4 KiB | 7.8 (0.34) | 5.9 (0.28) | 6.6 (0.23) | 2.9 (0.33) |
| Cauchy, schedule | 7+3 | 8 | 16 KiB | 4.8 (1.01) | 3.7 (0.85) | 4.4 (0.65) | 1.7 (1.05) |
| Cauchy, schedule | 7+3 | 8 | 1 MiB | 5.1 (0.93) | 3.8 (0.79) | 4.7 (0.60) | 1.8 (1.02) |
| Cauchy, bit matrix | 10+4 | 4 | 104 KiB | 5.6 (1.27) | 4.3 (1.07) | 5.3 (0.81) | 2.0 (1.37) |
<!-- /gen -->

* **Reed-Solomon, w = 8.** The gain grows with the number of coding devices, because they share the
  loads of the data. 45 to 72 % of the cycles of a 7+3 encoder are vector arithmetic, 15 to 24 %
  vector loads and stores.
* **w = 16 and 32** need two and four times as many look-ups per byte, and segment loads, which cost
  more than plain loads on every core. A program that can choose should take w = 8.
* **RAID-6** needs no look-ups: one doubling per data region.
* **Cauchy codes** consist of XORs only. Every packet is written once, whatever the number of its
  sources is.

## 3. Decoding and repair

D0, D1, ... are data devices, C0, C1, ... coding devices.

<!-- gen:decoding -->
| code | k+m | w | region | lost | X60 | C920v2 | X100 | P870 |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| Reed-Solomon | 7+3 | 8 | 4 KiB | D0 | 4.0 (0.17) | 3.0 (0.14) | 3.7 (0.11) | 1.4 (0.18) |
| Reed-Solomon | 7+3 | 8 | 4 KiB | D0, D1 | 9.6 (0.94) | 8.6 (0.66) | 8.9 (0.57) | 5.0 (0.64) |
| Reed-Solomon | 7+3 | 8 | 4 KiB | D0, D1, D2 | 12.0 (1.45) | 11.5 (0.94) | 11.5 (0.85) | 6.7 (0.92) |
| Reed-Solomon | 7+3 | 8 | 4 KiB | D0, C1 | 9.6 (0.83) | 8.4 (0.60) | 8.9 (0.51) | 4.8 (0.59) |
| Reed-Solomon | 7+3 | 8 | 4 KiB | C0, C1 | 10.1 (0.80) | 8.7 (0.58) | 9.3 (0.48) | 5.8 (0.50) |
| Reed-Solomon | 10+4 | 8 | 4 KiB | D0, D1, D2, D3 | 13.6 (1.90) | 14.1 (1.15) | 13.5 (1.07) | 8.0 (1.14) |
| Reed-Solomon | 20+4 | 8 | 1,400 bytes | D3, D7 | 9.2 (1.02) | 8.5 (0.69) | 8.6 (0.61) | 5.1 (0.65) |
| Reed-Solomon, only D0 wanted | 7+3 | 8 | 4 KiB | D0, C1, C2 | 4.0 (0.17) | 3.0 (0.15) | 3.6 (0.11) | 1.4 (0.18) |
| Reed-Solomon | 10+4 | 16 | 104,858 bytes | D0, D1 | 2.8 (1.56) | 2.9 (0.92) | 2.4 (0.94) | 1.7 (0.87) |
| Cauchy, schedule | 7+3 | 8 | 16 KiB | D0, D1 | 3.5 (0.98) | 2.9 (0.77) | 3.3 (0.62) | 1.6 (0.81) |
| Cauchy, schedule | 7+3 | 8 | 1 MiB | D0, D1 | 5.1 (0.61) | 3.8 (0.52) | 4.7 (0.39) | 1.7 (0.67) |
| Cauchy, bit matrix | 10+4 | 4 | 104 KiB | D0, D1 | 5.5 (0.62) | 4.2 (0.52) | 5.2 (0.40) | 2.0 (0.67) |
<!-- /gen -->

* **One lost data device** is the XOR of k regions, because the first row of the matrix consists of
  ones. Scalar code is good at this, too, so the factor is smaller than for other losses.
* **Several lost devices** are calculated in one pass, like coding devices.
* **One wanted device among several lost ones** costs as little as a single loss. The call is 4.7 to
  7.4 times as fast as one that calculates all three. The caller has to ask for it ([integration.md](integration.md),
  section 6).
* **Schedules.** `jerasure_schedule_decode_lazy`, which Ceph uses, makes a new schedule in every
  call. With regions of 16 KiB this takes 17 to 38 % of the call; with 1 MiB it does not matter.
* **Clay codes.** Ceph's `clay` plugin cuts every chunk into 8 or 64 parts and calls jerasure for
  pairs of them. With parts of 64 bytes such a call is 1.1 to 1.4 times as fast as with scalar code,
  with parts of 8 KiB 3.0 to 8.2 times. So large chunks pay off.

## 4. What is not faster

Times as fast as scalar code:

<!-- gen:small-gains -->
| call | region | X60 | C920v2 | X100 | P870 |
| :--- | :--- | ---: | ---: | ---: | ---: |
| XOR of one region | 4 KiB | 2.5 | 1.6 | 2.1 | 0.6 |
| multiply and add one region, w = 8 | 16 bytes | 0.8 | 0.8 | 0.7 | 0.6 |
| multiply and add one region, w = 32 | 64 KiB | 1.6 | 1.6 | 1.5 | 0.9 |
| encode 7+3, w = 32 | 64 KiB | 1.6 | 1.6 | 1.6 | 0.9 |
| encode four parities of three devices each | 4 KiB | 3.5 | 2.4 | 3.0 | 1.1 |
| encode 2+1, w = 8 | 128 bytes | 1.3 | 1.4 | 1.3 | 1.2 |
| decode 2+1, w = 8, one data device lost | 64 bytes | 1.1 | 1.1 | 1.0 | 1.1 |
| the same | 1 KiB | 1.9 | 1.5 | 1.7 | 0.9 |
<!-- /gen -->

* **The XOR of one region** is slower on the P870 by this estimate. The kernel moves groups of eight
  registers, which are slow on this core ([design.md](design.md), section 9), and scalar code is
  assumed to make three accesses of 8 bytes in a cycle. With three regions or more, the vector code
  is ahead on all four cores.
* **Very small regions.** The set-up of a call costs more than the work.
* **w = 32.** A word needs 32 look-ups, and the P870 is good at scalar loads.
* **Everything that is no work on regions** is scalar code: single multiplications, matrices,
  schedules.

On cores with registers of 512 bits and more, nobody knows whether the kernels are fast
([design.md](design.md), section 9).

## 5. Other libraries and architectures

**ISA-L** is Intel's library for erasure codes, with RVV kernels in assembly. It is Ceph's default
for new pools. The table compares `ec_encode_data` with `jerasure_matrix_encode` for w = 8: how many
times as fast as ISA-L jerasure is, and in brackets jerasure's cycles per byte of data.

<!-- gen:isa-l -->
| k+m | region | X60 | C920v2 | X100 | P870 |
| :--- | :--- | ---: | ---: | ---: | ---: |
| 2+1 | 128 bytes | 1.0 (1.27) | 1.2 (0.80) | 0.9 (0.81) | 1.1 (0.60) |
| 7+3 | 128 bytes | 0.9 (2.48) | 1.0 (1.60) | 0.8 (1.47) | 1.1 (1.17) |
| 7+3 | 512 bytes | 1.4 (1.48) | 1.6 (0.96) | 1.3 (0.86) | 1.5 (0.81) |
| 4+2 | 4 KiB | 2.1 (0.76) | 2.1 (0.57) | 1.9 (0.47) | 1.9 (0.48) |
| 7+3 | 4 KiB | 1.8 (1.19) | 2.0 (0.77) | 1.7 (0.69) | 1.7 (0.70) |
| 10+4 | 4 KiB | 1.6 (1.64) | 1.8 (0.99) | 1.5 (0.92) | 1.6 (0.94) |
| 7+3 | 1 MiB | 1.8 (1.15) | 2.0 (0.74) | 1.7 (0.66) | 1.8 (0.69) |
<!-- /gen -->

Both read every data region once. jerasure is ahead from 512 bytes on. Its matrix has a row and a
column of ones, which need no multiplication, and its kernel loads four registers at a time. With
128 bytes ISA-L is ahead for 7+3 on the X60 and the X100; on the other two cores both are about
level. Its callers prepare the tables beforehand; jerasure's interface has no place for them.

**x86-64 and AArch64** use the kernels that upstream has, region by region. The table has
instructions per byte for regions of 1 MiB; it compares work, not time. With registers of 128 bits,
as SSE and NEON have them, the RVV kernels need the fewest instructions for whole calls. Longer
registers need fewer still.

<!-- gen:architectures -->
| build | product, w = 8 | product, w = 16 | product, w = 32 | XOR | Reed-Solomon 7+3: encode | decode | Cauchy 7+3: encode |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| x86-64, scalar | 8.00 | 4.94 | 5.19 | 0.44 | 14.13 | 16.39 | 3.19 |
| x86-64, SSSE3 | 1.06 | 1.60 | 3.14 | 0.44 | 2.24 | 2.50 | 3.17 |
| AArch64, scalar | 11.00 | 3.75 | 4.06 | 0.44 | 19.23 | 21.80 | 3.08 |
| AArch64, NEON | 0.75 | 0.78 | 1.74 | 0.44 | 1.66 | 1.84 | 3.08 |
| riscv64, scalar | 12.00 | 5.75 | 6.25 | 0.88 | 21.52 | 24.31 | 5.94 |
| riscv64, RVV, 128 bits | 0.61 | 0.88 | 1.92 | 0.07 | 1.10 | 1.23 | 0.33 |
| riscv64, RVV, 256 bits | 0.30 | 0.44 | 0.96 | 0.04 | 0.55 | 0.67 | 0.17 |
| riscv64, RVV, 512 bits | 0.15 | 0.22 | 0.48 | 0.02 | 0.27 | 0.38 | 0.09 |
<!-- /gen -->

jerasure is the same code on all architectures, so its calls change on x86-64 and AArch64, too.
Compared with upstream's library, encoding regions from 4 KiB on takes 0.91 to 1.01 times as many
instructions there, and decoding them 0.45 to 1.08 times. `jerasure_schedule_decode_lazy` gains
most, because it finds its schedule faster. Smaller calls take up to 1.6 times as many, because more
is prepared before the work begins. Making a schedule for a small code takes up to 2.1 times as
many; a program does that once.

**Time on x86-64.** Without SSSE3, an encoder 7+3 takes 7.0 times as long and executes 6.3 times as
many instructions. For a single product with w = 8, it is 14.8 times the time and 7.5 times the
instructions. This was measured on a shared machine, so the last digits mean nothing. But
it is the same method of look-ups, and here the gain in time is larger than the count suggests.

## 6. How to measure again

```bash
make upstream          # downloads the sources of ISA-L and of the other references
make bench UPDATE=1    # measures and writes results/
make tables            # writes the tables of the documents from results/
```

`make bench` takes hours. It needs QEMU with plugins ([plugins/README.md](../plugins/README.md)),
the cross compilers of `make check`, and the history of this repository for version 1.1. To find
numbers in the text that do not agree with `results/`, run `make check-files`.
[results/README.md](../results/README.md) says for each file which program makes it.

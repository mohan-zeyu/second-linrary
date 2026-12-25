#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""The calls of jerasure with which Ceph's clay plugin encodes a stripe or repairs a chunk.

Transcribed from ErasureCodeClay.cc. A clay code cuts every chunk into sub-chunks. Pairs of them are
coupled by a 2+2 code: two of the four are known, and jerasure_matrix_decode() calculates the other
two, or one of them. Between that a k+m code works on whole planes of sub-chunks. bench/cycles.py
measures these calls, docs/gen_tables.py adds them up. The program prints how many there are.
"""

import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import toolchain

CODES = [(4, 2, 5, 4096), (4, 2, 5, 65536), (8, 4, 11, 4096)]  # k, m, d helpers, bytes of a chunk

# The erased devices of the 2+2 code: 0 and 1 are the coupled sub-chunks, 2 and 3 the uncoupled.
COUPLED, UNCOUPLED, BOTH_OF_ONE, BOTH_OF_OTHER = "0,1", "2,3", "1,3", "0,2"

Calls = collections.Counter[tuple[int, int, str]]  # (k, m, erased devices)


def pair_calls(what: str, digits: list[int], q: int, lost: set[int]) -> Calls:
    """The calls of the 2+2 code in the plane with these digits."""
    count: Calls = collections.Counter()
    for y, digit in enumerate(digits):
        for x in range(q):
            node, partner = y * q + x, y * q + digit
            if x == digit:
                continue
            if what == "repair":
                count[2, 2, UNCOUPLED if node not in lost else BOTH_OF_ONE] += 1
            elif node not in lost:
                if digit < x or partner in lost:
                    count[2, 2, UNCOUPLED] += 1
            elif partner not in lost:
                count[2, 2, BOTH_OF_ONE if digit <= x else BOTH_OF_OTHER] += 1
            elif digit < x:
                count[2, 2, COUPLED] += 1
    return count


def calls(what: str, k: int, m: int, d: int) -> tuple[int, Calls]:
    """Sub-chunks per chunk, and the number of calls; what: "encode" or "repair" (of chunk 0)."""
    q = d - k + 1
    assert (k + m) % q == 0, "shortened codes are not transcribed"
    t = (k + m) // q
    planes = q**t
    # the nodes whose uncoupled sub-chunks the k+m code calculates
    lost = set(range(k, k + m)) if what == "encode" else set(range(q))
    count: Calls = collections.Counter()
    for z in range(planes):
        digits = [z // q ** (t - 1 - i) % q for i in range(t)]
        if what == "repair" and digits[0] != 0:  # chunk 0 is repaired from a part of the planes
            continue
        count[k, m, ",".join(map(str, sorted(lost)))] += 1
        count += pair_calls(what, digits, q, lost)
    return planes, count


def shapes() -> list[tuple[int, int, str, int]]:
    """(k, m, erased devices, bytes) of all these calls."""
    found = []
    for k, m, d, chunk in CODES:
        for what in ("encode", "repair"):
            planes, count = calls(what, k, m, d)
            found += [(*call, chunk // planes) for call in count]
    return list(dict.fromkeys(found))


def main() -> int:
    toolchain.argument_parser(__doc__).parse_args()
    for k, m, d, chunk in CODES:
        for what in ("encode", "repair"):
            planes, count = calls(what, k, m, d)
            size = f"{planes} sub-chunks of {chunk // planes} bytes"
            print(f"{k}+{m}, d = {d}, {what}: {size}, calls {dict(count)}")
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)

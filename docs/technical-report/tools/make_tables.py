#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Write the numbers and the generated tables of the report from the result files.

tables/numbers.tex defines a macro for every measured number that the text uses. The statements of
the text that the numbers have to support are checked on the way: if one does not hold any more, the
program says which one and writes nothing.
"""

import argparse
import re
import sys
import textwrap
from collections.abc import Iterable
from itertools import pairwise
from statistics import median

import results
from results import CORES, KIB, MIB, SEGMENT, Call, Cycles, geometric_mean

TABLES = results.REPORT / "tables"
HEAD = "% Written by tools/make_tables.py from results/. Do not edit.\n"
WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")

# ---- the calls that the text speaks of ----

SEVEN = Call("encode", 7, 3, 8, 4 * KIB)
SEVEN_LONG = Call("encode", 7, 3, 8, MIB)
THREE_LOST = Call("decode", 7, 3, 8, 4 * KIB, "0,1,2")
ONE_LOST = Call("decode", 7, 3, 8, 4 * KIB, "0")
ALL_WANTED = Call("decode", 7, 3, 8, 4 * KIB, "0,8,9")
DATA_WANTED = Call("repair", 7, 3, 8, 4 * KIB, "0,8,9")
RAID = Call("raid6", 8, 2, 8, 4 * KIB)
CAUCHY = Call("schedule", 7, 3, 8, 16 * KIB, "-", 2048)
CAUCHY_LONG = Call("schedule", 7, 3, 8, MIB, "-", 2048)
LAZY = Call("unschedule", 7, 3, 8, 16 * KIB, "0,1", 2048)
LAZY_LONG = Call("unschedule", 7, 3, 8, MIB, "0,1", 2048)
SWIFT = Call("encode", 10, 4, 16, SEGMENT, "-", 0, results.HEADER)
SWIFT_REBUILD = Call("reconstruct", 10, 4, 16, SEGMENT, "2", 0, results.HEADER)
SWIFT_CAUCHY = Call("bits", 10, 4, 4, 104 * KIB, "-", 1024, results.HEADER)
WIDE = Call("encode", 7, 3, 32, 64 * KIB)
XOR = Call("xor", 2, 1, 8, 64 * KIB)
TINY = Call("multiply", 2, 1, 8, 16)
TINY_DECODE = Call("decode", 2, 1, 8, 64, "0")
CODES = [Call("encode", k, m, 8, 4 * KIB) for k, m in ((2, 2), (4, 2), (7, 3), (8, 4), (10, 4))]

# ---- spellings ----


def count(value: float) -> str:
    """A number with separators, or in words from a million on."""
    for size, name in ((10**9, "billion"), (10**6, "million")):
        if value >= size:
            return f"{value / size:.{0 if value >= 10 * size else 1}f}~{name}"
    return f"{value:,.0f}"


def word(value: int) -> str:
    return WORDS[value] if value < len(WORDS) else count(value)


def two_digits(value: float) -> str:
    return f"{value:.2f}"


class Statements:
    """What the text says in words, with the numbers that have to support it."""

    def __init__(self) -> None:
        self.wrong: list[str] = []

    def check(self, statement: str, holds: bool) -> None:
        if not holds:
            self.wrong.append(statement)


class Numbers(dict):
    """The macros of tables/numbers.tex: {name: text}."""

    def span(
        self, name: str, values: Iterable[float], spelling="{:.1f}".format, *, tile=False
    ) -> None:
        """The smallest and the largest of these values, or one number if both read the same.

        <name> is for sentences ("7.8 to 12.9"), <name>Tile for the tiles ("7.8--12.9").
        """
        values = list(values)
        ends = list(dict.fromkeys((spelling(min(values)), spelling(max(values)))))
        self[name] = " to ".join(ends)
        if tile:
            self[name + "Tile"] = "--".join(ends)

    def percent(self, name: str, shares: Iterable[float]) -> None:
        self.span(name, [100 * s for s in shares], "{:.0f}".format)
        self[name] += r"\,\%"

    def text(self) -> str:
        return HEAD + "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in self.items())


# ---- the numbers, chapter by chapter ----


def summary_numbers(n: Numbers, say: Statements, cycles: Cycles) -> None:
    """Title page, results at a glance, conclusion."""
    n["libraryVersion"] = results.library_version()
    n.span("encodeCeph", cycles.ratios(SEVEN), tile=True)
    n.span("decodeCeph", cycles.ratios(THREE_LOST), tile=True)
    n.span("encodeRaid", cycles.ratios(RAID), tile=True)
    n.span("encodeCauchy", cycles.ratios(CAUCHY), tile=True)
    n.span("encodeSwift", cycles.ratios(SWIFT), tile=True)
    n.span("encodeCephOverlap", cycles.ratios(SEVEN, column="cycles_overlapped"))

    typical = results.in_order(results.TYPICAL_CALLS)
    say.check(
        "The typical calls are faster on all four cores.",
        min(r for call in typical for r in cycles.ratios(call)) > 1.05,
    )
    n.span("isalSeven", cycles.ratios(SEVEN, "isa-l"), tile=True)

    traffic = {
        code: [cycles.get(SEVEN_LONG, code, core, "dram_bytes") for core in CORES]
        for code in ("scalar", "1.1", "present", "isa-l")
    }
    n["dramScalar"] = f"{traffic['scalar'][0]:.1f}"
    n["dramPresent"] = f"{traffic['present'][0]:.1f}"
    n["dramByRegion"] = f"{traffic['1.1'][0]:.1f}"
    n.span("dramByRegionOthers", traffic["1.1"][1:])
    n["dramLeast"] = two_digits(1 + 2 * SEVEN.m / SEVEN.k)
    say.check(
        "The traffic of one pass is the least possible, on all four cores and also with ISA-L.",
        all(
            abs(t / (1 + 2 * SEVEN.m / SEVEN.k) - 1) < 0.03
            for code in ("present", "isa-l")
            for t in traffic[code]
        ),
    )


def background_numbers(n: Numbers, say: Statements, cycles: Cycles) -> None:
    """Introduction, background."""
    n["regionScalar"] = f"{results.region_instructions('rv-scalar-gcc'):.0f}"
    n["regionSse"] = two_digits(results.region_instructions("x86-sse"))
    n["regionNeon"] = two_digits(results.region_instructions("a64-neon"))
    moves = ("vload", "vstore", "scalar_memory")
    n.percent(
        "movingShare",
        [
            sum(cycles.get(SEVEN_LONG, "1.1", core, c) for c in moves)
            / cycles.get(SEVEN_LONG, "1.1", core)
            for core in CORES
        ],
    )

    def cost(core: str, mnemonic: str, registers: int = 1) -> float:
        """Cycles per register of an instruction on this many registers."""
        return results.costs(core)[mnemonic][f"e8m{registers}"] / registers

    look_up = "vrgather.vv"
    moving = [cost(c, m) / cost(c, look_up) for c in CORES for m in ("vle8.v", "vse8.v")]
    n.span("moveToLookUp", moving)
    n.span("lookUpTwo", [cost(c, look_up, 2) / cost(c, look_up) for c in CORES])
    n.span("lookUpFour", [cost(c, look_up, 4) / cost(c, look_up) for c in CORES])
    groups = {c: [cost(c, "vle8.v", k) / cost(c, "vle8.v", 2) for k in (4, 8)] for c in CORES}
    n.span("groupLoads", groups.pop("p870"))
    n.span("groupLoadsOthers", [ratio for ratios in groups.values() for ratio in ratios])
    n["segmentTwo"] = (
        f"{max(results.costs(c)['vlseg2e8.v']['e8m1'] / 2 / cost(c, 'vle8.v') for c in CORES):.1f}"
    )
    half = [results.costs(c)[look_up]["e8mf2"] / cost(c, look_up) for c in ("x60", "x100")]
    say.check(
        "A look-up in half a register costs a quarter on the X60 and half on the X100.",
        half == [0.25, 0.5],
    )


def design_numbers(n: Numbers, say: Statements, cycles: Cycles) -> None:
    n["kernelLines"] = count(results.kernel_lines())
    with_schedule = {
        code: [
            (cycles.get(LAZY, code, core) - cycles.get(LAZY_LONG, code, core)) * LAZY.data
            for core in CORES
        ]
        for code in ("1.1", "present")
    }
    cheaper = [a / b for a, b in zip(with_schedule["1.1"], with_schedule["present"], strict=True)]
    n.span("scheduleCheaper", cheaper)
    n.percent(
        "scheduleShare",
        [
            schedule / (cycles.get(LAZY, "present", core) * LAZY.data)
            for schedule, core in zip(with_schedule["present"], CORES, strict=True)
        ],
    )
    say.check("Schedules are made several times faster.", min(cheaper) > 3)

    # the box about one call, on the X60
    turns = SEVEN.bytes // (4 * results.core_model("x60").vlen // 8)
    n["callTurns"] = count(turns)
    n["callCycles"] = count(cycles.get(SEVEN, "present", "x60") * SEVEN.data)
    n["callCyclesScalar"] = count(cycles.get(SEVEN, "scalar", "x60") * SEVEN.data)
    n["callInstructions"] = count(cycles.get(SEVEN, "present", "x60", "instructions") * SEVEN.data)
    n["callInstructionsScalar"] = count(
        cycles.get(SEVEN, "scalar", "x60", "instructions") * SEVEN.data
    )


def verification_numbers(n: Numbers, say: Statements) -> None:
    n["bytesRegions"] = count(results.total("region_kernels.csv", "bytes_compared"))
    n["bytesExhaustive"] = count(results.total("region_kernels_exhaustive.csv", "bytes_compared"))
    n["casesFunctions"] = count(results.total("region_functions.csv", "comparisons"))
    n["casesUpstream"] = count(results.total("jerasure_upstream.csv", "comparisons"))
    n["bytesIsal"] = count(results.total("isal_oracle.csv", "bytes_compared"))
    n["wordsLiberasurecode"] = count(
        results.total("liberasurecode_oracle.csv", "elements_compared")
    )
    n["runsOwn"] = count(results.own_runs())
    n["lossesSwift"] = count(results.swift_losses())
    n["swiftCodes"] = word(results.swift_codes())
    say.check("No check found a difference.", results.failures() == 0)

    n["draftInstructions"] = word(results.draft_instructions())
    for name, architecture in (("Riscv", "riscv64"), ("Sse", "x86-64")):
        wrong, processes = results.wrong_with_threads("1.1", architecture)
        n[f"threads{name}"] = f"{wrong} of {processes}"
        say.check(
            f"With four threads this work is always right ({architecture}).",
            results.wrong_with_threads("present", architecture)[0] == 0,
        )

    noticed = results.mistakes()
    n["mistakesAll"] = count(noticed.total())
    n["mistakesMain"] = count(noticed["jerasure-upstream"] + noticed["region-functions"])
    n["mistakesBuild"] = word(noticed["autotools"] + noticed["Ceph's CMake files"])
    say.check("The checks notice all of them.", not noticed["MISSED"] + noticed["ERROR"])


def performance_numbers(n: Numbers, say: Statements, cycles: Cycles) -> None:
    n["callsAll"] = count(len(cycles.calls))
    n["costSevenXsixty"] = two_digits(cycles.get(SEVEN, "present", "x60"))
    n["speedSeven"] = two_digits(1 / cycles.get(SEVEN, "present", "x60"))
    n["speedSevenScalar"] = two_digits(1 / cycles.get(SEVEN, "scalar", "x60"))
    n.span(
        "costSevenOthers", [cycles.get(SEVEN, "present", c) for c in list(CORES)[1:]], two_digits
    )
    n.span("costRaid", [cycles.get(RAID, "present", core) for core in CORES], two_digits)
    wide, narrow = Call("encode", 10, 4, 16, 4 * KIB), Call("encode", 10, 4, 8, 4 * KIB)
    n.span(
        "sixteenAgainstEight",
        [cycles.get(wide, "present", c) / cycles.get(narrow, "present", c) for c in CORES],
    )
    eight, wider, others = (list(group.values()) for group in results.ENCODERS.values())
    gains = [cycles.ratios(c) for c in eight]
    say.check(
        "The more products an encoder calculates, the more it gains.",
        all(a < b for one, next_one in pairwise(gains) for a, b in zip(one, next_one, strict=True)),
    )
    say.check(
        "Reed-Solomon codes with 8-bit words gain most, from 4+2 on.",
        all(
            min(cycles.ratio(c, core) for c in eight[1:])
            > max(cycles.ratio(c, core) for c in wider + others)
            for core in CORES
        ),
    )
    say.check(
        "RAID-6 is the cheapest code that survives the loss of any two chunks.",
        all(
            cycles.get(RAID, "present", core)
            < min(
                cycles.get(c, "present", core)
                for c in eight + wider + others
                if c.operation not in ("raid6", "local")
            )
            for core in CORES
        ),
    )
    say.check(
        "Restoring several chunks gains about as much as encoding them, a single chunk less.",
        all(
            0.8 * encode < several < 1.1 * encode and one < several
            for encode, several, one in zip(
                *(cycles.ratios(c) for c in (SEVEN, THREE_LOST, ONE_LOST)), strict=True
            )
        ),
    )

    n.span(
        "repairGain",
        [
            cycles.get(ALL_WANTED, "present", c) / cycles.get(DATA_WANTED, "present", c)
            for c in CORES
        ],
    )
    for name, size in (("Large", 8 * KIB), ("Small", 64)):
        calls = [c for c in cycles.of("clay") if c.k == 2 and c.bytes == size]  # pairs of parts
        n.span(f"clay{name}", [r for c in calls for r in cycles.ratios(c)])

    # one pass
    def saved(column: str) -> list[float]:
        return [1 - 1 / r for r in cycles.ratios(SEVEN_LONG, "1.1", column=column)]

    n.percent("loadsSaved", saved("vload"))
    n.percent("storesSaved", saved("vstore"))
    n.span("onePassSeven", cycles.ratios(SEVEN_LONG, "1.1"))
    n.span("onePassRaid", cycles.ratios(RAID, "1.1"))
    n.span("onePassCauchy", cycles.ratios(CAUCHY, "1.1"))
    arithmetic = cycles.ratios(SEVEN_LONG, "1.1", column="varith")
    say.check("One pass leaves the arithmetic as it is.", all(0.8 < r < 1.25 for r in arithmetic))
    parts = ("vload", "vstore", "varith", "scalar_memory", "scalar_other")
    say.check(
        "The arithmetic is the largest part in Reed-Solomon codes, the loads in the Cauchy code.",
        all(
            max(parts, key=lambda p: cycles.get(call, "present", core, p)) == largest
            for call, largest in ((SEVEN_LONG, "varith"), (SWIFT, "varith"), (CAUCHY, "vload"))
            for core in CORES
        ),
    )

    # ISA-L
    n.span("isalCodes", [r for c in CODES for r in cycles.ratios(c, "isa-l")])
    longer = [Call("encode", 7, 3, 8, s) for s in (512, 4 * KIB, 64 * KIB, MIB)]
    say.check(
        "This work is ahead of ISA-L from 512 bytes on, on all four cores.",
        min(r for c in longer for r in cycles.ratios(c, "isa-l")) > 1.05,
    )
    x60, c920v2, x100, p870 = cycles.ratios(Call("encode", 7, 3, 8, 128), "isa-l")
    say.check(
        "ISA-L is ahead for 128 bytes on the X60 and the X100, and level on the others.",
        max(x60, x100) < 0.9 and 0.94 < min(c920v2, p870) < max(c920v2, p870) < 1.06,
    )

    # how far to trust the estimates
    n["handLookUps"], n["handVectors"], hand, model = estimate_by_hand(cycles)
    say.check("The estimate by hand agrees with the plugin's.", abs(hand / model - 1) < 0.02)
    overlapped = {
        c: cycles.ratios(c, column="cycles_overlapped")
        for c in results.in_order(results.TYPICAL_CALLS)
    }
    say.check(
        "With perfect overlap the typical calls are faster on three cores.",
        min(min(r[:3]) for r in overlapped.values()) > 1,
    )
    trust_numbers(n, say, cycles)
    single = (ONE_LOST, SWIFT_REBUILD)
    say.check(
        "With perfect overlap, restoring one chunk gains nothing on the P870; the others do.",
        max(overlapped[c][3] for c in single) < 1.05
        and min(r[3] for c, r in overlapped.items() if c not in single) > 1.05,
    )
    n["nativeClock"] = f"{float(results.native_processor()):.1f}"
    encoder = results.native("encode 7+3, 8 bits")
    n["nativeTime"] = f"{encoder.time:.1f}"
    n["nativeInstructions"] = f"{encoder.instructions:.1f}"
    say.check(
        "On x86-64 the kernels save at least as much time as instructions.",
        all(g.time > 0.97 * g.instructions for g in map(results.native, results.NATIVE)),
    )

    # numbers of instructions
    n["sevenScalar"] = f"{results.encoder_instructions('rv-scalar-gcc'):.1f}"
    lengths = [results.encoder_instructions("rv-rvv-gcc", vlen) for vlen in (128, 256, 512)]
    say.check(
        "Registers of twice the length need half the instructions.",
        all(1.9 < a / b < 2.1 for a, b in pairwise(lengths)),
    )
    clang = [r for c in cycles.calls for r in cycles.ratios(c, "present-clang")]
    n.span("clangRange", clang, two_digits)
    n["clangMean"] = two_digits(geometric_mean(clang))
    others = ("x86", "a64")
    for name, operations in (("otherEncode", results.ENCODING), ("otherDecode", results.DECODING)):
        n.span(name, results.over_upstream(operations, results.LARGE, *others), two_digits)
    small = (*results.ENCODING, *results.DECODING, "parity")
    n["otherSmall"] = f"{max(results.over_upstream(small, results.SMALL, *others)):.1f}"
    schedules = results.over_upstream(("dumb", "smart"), results.SMALL, *others)
    n["otherSchedule"] = f"{max(schedules):.1f}"

    # what is not faster
    n["xorPeight"] = f"{cycles.ratio(XOR, 'p870'):.1f}"
    n.span("thirtyTwoOthers", cycles.ratios(WIDE)[:3])
    n["thirtyTwoPeight"] = two_digits(cycles.ratio(WIDE, "p870"))
    n.span("tinyRegion", cycles.ratios(TINY))
    say.check(
        "The XOR of one region with another is slower on the P870, and only there.",
        cycles.ratio(XOR, "p870") < 1 < min(cycles.ratios(XOR)[:3]),
    )
    for operation, k in (("encode", 7), ("multiply", 2)):
        calls = [c for c in cycles.of(operation) if (c.k, c.w) == (k, 8)]
        calls.sort(key=lambda c: c.bytes)
        say.check(
            f"Products gain more in long regions ({operation}).",
            all(
                a < 1.01 * b
                for short, longer in pairwise(calls)
                for a, b in zip(cycles.ratios(short), cycles.ratios(longer), strict=True)
            ),
        )
    say.check(
        "With three sources or more, XOR is faster on all four cores.",
        min(r for c in cycles.of("local", "unlocal") for r in cycles.ratios(c)) > 1,
    )
    say.check(
        "32-bit words gain nothing on the P870 and something on the others.",
        cycles.ratio(WIDE, "p870") < 1.05 and min(cycles.ratios(WIDE)[:3]) > 1.4,
    )
    say.check(
        "Regions of 16 bytes are slower; decoding 64 bytes is hardly faster.",
        max(cycles.ratios(TINY)) < 1 and all(1 < r < 1.15 for r in cycles.ratios(TINY_DECODE)),
    )
    longer = TINY_DECODE._replace(bytes=KIB)
    n["shortDecodePeight"] = two_digits(cycles.ratio(longer, "p870"))
    slower = {c for c in cycles.whole() if min(cycles.ratios(c)) < 0.995}
    say.check(
        "Of the calls that encode or decode, only 32-bit words and one lost chunk of 2+1 lose.",
        slower == {WIDE, longer},
    )


def trust_numbers(n: Numbers, say: Statements, cycles: Cycles) -> None:
    """How far the estimates can be trusted: main memory, scalar instructions, the mean."""
    # time for the memory moves the ratio of the cycles towards that of the traffic
    longer = cycles.ratios(SEVEN_LONG)
    moved = cycles.ratios(SEVEN_LONG, column="dram_bytes")
    n.span("longCycles", longer)
    n.span("longTraffic", moved)
    say.check(
        "Waiting for memory makes the gain of 7+3 with 1 MiB smaller, on all four cores.",
        all(m < c for m, c in zip(moved, longer, strict=True)),
    )
    n.span("byRegionTraffic", cycles.ratios(SEVEN_LONG, "1.1", column="dram_bytes"))
    say.check(
        "Against region by region one pass saves more traffic than cycles, on all four cores.",
        all(
            m > c
            for m, c in zip(
                cycles.ratios(SEVEN_LONG, "1.1", column="dram_bytes"),
                cycles.ratios(SEVEN_LONG, "1.1"),
                strict=True,
            )
        ),
    )
    say.check(
        "With chunks of 1 MiB the Cauchy code moves equally many bytes with and without kernels.",
        all(0.95 < m < 1.05 for m in cycles.ratios(CAUCHY_LONG, column="dram_bytes")),
    )
    say.check(
        "The typical calls of Ceph do not need main memory.",
        all(
            cycles.get(call, code, core, "dram_bytes") < 0.01
            for call in results.in_order(results.TYPICAL_CALLS)
            if call.bytes <= 16 * KIB
            for code in ("scalar", "present")
            for core in CORES
        ),
    )

    # scalar instructions; the same definitions as in docs/gen_tables.py
    whole = cycles.whole()

    def scalar_part(call: Call, core: str) -> float:
        """The part of the kernels' cycles that scalar instructions take."""
        parts = ("scalar_memory", "scalar_other")
        return sum(cycles.get(call, "present", core, p) for p in parts) / cycles.get(
            call, "present", core
        )

    n.percent("scalarPart", [median(scalar_part(c, core) for c in whole) for core in CORES])
    # the scalar code has no other instructions, so its cycles shrink to 0.8 times
    smaller = [
        geometric_mean(0.8 / (1 - 0.2 * scalar_part(c, core)) for c in whole) for core in CORES
    ]
    n.percent("scalarDiscountLoss", [1 - s for s in smaller])
    for name, sizes in (("scalarLarge", results.LARGE), ("scalarSmall", results.SMALL)):
        most = max(results.over_upstream(results.ENCODING + results.DECODING, sizes, "rv"))
        n[name] = f"{100 * (most - 1):.0f}"

    # all calls that encode or decode
    n["callsWhole"] = count(len(whole))
    for name, column in (("meanGain", "cycles"), ("meanGainOverlap", "cycles_overlapped")):
        n.span(
            name,
            [geometric_mean(cycles.ratio(c, core, column=column) for c in whole) for core in CORES],
        )
    both = {c: cycles.ratios(c) + cycles.ratios(c, column="cycles_overlapped") for c in whole}
    n["callsClear"] = count(sum(min(ratios) > 1.2 for ratios in both.values()))
    n.span(
        "overlapChange",
        [
            cycles.ratio(c, core, column="cycles_overlapped") / cycles.ratio(c, core)
            for c in whole
            for core in CORES
        ],
    )


def integration_numbers(n: Numbers, say: Statements, cycles: Cycles) -> None:
    n["cephVectorObjects"] = word(results.ceph_objects_with_vectors())
    alone = {c: cycles.ratios(c, fast="1.1") for c in (SEVEN, SWIFT, SWIFT_CAUCHY, RAID, CAUCHY)}
    n.span("aloneSeven", alone[SEVEN])
    n.span("aloneSwift", alone[SWIFT])
    n.span("aloneSwiftCauchy", alone[SWIFT_CAUCHY])
    n.span("bothSwiftCauchy", cycles.ratios(SWIFT_CAUCHY))
    say.check(
        "A new gf-complete alone makes codes with look-ups faster on all four cores.",
        min(alone[SEVEN] + alone[SWIFT]) > 1.3,
    )
    say.check(
        "It makes codes without look-ups slower than the scalar code on the P870, and only there.",
        all(max(alone[c][3:]) < 1 < min(alone[c][:3]) for c in (RAID, CAUCHY, SWIFT_CAUCHY)),
    )
    counts = {
        call: [
            results.ubuntu_instructions(call, situation)
            for situation in ("ubuntu-nov", "rvv-nov", "rvv-v256")
        ]
        for call in results.UBUNTU_CALLS
    }
    before, scalar, vectors = counts["PyECLib: encode"]
    n["ubuntuTotal"] = f"{before / vectors:.1f}"
    n["ubuntuFlags"] = two_digits(before / scalar)
    n["ubuntuVectors"] = f"{scalar / vectors:.1f}"
    n.span("swiftTotal", [counts[c][0] / counts[c][2] for c in counts if c.startswith("Swift")])
    say.check(
        "In Ubuntu's packages, every call executes several times fewer instructions.",
        min(c[0] / c[2] for c in counts.values()) > 4,
    )


def development_numbers(n: Numbers, say: Statements, cycles: Cycles) -> None:
    n["firstCount"] = f"{cycles.ratio(SEVEN_LONG, 'x60', fast='1.1', column='instructions'):.0f}"
    executed = cycles.ratios(SWIFT, "present", "1.1", column="instructions")
    n["sameInstructions"] = f"{min(executed):.2f} to {max(executed):.2f}"
    n.span("fewerCycles", cycles.ratios(SWIFT, "1.1"))
    say.check(
        "Swift's encoder takes about as many instructions as in version 1.1 and fewer cycles.",
        0.9 < min(executed) < max(executed) < 1.1 and min(cycles.ratios(SWIFT, "1.1")) > 1.2,
    )

    # calls that are slower than in version 1.1
    more = {
        (c, core): cycles.ratio(c, core, "present", "1.1") - 1
        for c in cycles.calls
        for core in CORES
    }
    short = {(c, core) for c, core in more if c.k == 2 and c.bytes <= 512}
    single = {(c, core) for c, core in more if c not in cycles.whole() and core == "p870"} - short
    say.check(
        "Only short calls for two chunks and, on the P870, single regions became slower.",
        max(more[case] for case in more.keys() - short - single) < 0.02,
    )
    n["slowerShort"] = rf"{100 * max(more[case] for case in short):.0f}\,\%"
    n["slowerSingle"] = rf"{100 * max(more[case] for case in single):.0f}\,\%"


# ---- tables ----


def tabular(columns: str, head: Iterable[str], body: Iterable[Iterable[str]]) -> str:
    lines = [" & ".join(row) + r"\\" for row in body]
    return (
        f"{HEAD}\\begin{{tabular}}{{@{{}}{columns}@{{}}}}\n\\toprule\n{' & '.join(head)}\\\\\n"
        "\\midrule\n" + "\n".join(lines) + "\n\\bottomrule\n\\end{tabular}\n"
    )


def cores_table() -> str:
    """The four cores and what the estimates assume about them."""
    where = {
        "x60": ("SpacemiT X60", "K1 (Banana Pi BPI-F3)", "in order"),
        "c920v2": ("XuanTie C920v2", "Sophgo SG2044", "out of order"),
        "x100": ("SpacemiT X100", "K3", "out of order"),
        "p870": ("SiFive P870", "no board known", "out of order"),
    }

    def size(level: str) -> str:
        kib = int(level.split(":")[0])
        return f"{kib // 1024}\\,MiB" if kib >= 1024 else f"{kib}\\,KiB"

    body = []
    for core, names in where.items():
        model = results.core_model(core)
        integer, memory, _, branch = model.scalar.split(":")
        scalar = f"{integer}, {memory}, {branch}"
        body.append([*names, f"{model.vlen} bits", size(model.l1), size(model.l2), scalar])
    head = ("core", "chip", "execution", "registers", "L1 data", "L2", "scalar costs")
    return tabular("lllllll", head, body)


def kernel_steps(core: str) -> list[tuple[str, str, int, float]]:
    """Instruction, purpose, number and cost for one piece of the 7+3 encoder with 8-bit words.

    A piece is four registers of each region. The first row and the first column of the matrix are
    ones; the sums begin with the first source.
    """
    k, m, registers = SEVEN.k, SEVEN.m, 4
    ones = k + m - 1
    products = k * m - ones
    cost = results.costs(core)
    e8m1 = {name: cost[name]["e8m1"] for name in cost if "e8m1" in cost[name]}
    return [
        (
            "vle8.v, LMUL 4",
            f"read a piece of the {word(k)} data regions",
            k,
            cost["vle8.v"]["e8m4"],
        ),
        ("vle8.v", f"read the tables of {products} products", 2 * products, e8m1["vle8.v"]),
        (
            "vand.vx, vsrl.vi",
            f"separate the digits of {word(k - 1)} pieces",
            2 * (k - 1) * registers,
            (e8m1["vand.vx"] + e8m1["vsrl.vi"]) / 2,
        ),
        ("vrgather.vv", "look up", 2 * products * registers, e8m1["vrgather.vv"]),
        (
            "vxor.vv",
            "add products and plain data to the sums",
            (2 * products + ones - m) * registers,
            e8m1["vxor.vv"],
        ),
        ("vmv1r.v", "begin the sums with the first region", m * registers, e8m1["vmv1r.v"]),
        ("vse8.v", f"write a piece of the {word(m)} coding regions", m * registers, e8m1["vse8.v"]),
    ]


def estimate_by_hand(cycles: Cycles, core: str = "x60") -> tuple[str, str, float, float]:
    """For the text: the share of the look-ups; vector cycles per byte by hand and by the plugin."""
    steps = kernel_steps(core)
    piece = SEVEN.k * 4 * results.core_model(core).vlen // 8
    by_hand = sum(number * cost for _, _, number, cost in steps) / piece
    model = sum(cycles.get(SEVEN_LONG, "present", core, c) for c in ("vload", "vstore", "varith"))
    look_ups = next(n * c for name, _, n, c in steps if name == "vrgather.vv")
    share = look_ups / piece / cycles.get(SEVEN_LONG, "present", core)
    return rf"{100 * share:.0f}\,\%", two_digits(by_hand), by_hand, model


def by_hand_table() -> str:
    """One estimate, instruction by instruction."""
    cycles, core = Cycles(), "x60"
    piece = SEVEN.k * 4 * results.core_model(core).vlen // 8
    steps = kernel_steps(core)
    body = [
        [rf"\code{{{name}}}", purpose, count(number), two_digits(cost), f"{number * cost:.0f}"]
        for name, purpose, number, cost in steps
    ]
    whole = cycles.get(SEVEN_LONG, "present", core)
    vectors = sum(number * cost for _, _, number, cost in steps)
    body += [
        [
            "scalar",
            "addresses, loops, set-up of the call",
            "",
            "",
            f"{whole * piece - vectors:.0f}",
        ],
    ]
    text = tabular("llrrr", ("instruction", "what for", "number", "cycles each", "cycles"), body)
    total = (
        r"\midrule"
        + "\n"
        + rf"\textbf{{sum}} & \multicolumn{{3}}{{l}}{{for {piece} bytes of data: "
        rf"\textbf{{{whole:.2f} cycles per byte}}}} & \textbf{{{whole * piece:,.0f}}}\\" + "\n"
    )
    return text.replace(r"\bottomrule", total + r"\bottomrule")


def calls_table() -> str:
    """Estimated cycles per byte of data of the calls in the figures, scalar code and this work."""
    cycles = Cycles()
    body = []
    for group in (results.ENCODERS, results.DECODERS):
        for heading, calls in group.items():
            title = heading.replace("; lost:", ": decode, lost")
            title = title if "lost" in title else f"{title}: encode"
            if body:
                body.append(
                    [r"\addlinespace[2pt]" + rf"\multicolumn{{9}}{{@{{}}l}}{{\textbf{{{title}}}}}"]
                )
            else:
                body.append([rf"\multicolumn{{9}}{{@{{}}l}}{{\textbf{{{title}}}}}"])
            for name, call in calls.items():
                cells = [
                    f"{cycles.get(call, code, core):.2f}"
                    for core in CORES
                    for code in ("scalar", "present")
                ]
                body.append([r"\quad " + name, *cells])
    head = ["call"] + ["scalar", "vectors"] * len(CORES)
    text = tabular("l" + "rr" * len(CORES), head, body)
    names = " & ".join(rf"\multicolumn{{2}}{{c}}{{{name}}}" for name in CORES.values())
    rules = "".join(rf"\cmidrule(lr){{{2 * i + 2}-{2 * i + 3}}}" for i in range(len(CORES)))
    return text.replace(r"\toprule", "\\toprule\n & " + names + "\\\\\n" + rules, 1)


def functions() -> str:
    """The new functions of gf-complete that work on many regions, as its header declares them."""
    text = results.declarations("gf_multiply_regions", "gf_xor_regions", "gf_raid6_regions")
    lines = []
    for line in text.replace("GFP ", "gf_t *").split("\n"):
        name, parameters = line.split("(", 1)
        parts = [p.replace(" ", "\0") for p in parameters.split(", ")]  # breaks only after a comma
        indent = " " * (len(name) + 1)
        lines += textwrap.wrap(
            name.replace(" ", "\0") + "(" + ", ".join(parts), 108, subsequent_indent=indent
        )
    return "\n".join(lines).replace("\0", " ") + "\n"


# ---- files ----


def generated() -> dict[str, str]:
    """The contents of all files in tables/, or an exit with the statements that are wrong."""
    say, numbers, cycles = Statements(), Numbers(), Cycles()
    summary_numbers(numbers, say, cycles)
    background_numbers(numbers, say, cycles)
    design_numbers(numbers, say, cycles)
    verification_numbers(numbers, say)
    performance_numbers(numbers, say, cycles)
    integration_numbers(numbers, say, cycles)
    development_numbers(numbers, say, cycles)
    if say.wrong:
        raise SystemExit("The results do not support the text:\n  " + "\n  ".join(say.wrong))
    return {
        "numbers.tex": numbers.text(),
        "cores.tex": cores_table(),
        "by_hand.tex": by_hand_table(),
        "calls.tex": calls_table(),
        "functions.txt": functions(),
    }


def report_text() -> str:
    """All LaTeX of the report except the generated files, without comments."""
    files = [results.REPORT / "main.tex", results.REPORT / "style.tex"]
    for directory in ("sections", "diagrams"):
        files += sorted((results.REPORT / directory).glob("*.tex"))
    return "\n".join(re.sub(r"(?<!\\)%.*", "", f.read_text()) for f in files)


def missing_files(text: str) -> list[str]:
    r"""Files that the text names in \file{...} and that are not in the repository.

    A name may contain * for any text. Names of CSV files without a directory are in results/.
    """
    names = [n.replace(r"\_", "_") for n in re.findall(r"\\file\{((?:[^{}\\]|\\_)+)\}", text)]
    missing = []
    for name in dict.fromkeys(names):
        if name.endswith(".csv") and name.removeprefix("results/").count("/") == 0:
            found = results.has_result_file(name.removeprefix("results/"))
        else:
            found = any(results.ROOT.glob(name.rstrip("/")))
        if not found:
            missing.append(name)
    return missing


def check(texts: dict[str, str]) -> list[str]:
    """What is wrong with the files as they are."""
    problems = []
    for name, text in texts.items():
        path = TABLES / name
        if not path.exists() or path.read_text() != text:
            problems.append(f"tables/{name} is out of date: run tools/make_tables.py")
    text = report_text()
    used = set(re.findall(r"\\([A-Za-z]+)", text))
    macros = re.findall(r"\\newcommand\{\\([A-Za-z]+)\}", texts["numbers.tex"])
    problems += [f"no text uses \\{name}" for name in macros if name not in used]
    problems += [f"{name} does not exist" for name in missing_files(text)]
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="write nothing; fail if a file is out of date, if the text does not use a number, "
        "or if it names a file that does not exist",
    )
    args = parser.parse_args()
    texts = generated()
    if args.check:
        problems = check(texts)
        print("\n".join(problems) or "The tables fit the results and the text.")
        return bool(problems)
    TABLES.mkdir(exist_ok=True)
    for name, text in texts.items():
        (TABLES / name).write_text(text)
        print(f"tables/{name}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except results.MissingResult as e:
        sys.exit(f"make_tables.py: {e}")

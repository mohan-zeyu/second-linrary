#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Write tables/numbers.tex, a LaTeX macro for every measured number of the report, and tables/cores.tex.

The text says some things in words that other results could make wrong, such as "on all four cores".
claims() tests them.  With --check nothing is written: the exit status is 1 if a file is out of date,
if a claim is wrong, or if there is a macro that the text does not use.
"""

import argparse
import math
import re
import sys
from collections.abc import Iterable

import data
from data import CORES, ISAL, MIB, SCALAR, SINGLE, THIS, call, cost, gains, load

TABLES = data.REPORT / "tables"
HEAD = "% Made by tools/make_tables.py from the files in results/.  Do not edit.\n"

# ---------------------------------------------------------------- the calls that the text speaks of

SEVEN = call("encode", 7, 3, 8, 4096)
SEVEN_LONG = call("encode", 7, 3, 8, MIB)
THREE_LOST = call("decode", 7, 3, 8, 4096, "0,1,2")
ONE_LOST = call("decode", 7, 3, 8, 4096, "0")
ALL_THREE = call("decode", 7, 3, 8, 4096, "0,8,9")
ONLY_DATA = call("repair", 7, 3, 8, 4096, "0,8,9")
RAID = call("raid6", 8, 2, 8, 4096)
CAUCHY = call("schedule", 7, 3, 8, MIB)
LAZY = call("unschedule", 7, 3, 8, 16384, "0,1")
LAZY_LONG = call("unschedule", 7, 3, 8, MIB, "0,1")
SWIFT = call("encode", 10, 4, 16, 104858)
REBUILD = call("reconstruct", 10, 4, 16, 104858, "2")
WIDE = call("encode", 7, 3, 32, 65536)
XOR = [call("xor", 2, 1, 8, size) for size in (4096, 65536)]
MANY = [SEVEN, call("encode", 7, 3, 8, 65536), SEVEN_LONG]
CODES = [
    call("encode", k, m, 8, 4096) for k, m in ((2, 2), (4, 2), (7, 3), (8, 3), (8, 4), (10, 4))
]


def clay(size: int) -> list[float]:
    """The gains of all calls that Ceph's clay codes make for sub-chunks of this size."""
    shapes = {key[0] for key in data.all_calls() if key[0][0] == "clay" and key[0][4] == str(size)}
    return [gain for shape in shapes for gain in gains(shape)]


# ---------------------------------------------------------------- numbers


class Numbers:
    """Macros and the place that each one comes from.  A span gets a second macro \\...Dash for tiles."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.names: list[str] = []

    def text(self, name: str, text: str, source: str) -> None:
        self.lines.append(f"\\newcommand{{\\{name}}}{{{text}}}  % {source}")
        self.names.append(name)

    def value(self, name: str, value: float, source: str, digits: int = 1) -> None:
        self.text(name, f"{value:.{digits}f}", source)

    def span(
        self, name: str, values: Iterable[float], source: str, digits: int = 1, unit: str = ""
    ) -> None:
        values = list(values)
        low, high = f"{min(values):.{digits}f}", f"{max(values):.{digits}f}"
        self.text(name, (low if low == high else f"{low} to {high}") + unit, source)
        self.lines.append(
            f"\\newcommand{{\\{name}Dash}}{{{low if low == high else f'{low}--{high}'}{unit}}}"
        )

    def percent(self, name: str, values: Iterable[float], source: str) -> None:
        self.span(name, [100 * v for v in values], source, 0, r"\,\%")

    def count(self, name: str, value: int, source: str) -> None:
        for size, word in ((10**9, "billion"), (10**6, "million")):
            if value >= size:
                short = value / size
                self.text(name, f"{short:.{0 if short >= 10 else 1}f} {word}", source)
                return
        self.text(name, f"{value:,}".replace(",", "{,}"), source)

    def heading(self, text: str) -> None:
        self.lines.append(f"% {text}")


def ratio_of_costs(slow: tuple, fast: tuple, column: str = "cycles") -> list[float]:
    """The cost of one call against that of another one, both with this work."""
    return [cost(slow, THIS, core, column) / cost(fast, THIS, core, column) for core in CORES]


def saved(column: str) -> list[float]:
    """The part of a cost of the 7+3 encoder that one pass saves against region by region."""
    return [
        1 - cost(SEVEN_LONG, THIS, core, column) / cost(SEVEN_LONG, SINGLE, core, column)
        for core in CORES
    ]


def schedule_cost(code: str, core: str) -> float:
    """Cycles that a lazy decoder needs to make its schedule: what a short chunk costs in addition."""
    long, short = cost(LAZY_LONG, code, core), cost(LAZY, code, core)
    return (short - long) * int(LAZY[1]) * int(LAZY[4])


def cycles(n: Numbers) -> None:
    n.heading("estimated cycles of whole calls")
    n.span("EncodeCeph", gains(SEVEN), "encode 7+3, 8 bits, 4 KiB: scalar / this work")
    n.span("EncodeCephOverlap", gains(SEVEN, column="cycles_overlapped"), "the same, units overlap")
    n.span("DecodeCeph", gains(THREE_LOST), "decode 7+3, 4 KiB, D0 D1 D2 lost")
    n.span("EncodeRaid", gains(RAID), "RAID-6 8+2, 8 bits, 4 KiB")
    n.span("EncodeCauchy", gains(CAUCHY), "Cauchy schedule 7+3, 1 MiB")
    n.span("EncodeSwift", gains(SWIFT), "encode 10+4, 16 bits, segment of 1 MiB")
    n.value("CostSevenXsixty", cost(SEVEN, THIS, "x60"), "encode 7+3, 4 KiB, X60", 2)
    others = [core for core in CORES if core != "x60"]
    n.span("CostSevenOthers", [cost(SEVEN, THIS, core) for core in others], "the other cores", 2)
    n.span("CostRaid", [cost(RAID, THIS, core) for core in CORES], "RAID-6 8+2, 4 KiB", 2)
    wide, narrow = call("encode", 10, 4, 16, 4096), call("encode", 10, 4, 8, 4096)
    n.span(
        "SixteenAgainstEight", ratio_of_costs(wide, narrow), "encode 10+4, 4 KiB: 16 bits / 8 bits"
    )
    n.span(
        "RepairGain", ratio_of_costs(ALL_THREE, ONLY_DATA), "D0 C1 C2 of 7+3 lost: all / only D0"
    )
    share = [schedule_cost(THIS, core) / (cost(LAZY, THIS, core) * 7 * 16384) for core in CORES]
    n.percent("ScheduleShare", share, "lazy decoder 7+3: 16 KiB against 1 MiB")
    cheaper = [schedule_cost(SINGLE, core) / schedule_cost(THIS, core) for core in CORES]
    n.span("ScheduleCheaper", cheaper, "the same difference: upstream's jerasure / this one")
    n.span("ClayLarge", clay(8192), "calls of clay codes, sub-chunks of 8 KiB")
    n.span("ClaySmall", clay(64), "calls of clay codes, sub-chunks of 64 bytes")
    n.value("XorPeight", gains(XOR[1])[3], "XOR of one region, 64 KiB, P870")
    n.span("ThirtyTwoOthers", gains(WIDE)[:3], "encode 7+3, 32 bits, 64 KiB: X60, C920v2, X100")
    n.value("ThirtyTwoPeight", gains(WIDE)[3], "the same, P870", 2)
    n.span("TinyRegion", gains(call("multiply", 2, 1, 8, 16)), "multiply one region of 16 bytes")

    n.heading("one pass against region by region (version 1.1), and memory traffic")
    parts = ("vload", "vstore", "scalar_memory")
    moving = [
        sum(cost(SEVEN_LONG, SINGLE, c, p) for p in parts) / cost(SEVEN_LONG, SINGLE, c)
        for c in CORES
    ]
    n.percent("MovingShare", moving, "encode 7+3, 1 MiB, region by region: loads and stores")
    n.percent("LoadsSaved", saved("vload"), "the same call: vector loads")
    n.percent("StoresSaved", saved("vstore"), "the same call: vector stores")
    n.span(
        "OnePassSeven", gains(SEVEN_LONG, SINGLE), "encode 7+3, 1 MiB: region by region / one pass"
    )
    n.span("OnePassRaid", gains(RAID, SINGLE), "RAID-6 8+2, 4 KiB")
    n.span("OnePassCauchy", gains(CAUCHY, SINGLE), "Cauchy schedule 7+3, 1 MiB")
    n.value("DramScalar", cost(SEVEN_LONG, SCALAR, "x60", "dram_bytes"), "encode 7+3, 1 MiB, X60")
    n.value(
        "DramSingle", cost(SEVEN_LONG, SINGLE, "x60", "dram_bytes"), "the same, region by region"
    )
    rest = [cost(SEVEN_LONG, SINGLE, core, "dram_bytes") for core in others]
    n.span("DramSingleOthers", rest, "the other cores")
    n.value("DramThis", cost(SEVEN_LONG, THIS, "x60", "dram_bytes"), "one pass, X60")
    n.value(
        "DramLeast", 1 + 2 * 3 / 7, "every byte of data read, every coding byte read and written", 2
    )

    n.heading("Intel ISA-L")
    n.span(
        "IsalSeven", [g for shape in MANY for g in gains(shape, ISAL)], "encode 7+3, 4 KiB to 1 MiB"
    )
    n.span(
        "IsalCodes", [g for shape in CODES for g in gains(shape, ISAL)], "encode 2+2 to 10+4, 4 KiB"
    )

    n.heading("compilers")
    clang = [g for key in {k[0] for k in data.all_calls()} for g in gains(key, data.CLANG)]
    n.span("ClangRange", clang, "all calls: clang 18 / GCC 14", 2)
    mean = math.exp(sum(math.log(g) for g in clang) / len(clang))
    n.value("ClangMean", mean, "geometric mean of these", 2)

    n.heading("versions 1.1 and 2.0")
    count = {code: cost(SEVEN_LONG, code, "x60", "instructions") for code in (SCALAR, SINGLE)}
    n.value("DevInstructions", count[SCALAR] / count[SINGLE], "encode 7+3, 1 MiB, 256 bits", 0)
    more = {
        core: 1 / gains(SWIFT, SINGLE, column="instructions")[list(CORES).index(core)]
        for core in CORES
    }
    n.value("DevMoreShort", more["c920v2"], "encode 10+4, 16 bits: instructions, 128 bits", 2)
    n.value("DevMoreLong", more["x60"], "the same with 256 bits", 2)
    n.span("DevCycles", gains(SWIFT, SINGLE), "the same call: cycles of 1.1 / 2.0")


def costs(n: Numbers) -> None:
    n.heading("published costs of instructions, per register")

    def per_register(core: str, mnemonic: str, group: str, registers: int) -> float:
        return data.instruction_cost(core, mnemonic, group) / registers

    single = {core: per_register(core, "vrgather.vv", "e8m1", 1) for core in CORES}
    load_one = {core: per_register(core, "vle8.v", "e8m1", 1) for core in CORES}
    moves = [
        per_register(core, m, "e8m1", 1) / single[core]
        for core in CORES
        for m in ("vle8.v", "vse8.v")
    ]
    n.span("MoveToLookUp", moves, "vle8.v, vse8.v / vrgather.vv")
    two = [per_register(core, "vrgather.vv", "e8m2", 2) / single[core] for core in CORES]
    n.span("LookUpTwo", two, "vrgather.vv, LMUL 2 / LMUL 1")
    four = [per_register(core, "vrgather.vv", "e8m4", 4) / single[core] for core in CORES]
    n.span("LookUpFour", four, "vrgather.vv, LMUL 4 / LMUL 1")
    segment = [per_register(core, "vlseg2e8.v", "e8m1", 2) / load_one[core] for core in CORES]
    n.value("SegmentTwo", max(segment), "vlseg2e8.v / vle8.v")


def instruction_counts(n: Numbers) -> None:
    n.heading("numbers of instructions")
    for name, build in (("Scalar", "rv-scalar-gcc"), ("Sse", "x86-sse"), ("Neon", "a64-neon")):
        region = {"build": build, "w": 8, "method": "DEFAULT", "xor": 1, "bytes": MIB}
        value = data.instructions("instructions regions other", **region)
        n.value(
            f"InsnRegion{name}",
            value,
            f"multiply one region, 8 bits, {build}",
            0 if value > 10 else 2,
        )
    seven = {"technique": "reed_sol_van", "k": 7, "m": 3, "w": 8, "chunk": MIB, "phase": "enc"}
    value = data.instructions("instructions jerasure", build="rv-scalar-gcc", **seven)
    n.value("InsnSevenScalar", value, "encode 7+3, 1 MiB, scalar")
    n.span(
        "OtherEncode", other_architectures("encode raid6 schedule bits"), "this work / upstream", 2
    )
    decoders = other_architectures("decode unschedule unbits", 4096)
    n.span("OtherDecode", decoders, "decoders, 4 KiB and more", 2)
    n.value("OtherWorst", max(other_architectures()), "all calls, x86-64 and AArch64", 2)


def other_architectures(operations: str = "", least: int = 0) -> list[float]:
    """Instructions of this work against upstream's library on x86-64 and AArch64."""
    rows = load("instructions upstream")
    column = data.this_column(rows)
    chosen = [
        r
        for r in rows
        if (not operations or r["arguments"].split()[0] in operations.split())
        and int(r["arguments"].split()[4]) >= least
    ]
    return [float(r[column]) / float(r["upstream"]) for r in chosen]


def checks(n: Numbers) -> None:
    n.heading("volume of the checks")

    def total(file: str, column: str) -> int:
        return sum(int(r[column]) for r in load(file))

    n.count("RegionBytes", total("region kernels", "bytes_compared"), "region_kernels.csv")
    n.count(
        "ExhaustiveBytes",
        total("region kernels exhaustive", "bytes_compared"),
        "its exhaustive form",
    )
    n.count("FunctionCases", total("region functions", "comparisons"), "region_functions.csv")
    n.count("UpstreamCases", total("upstream comparison", "comparisons"), "jerasure_upstream.csv")
    n.count("IsalBytes", total("isal oracle", "bytes_compared"), "isal_oracle.csv")
    n.count(
        "LecWords", total("liberasurecode oracle", "elements_compared"), "liberasurecode_oracle.csv"
    )
    examples = [r for r in load("examples") if r["identical_to_scalar"] != "reference"]
    own = len(load("gf_unit")) + len(examples) + len(load("encoder decoder"))
    n.count("OwnRuns", own, "gf_unit.csv, jerasure_examples.csv, encoder_decoder.csv")
    patterns = sum(
        total(f, "patterns") for f in ("swift interoperability", "swift cross builds", "ubuntu")
    )
    n.count("SwiftPatterns", patterns, "swift_*.csv, ubuntu_liberasurecode.csv")
    draft = [
        re.search(r"(\d+) vector instructions executed", r["detail"]) for r in load("robustness")
    ]
    n.text("DraftInstructions", {m[1] for m in draft if m}.pop(), "robustness.csv, V 0.7.1")
    for name, build, check in (
        ("RaceRiscv", "rvv", "vlen=256"),
        ("RaceSse", "SSE native", "4 threads"),
    ):
        failing, processes = races(SINGLE, build, check)
        n.text(name, f"{failing} of {processes}", "threads.csv, upstream's jerasure")
    silent, main, everything = mistakes()
    n.count("MistakesAll", everything, "mistakes.csv")
    n.count("MistakesSilent", silent, "without an effect")
    n.count("MistakesReal", everything - silent, "with an effect")
    n.count("MistakesMain", main, "found by the two main tests")
    vector_objects = next(
        r["detail"]
        for r in load("ceph build")
        if r["config"] == "unpatched" and "containing V instructions" in r["check"]
    )
    n.text("CephVectorObjects", vector_objects.split(":")[0], "ceph_build.csv, unpatched")


def races(code: str, build: str, check: str) -> tuple[int, int]:
    """Processes with a wrong result, and all processes, of the test with four threads."""
    rows = [
        r
        for r in load("threads")
        if r["code"] == data.code_name(code)
        and build in r["build"]
        and check in r["check"]
        and r["check"].startswith("4 threads")
    ]
    if len(rows) != 1:
        sys.exit(f"threads.csv has {len(rows)} rows for {code}, {build}, {check}, expected 1")
    return int(rows[0]["failing"]), int(rows[0]["processes"])


def mistakes() -> tuple[int, int, int]:
    """Planted mistakes: without an effect, found by the two main tests, all."""
    found = [r["found by"] for r in load("mistakes")]
    silent = sum(f.startswith("changes nothing") for f in found)
    main = sum(re.fullmatch(r"[\w-]+", f) is not None for f in found)
    return silent, main, len(found)


def surroundings(n: Numbers) -> None:
    n.heading("Ubuntu's packages, x86-64, size of the kernels")
    whole = {r["situation"]: float(r["enc_vand_10_4_insns_per_byte"]) for r in load("ubuntu")}
    n.value("UbuntuTotal", whole["ubuntu-nov"] / whole["rvv-v256"], "encode() of PyECLib, 256 bits")
    n.value("UbuntuFlags", whole["ubuntu-nov"] / whole["rvv-nov"], "-O1 against -O3, no V", 2)
    n.value("UbuntuVector", whole["rvv-nov"] / whole["rvv-v256"], "no V against 256 bits")
    row = next(r for r in load("native x86") if "multiply-xor w=8" in r["bench"])
    n.value(
        "XeonTime", float(row["x86_sse_MBps"]) / float(row["x86_scalar_MBps"]), "native_x86.csv"
    )
    region = {"w": 8, "method": "DEFAULT", "xor": 1, "bytes": MIB}
    counts = [
        data.instructions("instructions regions other", build=b, **region)
        for b in ("x86-scalar", "x86-sse")
    ]
    n.value("XeonInstructions", counts[0] / counts[1], "the same in instructions")
    clock = re.search(r"([\d.]+)GHz", row["host"])[1]
    n.text("XeonName", f"an Intel Xeon with {float(clock):.1f}\\,GHz", "native_x86.csv")
    kernels = [*(data.REPO / "gf-complete" / "src" / "rvv").glob("*.[ch]")]
    lines = sum(len(f.read_text().splitlines()) for f in kernels)
    n.count("KernelLines", lines, "gf-complete/src/rvv/")


# ---------------------------------------------------------------- statements in words


def claims() -> list[str]:
    """The statements of the text that the present results contradict."""
    wrong = []

    def claim(holds: bool, statement: str) -> None:
        if not holds:
            wrong.append(statement)

    three = slice(0, 3)  # X60, C920v2, X100
    overlapped = {
        s: gains(s, column="cycles_overlapped")
        for s in (SEVEN, THREE_LOST, ONE_LOST, RAID, CAUCHY, SWIFT, REBUILD)
    }
    claim(
        all(g > 1 for s in overlapped for g in gains(s)),
        "headline: every call is faster on every core",
    )
    claim(
        all(g > 1 for s in overlapped for g in overlapped[s][three]),
        "trust: also with overlap on three cores",
    )
    claim(
        max(overlapped[ONE_LOST][3], overlapped[REBUILD][3]) < 1.05,
        "trust: restoring one chunk gains nothing on the P870 if units overlap",
    )
    claim(
        min(overlapped[s][3] for s in (SEVEN, THREE_LOST, RAID, CAUCHY, SWIFT)) > 1,
        "trust: the other calls do",
    )
    claim(
        max(gains(s)[3] for s in XOR) < 1 < min(min(gains(s)[three]) for s in XOR),
        "not faster: the XOR of one region, on the P870 only",
    )
    claim(
        min(g for key in ("local", "unlocal") for s in data.calls_of(key) for g in gains(s)) > 1,
        "not faster: three sources are ahead on all cores",
    )
    claim(
        gains(WIDE)[3] < 1.05 and min(gains(WIDE)[three]) > 1.4,
        "not faster: 32-bit words gain nothing on the P870",
    )
    claim(max(gains(call("multiply", 2, 1, 8, 16))) < 1, "not faster: regions of 16 bytes")
    claim(
        all(0.95 < g < 1.1 for g in gains(call("decode", 2, 1, 8, 64, "0"))),
        "not faster: 64 bytes, two data chunks, as fast",
    )
    eight = [gains(call("encode", k, m, 8, 4096)) for k, m in ((2, 2), (4, 2), (7, 3), (10, 4))]
    claim(
        all(a[i] < b[i] for a, b in zip(eight, eight[1:], strict=False) for i in range(4)),
        "encoding: more products, more gain",
    )
    isal = {
        size: gains(call("encode", 7, 3, 8, size), ISAL) for size in (128, 512, 4096, 65536, MIB)
    }
    claim(
        min(g for size, v in isal.items() if size >= 512 for g in v) > 1,
        "ISA-L: ahead from 512 bytes on, all cores",
    )
    x60, c920v2, x100, p870 = isal[128]
    claim(
        max(x60, x100) < 0.95 and min(c920v2, p870) > 0.9,
        "ISA-L is ahead for 128 bytes on the X60 and the X100",
    )
    traffic = [
        cost(SEVEN_LONG, code, core, "dram_bytes") for code in (THIS, ISAL) for core in CORES
    ]
    claim(max(traffic) - min(traffic) < 0.1, "ISA-L and this work: the same traffic, on all cores")
    claim(
        all(cost(CAUCHY, THIS, c, "vload") > cost(CAUCHY, THIS, c, "varith") for c in CORES),
        "where the cycles go: loads dominate in Cauchy codes",
    )
    claim(
        all(cost(SEVEN_LONG, THIS, c, "varith") > 0.4 * cost(SEVEN_LONG, THIS, c) for c in CORES),
        "where the cycles go: look-ups dominate in Reed-Solomon codes",
    )
    claim(
        all(
            abs(cost(SEVEN_LONG, THIS, c, "varith") / cost(SEVEN_LONG, SINGLE, c, "varith") - 1)
            < 0.2
            for c in CORES
        ),
        "one pass: the arithmetic stays",
    )
    half = {
        core: data.instruction_cost(core, "vrgather.vv", "e8mf2")
        / data.instruction_cost(core, "vrgather.vv", "e8m1")
        for core in CORES
    }
    claim(
        half["x60"] == 0.25 and half["x100"] == 0.5,
        "choices: a look-up in half a register costs a quarter on the X60 and half on the X100",
    )
    claim(min(gains(SWIFT, SINGLE)) > 1, "development: version 2.0 needs fewer cycles on all cores")
    claim(
        races(THIS, "rvv", "vlen=256")[0] == races(THIS, "SSE native", "4 threads")[0] == 0,
        "threads: this work does not fail",
    )
    silent, main_tests, everything = mistakes()
    claim(
        everything - silent - main_tests == 2,
        "mistakes: one for the sanitizer, one for the choice of the kernels",
    )
    differences = [
        r["mismatches"]
        for f in (
            "region kernels",
            "region kernels exhaustive",
            "isal oracle",
            "liberasurecode oracle",
        )
        for r in load(f)
    ]
    differences += [
        r["failed"] for f in ("region functions", "upstream comparison") for r in load(f)
    ]
    differences += [
        r[c]
        for f in ("swift interoperability", "swift cross builds", "ubuntu")
        for r in load(f)
        for c in ("decode_bad", "recon_bad")
    ]
    claim(set(differences) == {"0"}, "verification: no difference anywhere")
    claim({r["result"] for r in load("robustness")} == {"pass"}, "robustness: every check passes")
    claim(
        {r["same_as_ubuntu"] for r in load("ubuntu")} == {"yes"},
        "Swift: all fragments are identical to Ubuntu's",
    )
    xeon = {
        r["bench"]: float(r["x86_sse_MBps"]) / float(r["x86_scalar_MBps"])
        for r in load("native x86")
    }
    claim(
        next(v for k, v in xeon.items() if "multiply-xor w=8" in k) > 10,
        "x86-64: time saves more than instructions",
    )
    return wrong


# ---------------------------------------------------------------- the table of cores


def cores() -> str:
    processors = {
        "x60": "SpacemiT K1",
        "c920v2": "Sophgo SG2044",
        "x100": "SpacemiT K3",
        "p870": "--",
    }
    makers = {
        "x60": "SpacemiT X60",
        "c920v2": "T-Head C920v2",
        "x100": "SpacemiT X100",
        "p870": "SiFive P870",
    }
    rows = []
    for core in CORES:
        c = data.assumed_core(core)
        integer, memory, _, branch = c["scalar"].split(":")
        size = {
            level: f"{int(c[level]) // 1024}\\,MiB"
            if int(c[level]) >= 1024
            else f"{c[level]}\\,KiB"
            for level in ("l1", "l2")
        }
        order = "in order" if core == "x60" else "out of order"
        rows.append(
            " & ".join(
                [
                    makers[core],
                    processors[core],
                    f"{c['vlen']} bits",
                    order,
                    size["l1"],
                    size["l2"],
                    f"{integer}, {memory}, {branch}",
                ]
            )
            + r"\\"
        )
    head = r"core & processor & registers & execution & L1 data & L2 & scalar costs\\\midrule"
    return "\n".join(
        [
            r"\begin{tabular}{@{}lllllll@{}}",
            r"\toprule",
            head,
            *rows,
            r"\bottomrule",
            r"\end{tabular}",
            "",
        ]
    )


# ---------------------------------------------------------------- main


def unused(numbers: Numbers) -> list[str]:
    text = "".join(
        f.read_text()
        for f in [*data.REPORT.glob("sections/*.tex"), *data.REPORT.glob("diagrams/*.tex")]
    )
    used = set(re.findall(r"\\([A-Za-z]+)", text))
    return [name for name in numbers.names if not {name, name + "Dash"} & used]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--check", action="store_true", help="write nothing, report what is out of date"
    )
    check = parser.parse_args().check
    numbers = Numbers()
    for part in (cycles, costs, instruction_counts, checks, surroundings):
        part(numbers)
    files = {"numbers.tex": "\n".join(numbers.lines) + "\n", "cores.tex": cores()}
    problems = [f"no longer true: {statement}" for statement in claims()]
    problems += [f"tables/numbers.tex: no text uses \\{name}" for name in unused(numbers)]
    for name, content in files.items():
        path = TABLES / name
        if not check:
            path.write_text(HEAD + content)
        elif not path.exists() or path.read_text() != HEAD + content:
            problems.append(f"tables/{name} is out of date: run tools/make_tables.py")
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        sys.exit(1)
    print(f"{len(numbers.names)} numbers, {'up to date' if check else 'written to tables/'}")


if __name__ == "__main__":
    main()

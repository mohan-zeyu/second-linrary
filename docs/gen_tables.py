#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Write the tables of the documents from results/, and check the numbers in their text.

A table stands between <!-- gen:NAME --> and <!-- /gen -->; TABLES says which function makes it.
A number in running text is a claim: CLAIMS calculates the words around it from results/, and the
document has to contain them. After new measurements the tables follow by themselves; the claims
that are wrong are listed and have to be corrected by hand.
"""

import argparse
import csv
import functools
import math
import re
import statistics
import sys
from collections.abc import Callable, Container, Iterable, Iterator, Sequence
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "plugins"))
import rvvcost  # noqa: E402

KIB, MIB = 1 << 10, 1 << 20

# ---- results/ --------------------------------------------------------------------------------

CORES = {"x60": "X60", "c920v2": "C920v2", "x100": "X100", "p870": "P870"}
SMALL, LARGE = range(4 * KIB), range(4 * KIB, 1 << 31)  # bytes of a region
ENCODING, DECODING = ("encode", "raid6", "schedule", "bits"), ("decode", "unschedule", "unbits")

# The versions of the code in cycles.csv
SCALAR, PRESENT, CLANG, ISAL, RELEASE_1_1 = "scalar", "present", "present-clang", "isa-l", "1.1"


class BadResults(Exception):
    """A file in results/ does not have what the documents need."""


@functools.cache
def rows(name: str) -> list[dict[str, str]]:
    """The rows of a file in results/, at least one."""
    path = REPO / "results" / name
    if not path.exists():
        raise BadResults(f"results/{name} is missing")
    with path.open(newline="") as f:
        found = list(csv.DictReader(f))
    if not found:
        raise BadResults(f"results/{name} has no rows")
    return found


class Call(NamedTuple):
    """A call of jerasure as bench/ec_shapes.c makes it; every region has so many bytes."""

    operation: str
    k: int
    m: int
    w: int
    bytes: int
    devices: str = "-"  # the lost ones
    packet: int = 0
    offset: int = 0


@functools.cache
def cycles() -> dict[tuple[Call, str, str], dict[str, str]]:
    """The rows of cycles.csv by call, version of the code and core."""
    result = {}
    for r in rows("cycles.csv"):
        numbers = [int(r[c]) for c in ("k", "m", "w", "bytes")]
        call = Call(r["operation"], *numbers, r["devices"], int(r["packet"]), int(r["offset"]))
        result[call, r["code"], r["core"]] = r
    return result


def calls(*operations: str, wanted: Callable[[Call], bool] = lambda call: True) -> list[Call]:
    """The measured calls of these operations that fulfil a condition, at least one."""
    every = dict.fromkeys(call for call, _, _ in cycles())
    found = [call for call in every if call.operation in operations and wanted(call)]
    if not found:
        raise BadResults(f"results/cycles.csv lacks calls of {' and '.join(operations)}")
    return found


def cost(call: Call, core: str, code: str = PRESENT, column: str = "cycles") -> float:
    """Estimated cycles per byte of data, or another column of cycles.csv per byte of data."""
    if (call, code, core) not in cycles():
        raise BadResults(f"results/cycles.csv lacks {call} for {code!r} on {core}")
    return float(cycles()[call, code, core][column]) / (call.k * call.bytes)


def faster(call: Call, core: str, than: str = SCALAR, column: str = "cycles") -> float:
    """How many times as fast as another version of the code."""
    return cost(call, core, than, column) / cost(call, core, PRESENT, column)


def gains(some: Iterable[Call], than: str = SCALAR) -> list[float]:
    """The same for several calls on all cores."""
    return [faster(call, core, than) for call in some for core in CORES]


def instructions(name: str, **wanted: object) -> float:
    """Instructions per byte in the only row of the file that has these properties."""
    found = [r for r in rows(name) if all(r[k] == str(v) for k, v in wanted.items())]
    if len(found) != 1:
        raise BadResults(f"results/{name} has {len(found)} rows with {wanted}")
    return float(found[0].get("insns_per_byte") or found[0]["insns_per_data_byte"])


def of_region(w: int, method: str, **build: object) -> float:
    """Instructions per byte for one region of 1 MiB, multiplied and added."""
    return instructions("instructions_regions_other_isa.csv", xor=1, w=w, method=method, **build)


def of_code(technique: str, phase: str, **build: object) -> float:
    """Instructions per byte of data for a whole call with a code 7+3 and regions of 1 MiB."""
    file = "instructions_jerasure_other_isa.csv"
    return instructions(file, k=7, m=3, technique=technique, phase=phase, **build)


def over_upstream(operations: Container[str], sizes: range, *architectures: str) -> list[float]:
    """Instructions of this library over upstream's, for calls that do not use the RVV kernels.

    The architectures are "x86", "a64" and "rv", which is RISC-V without vectors.
    """
    found = []
    for r in rows("instructions_upstream.csv"):
        operation, _, _, _, size, *_ = r["arguments"].split()
        if r["isa"] in architectures and operation in operations and int(size) in sizes:
            found.append(int(r["present"]) / int(r["upstream"]))
    return found


def published_cost(core: str, instruction: str, column: str) -> float:
    """The cost of an instruction with full vectors in plugins/costs/."""
    lines = (REPO / "plugins/costs" / f"{core}.tsv").read_text().splitlines()
    header, *body = [line.split("\t") for line in lines if not line.startswith("#")]
    row = next(r for r in body if r[0] == instruction)
    return float(row[header.index(column)].split("/")[0])


# ---- words -----------------------------------------------------------------------------------


def table(header: Sequence[str], body: Iterable[Sequence[object]], text_columns: int = 1) -> str:
    numbers = len(header) - text_columns
    lines = [header, [":---"] * text_columns + ["---:"] * numbers, *body]
    return "\n".join("| " + " | ".join(map(str, line)) + " |" for line in lines)


def size(n: int) -> str:
    if n % MIB == 0:
        return f"{n // MIB} MiB"
    return f"{n // KIB} KiB" if n % KIB == 0 else f"{n:,} bytes"


def lost(call: Call) -> str:
    """The lost devices: D0, D1 ... with data, C0, C1 ... with coding."""
    ids = [int(d) for d in call.devices.split(",")]
    return ", ".join(f"D{d}" if d < call.k else f"C{d - call.k}" for d in ids)


def span(values: Iterable[float], digits: int = 1) -> str:
    """The smallest and the largest value: "2.4 to 7.1"."""
    values = list(values)
    return f"{min(values):.{digits}f} to {max(values):.{digits}f}"


def percent(shares: Iterable[float]) -> str:
    return f"{span((100 * share for share in shares), 0)} %"


def mean(ratios: Iterable[float]) -> float:
    """The geometric mean."""
    logarithms = [math.log(r) for r in ratios]
    return math.exp(sum(logarithms) / len(logarithms))


def ratios(call: Call, than: str = SCALAR) -> list[str]:
    """For each core: how many times as fast."""
    return [f"{faster(call, core, than):.1f}" for core in CORES]


def ratios_and_costs(call: Call, than: str = SCALAR) -> list[str]:
    """For each core: how many times as fast, and in brackets the cycles per byte of data."""
    return [f"{faster(call, core, than):.1f} ({cost(call, core):.2f})" for core in CORES]


# ---- tables: speed ---------------------------------------------------------------------------

CEPH_ENCODE = Call("encode", 7, 3, 8, 4 * KIB)
CAUCHY_ENCODE = Call("schedule", 7, 3, 8, MIB, packet=2048)
CAUCHY_DECODE = CAUCHY_ENCODE._replace(operation="unschedule", devices="0,1")

SWIFT_REGION = 104858  # bytes: a segment of 1 MiB in ten parts, whole words of 16 bits
SWIFT_ENCODE = Call("encode", 10, 4, 16, SWIFT_REGION, offset=80)
SWIFT_DECODE = SWIFT_ENCODE._replace(operation="decode", devices="0,1")
SWIFT_REBUILD = SWIFT_ENCODE._replace(operation="reconstruct", devices="2")
SWIFT_BITS_ENCODE = Call("bits", 10, 4, 4, 104 * KIB, packet=1024, offset=80)
SWIFT_BITS_DECODE = SWIFT_BITS_ENCODE._replace(operation="unbits", devices="0,1")


def speed() -> str:
    """README.md: six typical operations."""
    operations = {
        "Ceph, `reed_sol_van` 7+3, chunks of 4 KiB: encode": CEPH_ENCODE,
        "the same: decode, three data chunks lost": Call("decode", 7, 3, 8, 4 * KIB, "0,1,2"),
        "the same: decode, one data chunk lost": Call("decode", 7, 3, 8, 4 * KIB, "0"),
        "Ceph, `reed_sol_r6_op` 4+2, chunks of 4 KiB: encode": Call("raid6", 4, 2, 8, 4 * KIB),
        "Ceph, `cauchy_good` 7+3, chunks of 16 KiB: encode": CAUCHY_ENCODE._replace(bytes=16 * KIB),
        "Swift, `jerasure_rs_vand` 10+4, segments of 1 MiB: encode": SWIFT_ENCODE,
    }
    body = [[label, *ratios(call)] for label, call in operations.items()]
    return table(["operation", *CORES.values()], body)


def cores() -> str:
    """The processors of the estimates, as the cost model describes them."""
    order = {"x60": "in order"}
    body = []
    for name, core in rvvcost.CORES.items():
        caches = [c.split(":") for c in (core.l1, core.l2)]
        caches = [f"{size(int(kib) * KIB)}, {ways} ways" for kib, ways in caches]
        integer, memory, _, branch = core.scalar.split(":")
        execution = order.get(name, "out of order")
        scalar = f"{integer}, {memory}, {branch}"
        body.append([core.name, execution, f"{core.vlen} bits", *caches, scalar])
    scalar = "scalar integer, memory, branch: cycles"
    header = ["core", "execution", "vector register", "L1 data cache", "L2 cache", scalar]
    return table(header, body, 2)


def encoding() -> str:
    reed_solomon = [(4, 2, 8, 4096), (7, 3, 8, 128), (7, 3, 8, 512), (7, 3, 8, 4096)]
    reed_solomon += [(7, 3, 8, MIB), (10, 4, 8, 4096), (4, 2, 16, 4096), (10, 4, 16, 4096)]
    reed_solomon += [(7, 3, 32, 4096)]
    some = [("Reed-Solomon", Call("encode", *shape)) for shape in reed_solomon]
    some += [("RAID-6", Call("raid6", k, 2, 8, 4 * KIB)) for k in (4, 8)]
    some += [("Cauchy, schedule", CAUCHY_ENCODE._replace(bytes=n)) for n in (16 * KIB, MIB)]
    some += [("Cauchy, bit matrix", SWIFT_BITS_ENCODE)]
    body = [[code, f"{c.k}+{c.m}", c.w, size(c.bytes), *ratios_and_costs(c)] for code, c in some]
    return table(["code", "k+m", "w", "region", *CORES.values()], body, 4)


def decoding() -> str:
    reed_solomon = [(7, 3, 8, 4096, d) for d in ("0", "0,1", "0,1,2", "0,8", "7,8")]
    reed_solomon += [(10, 4, 8, 4096, "0,1,2,3"), (20, 4, 8, 1400, "3,7")]
    some = [("Reed-Solomon", Call("decode", *shape)) for shape in reed_solomon]
    some += [("Reed-Solomon, only D0 wanted", Call("repair", 7, 3, 8, 4 * KIB, "0,8,9"))]
    some += [("Reed-Solomon", SWIFT_DECODE)]
    some += [("Cauchy, schedule", CAUCHY_DECODE._replace(bytes=n)) for n in (16 * KIB, MIB)]
    some += [("Cauchy, bit matrix", SWIFT_BITS_DECODE)]
    body = [
        [code, f"{c.k}+{c.m}", c.w, size(c.bytes), lost(c), *ratios_and_costs(c)]
        for code, c in some
    ]
    return table(["code", "k+m", "w", "region", "lost", *CORES.values()], body, 5)


def small_gains() -> str:
    """Calls that vectors make hardly faster, or slower, on one core at least."""
    some = [
        ("XOR of one region", Call("xor", 2, 1, 8, 4 * KIB)),
        ("multiply and add one region, w = 8", Call("multiply", 2, 1, 8, 16)),
        ("multiply and add one region, w = 32", Call("multiply", 2, 1, 32, 64 * KIB)),
        ("encode 7+3, w = 32", Call("encode", 7, 3, 32, 64 * KIB)),
        ("encode four parities of three devices each", Call("local", 12, 4, 8, 4 * KIB)),
        ("encode 2+1, w = 8", Call("encode", 2, 1, 8, 128)),
        ("decode 2+1, w = 8, one data device lost", Call("decode", 2, 1, 8, 64, "0")),
        ("the same", Call("decode", 2, 1, 8, KIB, "0")),
    ]
    body = [[label, size(call.bytes), *ratios(call)] for label, call in some]
    return table(["call", "region", *CORES.values()], body, 2)


def isa_l() -> str:
    shapes = [(2, 1, 128), (7, 3, 128), (7, 3, 512), (4, 2, 4096), (7, 3, 4096), (10, 4, 4096)]
    shapes += [(7, 3, MIB)]
    body = [
        [f"{k}+{m}", size(n), *ratios_and_costs(Call("encode", k, m, 8, n), ISAL)]
        for k, m, n in shapes
    ]
    return table(["k+m", "region", *CORES.values()], body, 2)


def architectures() -> str:
    """Instructions per byte of the same sources on three architectures."""
    builds: dict[str, dict[str, object]] = {
        "x86-64, scalar": {"build": "x86-scalar"},
        "x86-64, SSSE3": {"build": "x86-sse"},
        "AArch64, scalar": {"build": "a64-scalar"},
        "AArch64, NEON": {"build": "a64-neon"},
        "riscv64, scalar": {"build": "rv-scalar-gcc"},
    }
    for bits in (128, 256, 512):
        builds[f"riscv64, RVV, {bits} bits"] = {"build": "rv-rvv-gcc", "vlen": bits}
    columns = {
        "product, w = 8": functools.partial(of_region, 8, "DEFAULT"),
        "product, w = 16": functools.partial(of_region, 16, "DEFAULT"),
        "product, w = 32": functools.partial(of_region, 32, "DEFAULT"),
        "XOR": functools.partial(of_region, 8, "XOR"),
        "Reed-Solomon 7+3: encode": functools.partial(of_code, "reed_sol_van", "enc"),
        "decode": functools.partial(of_code, "reed_sol_van", "dec"),
        "Cauchy 7+3: encode": functools.partial(of_code, "cauchy_good", "enc"),
    }
    body = [
        [label, *(f"{number(**build):.2f}" for number in columns.values())]
        for label, build in builds.items()
    ]
    return table(["build", *columns], body)


SWIFT_CALLS = {
    "`jerasure_rs_vand`: write a segment": SWIFT_ENCODE,
    "`jerasure_rs_vand`: read with two data fragments lost": SWIFT_DECODE,
    "`jerasure_rs_vand`: rebuild one fragment": SWIFT_REBUILD,
    "`jerasure_rs_cauchy`: write a segment": SWIFT_BITS_ENCODE,
    "`jerasure_rs_cauchy`: read with two data fragments lost": SWIFT_BITS_DECODE,
}


def swift_speed() -> str:
    """What jerasure does for the two backends of Swift."""
    body = [[label, *ratios_and_costs(call)] for label, call in SWIFT_CALLS.items()]
    return table(["policy 10+4, segments of 1 MiB", *CORES.values()], body)


def swift_ubuntu() -> str:
    """Whole calls from Python with Ubuntu's packages, in instructions per byte."""
    libraries = {
        "ubuntu-v256": "Ubuntu's",
        "rvv-nov": "this one, processor without vectors",
        "rvv-v128": "this one, 128 bits",
        "rvv-v256": "this one, 256 bits",
        "rvv-v512": "this one, 512 bits",
    }
    pyeclib = {r["situation"]: r for r in rows("ubuntu_liberasurecode.csv")}
    swift_itself = {r["situation"]: r for r in rows("ubuntu_swift_layer.csv")}
    body = []
    for name, label in libraries.items():
        numbers = [pyeclib[name][f"{op}_vand_10_4_insns_per_byte"] for op in ("enc", "dec")]
        numbers += [pyeclib[name]["enc_cauchy_10_4_insns_per_byte"]]
        numbers += [swift_itself[name][f"{op}_vand_10_4_insns_per_byte"] for op in ("put", "get")]
        body.append([label, *(f"{float(n):.1f}" for n in numbers)])
    header = ["`libgf_complete.so.1`", "PyECLib `jerasure_rs_vand`: encode", "decode"]
    header += ["`jerasure_rs_cauchy`: encode", "Swift `jerasure_rs_vand`: write", "read"]
    return table(header, body)


def is_large(call: Call) -> bool:
    """Reed-Solomon codes as Ceph uses them: w = 8 and regions from 4 KiB on."""
    return call.w == 8 and call.bytes >= 4 * KIB


def loses_several(call: Call) -> bool:
    return is_large(call) and "," in call.devices


def releases() -> str:
    """CHANGELOG.md: version 1.1 against this one, geometric means over groups of calls."""
    groups = {
        "Reed-Solomon, w = 8, regions from 4 KiB on: encode": calls("encode", wanted=is_large),
        "the same: decode, several devices lost": calls("decode", wanted=loses_several),
        "RAID-6: encode": calls("raid6"),
        "Cauchy codes: encode, decode": calls("schedule", "bits", "unschedule", "unbits"),
        "Reed-Solomon, w = 16 and 32: encode": calls("encode", wanted=lambda c: c.w > 8),
        "one of several lost devices wanted": calls("repair"),
        "decode with k = 2, regions of up to 512 bytes": calls(
            "decode", wanted=lambda c: c.k == 2 and c.bytes <= 512
        ),
    }
    body = [
        [label, *(f"{mean(faster(c, core, RELEASE_1_1) for c in some):.1f}" for core in CORES)]
        for label, some in groups.items()
    ]
    return table(["calls", *CORES.values()], body)


# ---- tables: correctness ---------------------------------------------------------------------


class Check(NamedTuple):
    """A check of tests/run.py; the one called region-kernels has the file region_kernels.csv."""

    what: str  # it calculates
    reference: str  # it is compared with
    unit: str
    amount: str = ""  # the column that says how much was compared; without one, a row is a run


CHECKS = {
    "region-kernels": Check(
        "all region methods, w = 4 to 32", "bit by bit", "GB", "bytes_compared"
    ),
    "region-kernels-exhaustive": Check(
        "all multipliers for w = 16, 65,536 for w = 32", "bit by bit", "GB", "bytes_compared"
    ),
    "region-functions": Check(
        "the functions for several regions", "bit by bit", "million comparisons", "comparisons"
    ),
    "jerasure-upstream": Check(
        "all functions of jerasure that work on regions",
        "upstream's jerasure",
        "million comparisons",
        "comparisons",
    ),
    "isal-oracle": Check("products, encoding and decoding, w = 8", "ISA-L", "GB", "bytes_compared"),
    "liberasurecode-oracle": Check(
        "products, w = 16", "liberasurecode", "million products", "elements_compared"
    ),
    "gf-unit": Check("gf-complete's unit test, w = 4 to 128", "its own references", "runs"),
    "jerasure-examples": Check("the output of jerasure's examples", "scalar code", "runs"),
    "encoder-decoder": Check("files, encoded and repaired", "the original files", "files"),
    "kernel-choice": Check("which function a method uses", "the expected one", "methods"),
    "threads": Check("first calls of four threads at once", "one thread", "processes", "processes"),
    "robustness": Check("see section 4", "", "runs"),
}

# The columns that judge a row, and what they say if all is well
VERDICTS = {
    "mismatches": ["0"],
    "failed": ["0"],
    "failing": ["0"],
    "rc": ["0"],
    "unexpected_output_lines": ["0"],
    "result": ["pass"],
    "restored_sha256_matches": ["yes"],
    "identical_to_scalar": ["yes", "reference"],
}


def results_of(name: str) -> list[dict[str, str]]:
    """The rows of a check, without those of upstream's code that serve as a control."""
    file = f"{name.replace('-', '_')}.csv"
    found = [r for r in rows(file) if r.get("code", PRESENT) == PRESENT]
    if not found:
        raise BadResults(f"results/{file} has only rows of the control")
    return found


def amount(name: str) -> str:
    """How much a check compared, such as "71.4 GB"."""
    check, some = CHECKS[name], results_of(name)
    if not check.amount:
        return f"{len(some)} {check.unit}"
    total = sum(int(r[check.amount]) for r in some if r[check.amount].isdigit())
    if not total:
        raise BadResults(f"the check {name} compared nothing")
    scale = {"GB": 1e9, "million": 1e6}.get(check.unit.split()[0])
    return f"{total / scale:.1f} {check.unit}" if scale else f"{total} {check.unit}"


def situations(name: str) -> int:
    """How many combinations of build, processor and environment a check has."""
    some = results_of(name)
    columns = [c for c in ("build", "vlen", "rvv_env", "cpu", "situation") if c in some[0]]
    return len({tuple(r[c] for c in columns) for r in some})


def checks() -> str:
    """One line for each check."""
    header = ["check", "what it calculates", "compared with", "amount", "situations"]
    body = [
        [f"`{name}`", check.what, check.reference, amount(name), situations(name)]
        for name, check in CHECKS.items()
    ]
    return table(header, body, 3)


def passes(name: str) -> bool:
    """Whether every row of a check says that all is well."""
    some = results_of(name)
    columns = [c for c in VERDICTS if c in some[0]]
    if not columns and name != "kernel-choice":  # it lists functions, and tests/run.py judges them
        raise BadResults(f"no column of the check {name} says whether it passes")
    return all(r[c] in VERDICTS[c] for r in some for c in columns)


# ---- claims ----------------------------------------------------------------------------------

Claim = str | tuple[str, bool]  # words that a document contains; with a condition for their truth
ENCODER = Call("encode", 7, 3, 8, MIB)


def share(core: str, code: str, *columns: str) -> float:
    """The part of the cycles of an encoder, 7+3 with 1 MiB, that belongs to these columns."""
    return sum(cost(ENCODER, core, code, c) for c in columns) / cost(ENCODER, core, code)


def readme() -> Iterator[Claim]:
    bits = {name: core.vlen for name, core in rvvcost.CORES.items()}
    wide = "SpacemiT X60 and X100 have vector registers of 256 bits"
    yield wide, bits["x60"] == bits["x100"] == 256
    yield "XuanTie C920v2 and SiFive P870 of 128 bits", bits["c920v2"] == bits["p870"] == 128
    slower = [core for core in CORES if faster(Call("xor", 2, 1, 8, 4 * KIB), core) < 1]
    yield "the XOR of one region is slower on one of them", len(slower) == 1
    yield from tiny_product()


def tiny_product() -> Iterator[Claim]:
    tiny = gains([Call("multiply", 2, 1, 8, 16)])
    yield "a product of 16 bytes is slower", max(tiny) < 1
    yield f"on all four cores, by up to {1 / min(tiny):.1f} times"


def design() -> Iterator[Claim]:
    # version 1.1 has the kernels for one region, and upstream's jerasure goes region by region
    moving = [share(core, RELEASE_1_1, "vload", "vstore", "scalar_memory") for core in CORES]
    yield f"{percent(moving)} of the estimated cost"
    look_up = [published_cost(core, "vrgather.vv", "e8m1") for core in CORES]
    yield f"costs {min(look_up):g} cycles on one core and {max(look_up):g} on another"
    yield f"take {span([load_in_a_group('p870', n) for n in (4, 8)])} times as long as"
    in_pairs = [1 / load_in_a_group(core, n) for core in ("x60", "c920v2") for n in (4, 8)]
    yield f"their loads take {span(in_pairs)} times as long in pairs"
    half, full = (published_cost("x60", "vrgather.vv", column) for column in ("e8mf2", "e8m1"))
    yield "a quarter of the time", half / full == 0.25


def load_in_a_group(core: str, registers: int) -> float:
    """The time to load a group of registers over that to load the same registers in pairs."""
    group, pair = (published_cost(core, "vle8.v", f"e8m{n}") for n in (registers, 2))
    return group / (pair * registers / 2)


def performance() -> Iterator[Claim]:
    yield from summary_claims()
    yield from model_claims()
    yield from scalar_claims()
    yield from call_claims()
    yield from isa_l_claims()
    yield from architecture_claims()
    yield from time_claims()


def summary_claims() -> Iterator[Claim]:
    encoders, decoders = calls("encode", wanted=is_large), calls("decode", wanted=loses_several)
    yield f"{span(gains(encoders), 0)} times for encoding, {span(gains(decoders), 0)} times"
    yield f"**RAID-6**: {span(gains(calls('raid6')))} times."
    yield f"**Cauchy codes**: {span(gains(calls('schedule', 'bits')))} times for encoding"
    w16, w32 = (calls("encode", wanted=lambda c, w=w: c.w == w) for w in (16, 32))
    yield f"{span(gains(w16))} times for w = 16, {span(gains(w32))} times for w = 32"


def whole_calls() -> list[Call]:
    """The calls that encode or decode, without those that work on one region or a pair of them."""
    single = ("multiply", "xor", "delta", "clay")
    return list(dict.fromkeys(c for c, _, _ in cycles() if c.operation not in single))


def model_claims() -> Iterator[Claim]:
    """Section 1: what makes the estimate uncertain, apart from the costs of scalar instructions."""
    whole = whole_calls()

    def means(column: str) -> str:
        numbers = [f"{mean(faster(c, core, SCALAR, column) for c in whole):.1f}" for core in CORES]
        return f"{', '.join(numbers[:3])} and {numbers[3]} times"

    yield f"the {len(whole)} calls that encode or decode would be {means('cycles_overlapped')}"
    yield f"Without any overlap it is {means('cycles')}"
    changes = [
        faster(c, core, SCALAR, "cycles_overlapped") / faster(c, core)
        for c in whole
        for core in CORES
    ]
    yield f"the factor of a single call by {span(changes)}"
    here = mean(cost(ENCODER, core, PRESENT, "dram_bytes") for core in CORES)
    yield f"moves {here:.1f} bytes from and to main memory per byte of data"
    moved = [faster(ENCODER, core, SCALAR, "dram_bytes") for core in CORES]
    calculated = [faster(ENCODER, core) for core in CORES]
    yield f"moves {span(moved)} times as many bytes"
    yield f"its cycles are {span(calculated)} times as many", min(calculated) > max(moved)
    clang = [cost(c, core, CLANG) / cost(c, core) for c in whole for core in CORES]
    less, more = 100 * (1 - min(clang)), 100 * (max(clang) - 1)
    yield f"costs between {less:.0f} % less and {more:.0f} % more"
    yield "in the mean the same", 0.99 < mean(clang) < 1.01
    both = ("cycles", "cycles_overlapped")
    clear = [
        c
        for c in whole
        if min(faster(c, core, SCALAR, column) for core in CORES for column in both) > 1.2
    ]
    yield f"{len(clear)} of the {len(whole)} calls gain more than 20 % on all of them, with perfect"


def scalar_claims() -> Iterator[Claim]:
    """Section 1: scalar instructions, whose costs are assumed."""

    def part(call: Call, core: str) -> float:
        """Their part of the kernels' cycles."""
        columns = ("scalar_memory", "scalar_other")
        return sum(cost(call, core, PRESENT, c) for c in columns) / cost(call, core)

    whole = whole_calls()
    medians = [statistics.median(part(c, core) for c in whole) for core in CORES]
    yield f"only {percent(medians)} of the kernels' cycles (the median on each core)"
    # scalar code has no other instructions, so its cycles shrink to 0.8 times
    lower = [mean(0.8 / (1 - 0.2 * part(c, core)) for c in whole) for core in CORES]
    yield f"the mean gain would shrink by {percent(1 - m for m in lower)}"
    large, small = (
        100 * (max(over_upstream(ENCODING + DECODING, sizes, "rv")) - 1) for sizes in (LARGE, SMALL)
    )
    yield f"it executes at most {large:.0f} % more instructions than upstream's library"
    yield f"for smaller ones up to {small:.0f} % more"


def call_claims() -> Iterator[Claim]:
    """Sections 2 to 4."""
    arithmetic, memory = (
        percent(share(core, PRESENT, *columns) for core in CORES)
        for columns in (["varith"], ["vload", "vstore"])
    )
    yield f"{arithmetic} of the cycles of a 7+3 encoder are vector arithmetic"
    yield f"{memory} vector loads and stores"
    every = Call("decode", 7, 3, 8, 4 * KIB, "0,8,9")
    wanted = every._replace(operation="repair")
    less = [cost(every, core) / cost(wanted, core) for core in CORES]
    yield f"The call is {span(less)} times as fast as one that calculates all three"
    short = CAUCHY_DECODE._replace(bytes=16 * KIB)
    set_up = [1 - cost(CAUCHY_DECODE, core) / cost(short, core) for core in CORES]
    yield f"With regions of 16 KiB this takes {percent(set_up)} of the call"
    for text, n in (("64 bytes such a call is", 64), ("8 KiB", 8 * KIB)):
        pairs = calls("clay", wanted=lambda c, n=n: c.k == 2 and c.bytes == n)
        yield f"parts of {text} {span(gains(pairs))} times"
    one, three = Call("xor", 2, 1, 8, 4 * KIB), Call("local", 12, 4, 8, 4 * KIB)
    yield "**The XOR of one region** is slower on the P870", faster(one, "p870") < 1
    ahead = "With three regions or more, the vector code is ahead on all four cores"
    yield ahead, min(gains([three])) > 1


def isa_l_claims() -> Iterator[Claim]:
    longer = gains(calls("encode", wanted=lambda c: c.w == 8 and c.bytes >= 512), ISAL)
    yield "jerasure is ahead from 512 bytes on", min(longer) > 1
    short = {core: faster(ENCODER._replace(bytes=128), core, ISAL) for core in CORES}
    ahead, level = (
        all(low < short[core] < high for core in cores)
        for cores, low, high in ((("x60", "x100"), 0, 0.9), (("c920v2", "p870"), 0.94, 1.06))
    )
    yield "With 128 bytes ISA-L is ahead for 7+3 on the X60 and the X100", ahead
    yield "on the other two cores both are about level", level


def architecture_claims() -> Iterator[Claim]:
    """Instructions on x86-64 and AArch64."""
    fewest = all(
        of_code(*call, build="rv-rvv-gcc", vlen=128)
        < min(of_code(*call, build="x86-sse"), of_code(*call, build="a64-neon"))
        for call in [("reed_sol_van", "enc"), ("reed_sol_van", "dec"), ("cauchy_good", "enc")]
    )
    yield "the RVV kernels need the fewest instructions for whole calls", fewest
    encoding, decoding = (over_upstream(o, LARGE, "x86", "a64") for o in (ENCODING, DECODING))
    yield f"encoding regions from 4 KiB on takes {span(encoding, 2)} times as many instructions"
    yield f"decoding them {span(decoding, 2)} times"
    small = over_upstream((*ENCODING, *DECODING, "parity"), SMALL, "x86", "a64")
    yield f"Smaller calls take up to {max(small):.1f} times as many"
    schedules = over_upstream(("dumb", "smart"), SMALL, "x86", "a64")
    yield f"Making a schedule for a small code takes up to {max(schedules):.1f} times as many"


def time_claims() -> Iterator[Claim]:
    """Time on x86-64 beside the number of instructions."""
    times = {r["bench"]: r["speedup"].removesuffix("x") for r in rows("native_x86.csv")}
    builds = ("x86-scalar", "x86-sse")
    scalar, sse = (of_code("reed_sol_van", "enc", build=build) for build in builds)
    time = times["jerasure reed_sol_van 7+3 1 MiB chunks encode"]
    yield f"Without SSSE3, an encoder 7+3 takes {time} times as long"
    yield f"executes {scalar / sse:.1f} times as many instructions"
    scalar, sse = (of_region(8, "DEFAULT", build=build) for build in builds)
    time = times["region multiply-xor w=8 1 MiB"]
    yield f"it is {time} times the time and {scalar / sse:.1f} times the instructions"


def correctness() -> Iterator[Claim]:
    lengths = {int(r["vlen"]) for r in rows("region_kernels.csv") if r["vlen"].isdigit()}
    yield f"registers of {min(lengths)} to {max(lengths):,} bits"
    yield "All of them pass.", all(passes(name) for name in CHECKS)
    control = [
        r
        for r in rows("threads.csv")
        if r["code"] != PRESENT and "4 threads" in r["check"] and "Sanitizer" not in r["build"]
    ]
    for build, which in (("rv", "the processes for RISC-V"), ("x86", "those for x86-64")):
        some = [r for r in control if r["build"].startswith(build)]
        processes, failing = (sum(int(r[c]) for r in some) for c in ("processes", "failing"))
        yield f"{100 * failing / processes:.0f} % of {which}"
    mistakes = rows("mistakes.csv")
    yield f"plants {len(mistakes)} mistakes in copies of the sources"
    noticed = not any(r["found by"] in ("MISSED", "ERROR") for r in mistakes)
    yield "The checks notice all of them.", noticed


def integration() -> Iterator[Claim]:
    lazy = over_upstream(("unschedule",), LARGE, "x86", "a64")
    yield f"`jerasure_schedule_decode_lazy` {span(lazy, 2)} times as many"
    ceph = {(r["config"], r["check"]): r["detail"] for r in rows("ceph_build.csv")}
    kernels = "RVV objects in jerasure_vendored"
    others = "non-RVV gf-complete objects containing V instructions"
    five = ceph["patched", kernels] == "5" and ceph["patched", others] == "0"
    yield "only the five kernel files contain vector instructions", five
    listed = (REPO / "ceph/upstream-files/src_erasure-code_jerasure_CMakeLists.txt").read_text()
    every = len(re.findall(r"gf-complete/src/\w+\.c", listed))
    vectors = ceph["unpatched", others].split(":")[0]
    yield f"{vectors} of {every} files contain vector instructions"
    for (k, m, w), low, high, text in (
        ((10, 4, 16), 1.9, 2.1, "w = 16 takes about twice the cycles"),
        ((7, 3, 32), 4, 5, "w = 32 more than four times the cycles"),
    ):
        wide, narrow = (Call("encode", k, m, bits, 4 * KIB) for bits in (w, 8))
        yield text, all(low < cost(wide, core) / cost(narrow, core) < high for core in CORES)


def swift() -> Iterator[Claim]:
    yield f"an estimated {span(gains(SWIFT_CALLS.values()))} times as fast"
    narrow = Call("encode", 10, 4, 8, MIB)
    half = all(0.45 < cost(narrow, core) / cost(SWIFT_ENCODE, core) < 0.55 for core in CORES)
    yield "about half of the cycles for 10+4", half
    abi = rows("swift_abi.csv") + rows("ubuntu_abi.csv")
    same = all(r["soname_new"] == r["soname_ref"] and r["removed"] == "0" for r in abi)
    yield "The sonames are the same and no symbol is missing", same
    yield from old_jerasure_claims()
    checked = rows("swift_interoperability.csv")
    policies = {(r["backend"], r["k"], r["m"], r["w"]) for r in checked}
    ten = sum(backend.startswith("jerasure") for backend, *_ in policies) == 10
    yield "Ten policies with jerasure", ten and all(r["status"] == "PASS" for r in checked)
    yield f"All {len({(r['build'], r['cpu'], r['rvv']) for r in checked})} combinations of build"
    version = {r["package"]: r["version"].split("-")[0] for r in rows("ubuntu_packages.csv")}
    versions = [version[p] for p in ("python3-pyeclib", "liberasurecode1", "python3-swift")]
    yield "PyECLib {}, liberasurecode {}, libJerasure and Swift {}".format(*versions)
    ubuntu = {r["situation"]: r for r in rows("ubuntu_liberasurecode.csv")}
    column = "enc_vand_10_4_insns_per_byte"
    fewer = float(ubuntu["rvv-nov"][column]) < float(ubuntu["ubuntu-nov"][column])
    yield "needs fewer instructions even without vectors", fewer
    yield "The fragments are the same", all(r["same_as_ubuntu"] == "yes" for r in ubuntu.values())


def old_jerasure_claims() -> Iterator[Claim]:
    """An old jerasure with the kernels is what version 1.1 was."""

    def part(call: Call, core: str) -> float:
        return cost(call, core) / cost(call, core, RELEASE_1_1)

    most, third = ([part(c, core) for core in CORES] for c in (SWIFT_ENCODE, SWIFT_BITS_ENCODE))
    yield f"Writing reaches {percent(most)} of the speed with `jerasure_rs_vand`"
    yield "about a third with `jerasure_rs_cauchy`", 0.3 < min(third) < max(third) < 0.4
    both = (SWIFT_ENCODE, SWIFT_BITS_ENCODE)
    old = [f"{cost(c, 'x60', SCALAR) / cost(c, 'x60', RELEASE_1_1):.1f}" for c in both]
    new = [f"{faster(c, 'x60'):.1f}" for c in both]
    yield f"{old[0]} and {old[1]} times as fast as scalar code instead of {new[0]} and {new[1]}"


def changelog() -> Iterator[Claim]:
    short = CAUCHY_DECODE._replace(bytes=16 * KIB)
    old, new = (
        [cost(short, core, code) - cost(CAUCHY_DECODE, core, code) for core in CORES]
        for code in (RELEASE_1_1, PRESENT)
    )
    several = min(a / b for a, b in zip(old, new, strict=True)) > 3
    yield "makes the schedule several times faster", several


CLAIMS: dict[str, Callable[[], Iterator[Claim]]] = {
    "README.md": readme,
    "CHANGELOG.md": changelog,
    "docs/correctness-report.md": correctness,
    "docs/design.md": design,
    "docs/integration.md": integration,
    "docs/openstack-swift.md": swift,
    "docs/performance-report.md": performance,
}

TABLES: dict[str, Callable[[], str]] = {
    "architectures": architectures,
    "checks": checks,
    "cores": cores,
    "decoding": decoding,
    "encoding": encoding,
    "isa-l": isa_l,
    "releases": releases,
    "small-gains": small_gains,
    "speed": speed,
    "swift-speed": swift_speed,
    "swift-ubuntu": swift_ubuntu,
}

# ---- the documents -----------------------------------------------------------------------------

BLOCK = re.compile(r"(<!-- gen:([\w-]+) -->\n).*?(<!-- /gen -->)", re.DOTALL)


def with_tables(text: str) -> str:
    """The document with its tables made anew."""

    def new(block: re.Match) -> str:
        start, name, end = block.groups()
        return f"{start}{TABLES[name]()}\n{end}" if name in TABLES else block[0]

    return BLOCK.sub(new, text)


def wrong_claims(document: str, text: str) -> Iterator[str]:
    """What is wrong in the running text of a document."""
    words = " ".join(text.split())
    for claim in CLAIMS[document]():
        sentence, holds = claim if isinstance(claim, tuple) else (claim, True)
        if sentence not in words:
            yield f"{document} should say: {sentence}"
        elif not holds:
            yield f"{document} says what results/ does not support: {sentence}"


def wrong_list_of_results() -> Iterator[str]:
    """Files that results/README.md names and that do not exist, and files that it does not name."""
    directory = REPO / "results"
    named = set(re.findall(r"\w+\.(?:csv|txt)\b", (directory / "README.md").read_text()))
    present = {path.name for path in directory.iterdir()} - {"README.md"}
    yield from (f"results/README.md names {name}, which does not exist" for name in named - present)
    yield from (f"results/README.md does not name {name}" for name in present - named)


def bring_up_to_date(check: bool) -> list[str]:
    """Write new tables, or with check only compare them; returns what is wrong."""
    paths = [REPO / "README.md", REPO / "CHANGELOG.md", *sorted((REPO / "docs").glob("*.md"))]
    old = {str(path.relative_to(REPO)): path.read_text() for path in paths}
    new = {name: with_tables(text) for name, text in old.items()}
    problems = [problem for name in CLAIMS for problem in wrong_claims(name, new[name])]
    problems += sorted(wrong_list_of_results())
    used = {block[2] for text in old.values() for block in BLOCK.finditer(text)}
    problems += [f"no document has the table {name}" for name in sorted(TABLES.keys() - used)]
    problems += [f"there is no table with the name {name}" for name in sorted(used - TABLES.keys())]
    for name in (name for name in old if new[name] != old[name]):
        if check:
            problems.append(f"{name}: tables are out of date, run docs/gen_tables.py")
        else:
            (REPO / name).write_text(new[name])
            print(f"wrote {name}")
    return problems


def main() -> int:
    description, _, epilog = __doc__.partition("\n")
    parser = argparse.ArgumentParser(
        description=description,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--check", action="store_true", help="write nothing; status 1 if a document is out of date"
    )
    args = parser.parse_args()
    try:
        problems = bring_up_to_date(args.check)
    except BadResults as reason:
        problems = [str(reason)]
    print("\n".join(problems) or "all tables and numbers agree with results/")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

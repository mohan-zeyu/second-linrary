# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""What the figures and tables of the report need from results/, plugins/costs/ and the code.

File names, column names and spellings of the result files are known in this module only.
"""

import csv
import fnmatch
import math
import re
import sys
from collections import Counter
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import NamedTuple

REPORT = Path(__file__).resolve().parents[1]
ROOT = REPORT.parents[1]
KIB, MIB = 1 << 10, 1 << 20

# the cores of the estimates, in the order in which every figure and table shows them
CORES = {"x60": "X60", "c920v2": "C920v2", "x100": "X100", "p870": "P870"}

# names that the files of results/ had before they were named by their subject
OLD_FILE_NAMES = {
    "ceph_build.csv": "ceph_cmake_emulation.csv",
    "encoder_decoder.csv": "c4_roundtrip.csv",
    "gf_unit.csv": "c2_gf_unit.csv",
    "instructions_jerasure.csv": "jerasure_counts.csv",
    "instructions_jerasure_other_isa.csv": "xisa_jerasure_counts.csv",
    "instructions_regions_other_isa.csv": "xisa_region_counts.csv",
    "instructions_upstream.csv": "upstream_counts.csv",
    "isal_oracle.csv": "c5_isal_oracle.csv",
    "jerasure_examples.csv": "c3_examples.csv",
    "jerasure_upstream.csv": "c10_jerasure_check.csv",
    "liberasurecode_oracle.csv": "c6_rsvand16_oracle.csv",
    "native_x86.csv": "native_x86_timing.csv",
    "region_functions.csv": "c12_regions_check.csv",
    "region_kernels.csv": "c1_region_check.csv",
    "region_kernels_exhaustive.csv": "c1x_exhaustive.csv",
    "robustness.csv": "c8_robustness.csv",
    "swift_instructions.csv": "c7_counts.csv",
    "swift_cross_builds.csv": "c7_xbuild.csv",
    "swift_interoperability.csv": "c7_interop.csv",
    "threads.csv": "c11_threads.csv",
    "ubuntu_liberasurecode.csv": "c9_distro_swift.csv",
    "ubuntu_swift_layer_instructions.csv": "c9_swift_layer_counts.csv",
}


class MissingResult(Exception):
    """A file of results, a row or a constant that the report needs is not there."""


def result_file(name: str) -> Path:
    path = ROOT / "results" / name
    if not path.exists() and name in OLD_FILE_NAMES:
        path = path.with_name(OLD_FILE_NAMES[name])
    return path


def has_result_file(pattern: str) -> bool:
    """Whether results/ has a file of this name, in which * stands for any text."""
    old = [name for name in OLD_FILE_NAMES if result_file(name).exists()]
    return bool(fnmatch.filter(old, pattern)) or any((ROOT / "results").glob(pattern))


@cache
def rows(name: str) -> list[dict[str, str]]:
    """The rows of results/<name>."""
    path = result_file(name)
    if not path.exists():
        raise MissingResult(f"results/{name} does not exist")
    with path.open(newline="") as f:
        found = list(csv.DictReader(f))
    if not found:
        raise MissingResult(f"{path.relative_to(ROOT)} has no rows")
    return found


def the_row(name: str, **values: object) -> dict[str, str]:
    """The only row of results/<name> with these values in its columns."""
    found = [r for r in rows(name) if all(r[c] == str(v) for c, v in values.items())]
    if len(found) != 1:
        raise MissingResult(f"{name} has {len(found)} rows with {values}, not one")
    return found[0]


def total(name: str, column: str) -> int:
    return sum(int(r[column]) for r in rows(name))


def geometric_mean(values: Iterable[float]) -> float:
    values = list(values)
    return math.exp(sum(map(math.log, values)) / len(values))


# ---- estimated cycles of calls (bench/cycles.py) ----


class Call(NamedTuple):
    """The arguments of bench/ec_shapes: one call of jerasure as Ceph or liberasurecode makes it."""

    operation: str
    k: int
    m: int
    w: int
    bytes: int  # of each region
    devices: str = "-"  # those that are lost: 0 to k-1 are data, k to k+m-1 coding chunks
    packet: int = 0
    offset: int = 0

    @property
    def data(self) -> int:
        """Bytes of the k data regions."""
        return self.k * self.bytes


SEGMENT = (MIB + 9) // 10  # a region of Swift's 10+4 code: 1 MiB cut into 10 fragments
HEADER = 80  # bytes that liberasurecode puts before the data

# calls that programs make, by headings, for the overview
TYPICAL_CALLS = {
    "Ceph, Reed–Solomon 7+3, 4 KiB": {
        "encode": Call("encode", 7, 3, 8, 4 * KIB),
        "decode, three data chunks lost": Call("decode", 7, 3, 8, 4 * KIB, "0,1,2"),
        "decode, one data chunk lost": Call("decode", 7, 3, 8, 4 * KIB, "0"),
    },
    "Ceph, other codes": {
        "RAID-6, 8+2, 4 KiB: encode": Call("raid6", 8, 2, 8, 4 * KIB),
        "Cauchy code, 7+3, 16 KiB: encode": Call("schedule", 7, 3, 8, 16 * KIB, "-", 2048),
    },
    "Swift, 10+4 with 16-bit words, 1 MiB": {
        "encode a segment": Call("encode", 10, 4, 16, SEGMENT, "-", 0, HEADER),
        "rebuild one fragment": Call("reconstruct", 10, 4, 16, SEGMENT, "2", 0, HEADER),
    },
}
ENCODERS = {
    "Reed–Solomon, 8-bit words, 4 KiB": {
        "2+2": Call("encode", 2, 2, 8, 4 * KIB),
        "4+2": Call("encode", 4, 2, 8, 4 * KIB),
        "7+3 (default of the plugin)": Call("encode", 7, 3, 8, 4 * KIB),
        "10+4": Call("encode", 10, 4, 8, 4 * KIB),
    },
    "Reed–Solomon, wider words": {
        "4+2, 16 bits, 4 KiB": Call("encode", 4, 2, 16, 4 * KIB),
        "10+4, 16 bits (Swift), 1 MiB": Call("encode", 10, 4, 16, SEGMENT, "-", 0, HEADER),
        "7+3, 32 bits, 64 KiB": Call("encode", 7, 3, 32, 64 * KIB),
    },
    "Codes that need no look-ups": {
        "RAID-6, 8+2, 4 KiB": Call("raid6", 8, 2, 8, 4 * KIB),
        "Cauchy, 7+3 (Ceph), 16 KiB": Call("schedule", 7, 3, 8, 16 * KIB, "-", 2048),
        "Cauchy, 10+4 (Swift), 1 MiB": Call("bits", 10, 4, 4, 104 * KIB, "-", 1024, HEADER),
        "local parities, 12+4, 4 KiB": Call("local", 12, 4, 8, 4 * KIB),
    },
}
DECODERS = {
    "Reed–Solomon 7+3, 8 bits, 4 KiB; lost:": {
        "one data chunk": Call("decode", 7, 3, 8, 4 * KIB, "0"),
        "two data chunks": Call("decode", 7, 3, 8, 4 * KIB, "0,1"),
        "three data chunks": Call("decode", 7, 3, 8, 4 * KIB, "0,1,2"),
        "one data and two coding chunks": Call("decode", 7, 3, 8, 4 * KIB, "0,8,9"),
        "the same, only the data wanted": Call("repair", 7, 3, 8, 4 * KIB, "0,8,9"),
    },
    "Reed–Solomon 10+4; lost:": {
        "four data chunks, 8 bits, 4 KiB": Call("decode", 10, 4, 8, 4 * KIB, "0,1,2,3"),
        "two, 16 bits (Swift), 1 MiB": Call("decode", 10, 4, 16, SEGMENT, "0,1", 0, HEADER),
    },
    "Cauchy code 7+3 (Ceph); lost:": {
        "two data chunks, 16 KiB": Call("unschedule", 7, 3, 8, 16 * KIB, "0,1", 2048),
        "two data chunks, 1 MiB": Call("unschedule", 7, 3, 8, MIB, "0,1", 2048),
    },
}
# what one pass over the memory adds to vector kernels for one region
BOTH_LIBRARIES = {
    "Reed–Solomon codes: encode": {
        "7+3, 8 bits, 4 KiB": Call("encode", 7, 3, 8, 4 * KIB),
        "10+4, 8 bits, 4 KiB": Call("encode", 10, 4, 8, 4 * KIB),
        "10+4, 16 bits (Swift), 1 MiB": Call("encode", 10, 4, 16, SEGMENT, "-", 0, HEADER),
    },
    "Codes that need no look-ups: encode": {
        "RAID-6, 8+2, 4 KiB": Call("raid6", 8, 2, 8, 4 * KIB),
        "Cauchy, 7+3 (Ceph), 16 KiB": Call("schedule", 7, 3, 8, 16 * KIB, "-", 2048),
        "Cauchy, 10+4 (Swift), 1 MiB": Call("bits", 10, 4, 4, 104 * KIB, "-", 1024, HEADER),
    },
    "Decode": {
        "7+3, 4 KiB, three data chunks lost": Call("decode", 7, 3, 8, 4 * KIB, "0,1,2"),
        "7+3, 4 KiB, one data chunk lost": Call("decode", 7, 3, 8, 4 * KIB, "0"),
    },
}


def in_order(groups: dict[str, dict[str, Call]]) -> list[Call]:
    return [call for calls in groups.values() for call in calls.values()]


def code_name(name: str) -> str:
    """One spelling for the versions of the code.

    "scalar" are these libraries without vector kernels, "present" this work, "present-clang" the
    same compiled with clang. "1.1" is version 1.1: vector kernels for one region, and upstream's
    jerasure, which works region by region. "isa-l" is the assembly of Intel's library.
    """
    old = {"now": "present", "now, clang": "present-clang", "round 2": "1.1"}
    return {**old, "upstream's jerasure": "1.1"}.get(name, name)


class Cycles:
    """results/cycles.csv: estimated cycles of each call, for each version of the code and core."""

    def __init__(self) -> None:
        self.row = {}
        for r in rows("cycles.csv"):
            numbers = (int(r[c]) for c in ("k", "m", "w", "bytes"))
            call = Call(r["operation"], *numbers, r["devices"], int(r["packet"]), int(r["offset"]))
            self.row[call, code_name(r["code"]), r["core"]] = r
        self.calls = list(dict.fromkeys(call for call, _, _ in self.row))

    def get(self, call: Call, code: str, core: str, column: str = "cycles") -> float:
        """Cycles, or whatever the column holds, for each byte of data."""
        try:
            return float(self.row[call, code, core][column]) / call.data
        except KeyError as e:
            raise MissingResult(f"cycles.csv: no {column} for {call}, {code}, {core}") from e

    def ratio(
        self,
        call: Call,
        core: str,
        slow: str = "scalar",
        fast: str = "present",
        column: str = "cycles",
    ) -> float:
        """How many times more cycles (or whatever the column holds) slow needs than fast."""
        return self.get(call, slow, core, column) / self.get(call, fast, core, column)

    def ratios(self, call: Call, slow: str = "scalar", fast: str = "present", **column) -> list:
        """ratio() on the four cores."""
        return [self.ratio(call, core, slow, fast, **column) for core in CORES]

    def of(self, *operations: str) -> list[Call]:
        """The calls of these operations."""
        return [c for c in self.calls if c.operation in operations]

    def whole(self) -> list[Call]:
        """The calls that encode or decode, without those for one region or a pair of regions."""
        return [c for c in self.calls if c.operation not in ("multiply", "xor", "delta", "clay")]


# ---- costs of instructions, and the model (plugins/) ----


@cache
def costs(core: str) -> dict[str, dict[str, float]]:
    """Cycles of each vector instruction with full vectors: {mnemonic: {"e8m1": cycles}}."""
    path = ROOT / "plugins" / "costs" / f"{core}.tsv"
    lines = [line for line in path.read_text().splitlines() if not line.startswith("#")]
    columns = lines[0].split("\t")[1:]
    table = {}
    for line in lines[1:]:
        mnemonic, *cells = line.split("\t")
        table[mnemonic] = {
            c: float(v.split("/")[0]) for c, v in zip(columns, cells, strict=True) if v != "-"
        }
    return table


class CoreModel(NamedTuple):
    """What the estimates assume about a core."""

    name: str
    vlen: int
    l1: str  # KiB:ways
    l2: str
    scalar: str  # cycles of integer:memory:floating-point:branch instructions


def core_model(core: str) -> CoreModel:
    sys.path.insert(0, str(ROOT / "plugins"))
    try:
        import rvvcost
    finally:
        sys.path.pop(0)
    return CoreModel(*rvvcost.CORES[core])


# ---- numbers of instructions (bench/counts.py) ----


def region_instructions(build: str) -> float:
    """Multiplying a region of 8-bit words by one factor: instructions per byte."""
    code = {"w": 8, "method": "DEFAULT", "xor": 1, "bytes": MIB}
    row = the_row("instructions_regions_other_isa.csv", build=build, **code)
    return float(row["insns_per_byte"])


def encoder_instructions(build: str, vlen: int | str = "-") -> float:
    """Encoding 7+3 with 8-bit words and chunks of 1 MiB: instructions per byte of data."""
    here = build.startswith("rv-")
    name = "instructions_jerasure.csv" if here else "instructions_jerasure_other_isa.csv"
    code = {"technique": "reed_sol_van", "k": 7, "m": 3, "w": 8, "chunk": MIB, "phase": "enc"}
    return float(the_row(name, build=build, vlen=vlen, **code)["insns_per_data_byte"])


def isal_instructions(vlen: int) -> float:
    """The same for ISA-L's assembly for RISC-V."""
    row = the_row("isal_compare.csv", library="isa-l", k=7, m=3, chunk=MIB, cpu=vlen)
    return float(row["insns_per_data_byte"])


def against_upstream(*operations: str, least: int = 0) -> list[float]:
    """Instructions of this work over those of upstream's libraries, on x86-64 and AArch64.

    For calls of these operations, or of all, with regions of this size at least.
    """
    result = []
    for r in rows("instructions_upstream.csv"):
        operation, _, _, _, size = r["arguments"].split()[:5]
        if int(size) >= least and (not operations or operation in operations):
            result.append(float(r.get("present") or r["now"]) / float(r["upstream"]))
    if not result:
        raise MissingResult(f"instructions_upstream.csv: no calls of {operations}")
    return result


def scalar_against_upstream() -> list[float]:
    """The same for this library without vectors on RISC-V, for the calls of Swift."""
    counts: dict[tuple[str, ...], dict[str, float]] = {}
    for r in rows("swift_instructions.csv"):
        call = counts.setdefault(tuple(r[c] for c in ("op", "backend", "k", "m", "w")), {})
        call[r["build"], r["rvv"]] = float(r["insns_per_data_byte"])
    return [c["rv-rvv-gcc", "off"] / c["up-rv-scalar-gcc", "-"] for c in counts.values()]


# ---- time on x86-64 (bench/native_x86.py) ----


class Native(NamedTuple):
    """How many times fewer the build with SSSE3 needs than the scalar one."""

    time: float
    lowest: float  # of nine runs
    highest: float
    instructions: float


NATIVE = {
    "multiply, 8 bits": ("region multiply-xor w=8", {"w": 8}),
    "multiply, 16 bits": ("region multiply-xor w=16", {"w": 16}),
    "multiply, 32 bits": ("region multiply-xor w=32", {"w": 32}),
    "encode 7+3, 8 bits": ("reed_sol_van 7+3", {"technique": "reed_sol_van", "phase": "enc"}),
    "decode 7+3, 8 bits": ("reed_sol_van 7+3", {"technique": "reed_sol_van", "phase": "dec"}),
    "encode 7+3, Cauchy": ("cauchy_good 7+3", {"technique": "cauchy_good", "phase": "enc"}),
}


def native(name: str) -> Native:
    """One of the measurements in NATIVE."""
    text, wanted = NATIVE[name]
    ending = {"enc": "encode", "dec": "decode"}.get(wanted.get("phase"), "")
    row = next(
        r for r in rows("native_x86.csv") if text in r["bench"] and r["bench"].endswith(ending)
    )
    slow, fast = ([float(v) for v in row[c].split("-")] for c in ("scalar_range", "sse_range"))
    if "phase" in wanted:
        file, column = "instructions_jerasure_other_isa.csv", "insns_per_data_byte"
        wanted = {"k": 7, "m": 3, "w": 8, "chunk": MIB, **wanted}
    else:
        file, column = "instructions_regions_other_isa.csv", "insns_per_byte"
        wanted = {"method": "DEFAULT", "xor": 1, "bytes": MIB, **wanted}
    scalar, vector = (
        float(the_row(file, build=build, **wanted)[column]) for build in ("x86-scalar", "x86-sse")
    )
    return Native(
        float(row["x86_sse_MBps"]) / float(row["x86_scalar_MBps"]),
        fast[0] / slow[1],
        fast[1] / slow[0],
        scalar / vector,
    )


def native_processor() -> str:
    """The clock rate of the processor of these measurements, in GHz."""
    return re.search(r"([\d.]+)GHz", rows("native_x86.csv")[0]["host"])[1]


# ---- checks (tests/, liberasurecode/, ceph/) ----


def failures() -> int:
    """The number of differences and failed runs in all result files of checks."""
    columns = {
        "region_kernels.csv": ("mismatches",),
        "region_kernels_exhaustive.csv": ("mismatches",),
        "isal_oracle.csv": ("mismatches",),
        "liberasurecode_oracle.csv": ("mismatches",),
        "region_functions.csv": ("failed",),
        "jerasure_upstream.csv": ("failed",),
        "swift_interoperability.csv": ("decode_bad", "recon_bad"),
        "swift_cross_builds.csv": ("decode_bad", "recon_bad"),
        "ubuntu_liberasurecode.csv": ("decode_bad", "recon_bad"),
    }
    counted = sum(total(name, c) for name, cs in columns.items() for c in cs)
    counted += sum(r["result"] != "pass" for r in rows("robustness.csv"))
    counted += sum(r["rc"] != "0" for r in rows("gf_unit.csv"))
    counted += sum(r["identical_to_scalar"] == "no" for r in rows("jerasure_examples.csv"))
    counted += sum(r["restored_sha256_matches"] != "yes" for r in rows("encoder_decoder.csv"))
    counted += sum(r["same_as_ubuntu"] != "yes" for r in rows("ubuntu_liberasurecode.csv"))
    return counted


def own_runs() -> int:
    """Runs of the libraries' own tests and example programs."""
    examples = [r for r in rows("jerasure_examples.csv") if r["identical_to_scalar"] != "reference"]
    return len(rows("gf_unit.csv")) + len(examples) + len(rows("encoder_decoder.csv"))


def swift_losses() -> int:
    """Sets of lost fragments that were restored with the libraries of Swift."""
    names = ("swift_interoperability", "swift_cross_builds", "ubuntu_liberasurecode")
    return sum(total(f"{name}.csv", "patterns") for name in names)


def swift_codes() -> int:
    """The number of codes with jerasure that liberasurecode's checks used."""
    used = [r for r in rows("swift_interoperability.csv") if r["backend"].startswith("jerasure")]
    return len({(r["backend"], r["k"], r["m"], r["w"]) for r in used})


def wrong_with_threads(code: str, architecture: str) -> tuple[int, int]:
    """Processes with wrong results, and all processes, when four threads call at once.

    code: "1.1", which has upstream's jerasure, or "present"; architecture: "riscv64", "no V" or
    "x86-64".
    """
    wanted = {
        "riscv64": ("rv", "4 threads, vlen=256"),
        "no V": ("rv", "4 threads, no V"),
        "x86-64": ("x86-64 SSE native", "4 threads"),
    }
    build, check = wanted[architecture]
    for r in rows("threads.csv"):
        if code_name(r["code"]) == code and build in r["build"] and r["check"] == check:
            return int(r["failing"]), int(r["processes"])
    raise MissingResult(f"threads.csv: no {check} for {code}, {architecture}")


def mistakes() -> Counter:
    """How many of the planted mistakes each check found; "nothing" for those without effect."""
    return Counter(
        "nothing" if r["found by"].startswith("changes nothing") else r["found by"]
        for r in rows("mistakes.csv")
    )


def draft_instructions() -> int:
    """Vector instructions that the library executes on a processor with the draft V 0.7.1."""
    for r in rows("robustness.csv"):
        if m := re.search(r"(\d+) vector instructions executed", r["detail"]):
            return int(m[1])
    raise MissingResult("robustness.csv: no row for V 0.7.1")


def ceph_objects_with_vectors() -> int:
    """Objects of gf-complete that contain vector instructions in Ceph's build without the patch."""
    for r in rows("ceph_build.csv"):
        if r["config"] == "unpatched" and "containing V instructions" in r["check"]:
            return int(r["detail"].split(":")[0])
    raise MissingResult("ceph_build.csv: no row for the unpatched build")


# calls from Python in Ubuntu's packages, all with the 10+4 code and 16-bit words
UBUNTU_CALLS = {
    "PyECLib: encode": "enc_vand_10_4_insns_per_byte",
    "PyECLib: decode": "dec_vand_10_4_insns_per_byte",
    "Swift: write an object": "put",
    "Swift: read an object": "get",
}


def ubuntu_instructions(call: str, situation: str) -> float:
    """Instructions per byte of data of one of UBUNTU_CALLS.

    situation: "ubuntu-nov" is Ubuntu's own gf-complete; "rvv-nov", "rvv-v128" and so on are this
    one, on a processor without vectors or with registers of this length.
    """
    column = UBUNTU_CALLS[call]
    if call.startswith("PyECLib"):
        return float(the_row("ubuntu_liberasurecode.csv", situation=situation)[column])
    row = the_row(
        "ubuntu_swift_layer_instructions.csv",
        situation=situation,
        op=column,
        ec_type="jerasure_rs_vand",
    )
    return float(row["insns_per_data_byte"])


# ---- the code ----


def library_version() -> str:
    """The number of the version that CHANGELOG.md describes first."""
    path = ROOT / "CHANGELOG.md"
    if not path.exists():
        return "2.0"
    return re.search(r"^## (\d+(?:\.\d+)+)", path.read_text(), re.MULTILINE)[1]


def declarations(*functions: str) -> str:
    """The declarations of these functions in gf_complete.h, a line for each parameter list."""
    text = (ROOT / "gf-complete" / "include" / "gf_complete.h").read_text()
    found = []
    for name in functions:
        m = re.search(rf"^extern (\w+ {name}\([^)]*\);)", text, re.MULTILINE)
        if m is None:
            raise MissingResult(f"gf_complete.h does not declare {name}")
        found.append(re.sub(r"\s+", " ", m[1]))
    return "\n".join(found)


def kernel_lines() -> int:
    files = (ROOT / "gf-complete" / "src" / "rvv").glob("*.[ch]")
    return sum(len(f.read_text().splitlines()) for f in files)

# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Read access to results/ and plugins/costs/ for the generators of this report.

This is the only file that knows the names of the result files, of their columns and of the versions of the code in them.
Everything is read from the working tree, so the report always describes the results that are checked out beside it.
"""

import csv
import re
import sys
from functools import cache
from pathlib import Path

REPORT = Path(__file__).resolve().parent.parent
REPO = REPORT.parent.parent
RESULTS = REPO / "results"
COSTS = REPO / "plugins" / "costs"
MIB = 1 << 20

# Name used in this report: the names that the file may have in results/, the preferred one first.
FILES = {
    "ceph build": ("ceph_build.csv", "ceph_cmake_emulation.csv"),
    "cycles": ("cycles.csv",),
    "encoder decoder": ("encoder_decoder.csv", "c4_roundtrip.csv"),
    "examples": ("jerasure_examples.csv", "c3_examples.csv"),
    "gf_unit": ("gf_unit.csv", "c2_gf_unit.csv"),
    "instructions jerasure": ("instructions_jerasure.csv", "jerasure_counts.csv"),
    "instructions jerasure other": ("instructions_jerasure_other_isa.csv", "xisa_jerasure_counts.csv"),
    "instructions regions other": ("instructions_regions_other_isa.csv", "xisa_region_counts.csv"),
    "instructions upstream": ("instructions_upstream.csv", "upstream_counts.csv"),
    "isal classes": ("isal_instruction_classes.csv", "c5_isal_rvvclass.csv"),
    "isal instructions": ("isal_compare.csv",),
    "isal oracle": ("isal_oracle.csv", "c5_isal_oracle.csv"),
    "kernel choice": ("kernel_choice.csv", "c1_dispatch.csv"),
    "liberasurecode oracle": ("liberasurecode_oracle.csv", "c6_rsvand16_oracle.csv"),
    "mistakes": ("mistakes.csv",),
    "native x86": ("native_x86.csv", "native_x86_timing.csv"),
    "region functions": ("region_functions.csv", "c12_regions_check.csv"),
    "region kernels": ("region_kernels.csv", "c1_region_check.csv"),
    "region kernels exhaustive": ("region_kernels_exhaustive.csv", "c1x_exhaustive.csv"),
    "robustness": ("robustness.csv", "c8_robustness.csv"),
    "swift abi": ("swift_abi.csv", "c7_abi.csv"),
    "swift cross builds": ("swift_cross_builds.csv", "c7_xbuild.csv"),
    "swift instructions": ("swift_instructions.csv", "c7_counts.csv"),
    "swift interoperability": ("swift_interoperability.csv", "c7_interop.csv"),
    "swift suite": ("swift_liberasurecode_suite.csv", "c7_suite.csv"),
    "threads": ("threads.csv", "c11_threads.csv"),
    "ubuntu": ("ubuntu_liberasurecode.csv", "c9_distro_swift.csv"),
    "ubuntu packages": ("ubuntu_packages.csv", "c9_distro_packages.csv"),
    "ubuntu pyeclib tests": ("ubuntu_pyeclib_tests.csv", "c9_pyeclib_tests.csv"),
    "ubuntu swift layer": ("ubuntu_swift_layer.csv", "c9_swift_layer.csv"),
    "upstream comparison": ("jerasure_upstream.csv", "c10_jerasure_check.csv"),
}

# Versions of the code: name used here, names that the column "code" may have.
SCALAR, THIS, SINGLE, CLANG, ISAL = "scalar", "this work", "region by region", "this work, clang", "ISA-L"
CODES = {
    SCALAR: ("scalar",),
    THIS: ("this work", "2.0", "now"),
    SINGLE: ("1.1", "region by region", "round 2"),
    CLANG: ("this work, clang", "2.0, clang", "now, clang"),
    ISAL: ("isa-l",),
}

CORES = {"x60": "X60", "c920v2": "C920v2", "x100": "X100", "p870": "P870"}


def path_of(name: str) -> Path:
    """The file of results/ that a name of FILES stands for."""
    for candidate in FILES[name]:
        if (RESULTS / candidate).exists():
            return RESULTS / candidate
    sys.exit(f"{RESULTS}: none of {', '.join(FILES[name])} is there; tools/data.py lists the names it knows")


@cache
def load(name: str) -> list[dict[str, str]]:
    """The rows of a result file."""
    with open(path_of(name), newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        sys.exit(f"{path_of(name)} has no rows")
    return rows


@cache
def code_name(code: str) -> str:
    """What cycles.csv and threads.csv call a version of the code."""
    present = {r["code"] for name in ("cycles", "threads") for r in load(name)}
    for candidate in CODES[code]:
        if candidate in present:
            return candidate
    sys.exit(f"no rows for the code '{code}' in cycles.csv or threads.csv; they have {sorted(present)}")


def this_column(rows: list[dict[str, str]]) -> str:
    """The column of this work in a file that has one column for each version."""
    for candidate in CODES[THIS]:
        if candidate in rows[0]:
            return candidate
    sys.exit(f"no column for this work among {list(rows[0])}")


# ---------------------------------------------------------------- estimated cycles of whole calls

CALL = ("operation", "k", "m", "w", "bytes", "devices", "packet", "offset")


@cache
def _cycles() -> dict[tuple, dict[str, str]]:
    return {(tuple(r[c] for c in CALL), r["code"], r["core"]): r for r in load("cycles")}


def call(operation: str, k: int, m: int, w: int, size: int, devices: str = "-") -> tuple[str, ...]:
    """The key of a measured call, for example call("decode", 7, 3, 8, 4096, "0,1,2")."""
    wanted = (operation, str(k), str(m), str(w), str(size), devices)
    found = {key[0] for key in _cycles() if key[0][: len(wanted)] == wanted}
    if len(found) != 1:
        sys.exit(f"cycles.csv has {len(found)} calls {wanted}, expected 1")
    return found.pop()


def all_calls() -> list[tuple]:
    """(call, code, core) of every row."""
    return list(_cycles())


def calls_of(operation: str) -> list[tuple[str, ...]]:
    """All measured calls of an operation."""
    return list(dict.fromkeys(key[0] for key in _cycles() if key[0][0] == operation))


def cost(shape: tuple[str, ...], code: str, core: str, column: str = "cycles") -> float:
    """A column of cycles.csv per byte of data, that is of the k data regions."""
    row = _cycles().get((shape, code_name(code), core))
    if row is None:
        sys.exit(f"cycles.csv has no row for {shape}, {code}, {core}")
    return float(row[column]) / (int(shape[1]) * int(shape[4]))


def gains(shape: tuple[str, ...], slow: str = SCALAR, fast: str = THIS, column: str = "cycles") -> list[float]:
    """How many times fewer cycles the code fast needs than the code slow, on each of the four cores."""
    return [cost(shape, slow, core, column) / cost(shape, fast, core, column) for core in CORES]


# The calls that stand for the whole on the first pages, with the names that a reader knows.
HEADLINE = [
    ("#Ceph, Reed–Solomon 7+3, chunks of 4 KiB", None),
    ("encode", call("encode", 7, 3, 8, 4096)),
    ("decode, three data chunks lost", call("decode", 7, 3, 8, 4096, "0,1,2")),
    ("decode, one data chunk lost", call("decode", 7, 3, 8, 4096, "0")),
    ("#Ceph, other codes", None),
    ("RAID-6, 8+2, 4 KiB: encode", call("raid6", 8, 2, 8, 4096)),
    ("Cauchy code 7+3, 1 MiB: encode", call("schedule", 7, 3, 8, MIB)),
    ("#Swift, 10+4 with 16-bit words, 1 MiB", None),
    ("encode a segment", call("encode", 10, 4, 16, 104858)),
    ("rebuild one fragment", call("reconstruct", 10, 4, 16, 104858, "2")),
]

ENCODING = [
    ("#Reed–Solomon, 8-bit words, chunks of 4 KiB", None),
    ("2+2", call("encode", 2, 2, 8, 4096)),
    ("4+2", call("encode", 4, 2, 8, 4096)),
    ("7+3 (Ceph's default)", call("encode", 7, 3, 8, 4096)),
    ("10+4", call("encode", 10, 4, 8, 4096)),
    ("#Reed–Solomon, wider words", None),
    ("4+2, 16 bits, 4 KiB", call("encode", 4, 2, 16, 4096)),
    ("10+4, 16 bits (Swift), 1 MiB", call("encode", 10, 4, 16, 104858)),
    ("7+3, 32 bits, 64 KiB", call("encode", 7, 3, 32, 65536)),
    ("#Codes that need only XOR and doubling", None),
    ("RAID-6, 8+2, 4 KiB", call("raid6", 8, 2, 8, 4096)),
    ("Cauchy 7+3 (Ceph), 1 MiB", call("schedule", 7, 3, 8, MIB)),
    ("Cauchy 10+4 (Swift), 1 MiB", call("bits", 10, 4, 4, 106496)),
    ("local parities, 12+4, 4 KiB", call("local", 12, 4, 8, 4096)),
]
DECODING = [
    ("#Reed–Solomon 7+3, 8 bits, 4 KiB, lost:", None),
    ("one data chunk", call("decode", 7, 3, 8, 4096, "0")),
    ("two data chunks", call("decode", 7, 3, 8, 4096, "0,1")),
    ("three data chunks", call("decode", 7, 3, 8, 4096, "0,1,2")),
    ("one data and two coding chunks", call("decode", 7, 3, 8, 4096, "0,8,9")),
    ("the same, only the data wanted", call("repair", 7, 3, 8, 4096, "0,8,9")),
    ("#Reed–Solomon 10+4, lost:", None),
    ("four data chunks, 8 bits, 4 KiB", call("decode", 10, 4, 8, 4096, "0,1,2,3")),
    ("two, 16 bits (Swift), 1 MiB", call("decode", 10, 4, 16, 104858, "0,1")),
    ("#Cauchy 7+3 (Ceph), lost:", None),
    ("two data chunks, 16 KiB", call("unschedule", 7, 3, 8, 16384, "0,1")),
    ("two data chunks, 1 MiB", call("unschedule", 7, 3, 8, MIB, "0,1")),
]


# ---------------------------------------------------------------- instruction counts


def instructions(file: str, **wanted) -> float:
    """The count per byte in the only row of a file whose columns have the wanted values."""
    rows = [r for r in load(file) if all(r[c] == str(v) for c, v in wanted.items())]
    column = next((c for c in ("insns_per_data_byte", "insns_per_byte") if c in load(file)[0]), None)
    if len(rows) != 1 or column is None:
        sys.exit(f"{path_of(file).name} has {len(rows)} rows for {wanted}, expected 1")
    return float(rows[0][column])


# ---------------------------------------------------------------- published costs of instructions


@cache
def _cost_table(core: str) -> dict[tuple[str, str], float]:
    table = {}
    with open(COSTS / f"{core}.tsv") as f:
        rows = csv.reader((line for line in f if not line.startswith("#")), delimiter="\t")
        header = next(rows)
        for mnemonic, *cells in rows:
            for column, cell in zip(header[1:], cells, strict=True):
                if cell != "-":
                    table[mnemonic, column] = float(cell.split("/")[0])  # with full vectors / with one element
    return table


def instruction_cost(core: str, mnemonic: str, group: str) -> float:
    """Measured reciprocal throughput in cycles with full vectors; group is a column such as e8m1."""
    return _cost_table(core)[mnemonic, group]


def assumed_core(core: str) -> dict[str, str]:
    """VLEN, caches and scalar costs that the cost model uses for a core (plugins/rvvcost.py)."""
    text = (REPO / "plugins" / "rvvcost.py").read_text()
    row = re.search(
        rf'"{core}": \w*\(\s*"([^"]+)",\s*(\d+),\s*"(\d+):(\d+)",\s*"(\d+):(\d+)",\s*"([\d.:]+)"',
        text,
    )
    if row is None:
        sys.exit(f"plugins/rvvcost.py: no line for the core {core} that tools/data.py understands")
    names = ("name", "vlen", "l1", "l1_ways", "l2", "l2_ways", "scalar")
    return dict(zip(names, row.groups(), strict=True))

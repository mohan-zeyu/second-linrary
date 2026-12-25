#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the pocketfft-rvv and gf-complete-rvv authors
"""Make the cost tables of the rvvcost plugin from the result pages of rvv-bench.

The pages, https://camel-cdr.github.io/rvv-bench-results/<page>/index.html, are saved beforehand as
<pages>/<page>.html, for the pages spacemit_x60, xuantie_c920v2, spacemit_x100 and sifive_p870.

They hold the reciprocal throughput of nearly every RVV instruction in cycles, measured on the core
for each element width and LMUL, once with full vectors (vl = VLMAX) and once with vl = 1. Of either
there are four tables, for the combinations of tail and mask policy. Those with an agnostic tail are
used, which is what compilers write. The mask policy makes no difference to instructions without a
mask, so there are two measurements of the same thing, and the smaller one is taken: a few cells of
the P870 differ by a factor of 5, a disturbance. A cell "4.12/3" of the result costs 4.12 cycles
with full vectors and 3 with one element.

What the pages lack or have wrong, and what stands in for it:
 * vfnmacc, vfnmsac, vfnmadd, vfnmsub were run as if they were widening (no e64, no LMUL 8): the
   rows of vfmacc and vfmadd are used.
 * Strided and strided-segment accesses: the row with a general stride.
 * There are no indexed accesses; the plugin charges them like strided ones, a lower bound.
"""

import argparse
import html
import re
import sys
from pathlib import Path

WIDTHS = [8, 16, 32, 64]
LMULS = ["mf8", "mf4", "mf2", "m1", "m2", "m4", "m8"]
COLUMNS = [f"e{w}{m}" for w in WIDTHS for m in LMULS]
PAGES = {
    "x60": "spacemit_x60",
    "c920v2": "xuantie_c920v2",
    "x100": "spacemit_x100",
    "p870": "sifive_p870",
}
SAME_COST = {"vfnmsac": "vfmacc", "vfnmacc": "vfmacc", "vfnmsub": "vfmadd", "vfnmadd": "vfmadd"}
SOURCE = "https://camel-cdr.github.io/rvv-bench-results"

Table = dict[str, dict[str, float]]  # instruction: {column: cycles}


def read_table(page: str, table_id: str) -> Table:
    """One table of a page; the instructions as they are written there."""
    text = page[page.find(f'id="{table_id}"') :]
    text = text[: text.find("</table>")]
    header = [html.unescape(x) for x in re.findall(r"<th>(.*?)</th>", text)][1:]
    rows = {}
    for row in re.findall(r"<tr>(<td>.*?)</tr>", text, flags=re.DOTALL):
        raw = re.findall(r"<td>(.*?)</td>", row, flags=re.DOTALL)
        cells = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in raw]
        numbers = zip(header, cells[1:], strict=False)
        rows[cells[0]] = {k: float(v) for k, v in numbers if re.fullmatch(r"[\d.]+", v)}
    return rows


def smaller(a: Table, b: Table) -> Table:
    """Cell by cell the smaller value of two tables."""
    result: Table = {}
    for instruction in {**a, **b}:
        rows = [t.get(instruction, {}) for t in (a, b)]
        columns = {**rows[0], **rows[1]}
        result[instruction] = {c: min(row[c] for row in rows if c in row) for c in columns}
    return result


def costs(page: str) -> dict[str, dict[str, tuple[float, float]]]:
    """{mnemonic: {column: (cycles with full vectors, cycles with one element)}}"""
    full, one = (
        smaller(read_table(page, f"tbl{length}aa"), read_table(page, f"tbl{length}au"))
        for length in "M1"
    )
    table: dict[str, dict[str, tuple[float, float]]] = {}
    for instruction, row in full.items():
        if "v0.t" in instruction or not instruction.startswith("v") or not row:
            continue
        name = instruction.split()[0]
        if re.match(r"v[ls]s(e|seg\d+e)\d+", name) and not instruction.endswith("t3"):
            continue
        single = one.get(instruction, {})
        table.setdefault(name, {c: (v, single.get(c, v)) for c, v in row.items()})
    for suffix in (".vv", ".vf"):
        for wrong, same in SAME_COST.items():
            table[wrong + suffix] = dict(table[same + suffix])
    return table


def cell(value: tuple[float, float] | None) -> str:
    if value is None:
        return "-"
    full, one = value
    return f"{full:g}" if full == one else f"{full:g}/{one:g}"


def main() -> int:
    description, _, epilog = __doc__.partition("\n")
    parser = argparse.ArgumentParser(
        description=description,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("pages", type=Path, help="directory with the saved pages")
    parser.add_argument("costs", type=Path, help="directory for the tables, plugins/costs")
    args = parser.parse_args()
    args.costs.mkdir(parents=True, exist_ok=True)
    for core, page in PAGES.items():
        table = costs((args.pages / f"{page}.html").read_text())
        lines = [
            f"# {core}: measured reciprocal throughput in cycles, {SOURCE}/{page}/ "
            "(vl = VLMAX / vl = 1, one number if they are equal)",
            "\t".join(["mnemonic", *COLUMNS]),
        ]
        for name, row in sorted(table.items()):
            lines.append("\t".join([name, *(cell(row.get(c)) for c in COLUMNS)]))
        (args.costs / f"{core}.tsv").write_text("\n".join(lines) + "\n")
        print(core, len(table), "instructions")
    return 0


if __name__ == "__main__":
    sys.exit(main())

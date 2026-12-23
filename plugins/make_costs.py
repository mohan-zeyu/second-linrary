#!/usr/bin/env python3
"""Make the cost tables of the rvvcost plugin from the result pages of rvv-bench.

    for c in spacemit_x60 xuantie_c920v2 spacemit_x100 sifive_p870; do
      curl -o pages/$c.html https://camel-cdr.github.io/rvv-bench-results/$c/index.html; done
    python3 plugins/make_costs.py pages plugins/costs

The pages hold the reciprocal throughput of (nearly) every RVV instruction in cycles, measured on the core for each element width and
LMUL, once with full vectors (vl = VLMAX) and once with vl = 1.  Of either there are four tables, for the four combinations of tail and
mask policy.  Those with an agnostic tail are used, which is what compilers write; the mask policy makes no difference to instructions
without a mask, so there are two measurements of the same thing, and the smaller one is taken (the other one had a disturbance: a few
cells of the P870 differ by a factor of 5).  A cell "4.12/3" costs 4.12 cycles with full vectors and 3 with one element.

What the pages lack or have wrong, and what stands in for it:

 * vfnmacc, vfnmsac, vfnmadd, vfnmsub were run as if they were widening (no e64, no LMUL 8): the rows of vfmacc and vfmadd are used.
 * Strided and strided-segment accesses: the row with a general stride.
 * There are no indexed accesses on the pages; the plugin charges them like strided ones, a lower bound.
"""
import html
import os
import re
import sys

WIDTHS = [8, 16, 32, 64]
LMULS = ["mf8", "mf4", "mf2", "m1", "m2", "m4", "m8"]
COLUMNS = [f"e{w}{m}" for w in WIDTHS for m in LMULS]
CORES = {"x60": "spacemit_x60", "c920v2": "xuantie_c920v2", "x100": "spacemit_x100", "p870": "sifive_p870"}


def read_table(page, table_id):
    """{instruction as written on the page: {column: cycles}}"""
    s = page[page.find(f'id="{table_id}"'):]
    s = s[:s.find("</table>")]
    header = [html.unescape(x) for x in re.findall(r"<th>(.*?)</th>", s)][1:]
    rows = {}
    for r in re.findall(r"<tr>(<td>.*?)</tr>", s, flags=re.S):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<td>(.*?)</td>", r, flags=re.S)]
        rows[cells[0]] = {k: float(v) for k, v in zip(header, cells[1:]) if re.fullmatch(r"[\d.]+", v)}
    return rows


def smaller(a, b):
    """cell by cell the smaller value of two tables"""
    return {i: {c: min(t[i][c] for t in (a, b) if c in t.get(i, {})) for c in {**a.get(i, {}), **b.get(i, {})}} for i in {**a, **b}}


def main():
    pages, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    for core, page in CORES.items():
        text = open(os.path.join(pages, page + ".html")).read()
        full, one = (smaller(read_table(text, f"tbl{length}aa"), read_table(text, f"tbl{length}au")) for length in "M1")
        table = {}
        for instruction, row in full.items():
            if "v0.t" in instruction or not instruction.startswith("v") or not row:
                continue
            name = instruction.split()[0]
            if re.match(r"v[ls]s(e|seg\d+e)\d+", name) and not instruction.endswith("t3"):
                continue
            table.setdefault(name, {c: (v, one.get(instruction, {}).get(c, v)) for c, v in row.items()})
        for suffix in (".vv", ".vf"):
            for wrong, same in (("vfnmsac", "vfmacc"), ("vfnmacc", "vfmacc"), ("vfnmsub", "vfmadd"), ("vfnmadd", "vfmadd")):
                table[wrong + suffix] = dict(table[same + suffix])
        with open(os.path.join(out, core + ".tsv"), "w") as f:
            f.write(f"# {core}: measured reciprocal throughput in cycles, https://camel-cdr.github.io/rvv-bench-results/{page}/ "
                    "(vl = VLMAX / vl = 1, one number if they are equal)\n")
            f.write("mnemonic\t" + "\t".join(COLUMNS) + "\n")
            for name, row in sorted(table.items()):
                cells = [("-" if c not in row else f"{row[c][0]:g}" if row[c][0] == row[c][1] else f"{row[c][0]:g}/{row[c][1]:g}")
                         for c in COLUMNS]
                f.write(name + "\t" + "\t".join(cells) + "\n")
        print(core, len(table), "instructions")


if __name__ == "__main__":
    main()

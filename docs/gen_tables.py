#!/usr/bin/env python3
"""Regenerate every table in docs/*.md from results/*.csv (the single source of truth).

    python3 docs/gen_tables.py           rewrite the tables in place (between <!-- BEGIN Tn --> / <!-- END Tn -->)
    python3 docs/gen_tables.py --check   exit 1 if any table in the docs differs from what the CSVs give

No number in the reports is typed by hand: each table is produced here from a results file.
"""
import csv
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bench"))
import clay_calls  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(REPO, "results")


def load(name):
    path = os.path.join(RES, name)
    return list(csv.DictReader(open(path))) if os.path.exists(path) else []


def md(header, rows, align=None):
    align = align or ["---"] + ["---:"] * (len(header) - 1)
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join(align) + " |"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def f(x, nd=3):
    return "–" if x is None else f"{x:.{nd}f}"


def ratio(a, b):
    return "–" if a is None or b is None or b == 0 else f"{a / b:.1f}×"


# ---------------------------------------------------------------- estimated time of whole calls (bench/cycles.py)
CORES = {"x60": "X60", "c920v2": "C920v2", "x100": "X100", "p870": "P870"}
CYC = {}
for _r in load("cycles.csv"):
    CYC[tuple(_r[c] for c in ("operation", "k", "m", "w", "bytes", "devices", "packet", "offset")), _r["code"], _r["core"]] = _r
SHAPES = list(dict.fromkeys(k[0] for k in CYC))


def cyc(shape, code, core, column="cycles"):
    r = CYC.get((shape, code, core))
    return float(r[column]) if r else None


def shapes(operation, **want):
    """the measured calls with these properties, in the order of bench/cycles.py"""
    names = ("k", "m", "w", "bytes", "devices", "packet", "offset")
    return [s for s in SHAPES if s[0] == operation and all(str(v) == s[1 + names.index(n)] for n, v in want.items())]


def one(operation, **want):
    s = shapes(operation, **want)
    assert len(s) == 1, (operation, want, s)
    return s[0]


def size(n):
    n = int(n)
    return f"{n >> 20} MiB" if n % (1 << 20) == 0 else f"{n >> 10} KiB" if n % 1024 == 0 else f"{n:,} B"


def four(shape, a, b=None, nd=2, column="cycles"):
    """one number per core: the cost of code a per byte of data, or how many times faster than a the code b is"""
    out = []
    for core in CORES:
        x = cyc(shape, a, core, column)
        y = int(shape[1]) * int(shape[4]) if b is None else cyc(shape, b, core, column)
        out.append("–" if x is None or not y else f"{x / y:.{nd}f}" if x / y < 100 or nd == 0 else f"{x / y:.0f}")
    return " / ".join(out)


def span(shape, a, b, nd=1):
    q = [cyc(shape, a, c) / cyc(shape, b, c) for c in CORES if cyc(shape, a, c)]
    return "–" if not q else f"{min(q):.{nd}f} to {max(q):.{nd}f}"


E_HEAD = ["cycles per byte of data", "times faster than scalar code", "than the second round"]


def e_table(rows, first):
    return (md([*first, *E_HEAD], [[*label, four(s, "now"), four(s, "scalar", "now", 1), four(s, "round 2", "now")] for *label, s in rows],
               ["---"] * len(first) + ["---:"] * 3) +
            f"\n\nEach cell: {' / '.join(CORES.values())}. Source: `results/cycles.csv`.") if CYC else "_(results/cycles.csv missing)_"


def e1():
    """encoding"""
    rows = []
    for k, m in ((2, 2), (4, 2), (7, 3), (8, 3), (8, 4), (10, 4)):
        rows.append([f"Reed-Solomon w=8, {k}+{m}", "4 KiB", one("encode", k=k, m=m, w=8, bytes=4096)])
    for k, m, n in ((2, 1, 128), (2, 2, 512), (7, 3, 128), (7, 3, 512), (7, 3, 65536), (7, 3, 1 << 20), (10, 4, 1 << 20)):
        rows.append([f"Reed-Solomon w=8, {k}+{m}", size(n), one("encode", k=k, m=m, w=8, bytes=n)])
    for s in shapes("encode", w=16) + shapes("encode", w=32):
        rows.append([f"Reed-Solomon w={s[3]}, {s[1]}+{s[2]}" + (" (Swift)" if s[7] == "80" else ""), size(s[4]), s])
    for s in shapes("raid6"):
        rows.append([f"RAID-6 w={s[3]}, {s[1]}+2", size(s[4]), s])
    for s in shapes("local"):
        rows.append([f"Local parities w={s[3]}, {s[1]}+{s[2]}", size(s[4]), s])
    for s in shapes("schedule"):
        rows.append([f"Cauchy schedule w=8, {s[1]}+{s[2]}, packets of 2 KiB", size(s[4]), s])
    for s in shapes("bits"):
        rows.append([f"Cauchy bit matrix w=4, {s[1]}+{s[2]}, packets of 1 KiB (Swift)", size(s[4]), s])
    return e_table(rows, ["encode", "region"])


def lost(s):
    k = int(s[1])
    return ", ".join(f"D{d}" if int(d) < k else f"C{int(d) - k}" for d in s[5].split(","))


def e2():
    """decoding"""
    rows = [[f"w={s[3]}, {s[1]}+{s[2]}", size(s[4]), lost(s), s] for s in shapes("decode")]
    rows += [[f"w={s[3]}, {s[1]}+{s[2]}, `jerasure_matrix_dotprod`", size(s[4]), lost(s), s] for s in shapes("reconstruct")]
    rows += [[f"w={s[3]}, {s[1]}+{s[2]}, only the first one wanted", size(s[4]), lost(s), s] for s in shapes("repair")]
    rows += [[f"local parities w={s[3]}, {s[1]}+{s[2]}", size(s[4]), lost(s), s] for s in shapes("unlocal")]
    rows += [[f"Cauchy schedule w=8, {s[1]}+{s[2]}", size(s[4]), lost(s), s] for s in shapes("unschedule")]
    rows += [[f"Cauchy bit matrix w=4, {s[1]}+{s[2]}", size(s[4]), lost(s), s] for s in shapes("unbits")]
    return e_table(rows, ["decode", "region", "lost"])


def e3():
    """one region at a time"""
    rows = [[f"multiply-XOR w={s[3]}", size(s[4]), s] for s in shapes("multiply")]
    rows += [["XOR", size(s[4]), s] for s in shapes("xor")]
    rows += [[f"parity delta, {s[1]}+{s[2]}, w={s[3]}", size(s[4]), s] for s in shapes("delta")]
    return e_table(rows, ["one source, one destination", "region"])


def e4():
    """where the time of an encoder goes"""
    if not CYC:
        return "_(results/cycles.csv missing)_"
    rows = []
    s = one("encode", k=7, m=3, w=8, bytes=1 << 20)
    data = int(s[1]) * int(s[4])
    for core, name in CORES.items():
        for code, label in (("round 2", "second round"), ("now", "now")):
            v = [cyc(s, code, core, c) / data for c in ("cycles", "vload", "vstore", "varith", "scalar_memory", "scalar_other")]
            rows.append([name, label, *[f"{x:.2f}" for x in v], f"{1024 * cyc(s, code, core, 'l1_misses') / data:.0f}",
                         f"{cyc(s, code, core, 'dram_bytes') / data:.2f}"])
    return md(["core", "code", "cycles per byte", "vector loads", "vector stores", "vector arithmetic", "scalar loads and stores", "other scalar",
               "L1 misses per KiB", "bytes from and to DRAM per byte"], rows, ["---", "---"] + ["---:"] * 8)


def e5():
    """ISA-L's assembly in estimated cycles"""
    rows = [[f"{s[1]}+{s[2]}", size(s[4]), four(s, "isa-l"), four(s, "now"), four(s, "isa-l", "now")] for s in shapes("encode", w=8)]
    return md(["code", "region", "ISA-L, cycles per byte of data", "jerasure on this gf-complete", "times faster than ISA-L"], rows,
              ["---", "---:"] + ["---:"] * 3)


def e7():
    """whole operations of Ceph's clay code, put together from the calls that they consist of"""
    if not CYC:
        return "_(results/cycles.csv missing)_"
    rows = []
    for k, m, d, chunk in clay_calls.CODES:
        for what in ("encode", "repair"):
            planes, count = clay_calls.calls(what, k, m, d)
            n = chunk // planes

            def total(code, core):
                return sum(times * cyc(("clay", str(a), str(b), "8", str(n), lost_, "0", "0"), code, core) for (a, b, lost_), times in count.items())
            pairs = sum(times for (a, _, _), times in count.items() if a == 2)
            rows.append([f"{k}+{m}, d = {d}, {size(chunk)}", {"encode": "encode", "repair": "repair one"}[what], f"{sum(count.values()) - pairs} + {pairs} calls, {size(n)}",
                         " / ".join(f"{total('now', c) / (k * chunk):.2f}" for c in CORES),
                         *[" / ".join(f"{total(code, c) / total('now', c):.{nd}f}" for c in CORES) for code, nd in (("scalar", 1), ("round 2", 2))]])
    return md(["clay code, chunk", "operation", "calls for k+m and for pairs, region", *E_HEAD], rows, ["---"] * 3 + ["---:"] * 3)


def geo(values):
    p = 1.0
    for x in values:
        p *= x ** (1 / len(values))
    return p


def e6():
    """does the conclusion depend on how much the units of a core overlap, or on the compiler?"""
    rows = []
    many = [s for s in SHAPES if s[0] not in ("multiply", "xor", "delta", "clay")]
    for core, name in CORES.items():
        def q(a, b, column="cycles"):
            v = [cyc(s, a, core, column) / cyc(s, b, core, column) for s in many if cyc(s, a, core)]
            return f"{geo(v):.2f} ({min(v):.2f} to {max(v):.2f})"
        rows.append([name, q("round 2", "now"), q("round 2", "now", "cycles_overlapped"), q("scalar", "now"), q("scalar", "now", "cycles_overlapped"),
                     q("now, clang", "now")])
    n = len(many)
    return md(["core", "second round / now, one after the other", "with perfect overlap", "scalar / now, one after the other", "with perfect overlap",
               "clang 18 / GCC 14"], rows) + f"\n\nGeometric mean, smallest and largest ratio of the {n} calls in E1 and E2."


# ---------------------------------------------------------------- region counts
REG = load("instructions_regions.csv")


def reg(build, w, method="DEFAULT", xr="1", n="1048576", vlen="-"):
    for r in REG:
        if (r["build"], r["w"], r["method"], r["xor"], r["bytes"], str(r["vlen"])) == (build, str(w), method, str(xr), str(n), str(vlen)):
            return float(r["insns_per_byte"])
    return None


def t1():
    """region kernels, 1 MiB, insns/byte"""
    rows = []
    for (w, m, xr, label) in [(4, "DEFAULT", 0, "w=4 multiply"), (4, "DEFAULT", 1, "w=4 multiply-xor"),
                              (8, "DEFAULT", 0, "w=8 multiply"), (8, "DEFAULT", 1, "w=8 multiply-xor"),
                              (16, "DEFAULT", 0, "w=16 multiply"), (16, "DEFAULT", 1, "w=16 multiply-xor"),
                              (32, "DEFAULT", 0, "w=32 multiply"), (32, "DEFAULT", 1, "w=32 multiply-xor"),
                              (8, "XOR", 1, "region XOR (gf_multby_one)")]:
        s = reg("rv-scalar-gcc", w, m, xr)
        v = [reg("rv-rvv-gcc", w, m, xr, vlen=L) for L in (128, 256, 512, 1024)]
        rows.append([label, f(s), *[f(x) for x in v], ratio(s, v[0]), ratio(s, v[1]), ratio(s, v[2])])
    return md(["kernel (GF_MULT_DEFAULT path)", "scalar", "RVV 128", "RVV 256", "RVV 512", "RVV 1024",
               "fewer @128", "fewer @256", "fewer @512"], rows)


def t1b():
    """size dependence at VLEN 256"""
    rows = []
    for (w, m) in [(8, "DEFAULT"), (16, "DEFAULT"), (32, "DEFAULT"), (8, "XOR")]:
        for n in ("4096", "65536", "1048576"):
            s = reg("rv-scalar-gcc", w, m, 1, n)
            v = reg("rv-rvv-gcc", w, m, 1, n, 256)
            rows.append([f"{'XOR' if m == 'XOR' else 'w=%d multiply-xor' % w}", f"{int(n) // 1024} KiB", f(s), f(v), ratio(s, v)])
    return md(["kernel", "region", "scalar", "RVV 256", "fewer"], rows, ["---", "---:", "---:", "---:", "---:"])


def t7():
    """compiler comparison"""
    rows = []
    for (w, m, xr) in [(4, "DEFAULT", 1), (8, "DEFAULT", 1), (16, "DEFAULT", 1), (32, "DEFAULT", 1), (8, "XOR", 1)]:
        row = [("XOR" if m == "XOR" else f"w={w} multiply-xor")]
        row += [f(reg("rv-scalar-gcc", w, m, xr)), f(reg("rv-scalar-clang", w, m, xr))]
        for L in (128, 256, 512):
            row += [f(reg("rv-rvv-gcc", w, m, xr, vlen=L)), f(reg("rv-rvv-clang", w, m, xr, vlen=L))]
        rows.append(row)
    return md(["kernel", "scalar GCC 14", "scalar clang 18", "RVV128 GCC", "RVV128 clang", "RVV256 GCC", "RVV256 clang",
               "RVV512 GCC", "RVV512 clang"], rows)


# ---------------------------------------------------------------- jerasure counts
JER = load("instructions_jerasure.csv")


def jer(build, tech, k, m, w, chunk, phase, vlen="-", rows=JER):
    for r in rows:
        if (r["build"], r["technique"], r["k"], r["m"], r["w"], r["chunk"], r["phase"], str(r["vlen"])) == \
                (build, tech, str(k), str(m), str(w), str(chunk), phase, str(vlen)):
            return float(r["insns_per_data_byte"])
    return None


def t2():
    rows = []
    for tech, w in [("reed_sol_van", 8)]:
        for (k, m) in [(2, 2), (4, 2), (7, 3), (8, 3), (10, 4)]:
            for ph in ("enc", "dec"):
                s = jer("rv-scalar-gcc", tech, k, m, w, 1 << 20, ph)
                v = [jer("rv-rvv-gcc", tech, k, m, w, 1 << 20, ph, L) for L in (128, 256, 512)]
                rows.append([f"RS-Vandermonde w=8 ({k}+{m})", {"enc": "encode", "dec": "decode"}[ph], f(s, 2),
                             *[f(x, 2) for x in v], ratio(s, v[0]), ratio(s, v[1]), ratio(s, v[2])])
    for (k, m, w) in [(4, 2, 16), (7, 3, 16), (4, 2, 32), (7, 3, 32)]:
        for ph in ("enc", "dec"):
            s = jer("rv-scalar-gcc", "reed_sol_van", k, m, w, 1 << 20, ph)
            v = [jer("rv-rvv-gcc", "reed_sol_van", k, m, w, 1 << 20, ph, L) for L in (128, 256, 512)]
            rows.append([f"RS-Vandermonde w={w} ({k}+{m})", {"enc": "encode", "dec": "decode"}[ph], f(s, 2),
                         *[f(x, 2) for x in v], ratio(s, v[0]), ratio(s, v[1]), ratio(s, v[2])])
    for ph in ("enc", "dec"):
        s = jer("rv-scalar-gcc", "reed_sol_r6_op", 4, 2, 8, 1 << 20, ph)
        v = [jer("rv-rvv-gcc", "reed_sol_r6_op", 4, 2, 8, 1 << 20, ph, L) for L in (128, 256, 512)]
        rows.append(["RAID-6 reed_sol_r6_op (4+2)", {"enc": "encode", "dec": "decode"}[ph], f(s, 2),
                     *[f(x, 2) for x in v], ratio(s, v[0]), ratio(s, v[1]), ratio(s, v[2])])
    for (k, m) in [(2, 2), (4, 2), (7, 3), (8, 3), (10, 4)]:
        for ph in ("enc", "dec"):
            s = jer("rv-scalar-gcc", "cauchy_good", k, m, 8, 1 << 20, ph)
            v = [jer("rv-rvv-gcc", "cauchy_good", k, m, 8, 1 << 20, ph, L) for L in (128, 256, 512)]
            rows.append([f"cauchy_good w=8 ps=2048 ({k}+{m})", {"enc": "encode", "dec": "decode"}[ph], f(s, 2),
                         *[f(x, 2) for x in v], ratio(s, v[0]), ratio(s, v[1]), ratio(s, v[2])])
    return md(["technique (k+m), 1 MiB chunks", "phase", "scalar", "RVV 128", "RVV 256", "RVV 512",
               "fewer @128", "fewer @256", "fewer @512"], rows, ["---", "---"] + ["---:"] * 7)


def t2b():
    """chunk-size dependence, RS 7+3 and cauchy 7+3 at VLEN 256"""
    rows = []
    for tech in ("reed_sol_van", "cauchy_good"):
        for chunk in (4096, 65536, 1 << 20):
            for ph in ("enc", "dec"):
                s = jer("rv-scalar-gcc", tech, 7, 3, 8, chunk, ph)
                v = jer("rv-rvv-gcc", tech, 7, 3, 8, chunk, ph, 256)
                ps = "" if tech == "reed_sol_van" else f", ps={min(2048, chunk // 8)}"
                rows.append([f"{tech} (7+3{ps})", f"{chunk // 1024} KiB", {"enc": "encode", "dec": "decode"}[ph], f(s, 2), f(v, 2), ratio(s, v)])
    return md(["technique", "chunk", "phase", "scalar", "RVV 256", "fewer"], rows, ["---", "---:", "---", "---:", "---:", "---:"])


# ---------------------------------------------------------------- cross-ISA
XR = load("instructions_regions_other_isa.csv")
XJ = load("instructions_jerasure_other_isa.csv")


def t4():
    builds = [("x86-scalar", "-", "x86-64 scalar"), ("x86-sse", "-", "x86-64 SSSE3/PCLMUL"), ("a64-scalar", "-", "AArch64 scalar"),
              ("a64-neon", "-", "AArch64 NEON"), ("rv-scalar-gcc", "-", "riscv64 scalar"), ("rv-rvv-gcc", "128", "riscv64 RVV 128"),
              ("rv-rvv-gcc", "256", "riscv64 RVV 256"), ("rv-rvv-gcc", "512", "riscv64 RVV 512")]

    def xr(b, vl, w, m):
        for r in XR:
            if (r["build"], str(r["vlen"]), r["w"], r["method"], r["xor"]) == (b, vl, str(w), m, "1"):
                return float(r["insns_per_byte"])

    def xj(b, vl, t, k, m, ph):
        for r in XJ:
            if (r["build"], str(r["vlen"]), r["technique"], r["k"], r["m"], r["phase"]) == (b, vl, t, str(k), str(m), ph):
                return float(r["insns_per_data_byte"])
    rows = []
    for b, vl, label in builds:
        rows.append([label, f(xr(b, vl, 8, "DEFAULT")), f(xr(b, vl, 16, "DEFAULT")), f(xr(b, vl, 32, "DEFAULT")), f(xr(b, vl, 8, "XOR")),
                     f(xj(b, vl, "reed_sol_van", 7, 3, "enc"), 2), f(xj(b, vl, "reed_sol_van", 7, 3, "dec"), 2),
                     f(xj(b, vl, "cauchy_good", 7, 3, "enc"), 2), f(xj(b, vl, "cauchy_good", 7, 3, "dec"), 2)])
    return md(["build (same sources, GCC)", "w=8 mul-xor", "w=16 mul-xor", "w=32 mul-xor", "XOR",
               "RS 7+3 enc", "RS 7+3 dec", "cauchy 7+3 enc", "cauchy 7+3 dec"], rows)


# ---------------------------------------------------------------- native x86 timing
NT = load("native_x86.csv")


def t5():
    """native x86 wall-clock next to the x86 instruction-count ratio of the same benchmark"""
    def xr(b, w, m):
        for r in XR:
            if (r["build"], r["w"], r["method"], r["xor"]) == (b, str(w), m, "1"):
                return float(r["insns_per_byte"])

    def xj(b, t, ph):
        for r in XJ:
            if (r["build"], r["technique"], r["k"], r["m"], r["phase"]) == (b, t, "7", "3", ph):
                return float(r["insns_per_data_byte"])
    keys = {"region multiply-xor w=8 1 MiB": ("r", 8, "DEFAULT"), "region multiply-xor w=16 1 MiB": ("r", 16, "DEFAULT"),
            "region multiply-xor w=32 1 MiB": ("r", 32, "DEFAULT"), "region XOR 1 MiB": ("r", 8, "XOR")}
    rows = []
    for r in NT:
        k = keys.get(r["bench"])
        if k:
            s, v = xr("x86-scalar", k[1], k[2]), xr("x86-sse", k[1], k[2])
        else:
            t = "reed_sol_van" if "reed_sol_van" in r["bench"] else "cauchy_good"
            ph = "enc" if r["bench"].endswith("encode") else "dec"
            s, v = xj("x86-scalar", t, ph), xj("x86-sse", t, ph)
        rows.append([r["bench"], f"{float(r['x86_scalar_MBps']):.0f} ({r['scalar_range']})", f"{float(r['x86_sse_MBps']):.0f} ({r['sse_range']})",
                     r["speedup"], ratio(s, v)])
    host = NT[0]["host"] if NT else ""
    return (md(["benchmark (native x86-64, one pinned thread)", "scalar MB/s (min–max)", "SSSE3 MB/s (min–max)",
                "time ratio", "instruction ratio (T4)"], rows) +
            f"\n\nHost: {host}; median of {NT[0]['runs']} interleaved runs per build." if rows else "_(results/native_x86.csv missing)_")


# ---------------------------------------------------------------- rvvclass
CL = load("instruction_classes.csv")


def t6():
    rows = []
    for r in CL:
        if r["build"] != "rv-rvv-gcc" and r["bench"] != "w8-DEFAULT-xor1":
            continue
        tot = float(r["per_byte_total"])
        cls = ["scalar", "vsetvl", "vload", "vstore", "vgather", "valu"]
        rows.append([r["build"].replace("rv-rvv-", ""), r["vlen"], r["bench"].replace("-DEFAULT", "").replace("-", " "), f(tot)] +
                    [f"{float(r[c]):.3f} ({100 * float(r[c]) / tot:.0f}%)" for c in cls])
    rows.sort(key=lambda x: (x[0], x[2], int(x[1])))
    return md(["build", "VLEN", "kernel", "total/byte", "scalar", "vsetvl", "vector load", "vector store", "vrgather", "other vector"], rows,
              ["---", "---:", "---"] + ["---:"] * 7)


# ---------------------------------------------------------------- correctness
def t9():
    rows = []
    c1 = load("region_kernels.csv")
    if c1:
        hashes = defaultdict(set)
        for r in c1:
            hashes[(r["w"], r["method"])].add(r["hash"])
        cfgs = len({(r["build"], r["vlen"], r["rvv_env"]) for r in c1})
        bad = sum(r["mismatches"] != "0" or r["rc"] != "0" for r in c1)
        rows.append(["C1 region multiply vs GF_MULT_SHIFT oracle (w=4/8/16/32, all methods)",
                     f"{cfgs} build×VLEN×env configurations, {len(c1)} method runs",
                     f"{sum(float(r['bytes_compared']) for r in c1):.2e} bytes",
                     f"{bad} failing runs; {sum(len(v) > 1 for v in hashes.values())} diverging output hashes"])
    c1x = load("region_kernels_exhaustive.csv")
    if c1x:
        hx = defaultdict(set)
        for r in c1x:
            hx[(r["w"], r["method"])].add(r["hash"])
        rows.append(["C1x exhaustive multipliers, DEFAULT path (w=16: all 65,536; w=32: 65,536 random), PLAN §7",
                     f"{len({(r['build'], r['vlen'], r['rvv_env']) for r in c1x})} configurations, {len(c1x)} runs",
                     f"{sum(float(r['bytes_compared']) for r in c1x):.2e} bytes",
                     f"{sum(r['mismatches'] != '0' or r['rc'] != '0' for r in c1x)} failing runs; {sum(len(v) > 1 for v in hx.values())} diverging output hashes"])
    c2 = load("gf_unit.csv")
    if c2:
        rows.append(["C2 gf-complete's own suite (gf_methods -A -U lines = make check), w=4..128",
                     f"{len(c2)} gf_unit runs", "–", f"{sum(r['rc'] != '0' or r['unexpected_output_lines'] != '0' for r in c2)} failing"])
    c3 = load("jerasure_examples.csv")
    if c3:
        n = [r for r in c3 if r["build"] != "rv-scalar-gcc"]
        rows.append(["C3 jerasure Examples, stdout vs scalar build", f"{len(n)} runs ({len({r['example'] + r['args'] for r in n})} programs/args)",
                     "full stdout", f"{sum(r['identical_to_scalar'] != 'yes' or r['rc'] != '0' for r in n)} differing"])
    c4 = load("encoder_decoder.csv")
    if c4:
        rows.append(["C4 encoder/decoder file round trip, 10 techniques, 2 erasure patterns", f"{len(c4)} round trips", "3,000,017-byte file",
                     f"{sum(r['restored_sha256_matches'] != 'yes' for r in c4)} failing"])
    c5 = load("isal_oracle.csv")
    if c5:
        rows.append(["C5 Intel ISA-L oracle (gf_mul, RS encode vs ISA-L base and ISA-L RVV, interop decode)", f"{len(c5)} checks",
                     f"{sum(float(r['bytes_compared']) for r in c5 if r['bytes_compared'] != '-'):.2e} bytes",
                     f"{sum(int(r['mismatches']) for r in c5)} mismatches"])
    c6 = load("liberasurecode_oracle.csv")
    if c6:
        rows.append(["C6 liberasurecode built-in GF(2^16) oracle", f"{len(c6)} checks",
                     f"{sum(float(r['elements_compared']) for r in c6):.2e} elements", f"{sum(int(r['mismatches']) for r in c6)} mismatches"])
    c7 = load("swift_liberasurecode_suite.csv")
    if c7:
        runs = {(r["build"], r["cpu"], r["rvv"]) for r in c7}
        jcases = sum(int(r["pass"]) for r in c7 if r["program"] == "liberasurecode_test" and r["backend"].startswith("jerasure"))
        ci = load("swift_interoperability.csv")
        rows.append(["C7 liberasurecode / OpenStack Swift end to end (upstream test suite + Swift-shaped policies)",
                     f"{len(runs)} build×CPU×dispatch runs; {jcases} jerasure-backend suite cases; {len(ci)} interop rows",
                     "fragments, objects", f"{sum(r['status'] != 'PASS' for r in c7)} failing suite rows"])
    c8 = load("robustness.csv")
    if c8:
        rows.append(["C8 robustness (UBSan trap, no-V fallback, first call of a process, no V outside src/rvv)", f"{len(c8)} checks", "–",
                     f"{sum(r['result'] != 'pass' for r in c8)} failing"])
    c10 = load("jerasure_upstream.csv")
    if c10:
        rows.append(["C10 every region function of jerasure vs upstream's jerasure on scalar code (random shapes, alignments, erasures)",
                     f"{len(c10)} runs: {len({r['build'] for r in c10})} builds, {len({r['situation'] for r in c10})} situations",
                     f"{sum(int(r['comparisons']) for r in c10):,} comparisons", f"{sum(r['rc'] != '0' or r['failed'] != '0' for r in c10)} failing runs"])
    c12 = load("region_functions.csv")
    if c12:
        rows.append(["C12 the functions of gf-complete for many regions, called directly, vs a bit-serial reference",
                     f"{len(c12)} runs: the same builds and situations", f"{sum(int(r['comparisons']) for r in c12):,} comparisons",
                     f"{sum(r['rc'] != '0' or r['failed'] != '0' for r in c12)} failing runs"])
    c11 = load("threads.csv")
    if c11:
        def t(code):
            rs = [r for r in c11 if r["code"] == code and r["check"].startswith("4 threads")]
            return sum(int(r["failing"]) for r in rs), sum(int(r["processes"]) for r in rs)
        rows.append(["C11 first calls of four threads at once", f"{t('now')[1]} processes", "–",
                     f"{t('now')[0]} failing; second round, as a control: {t('round 2')[0]} of {t('round 2')[1]}"])
    ce = load("ceph_build.csv")
    if ce:
        rows.append(["Ceph CMake emulation (patched Ceph jerasure CMakeLists.txt, riscv64)",
                     f"{sum(r['config'].startswith('patched') and r['result'] in ('pass', 'FAIL') for r in ce)} checks", "–",
                     f"{sum(r['config'].startswith('patched') and r['result'] == 'FAIL' for r in ce)} failing"])
    return md(["check", "scope", "compared", "result"], rows, ["---", "---", "---:", "---"])


def t12():
    """C10 and C12 per build and situation"""
    direct = {(r["build"], r["situation"]): r for r in load("region_functions.csv")}
    rows = []
    for r in load("jerasure_upstream.csv"):
        cpu = (r["situation"].replace("vlen=", "VLEN ").replace(" rvv_ta_all_1s=true rvv_ma_all_1s=true", ", agnostic elements all ones")
               .replace(" rvv_vl_half_avl=true", ", vl = AVL/2 where allowed"))
        d = direct[r["build"], r["situation"]]
        rows.append([r["build"], cpu, r["one_pass_kernels"], f"{int(r['comparisons']):,}", r["failed"], f"{int(d['comparisons']):,}", d["failed"]])
    return md(["build", "CPU", "one-pass kernels", "C10: comparisons", "failed", "C12: comparisons", "failed"], rows, ["---"] * 3 + ["---:"] * 4)


def t13():
    """C11: processes with a failure"""
    rows = {}
    for r in load("threads.csv"):
        b = "riscv64" if "rv-rvv" in r["build"] else r["build"].replace(" native", "")
        rows.setdefault((b, r["check"].replace("vlen=", "VLEN ")), {})[r["code"]] = f"{r['failing']} of {r['processes']}"
    return md(["build", "check", "second round", "now"], [[b, c, v.get("round 2", "–"), v.get("now", "–")] for (b, c), v in rows.items()],
              ["---", "---", "---:", "---:"])


FUNCTIONS = {"encode": "`jerasure_matrix_encode`", "decode": "`jerasure_matrix_decode`", "raid6": "`reed_sol_r6_encode`", "schedule": "`jerasure_schedule_encode`",
             "unschedule": "`jerasure_schedule_decode_lazy`", "bits": "`jerasure_bitmatrix_encode`", "unbits": "`jerasure_bitmatrix_decode`", "multiply": "`galois_wNN_region_multiply`",
             "xor": "`galois_region_xor`", "parity": "`jerasure_do_parity`", "double": "`reed_sol_galois_wNN_region_multby_2`", "vandermonde": "`reed_sol_vandermonde_coding_matrix`",
             "cauchy": "`cauchy_good_general_coding_matrix`", "invert": "`jerasure_invert_matrix`", "smart": "`jerasure_smart_bitmatrix_to_schedule`",
             "dumb": "`jerasure_dumb_bitmatrix_to_schedule`", "cache": "`jerasure_generate_schedule_cache`"}


def t14():
    """calls on x86-64 and AArch64: upstream's library and this one"""
    counts = {(r["isa"], tuple(r["arguments"].split())): (int(r["upstream"]), int(r["now"])) for r in load("instructions_upstream.csv")}
    calls = sorted({a for _, a in counts}, key=lambda a: (list(FUNCTIONS).index(a[0]), int(a[3]), int(a[1]), int(a[4]), a[5:]))
    rows = []
    for a in calls:
        what = [] if a[0] in ("multiply", "xor", "double") else [f"{a[1]}+{a[2]}"] if a[0] != "parity" else [f"k = {a[1]}"]
        what += [] if a[0] in ("xor", "parity") else [f"w = {a[3]}"]
        what += [size(int(a[4]))] if a[0] in ("encode", "decode", "raid6", "schedule", "unschedule", "bits", "unbits", "multiply", "xor", "parity", "double") else []
        what += [f"lost: {lost(a[:5] + a[6:7])}"] if a[0] in ("decode", "unschedule", "unbits") else []
        cells = []
        for isa in ("x86", "a64"):
            old, new = counts[isa, a]
            cells += [f"{old:,}", f"{new:,}", f"{new / old:.2f}"]
        rows.append([FUNCTIONS[a[0]], ", ".join(what), *cells])
    return md(["function", "call", "x86-64: upstream", "now", "ratio", "AArch64: upstream", "now", "ratio"], rows, ["---"] * 2 + ["---:"] * 6)


def t9b():
    """C1 per (w, method): one hash for all configurations"""
    c1 = load("region_kernels.csv")
    groups = defaultdict(list)
    for r in c1:
        groups[(int(r["w"]), r["method"])].append(r)
    rows = []
    for (w, m), rs in sorted(groups.items()):
        rows.append([w, m, len(rs), f"{sum(float(r['bytes_compared']) for r in rs):.2e}", sum(int(r["mismatches"]) for r in rs),
                     ", ".join(sorted({r["hash"] for r in rs}))])
    return md(["w", "method", "configurations", "bytes compared", "mismatches", "output hash (all configurations)"], rows,
              ["---:", "---", "---:", "---:", "---:", "---"])


def t9c():
    """C1x per (w, multiplier set): one hash for all configurations"""
    c1x = load("region_kernels_exhaustive.csv")
    groups = defaultdict(list)
    for r in c1x:
        groups[(int(r["w"]), r["method"])].append(r)
    rows = []
    for (w, m), rs in sorted(groups.items()):
        rows.append([w, m.replace("DEFAULT/", ""), rs[0]["multipliers"], len(rs), f"{sum(float(r['bytes_compared']) for r in rs):.2e}",
                     sum(int(r["mismatches"]) for r in rs), ", ".join(sorted({r["hash"] for r in rs}))])
    return md(["w", "multiplier set", "multipliers", "configurations", "bytes compared", "mismatches", "output hash (all configurations)"], rows,
              ["---:", "---", "---:", "---:", "---:", "---:", "---"])


def t10():
    """Ceph emulation summary"""
    ce = load("ceph_build.csv")
    rows = []
    for cfg in ("patched", "unpatched", "patched-debug"):
        rs = [r for r in ce if r["config"] == cfg]
        info = {r["check"]: r["detail"] for r in rs if r["result"] == "info"}
        npass = sum(r["result"] == "pass" for r in rs)
        nfail = sum(r["result"] == "FAIL" for r in rs)
        other = [f"{r['check']}: {r['result']}" for r in rs if r["result"] not in ("pass", "FAIL", "info")]
        rows.append([cfg, info.get("RVV objects in jerasure_vendored", "–"),
                     info.get("non-RVV gf-complete objects containing V instructions", "–").split(":")[0],
                     f"{npass} pass / {nfail} fail", "; ".join(other) or "–"])
    return md(["Ceph CMakeLists.txt", "RVV objects", "other gf-complete objects with V instructions", "runs", "notes"], rows,
              ["---", "---:", "---:", "---", "---"])


def t11():
    """ISA-L (RVV assembly / C base code) vs jerasure on this gf-complete, RS encode"""
    ic = load("isal_compare.csv")

    def g(lib, k, m, chunk, cpu):
        for r in ic:
            if (r["library"], r["k"], r["m"], r["chunk"], r["cpu"]) == (lib, str(k), str(m), str(chunk), str(cpu)):
                return float(r["insns_per_data_byte"])
        return None
    rows = []
    for chunk, label in ((1 << 20, "1 MiB"), (4096, "4 KiB")):
        for (k, m) in [(2, 2), (4, 2), (7, 3), (8, 3), (10, 4)]:
            a = [g("isa-l", k, m, chunk, c) for c in ("nov", 128, 256, 512)]
            b = [g("jerasure+gf-complete", k, m, chunk, c) for c in ("nov", 128, 256, 512)]
            rows.append([f"{k}+{m}, {label}", f(a[0], 2), *[f(x) for x in a[1:]], f(b[0], 2), *[f(x) for x in b[1:]],
                         *["–" if x is None or y is None else f"{x / y:.2f}" for x, y in zip(a[1:], b[1:])]])
    return md(["RS encode (k+m, chunk)", "ISA-L no V", "ISA-L RVV 128", "256", "512", "this work no V", "this work RVV 128", "256", "512",
               "ISA-L / this work @128", "@256", "@512"], rows)


def th():
    """README headline table: estimated time of typical calls"""
    if not CYC:
        return "_(results/cycles.csv missing)_"
    calls = [("Ceph `reed_sol_van` 7+3, 4 KiB: encode", one("encode", k=7, m=3, w=8, bytes=4096)),
             ("the same, 1 MiB", one("encode", k=7, m=3, w=8, bytes=1 << 20)),
             ("the same, 4 KiB, three data devices lost: decode", one("decode", k=7, m=3, w=8, bytes=4096, devices="0,1,2")),
             ("Ceph `reed_sol_van` 4+2, 4 KiB: encode", one("encode", k=4, m=2, w=8, bytes=4096)),
             ("Ceph `reed_sol_r6_op` 4+2, 4 KiB: encode", one("raid6", k=4, w=8)),
             ("Ceph `cauchy_good` 7+3, 1 MiB: encode", one("schedule", k=7, m=3, bytes=1 << 20)),
             ("Swift `jerasure_rs_vand` 10+4, 1 MiB segment: encode", one("encode", k=10, m=4, w=16, offset=80)),
             ("the same: rebuild one fragment", one("reconstruct", k=10, m=4, w=16))]
    rows = [[label, " → ".join(f"{cyc(s, c, 'x60') / (int(s[1]) * int(s[4])):.2f}" for c in ("scalar", "round 2", "now")),
             span(s, "scalar", "now"), span(s, "round 2", "now")] for label, s in calls]
    return md(["call", "X60, cycles per byte of data: scalar → second round → now", "times faster than scalar code, four cores", "than the second round"], rows)


TABLES = {"TH": th, "E1": e1, "E2": e2, "E3": e3, "E4": e4, "E5": e5, "E6": e6, "E7": e7, "T1": t1, "T1b": t1b, "T2": t2, "T2b": t2b, "T4": t4, "T5": t5, "T6": t6, "T7": t7, "T9": t9, "T9b": t9b, "T9c": t9c, "T10": t10, "T11": t11, "T12": t12, "T13": t13, "T14": t14}
DOCS = ["docs/performance-report.md", "docs/correctness-report.md", "docs/integration.md", "README.md"]


def main():
    check = "--check" in sys.argv
    stale = []
    for d in DOCS:
        p = os.path.join(REPO, d)
        if not os.path.exists(p):
            continue
        s = open(p).read()
        new = s
        for name, fn in TABLES.items():
            pat = re.compile(rf"(<!-- BEGIN {name} -->\n)(.*?)(<!-- END {name} -->)", re.S)
            if pat.search(new):
                new = pat.sub(lambda m: m.group(1) + fn() + "\n" + m.group(3), new)
        if new != s:
            stale.append(d)
            if not check:
                open(p, "w").write(new)
    if check:
        if stale:
            print("stale tables in:", ", ".join(stale))
            sys.exit(1)
        print("all tables match results/")
    else:
        print("updated:", ", ".join(stale) if stale else "nothing (already current)")


if __name__ == "__main__":
    main()

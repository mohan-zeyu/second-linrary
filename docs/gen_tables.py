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


# ---------------------------------------------------------------- region counts
REG = load("region_counts.csv")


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


def t8():
    """LMUL / unroll sweep"""
    rows = []
    for comp in ("gcc", "clang"):
        for (tag, label) in [("-m1u1", "LMUL 1, no unroll"), ("", "LMUL 1, unroll 2 (default)"), ("-m2", "LMUL 2"), ("-m4", "LMUL 4")]:
            b = f"rv-rvv-{comp}{tag}"
            row = [f"{'GCC 14' if comp == 'gcc' else 'clang 18'}: {label}"]
            for w in (8, 16):
                row += [f(reg(b, w, "DEFAULT", 1, vlen=L)) for L in (128, 256, 512)]
            rows.append(row)
    return md(["build", "w=8 @128", "w=8 @256", "w=8 @512", "w=16 @128", "w=16 @256", "w=16 @512"], rows)


# ---------------------------------------------------------------- jerasure counts
JER = load("jerasure_counts.csv")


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
XR = load("xisa_region_counts.csv")
XJ = load("xisa_jerasure_counts.csv")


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
NT = load("native_x86_timing.csv")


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
            f"\n\nHost: {host}; median of {NT[0]['runs']} interleaved runs per build." if rows else "_(results/native_x86_timing.csv missing)_")


# ---------------------------------------------------------------- rvvclass
CL = load("rvvclass.csv")


def t6():
    rows = []
    for r in CL:
        if r["build"] not in ("rv-rvv-gcc", "rv-rvv-clang-m2", "rv-rvv-clang-m4", "rv-rvv-clang-m1u1", "rv-rvv-clang"):
            continue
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
    c1 = load("c1_region_check.csv")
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
    c1x = load("c1x_exhaustive.csv")
    if c1x:
        hx = defaultdict(set)
        for r in c1x:
            hx[(r["w"], r["method"])].add(r["hash"])
        rows.append(["C1x exhaustive multipliers, DEFAULT path (w=16: all 65,536; w=32: 65,536 random), PLAN §7",
                     f"{len({(r['build'], r['vlen'], r['rvv_env']) for r in c1x})} configurations, {len(c1x)} runs",
                     f"{sum(float(r['bytes_compared']) for r in c1x):.2e} bytes",
                     f"{sum(r['mismatches'] != '0' or r['rc'] != '0' for r in c1x)} failing runs; {sum(len(v) > 1 for v in hx.values())} diverging output hashes"])
    c2 = load("c2_gf_unit.csv")
    if c2:
        rows.append(["C2 gf-complete's own suite (gf_methods -A -U lines = make check), w=4..128",
                     f"{len(c2)} gf_unit runs", "–", f"{sum(r['rc'] != '0' or r['unexpected_output_lines'] != '0' for r in c2)} failing"])
    c3 = load("c3_examples.csv")
    if c3:
        n = [r for r in c3 if r["build"] != "rv-scalar-gcc"]
        rows.append(["C3 jerasure Examples, stdout vs scalar build", f"{len(n)} runs ({len({r['example'] + r['args'] for r in n})} programs/args)",
                     "full stdout", f"{sum(r['identical_to_scalar'] != 'yes' or r['rc'] != '0' for r in n)} differing"])
    c4 = load("c4_roundtrip.csv")
    if c4:
        rows.append(["C4 encoder/decoder file round trip, 10 techniques, 2 erasure patterns", f"{len(c4)} round trips", "3,000,017-byte file",
                     f"{sum(r['restored_sha256_matches'] != 'yes' for r in c4)} failing"])
    c5 = load("c5_isal_oracle.csv")
    if c5:
        rows.append(["C5 Intel ISA-L oracle (gf_mul, RS encode vs ISA-L base and ISA-L RVV, interop decode)", f"{len(c5)} checks",
                     f"{sum(float(r['bytes_compared']) for r in c5 if r['bytes_compared'] != '-'):.2e} bytes",
                     f"{sum(int(r['mismatches']) for r in c5)} mismatches"])
    c6 = load("c6_rsvand16_oracle.csv")
    if c6:
        rows.append(["C6 liberasurecode built-in GF(2^16) oracle", f"{len(c6)} checks",
                     f"{sum(float(r['elements_compared']) for r in c6):.2e} elements", f"{sum(int(r['mismatches']) for r in c6)} mismatches"])
    c7 = load("c7_suite.csv")
    if c7:
        runs = {(r["build"], r["cpu"], r["rvv"]) for r in c7}
        jcases = sum(int(r["pass"]) for r in c7 if r["program"] == "liberasurecode_test" and r["backend"].startswith("jerasure"))
        ci = load("c7_interop.csv")
        rows.append(["C7 liberasurecode / OpenStack Swift end to end (upstream test suite + Swift-shaped policies)",
                     f"{len(runs)} build×CPU×dispatch runs; {jcases} jerasure-backend suite cases; {len(ci)} interop rows",
                     "fragments, objects", f"{sum(r['status'] != 'PASS' for r in c7)} failing suite rows"])
    c8 = load("c8_robustness.csv")
    if c8:
        rows.append(["C8 robustness (UBSan trap, no-V fallback, no V outside src/rvv)", f"{len(c8)} checks", "–",
                     f"{sum(r['result'] != 'pass' for r in c8)} failing"])
    ce = load("ceph_cmake_emulation.csv")
    if ce:
        rows.append(["Ceph CMake emulation (patched Ceph jerasure CMakeLists.txt, riscv64)",
                     f"{sum(r['config'] == 'patched' and r['result'] in ('pass', 'FAIL') for r in ce)} runs (patched)", "–",
                     f"{sum(r['config'] == 'patched' and r['result'] == 'FAIL' for r in ce)} failing"])
    return md(["check", "scope", "compared", "result"], rows, ["---", "---", "---:", "---"])


def t9b():
    """C1 per (w, method): one hash for all configurations"""
    c1 = load("c1_region_check.csv")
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
    c1x = load("c1x_exhaustive.csv")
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
    ce = load("ceph_cmake_emulation.csv")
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
    """README headline table"""
    rows = []
    def rr(label, s, v):
        rows.append([label, f(s, 2 if s and s > 1 else 3), *[f(x, 2 if x and x > 1 else 3) for x in v], ratio(s, v[1])])
    rr("GF(2^8) region multiply-XOR (1 MiB), insns/byte", reg("rv-scalar-gcc", 8, "DEFAULT", 1), [reg("rv-rvv-gcc", 8, "DEFAULT", 1, vlen=L) for L in (128, 256, 512)])
    rr("region XOR (1 MiB), insns/byte", reg("rv-scalar-gcc", 8, "XOR", 1), [reg("rv-rvv-gcc", 8, "XOR", 1, vlen=L) for L in (128, 256, 512)])
    for (k, m) in [(7, 3), (10, 4)]:
        for ph in ("enc", "dec"):
            rr(f"Ceph reed_sol_van w=8 {k}+{m} {'encode' if ph == 'enc' else 'decode'}, insns/data byte",
               jer("rv-scalar-gcc", "reed_sol_van", k, m, 8, 1 << 20, ph), [jer("rv-rvv-gcc", "reed_sol_van", k, m, 8, 1 << 20, ph, L) for L in (128, 256, 512)])
    rr("Swift jerasure_rs_vand w=16 (RS 7+3 encode), insns/data byte", jer("rv-scalar-gcc", "reed_sol_van", 7, 3, 16, 1 << 20, "enc"),
       [jer("rv-rvv-gcc", "reed_sol_van", 7, 3, 16, 1 << 20, "enc", L) for L in (128, 256, 512)])
    rr("Ceph cauchy_good 7+3 encode, insns/data byte", jer("rv-scalar-gcc", "cauchy_good", 7, 3, 8, 1 << 20, "enc"),
       [jer("rv-rvv-gcc", "cauchy_good", 7, 3, 8, 1 << 20, "enc", L) for L in (128, 256, 512)])
    rr("Ceph reed_sol_r6_op 4+2 encode, insns/data byte", jer("rv-scalar-gcc", "reed_sol_r6_op", 4, 2, 8, 1 << 20, "enc"),
       [jer("rv-rvv-gcc", "reed_sol_r6_op", 4, 2, 8, 1 << 20, "enc", L) for L in (128, 256, 512)])
    return md(["QEMU dynamic instruction count (GCC 14)", "scalar (today)", "RVV VLEN 128", "RVV VLEN 256", "RVV VLEN 512", "fewer @256"], rows)


TABLES = {"TH": th, "T1": t1, "T1b": t1b, "T2": t2, "T2b": t2b, "T4": t4, "T5": t5, "T6": t6, "T7": t7, "T8": t8, "T9": t9, "T9b": t9b, "T9c": t9c, "T10": t10, "T11": t11}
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

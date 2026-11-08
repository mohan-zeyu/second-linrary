#!/usr/bin/env python3
"""Generate the LaTeX tables and the number macros of docs/report/main.tex from results/*.csv.

    python3 docs/report/gen_tables_tex.py      -> docs/report/tables/*.tex, docs/report/tables/numbers.tex

Every number quoted in the report text is a macro \\val{key} defined in tables/numbers.tex, so a rerun of the
measurements (scripts/run_all.sh) followed by this script and make_figures.py updates the whole report.
Missing inputs are skipped: the report then shows a "pending" box instead of a table.
"""
import csv
import glob
import os
import statistics
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
RES = os.path.join(REPO, "results")
OUT = os.path.join(HERE, "tables")
os.makedirs(OUT, exist_ok=True)
VL = (128, 256, 512, 1024)
VALS = {}


def load(name):
    p = os.path.join(RES, name)
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []


def val(key, s):
    VALS[key] = s


def tex(s):
    return str(s).replace("_", r"\_").replace("%", r"\%").replace("#", r"\#").replace("&", r"\&")


def f(x, nd=3):
    return "--" if x is None else f"{x:,.{nd}f}"


def fx(a, b, nd=1):
    return "--" if a is None or b is None or b == 0 else f"{a / b:.{nd}f}$\\times$"


def ratio(a, b):
    return None if a is None or b is None or b == 0 else a / b


def write(name, body):
    with open(os.path.join(OUT, name + ".tex"), "w") as fh:
        fh.write(body + "\n")
    print(f"tables/{name}.tex")


def tabular(spec, header, rows, midrules=()):
    out = [f"\\begin{{tabular}}{{{spec}}}", "\\toprule", " & ".join(header) + " \\\\", "\\midrule"]
    for i, r in enumerate(rows):
        if i in midrules:
            out.append("\\midrule")
        out.append(" & ".join(str(c) for c in r) + " \\\\")
    out += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(out)


# ============================================================ region kernels
REG = load("region_counts.csv")
REGI = {(r["build"], r["w"], r["method"], r["xor"], r["bytes"], r["vlen"]): float(r["insns_per_byte"]) for r in REG}


def reg(build, w, method="DEFAULT", xr=1, n=1048576, vlen="-"):
    return REGI.get((build, str(w), method, str(xr), str(n), str(vlen)))


KERNELS = [  # key, w, method, xor, label
    ("w4.mul", 4, "DEFAULT", 0, r"$w{=}4$ multiply"), ("w4.mx", 4, "DEFAULT", 1, r"$w{=}4$ multiply-XOR"),
    ("w8.mul", 8, "DEFAULT", 0, r"$w{=}8$ multiply"), ("w8.mx", 8, "DEFAULT", 1, r"$w{=}8$ multiply-XOR"),
    ("w16.mul", 16, "DEFAULT", 0, r"$w{=}16$ multiply"), ("w16.mx", 16, "DEFAULT", 1, r"$w{=}16$ multiply-XOR"),
    ("w32.mul", 32, "DEFAULT", 0, r"$w{=}32$ multiply"), ("w32.mx", 32, "DEFAULT", 1, r"$w{=}32$ multiply-XOR"),
    ("xor", 8, "XOR", 1, r"region XOR (\code{gf\_multby\_one})"),
]
if REG:
    rows = []
    for key, w, m, xr, label in KERNELS:
        s = reg("rv-scalar-gcc", w, m, xr)
        v = [reg("rv-rvv-gcc", w, m, xr, vlen=L) for L in VL]
        val(f"reg.{key}.scalar", f(s))
        for L, x in zip(VL, v):
            val(f"reg.{key}.{L}", f(x))
            val(f"reg.{key}.x{L}", fx(s, x))
        for c in ("clang",):
            cs = reg("rv-scalar-clang", w, m, xr)
            val(f"reg.{key}.scalar.{c}", f(cs))
            for L in VL:
                val(f"reg.{key}.{L}.{c}", f(reg("rv-rvv-clang", w, m, xr, vlen=L)))
        rows.append([label, f(s)] + [f(x) for x in v] + [fx(s, x) for x in v[:3]])
    write("t_region", tabular("@{}l r rrrr rrr@{}",
                              ["kernel (\\code{GF\\_MULT\\_DEFAULT})", "scalar", "128", "256", "512", "1024",
                               "$\\times$128", "$\\times$256", "$\\times$512"], rows, midrules=(8,)))
    # variants (LMUL / unroll)
    rows = []
    for comp, cname in (("gcc", "GCC 14"), ("clang", "clang 18")):
        for suf, lab in (("-m1u1", "LMUL 1, unroll 1"), ("", "LMUL 1, unroll 2 (default)"), ("-m2", "LMUL 2"), ("-m4", "LMUL 4")):
            b = f"rv-rvv-{comp}{suf}"
            r8 = [reg(b, 8, vlen=L) for L in (128, 256, 512)]
            r16 = [reg(b, 16, vlen=L) for L in (128, 256, 512)]
            for L, x in zip((128, 256, 512), r8):
                val(f"var.{comp}{suf or '-def'}.w8.{L}", f(x))
            for L, x in zip((128, 256, 512), r16):
                val(f"var.{comp}{suf or '-def'}.w16.{L}", f(x))
            rows.append([f"{cname}: {lab}"] + [f(x) for x in r8] + [f(x) for x in r16])
    write("t_lmul", tabular("@{}l rrr rrr@{}", ["build", "$w{=}8$ @128", "@256", "@512", "$w{=}16$ @128", "@256", "@512"],
                            rows, midrules=(4,)))
    # compilers
    rows = []
    for key, w, m, xr, label in [k for k in KERNELS if k[0].endswith(".mx") or k[0] == "xor"]:
        row = [label, f(reg("rv-scalar-gcc", w, m, xr)), f(reg("rv-scalar-clang", w, m, xr))]
        for L in (128, 256, 512):
            g, c = reg("rv-rvv-gcc", w, m, xr, vlen=L), reg("rv-rvv-clang", w, m, xr, vlen=L)
            row += [f(g), f(c)]
        rows.append(row)
    g32, c32 = reg("rv-rvv-gcc", 32, vlen=256), reg("rv-rvv-clang", 32, vlen=256)
    if g32 and c32:
        val("cmp.w32.clangless", f"{100 * (1 - c32 / g32):.0f}\\,\\%")
    write("t_compilers", tabular("@{}l rr rr rr rr@{}",
                                 ["kernel", "scalar GCC", "scalar clang", "128 GCC", "128 clang", "256 GCC", "256 clang",
                                  "512 GCC", "512 clang"], rows))
    # region size
    rows = []
    for key, w, m in (("w8", 8, "DEFAULT"), ("w16", 16, "DEFAULT"), ("w32", 32, "DEFAULT"), ("xor", 8, "XOR")):
        for n in (4096, 65536, 1048576):
            s, v = reg("rv-scalar-gcc", w, m, 1, n), reg("rv-rvv-gcc", w, m, 1, n, 256)
            lab = "region XOR" if m == "XOR" else f"$w{{=}}{w}$ multiply-XOR"
            rows.append([lab if n == 4096 else "", f"{n // 1024} KiB", f(s), f(v), fx(s, v)])
            val(f"size.{key}.{n // 1024}k.256", f(v))
            val(f"size.{key}.{n // 1024}k.x256", fx(s, v))
        a, b = reg("rv-rvv-gcc", w, m, 1, 4096, 256), reg("rv-rvv-gcc", w, m, 1, 1048576, 256)
        if a and b:
            val(f"size.{key}.percall", f"{(a - b) * 4096:,.0f}")
    write("t_size", tabular("@{}l r rrr@{}", ["kernel", "region", "scalar", "RVV 256", "fewer"], rows, midrules=(3, 6, 9)))

    # analytic per-iteration model vs measured: insns/byte = N / (U * L * VLEN/8)
    MODEL = [  # label, build, w, method, xor, N per iteration, groups U, lmul L, word note
        (r"$w{=}8$ multiply (unroll 2)", "rv-rvv-gcc", 8, "DEFAULT", 0, 20, 2, 1),
        (r"$w{=}8$ multiply-XOR (unroll 2)", "rv-rvv-gcc", 8, "DEFAULT", 1, 24, 2, 1),
        (r"$w{=}8$ multiply-XOR (unroll 1)", "rv-rvv-gcc-m1u1", 8, "DEFAULT", 1, 14, 1, 1),
        (r"$w{=}8$ multiply-XOR, LMUL 2", "rv-rvv-gcc-m2", 8, "DEFAULT", 1, 14, 1, 2),
        (r"$w{=}8$ multiply-XOR, LMUL 4", "rv-rvv-gcc-m4", 8, "DEFAULT", 1, 14, 1, 4),
        (r"$w{=}4$ multiply-XOR (unroll 2)", "rv-rvv-gcc", 4, "DEFAULT", 1, 24, 2, 1),
        (r"$w{=}16$ multiply-XOR (segment 2)", "rv-rvv-gcc", 16, "DEFAULT", 1, 28, 2, 1),
        (r"region XOR (LMUL 8)", "rv-rvv-gcc", 8, "XOR", 1, 9, 1, 8),
    ]
    rows = []
    for lab, b, w, m, xr, N, U, L in MODEL:
        row = [lab, str(N), f"{U}$\\cdot${L}$\\cdot$\\vlen/8"]
        worst = 0
        for V in (128, 256, 512):
            pred = N / (U * L * V / 8)
            meas = reg(b, w, m, xr, vlen=V)
            row += [f(pred), f(meas)]
            if meas:
                worst = max(worst, abs(meas - pred) / pred)
        row.append(f"{100 * worst:.1f}\\,\\%")
        rows.append(row)
    write("t_model", tabular("@{}l r l rr rr rr r@{}",
                             ["kernel", "$N$", "bytes/iter.", "model 128", "meas.", "model 256", "meas.", "model 512", "meas.",
                              "max dev."], rows))

# ============================================================ instruction classes
CL = load("rvvclass.csv")
if CL:
    rows = []
    want = [("rv-rvv-gcc", "w4-DEFAULT-xor1"), ("rv-rvv-gcc", "w8-DEFAULT-xor0"), ("rv-rvv-gcc", "w8-DEFAULT-xor1"),
            ("rv-rvv-gcc", "w16-DEFAULT-xor1"), ("rv-rvv-gcc", "w32-DEFAULT-xor1"), ("rv-rvv-gcc", "w8-XOR-xor1"),
            ("rv-rvv-clang-m1u1", "w8-DEFAULT-xor1"), ("rv-rvv-clang-m2", "w8-DEFAULT-xor1"), ("rv-rvv-clang-m4", "w8-DEFAULT-xor1")]
    idx = {(r["build"], r["bench"], r["vlen"]): r for r in CL}
    for b, bench in want:
        r = idx.get((b, bench, "256"))
        if not r:
            continue
        tot = float(r["per_byte_total"])
        lab = bench.replace("-DEFAULT", "").replace("-XOR", " XOR").replace("-xor1", " mul-XOR").replace("-xor0", " mul")
        lab = lab.replace("w8 XOR mul-XOR", "region XOR")
        cells = [f"{float(r[c]):.3f} ({100 * float(r[c]) / tot:.0f}\\,\\%)" for c in ("scalar", "vsetvl", "vload", "vstore", "vgather", "valu")]
        rows.append([b.replace("rv-rvv-", ""), tex(lab), f(tot)] + cells)
        val(f"cls.{b.replace('rv-rvv-', '')}.{bench}.scalarpct", f"{100 * float(r['scalar']) / tot:.0f}\\,\\%")
    write("t_rvvclass", tabular("@{}ll r rrrrrr@{}", ["build", "kernel", "total", "scalar", "vsetvl", "v.\\ load", "v.\\ store",
                                                      "vrgather", "other v."], rows, midrules=(6,)))

# ============================================================ jerasure
JER = load("jerasure_counts.csv")
JI = {(r["build"], r["technique"], r["k"], r["m"], r["w"], r["chunk"], r["phase"], r["vlen"]): float(r["insns_per_data_byte"]) for r in JER}


def jer(build, tech, k, m, w, phase, vlen="-", chunk=1048576):
    return JI.get((build, tech, str(k), str(m), str(w), str(chunk), phase, str(vlen)))


PROFILES = [("reed_sol_van", 8, 2, 2), ("reed_sol_van", 8, 4, 2), ("reed_sol_van", 8, 7, 3), ("reed_sol_van", 8, 8, 3),
            ("reed_sol_van", 8, 10, 4), ("reed_sol_van", 16, 4, 2), ("reed_sol_van", 16, 7, 3), ("reed_sol_van", 32, 4, 2),
            ("reed_sol_van", 32, 7, 3), ("reed_sol_r6_op", 8, 4, 2), ("cauchy_good", 8, 2, 2), ("cauchy_good", 8, 4, 2),
            ("cauchy_good", 8, 7, 3), ("cauchy_good", 8, 8, 3), ("cauchy_good", 8, 10, 4)]
TNAME = {"reed_sol_van": "RS-Vandermonde", "reed_sol_r6_op": "RAID-6 \\code{r6\\_op}", "cauchy_good": "Cauchy (good), ps 2048"}
if JER:
    rows, mids, last = [], [], None
    for t, w, k, m in PROFILES:
        for ph in ("enc", "dec"):
            s = jer("rv-scalar-gcc", t, k, m, w, ph)
            v = [jer("rv-rvv-gcc", t, k, m, w, ph, L) for L in (128, 256, 512)]
            if s is None:
                continue
            key = f"jer.{t}.{w}.{k}.{m}.{ph}"
            val(key + ".scalar", f(s, 2))
            for L, x in zip((128, 256, 512), v):
                val(f"{key}.{L}", f(x, 2))
                val(f"{key}.x{L}", fx(s, x))
            grp = (t, w)
            if last is not None and grp != last:
                mids.append(len(rows))
            last = grp
            lab = f"{TNAME[t]} $w{{=}}{w}$ ({k}+{m})" if ph == "enc" else ""
            rows.append([lab, "encode" if ph == "enc" else "decode", f(s, 2)] + [f(x, 2) for x in v] + [fx(s, x) for x in v])
    write("t_jerasure", tabular("@{}ll r rrr rrr@{}", ["profile, 1 MiB chunks", "phase", "scalar", "128", "256", "512",
                                                       "$\\times$128", "$\\times$256", "$\\times$512"], rows, midrules=mids))
    x = jer("rv-scalar-gcc", "reed_sol_r6_op", 4, 2, 8, "enc")
    y = jer("rv-rvv-gcc", "reed_sol_r6_op", 4, 2, 8, "enc", 256)
    if x and y:
        val("raid6.enc.x256", fx(x, y))
    # chunk size
    rows = []
    for t, ch, ps in (("reed_sol_van", 4096, ""), ("reed_sol_van", 65536, ""), ("reed_sol_van", 1048576, ""),
                      ("cauchy_good", 4096, "ps 512"), ("cauchy_good", 65536, "ps 2048"), ("cauchy_good", 1048576, "ps 2048")):
        for ph in ("enc", "dec"):
            s, v = jer("rv-scalar-gcc", t, 7, 3, 8, ph, chunk=ch), jer("rv-rvv-gcc", t, 7, 3, 8, ph, 256, chunk=ch)
            rows.append([f"{TNAME[t].split(',')[0]} (7+3) {ps}" if ph == "enc" else "", f"{ch // 1024} KiB" if ph == "enc" else "",
                         "encode" if ph == "enc" else "decode", f(s, 2), f(v, 2), fx(s, v)])
            val(f"chunk.{t}.{ch // 1024}k.{ph}.256", f(v, 2))
            val(f"chunk.{t}.{ch // 1024}k.{ph}.x256", fx(s, v))
            val(f"chunk.{t}.{ch // 1024}k.{ph}.scalar", f(s, 2))
    write("t_chunk", tabular("@{}ll l rrr@{}", ["technique", "chunk", "phase", "scalar", "RVV 256", "fewer"], rows, midrules=(6,)))

    # encode model: E = [m c + (k-1) x + (m-1)(k-1) r] / k ; fit c over all configurations
    pts = []
    for b, L in (("rv-scalar-gcc", "-"), ("rv-rvv-gcc", 128), ("rv-rvv-gcc", 256), ("rv-rvv-gcc", 512)):
        r8, xx = reg(b, 8, vlen=L), reg(b, 8, "XOR", vlen=L)
        for k, m in ((2, 2), (4, 2), (7, 3), (8, 3), (10, 4)):
            E = jer(b, "reed_sol_van", k, m, 8, "enc", L)
            if None in (r8, xx, E):
                continue
            base = ((k - 1) * xx + (m - 1) * (k - 1) * r8) / k
            pts.append((b, L, k, m, E, base, (E - base) * k / m))
    if pts:
        num = sum((E - base) * (m / k) for _, _, k, m, E, base, _ in pts)
        den = sum((m / k) ** 2 for _, _, k, m, _, _, _ in pts)
        c = num / den
        res = max(abs(E - (base + m * c / k)) for _, _, k, m, E, base, _ in pts)
        val("model.memcpy", f"{c:.3f}")
        val("model.maxres", f"{res:.4f}")
        val("model.npts", str(len(pts)))
        val("model.crange", f"{min(p[6] for p in pts):.3f}--{max(p[6] for p in pts):.3f}")
        shares = {}
        for b, L, k, m, E, base, _ in pts:
            shares[(b, L, k, m)] = 100 * (m * c / k) / E
        for (b, L, k, m), sh in shares.items():
            val(f"model.share.{'scalar' if b.endswith('scalar-gcc') else L}.{k}.{m}", f"{sh:.0f}\\,\\%")
        # what a vector memcpy would buy (memcpy at region-XOR cost)
        for L in (256,):
            r8, xx = reg("rv-rvv-gcc", 8, vlen=L), reg("rv-rvv-gcc", 8, "XOR", vlen=L)
            for k, m in ((7, 3), (2, 2)):
                E = jer("rv-rvv-gcc", "reed_sol_van", k, m, 8, "enc", L)
                Ev = ((k - 1) * xx + (m - 1) * (k - 1) * r8 + m * xx) / k
                val(f"model.vmemcpy.{L}.{k}.{m}", f(Ev, 2))
                val(f"model.vmemcpy.gain.{L}.{k}.{m}", fx(E, Ev, 2))
        rows = []
        for b, L, k, m, E, base, cc in pts:
            pred = base + m * c / k
            rows.append(["scalar" if L == "-" else f"RVV {L}", f"({k}+{m})", f(E, 3), f(base, 3), f(pred, 3), f"{E - pred:+.4f}", f(cc, 3)])
        write("t_encode_model", tabular("@{}ll rrrrr@{}", ["build", "$(k{+}m)$", "measured", "model w/o memcpy",
                                                           "model", "residual", "implied $c$"], rows, midrules=(5, 10, 15)))

    # cauchy two-term model: scalar = X + O, rvv(V) = X / s(V) + O, s from region XOR
    xs = reg("rv-scalar-gcc", 8, "XOR")
    worst, Os = 0, []
    for k, m in ((2, 2), (4, 2), (7, 3), (8, 3), (10, 4)):
        for ph in ("enc", "dec"):
            S = jer("rv-scalar-gcc", "cauchy_good", k, m, 8, ph)
            R1 = jer("rv-rvv-gcc", "cauchy_good", k, m, 8, ph, 128)
            s1 = ratio(xs, reg("rv-rvv-gcc", 8, "XOR", vlen=128))
            if None in (S, R1, s1):
                continue
            X = (S - R1) / (1 - 1 / s1)
            O = S - X
            Os.append(O)
            val(f"amdahl.{k}.{m}.{ph}.O", f(O, 2))
            val(f"amdahl.{k}.{m}.{ph}.Ofrac256", f"{100 * O / jer('rv-rvv-gcc', 'cauchy_good', k, m, 8, ph, 256):.0f}\\,\\%")
            for L in (256, 512):
                sL = ratio(xs, reg("rv-rvv-gcc", 8, "XOR", vlen=L))
                meas = jer("rv-rvv-gcc", "cauchy_good", k, m, 8, ph, L)
                if sL and meas:
                    worst = max(worst, abs(X / sL + O - meas) / meas)
    if Os:
        val("amdahl.maxerr", f"{100 * worst:.1f}\\,\\%")

# ============================================================ cross-ISA
XR, XJ = load("xisa_region_counts.csv"), load("xisa_jerasure_counts.csv")
if XR and XJ:
    def xr(b, w, m, vlen="-"):
        for r in XR:
            if (r["build"], r["w"], r["method"], r["xor"], r["bytes"], r["vlen"]) == (b, str(w), m, "1", "1048576", str(vlen)):
                return float(r["insns_per_byte"])

    def xj(b, t, ph, vlen="-"):
        for r in XJ:
            if (r["build"], r["technique"], r["k"], r["m"], r["w"], r["phase"], r["vlen"], r["chunk"]) == (b, t, "7", "3", "8", ph, str(vlen), "1048576"):
                return float(r["insns_per_data_byte"])
    rows = []
    for b, lab, L in (("x86-scalar", "x86-64 scalar", "-"), ("x86-sse", "x86-64 SSSE3/PCLMUL", "-"), ("a64-scalar", "AArch64 scalar", "-"),
                      ("a64-neon", "AArch64 NEON", "-"), ("rv-scalar-gcc", "riscv64 scalar", "-"), ("rv-rvv-gcc", "riscv64 RVV 128", 128),
                      ("rv-rvv-gcc", "riscv64 RVV 256", 256), ("rv-rvv-gcc", "riscv64 RVV 512", 512)):
        cells = [xr(b, 8, "DEFAULT", L), xr(b, 16, "DEFAULT", L), xr(b, 32, "DEFAULT", L), xr(b, 8, "XOR", L),
                 xj(b, "reed_sol_van", "enc", L), xj(b, "reed_sol_van", "dec", L), xj(b, "cauchy_good", "enc", L), xj(b, "cauchy_good", "dec", L)]
        rows.append([lab] + [f(c, 3 if i < 4 else 2) for i, c in enumerate(cells)])
        tag = b + ("" if L == "-" else f".{L}")
        for name, c in zip(("w8", "w16", "w32", "xor", "rsenc", "rsdec", "cenc", "cdec"), cells):
            val(f"xisa.{tag}.{name}", f(c, 3 if name in ("w8", "w16", "w32", "xor") else 2))
    write("t_xisa", tabular("@{}l rrrr rrrr@{}", ["build (same sources, GCC)", "$w{=}8$", "$w{=}16$", "$w{=}32$", "XOR",
                                                   "RS enc", "RS dec", "Cauchy enc", "Cauchy dec"], rows, midrules=(4,)))
    a, b = xj("x86-sse", "reed_sol_van", "enc"), xj("rv-rvv-gcc", "reed_sol_van", "enc", 256)
    if a and b:
        val("xisa.sse.over.rvv256", fx(a, b))
    a, b = xj("a64-neon", "reed_sol_van", "enc"), xj("rv-rvv-gcc", "reed_sol_van", "enc", 128)
    if a and b:
        val("xisa.neon.over.rvv128", fx(a, b, 2))

# ============================================================ native x86
NT = load("native_x86_timing.csv")
if NT:
    rows = [[tex(r["bench"]), r["x86_scalar_MBps"], r["x86_sse_MBps"], tex(r["speedup"]).replace("x", "$\\times$")] for r in NT]
    write("t_native", tabular("@{}l rrr@{}", ["benchmark (native x86-64, one pinned thread)", "scalar MB/s", "SSSE3 MB/s", "speed-up"], rows))

# ============================================================ correctness
c1 = load("c1_region_check.csv")
c2 = load("c2_gf_unit.csv")
c3, c4, c5, c6 = load("c3_examples.csv"), load("c4_roundtrip.csv"), load("c5_isal_oracle.csv"), load("c6_rsvand16_oracle.csv")
c8, ce = load("c8_robustness.csv"), load("ceph_cmake_emulation.csv")
s7, i7, x7, a7, k7 = load("c7_suite.csv"), load("c7_interop.csv"), load("c7_xbuild.csv"), load("c7_abi.csv"), load("c7_counts.csv")
rows = []
if c1:
    hashes = defaultdict(set)
    for r in c1:
        hashes[(r["w"], r["method"])].add(r["hash"])
    cfgs = len({(r["build"], r["vlen"], r["rvv_env"]) for r in c1})
    bad = sum(r["mismatches"] != "0" or r["rc"] != "0" for r in c1)
    nb = sum(float(r["bytes_compared"]) for r in c1)
    val("c1.cfgs", str(cfgs)); val("c1.runs", f"{len(c1):,}"); val("c1.bytes", f"{nb:.2e}".replace("e+", "\\times10^{") + "}")
    val("c1.bad", str(bad)); val("c1.methods", str(len(hashes))); val("c1.diverging", str(sum(len(v) > 1 for v in hashes.values())))
    rows.append(["C1", "region multiply/XOR vs \\code{GF\\_MULT\\_SHIFT} oracle, guard bytes", f"{cfgs} configs, {len(c1):,} runs",
                 f"${nb:.2e}$ B".replace("e+", "\\times10^{") + "}", f"{bad}"])
else:
    rows.append(["C1", "region multiply/XOR vs \\code{GF\\_MULT\\_SHIFT} oracle, guard bytes", "\\pending{final rerun}", "", ""])
if c2:
    bad2 = sum(r.get("rc", "0") != "0" or r.get("unexpected_output_lines", "0") != "0" for r in c2)
    val("c2.runs", f"{len(c2):,}"); val("c2.bad", str(bad2))
    rows.append(["C2", "gf-complete's own suite (\\code{gf\\_methods -A -U} = \\code{make check}), $w$ 4--128", f"{len(c2):,} runs", "--", str(bad2)])
else:
    rows.append(["C2", "gf-complete's own suite (\\code{make check} lines), $w$ 4--128", "\\pending{final rerun}", "", ""])
if c3:
    n = [r for r in c3 if r["identical_to_scalar"] != "reference"]
    bad3 = sum(r["identical_to_scalar"] != "yes" or r["rc"] != "0" for r in n)
    progs = len({r["example"] + r["args"] for r in n})
    val("c3.runs", str(len(n))); val("c3.progs", str(progs)); val("c3.bad", str(bad3))
    rows.append(["C3", "jerasure \\code{Examples/}: full stdout identical to the scalar build", f"{len(n)} runs, {progs} programs", "stdout", str(bad3)])
if c4:
    bad4 = sum(r["restored_sha256_matches"] != "yes" for r in c4)
    tech = len({(r["technique"], r["w"], r["packetsize"]) for r in c4})
    val("c4.runs", str(len(c4))); val("c4.tech", str(tech)); val("c4.bad", str(bad4))
    rows.append(["C4", "encoder/decoder file round trip, Ceph techniques, 2 erasure patterns", f"{len(c4)} round trips", "SHA-256", str(bad4)])
if c5:
    nb = sum(float(r["bytes_compared"]) for r in c5 if r["bytes_compared"] not in ("-", ""))
    bad5 = sum(int(r["mismatches"]) for r in c5)
    val("c5.rows", str(len(c5))); val("c5.bytes", f"{nb:,.0f}"); val("c5.bad", str(bad5))
    val("c5.cpus", str(len({r['cpu'] for r in c5})))
    rows.append(["C5", "Intel ISA-L: \\code{gf\\_mul}, RS encode vs ISA-L base C and ISA-L RVV, interop decode", f"{len(c5)} checks",
                 f"{nb / 1e6:,.0f} MB", str(bad5)])
if c6:
    ne = sum(float(r["elements_compared"]) for r in c6)
    bad6 = sum(int(r["mismatches"]) for r in c6)
    val("c6.elems", f"{ne:,.0f}"); val("c6.bad", str(bad6))
    rows.append(["C6", "liberasurecode built-in \\GF{16} (\\code{rs\\_galois}) vs gf-complete $w{=}16$", f"{len(c6)} checks",
                 f"{ne / 1e6:,.0f} M elem.", str(bad6)])
if i7:
    runs = len({(r["build"], r["cpu"], r["rvv"]) for r in i7})
    pat = sum(int(r["patterns"]) for r in i7)
    bad7 = sum(int(r["decode_bad"]) + int(r["recon_bad"]) for r in i7) + sum(r["status"] != "PASS" for r in i7)
    groups = defaultdict(set)
    for r in i7:
        groups[(r["backend"], r["k"], r["m"], r["w"], r["bytes"])].add(r["frag_hash"])
    val("c7.runs", str(runs)); val("c7.checks", str(len(i7))); val("c7.patterns", f"{pat:,}"); val("c7.bad", str(bad7))
    val("c7.groups", str(len(groups))); val("c7.distinct", str(max(len(v) for v in groups.values())))
    val("c7.policies", str(len({(r['backend'], r['k'], r['m'], r['w']) for r in i7})))
    rows.append(["C7", "liberasurecode (Swift) chain: Swift policies, every erasure pattern up to $m$", f"{len(i7)} checks, {runs} runs",
                 f"{pat:,} patterns", str(bad7)])
if s7:
    jcases = sum(int(r["pass"]) for r in s7 if r["program"] == "liberasurecode_test" and r["backend"].startswith("jerasure"))
    val("c7.suite.jcases", f"{jcases:,}"); val("c7.suite.rows", str(len(s7)))
    val("c7.suite.bad", str(sum(r["status"] != "PASS" for r in s7)))
if x7:
    val("c7.xb.cases", str(len(x7))); val("c7.xb.bad", str(sum(r["status"] != "PASS" for r in x7)))
    val("c7.xb.patterns", f"{sum(int(r['patterns']) for r in x7):,}")
    val("c7.xb.pairs", str(len({(r['writer'], r['reader']) for r in x7})))
    rows.append(["C7", "cross-build fragments (RVV $\\leftrightarrow$ upstream, x86 SSE $\\leftrightarrow$ RVV)", f"{len(x7)} cases",
                 f"{sum(int(r['patterns']) for r in x7):,} patterns", str(sum(r['status'] != 'PASS' for r in x7))])
if c8:
    bad8 = sum(r["result"] != "pass" for r in c8)
    val("c8.checks", str(len(c8))); val("c8.bad", str(bad8))
    rows.append(["C8", "UBSan trap build, RVV binary on a CPU without V, no V outside \\code{src/rvv}", f"{len(c8)} checks", "--", str(bad8)])
if ce:
    pp = sum(r["config"].startswith("patched") and r["result"] == "pass" for r in ce)
    pf = sum(r["config"].startswith("patched") and r["result"] == "FAIL" for r in ce)
    val("ceph.patched.pass", str(pp)); val("ceph.patched.fail", str(pf))
    up = [r for r in ce if r["config"] == "unpatched"]
    for r in up:
        if "non-RVV" in r["check"]:
            val("ceph.unpatched.vobjs", r["detail"].split(":")[0])
    rows.append(["Ceph", "Ceph's own CMake code (patched) for riscv64, plugin-equivalent programs", f"{pp + pf} runs", "--", str(pf)])
write("t_correctness", tabular("@{}l p{7.4cm} l r r@{}", ["item", "what is compared", "scope", "volume", "fail"], rows))

if c5:
    agg = defaultdict(lambda: [0, 0, 0])
    for r in c5:
        key = r["check"]
        agg[key][0] += 1
        agg[key][1] += float(r["bytes_compared"]) if r["bytes_compared"] not in ("-", "") else 0
        agg[key][2] += int(r["mismatches"])
    rows = [[f"\\code{{{tex(k)}}}", str(v[0]), f"{v[1]:,.0f}", str(v[2])] for k, v in agg.items()]
    write("t_c5", tabular("@{}l rrr@{}", ["ISA-L check", "rows", "bytes compared", "mismatches"], rows))

if i7:
    agg = defaultdict(lambda: [0, 0, 0, set()])
    for r in i7:
        k = (r["backend"], r["k"], r["m"], r["w"])
        agg[k][0] += 1
        agg[k][1] += int(r["patterns"])
        agg[k][2] += int(r["decode_bad"]) + int(r["recon_bad"])
        agg[k][3].add((r["bytes"], r["frag_hash"]))
    rows = []
    for (b, k, m, w), v in agg.items():
        sizes = len({s for s, _ in v[3]})
        rows.append([f"\\code{{{tex(b)}}}", k, m, w, v[0], f"{v[1]:,}", v[2], f"{len(v[3])}/{sizes}"])
    write("t_c7_interop", tabular("@{}l rrr rrr r@{}", ["backend", "$k$", "$m$", "$w$", "checks", "patterns", "fail",
                                                        "hashes/sizes"], rows))
if x7:
    rows = []
    seen = defaultdict(lambda: [0, 0, 0])
    for r in x7:
        key = (r["writer"], r["reader"])
        seen[key][0] += 1
        seen[key][1] += int(r["patterns"])
        seen[key][2] += r["status"] == "PASS"
    for (wtr, rdr), v in seen.items():
        rows.append([f"\\code{{{tex(wtr)}}}", f"\\code{{{tex(rdr)}}}", f"{v[2]}/{v[0]}", f"{v[1]:,}"])
    write("t_c7_xbuild", tabular("@{}ll rr@{}", ["fragments written by", "decoded/reconstructed by", "pass", "patterns"], rows))
if a7:
    rows = [[f"\\code{{{tex(r['library'])}}}", "identical" if r["soname_new"] == r["soname_ref"] and r["needed_new"] == r["needed_ref"] else "differs",
             f"{r['symbols_new']} / {r['symbols_ref']}", r["removed"], r["added"], r["status"]] for r in a7]
    write("t_abi", tabular("@{}l l r r r l@{}", ["library", "SONAME, NEEDED", "symbols new/ref", "removed", "added", "status"], rows))
if k7:
    idx = {(r["build"], r["cpu"], r["rvv"], r["op"], r["backend"], r["k"], r["m"], r["w"]): float(r["insns_per_data_byte"]) for r in k7}
    pols = []
    for r in k7:
        p = (r["backend"], r["k"], r["m"], r["w"])
        if p not in pols:
            pols.append(p)
    rows = []
    for (b, k, m, w) in pols:
        for op in ("enc", "dec"):
            up = idx.get(("up-rv-scalar-gcc", "nov", "-", op, b, k, m, w))
            v = [idx.get(("rv-rvv-gcc", str(L), "on", op, b, k, m, w)) for L in (128, 256, 512)]
            off = idx.get(("rv-rvv-gcc", "256", "off", op, b, k, m, w))
            if up is None:
                continue
            rows.append([f"\\code{{{tex(b)}}} ({k}+{m}, $w{{=}}{w}$)" if op == "enc" else "", "encode" if op == "enc" else "decode",
                         f(up), f(off)] + [f(x) for x in v] + [fx(up, v[1])])
            val(f"c7cnt.{b}.{k}.{m}.{w}.{op}.up", f(up)); val(f"c7cnt.{b}.{k}.{m}.{w}.{op}.256", f(v[1]))
            val(f"c7cnt.{b}.{k}.{m}.{w}.{op}.x256", fx(up, v[1]))
    write("t_c7_counts", tabular("@{}ll rr rrr r@{}", ["policy", "op", "upstream", "RVV off", "128", "256", "512", "$\\times$256"], rows))

if ce:
    rows = []
    for cfg in ("patched", "patched-debug", "unpatched"):
        rs = [r for r in ce if r["config"] == cfg]
        if not rs:
            continue
        info = {r["check"]: r["detail"] for r in rs if r["result"] == "info"}
        npass = sum(r["result"] == "pass" for r in rs)
        nfail = sum(r["result"] == "FAIL" for r in rs)
        other = [r for r in rs if r["result"] not in ("pass", "FAIL", "info")]
        rows.append([cfg, info.get("RVV objects in jerasure_vendored", "--"),
                     info.get("non-RVV gf-complete objects containing V instructions", "--").split(":")[0],
                     f"{npass} pass / {nfail} fail", "; ".join(tex(r["result"]) for r in other) or "--"])
    write("t_ceph", tabular("@{}l rrl l@{}", ["Ceph \\code{CMakeLists.txt}", "RVV objects", "other objects with V", "runs", "other"], rows))

# ============================================================ numbers file
with open(os.path.join(OUT, "numbers.tex"), "w") as fh:
    fh.write("% generated by gen_tables_tex.py from results/*.csv -- do not edit\n")
    fh.write("\\makeatletter\n")
    for k in sorted(VALS):
        fh.write(f"\\expandafter\\def\\csname val@{k}\\endcsname{{{VALS[k]}}}\n")
    fh.write("\\makeatother\n")
    fh.write("\\newcommand{\\val}[1]{\\ifcsname val@#1\\endcsname\\csname val@#1\\endcsname\\else{\\color{rvred}\\textbf{??}}\\fi}\n")
    r6 = VALS.get("raid6.enc.x256")
    if r6:
        fh.write(f"\\providecommand{{\\RaidSixEncFewer}}{{{r6}}}\n")
print(f"tables/numbers.tex ({len(VALS)} values)")

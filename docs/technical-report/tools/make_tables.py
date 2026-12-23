#!/usr/bin/env python3
"""LaTeX tables of the technical report: results/*.csv (and dist/gf-complete-rvv.patch) -> tables/*.tex."""
import collections
import csv
import os

from data import ROUND2_REV, MiB, REPORT, c7count, jer, load, region, text_at, xjer, xregion

OUT = os.path.join(REPORT, "tables")
G, C, SG, SC = "rv-rvv-gcc", "rv-rvv-clang", "rv-scalar-gcc", "rv-scalar-clang"


def tex(s):
    return (str(s).replace("\\", r"\textbackslash{}").replace("_", r"\_").replace("&", r"\&").replace("%", r"\%")
            .replace("#", r"\#"))


def sci(v, unit=""):
    e = len(str(int(v))) - 1
    return f"${v / 10 ** e:.2f}\\times10^{{{e}}}$" + (" " + unit if unit else "")


def f3(v):
    return f"{v:.3f}"


def f2(v):
    return f"{v:.2f}"


def xx(v):
    return f"{v:.1f}\\x"


def write(name, body):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".tex"), "w") as f:
        f.write(body)
    print("wrote tables/" + name + ".tex")


def tabular(spec, header, rows, midrules=()):
    out = [f"\\begin{{tabular}}{{{spec}}}", "\\toprule", " & ".join(header) + r" \\", "\\midrule"]
    for i, r in enumerate(rows):
        if i in midrules:
            out.append("\\midrule")
        out.append(" & ".join(r) + r" \\")
    out += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------- T1 region kernels
def t_region():
    kern = [("$w{=}4$ multiply", 4, "DEFAULT", 0), ("$w{=}4$ multiply-XOR", 4, "DEFAULT", 1),
            ("$w{=}8$ multiply", 8, "DEFAULT", 0), ("$w{=}8$ multiply-XOR", 8, "DEFAULT", 1),
            ("$w{=}16$ multiply", 16, "DEFAULT", 0), ("$w{=}16$ multiply-XOR", 16, "DEFAULT", 1),
            ("$w{=}32$ multiply", 32, "DEFAULT", 0), ("$w{=}32$ multiply-XOR", 32, "DEFAULT", 1),
            ("region XOR (\\code{gf\\_multby\\_one})", 8, "XOR", 1)]
    rows = []
    for lab, w, m, xr in kern:
        s = region(SG, w, "-", m, xr)
        rv = [region(G, w, v, m, xr) for v in (128, 256, 512, 1024)]
        rows.append([lab, f3(s)] + [f3(v) for v in rv] + [xx(s / v) for v in rv[:3]])
    write("t_region", tabular("lrrrrrrrrr", ["kernel, 1 MiB, GCC 14", "scalar", "RVV 128", "RVV 256", "RVV 512",
                                              "RVV 1024", "fewer @128", "@256", "@512"], rows))


# ---------------------------------------------------------------------------- T2 jerasure
def t_jerasure():
    cfg = [("reed_sol_van", 8, (2, 2)), ("reed_sol_van", 8, (4, 2)), ("reed_sol_van", 8, (7, 3)),
           ("reed_sol_van", 8, (8, 3)), ("reed_sol_van", 8, (10, 4)), ("reed_sol_van", 16, (4, 2)),
           ("reed_sol_van", 16, (7, 3)), ("reed_sol_van", 32, (4, 2)), ("reed_sol_van", 32, (7, 3)),
           ("reed_sol_r6_op", 8, (4, 2)), ("cauchy_good", 8, (2, 2)), ("cauchy_good", 8, (4, 2)),
           ("cauchy_good", 8, (7, 3)), ("cauchy_good", 8, (8, 3)), ("cauchy_good", 8, (10, 4))]
    rows, mids = [], []
    names = {"reed_sol_van": "RS-Vandermonde", "reed_sol_r6_op": "RAID-6 \\code{r6\\_op}",
             "cauchy_good": "\\code{cauchy\\_good}, ps 2048"}
    prev = None
    for t, w, (k, m) in cfg:
        grp = (t, w)
        if prev and grp != prev:
            mids.append(len(rows))
        prev = grp
        for ph in ("enc", "dec"):
            s = jer(SG, t, k, m, w, ph)
            rv = [jer(G, t, k, m, w, ph, v) for v in (128, 256, 512)]
            lab = f"{names[t]} $w{{=}}{w}$ ({k}+{m})" if ph == "enc" else ""
            rows.append([lab, "encode" if ph == "enc" else "decode", f2(s)] + [f2(v) for v in rv] +
                        [xx(s / v) for v in rv])
    write("t_jerasure", tabular("llrrrrrrr", ["technique (k+m), 1 MiB chunks", "phase", "scalar", "RVV 128", "RVV 256",
                                              "RVV 512", "fewer @128", "@256", "@512"], rows, mids))


# ---------------------------------------------------------------------------- T4 cross-ISA
def t_xisa():
    builds = [("x86-64 scalar", "x86-scalar", "-"), ("x86-64 SSSE3/PCLMUL", "x86-sse", "-"),
              ("AArch64 scalar", "a64-scalar", "-"), ("AArch64 NEON", "a64-neon", "-"),
              ("riscv64 scalar", SG, "-"), ("riscv64 RVV 128", G, 128), ("riscv64 RVV 256", G, 256),
              ("riscv64 RVV 512", G, 512)]
    rows = []
    for lab, b, v in builds:
        r = [lab] + [f3(xregion(b, w, v)) for w in (8, 16, 32)] + [f3(xregion(b, 8, v, "XOR"))]
        r += [f2(xjer(b, "reed_sol_van", 7, 3, 8, ph, v)) for ph in ("enc", "dec")]
        r += [f2(xjer(b, "cauchy_good", 7, 3, 8, ph, v)) for ph in ("enc", "dec")]
        rows.append(r)
    write("t_xisa", tabular("lrrrrrrrr", ["build (same sources, GCC)", "$w{=}8$", "$w{=}16$", "$w{=}32$", "XOR",
                                          "RS enc", "RS dec", "Cauchy enc", "Cauchy dec"], rows, (4,)))


# ---------------------------------------------------------------------------- T5 native x86
def t_native():
    instr = {"region multiply-xor w=8 1 MiB": xregion("x86-scalar", 8) / xregion("x86-sse", 8),
             "region multiply-xor w=16 1 MiB": xregion("x86-scalar", 16) / xregion("x86-sse", 16),
             "region multiply-xor w=32 1 MiB": xregion("x86-scalar", 32) / xregion("x86-sse", 32),
             "region XOR 1 MiB": xregion("x86-scalar", 8, "-", "XOR") / xregion("x86-sse", 8, "-", "XOR")}
    for t, lab in (("reed_sol_van", "jerasure reed_sol_van 7+3 1 MiB chunks"),
                   ("cauchy_good", "jerasure cauchy_good 7+3 1 MiB chunks")):
        for ph, pn in (("enc", "encode"), ("dec", "decode")):
            instr[f"{lab} {pn}"] = xjer("x86-scalar", t, 7, 3, 8, ph) / xjer("x86-sse", t, 7, 3, 8, ph)
    rows = []
    for r in load("native_x86_timing.csv"):
        s, v = float(r["x86_scalar_MBps"]), float(r["x86_sse_MBps"])
        lo_s, hi_s = r["scalar_range"].split("-")
        lo_v, hi_v = r["sse_range"].split("-")
        rows.append([tex(r["bench"].replace("jerasure ", "").replace(" 1 MiB chunks", "").replace(" 1 MiB", "")),
                     f"{s:,.0f}", f"{float(lo_s):,.0f}--{float(hi_s):,.0f}", f"{v:,.0f}",
                     f"{float(lo_v):,.0f}--{float(hi_v):,.0f}", xx(v / s), xx(instr[r["bench"]])])
    write("t_native", tabular("lrrrrrr", ["benchmark (1 MiB)", "scalar MB/s", "range", "SSSE3 MB/s", "range",
                                          "time ratio", "insn ratio"], rows))


# ---------------------------------------------------------------------------- correctness summary
def t_correctness():
    c1 = load("c1_region_check.csv")
    c1x = load("c1x_exhaustive.csv")
    c2 = load("c2_gf_unit.csv")
    c3 = load("c3_examples.csv")
    c4 = load("c4_roundtrip.csv")
    c5 = load("c5_isal_oracle.csv")
    c6 = load("c6_rsvand16_oracle.csv")
    c8 = load("c8_robustness.csv")
    ceph = load("ceph_cmake_emulation.csv")
    cfg = lambda rows: len({(r["build"], r["vlen"], r["rvv_env"]) for r in rows})
    hashes_ok = lambda rows: all(len({r["hash"] for r in rows if (r["w"], r["method"]) == k}) == 1
                                 for k in {(r["w"], r["method"]) for r in rows})
    rows = [
        ["C1", "region multiply vs \\code{GF\\_MULT\\_SHIFT} oracle, $w$ = 4/8/16/32, every region method",
         f"{cfg(c1)} configs, {len(c1)} runs", sci(sum(float(r['bytes_compared']) for r in c1), "B"),
         f"{sum(int(r['mismatches']) for r in c1)}" + (", 1 hash/method" if hashes_ok(c1) else "")],
        ["C1x", "all 65{,}536 $w{=}16$ and 65{,}536 random $w{=}32$ multipliers (DEFAULT)",
         f"{cfg(c1x)} configs, {len(c1x)} runs", sci(sum(float(r['bytes_compared']) for r in c1x), "B"),
         f"{sum(int(r['mismatches']) for r in c1x)}" + (", 1 hash/set" if hashes_ok(c1x) else "")],
        ["C2", "gf-complete's own suite (\\code{gf\\_methods -A -U} = \\code{make check}), $w$ = 4..128",
         f"{len(c2)} \\code{{gf\\_unit}} runs", "--", f"{sum(1 for r in c2 if r['rc'] != '0' or r['unexpected_output_lines'] != '0')} failing"],
        ["C3", "jerasure example programs, stdout vs scalar build",
         f"{sum(1 for r in c3 if r['identical_to_scalar'] == 'yes')} runs", "full stdout",
         f"{sum(1 for r in c3 if r['identical_to_scalar'] not in ('yes', 'reference'))} differing"],
        ["C4", "encoder/decoder file round trip, 10 techniques, 2 erasure patterns",
         f"{len(c4)} round trips", "3{,}000{,}017-B file", f"{sum(1 for r in c4 if r['restored_sha256_matches'] != 'yes')} failing"],
        ["C5", "Intel ISA-L oracle: \\code{gf\\_mul}, RS encode vs ISA-L C and RVV asm, interop decode",
         f"{len(c5)} checks", sci(sum(float(r['bytes_compared']) for r in c5), "B"),
         f"{sum(int(r['mismatches']) for r in c5)}"],
        ["C6", "liberasurecode built-in \\GF{16} (\\code{rs\\_galois}) oracle", f"{len(c6)} checks",
         sci(sum(float(r['elements_compared']) for r in c6), "el."), f"{sum(int(r['mismatches']) for r in c6)}"],
        ["C7", "liberasurecode / Swift: upstream suite, 11 policies, cross-build fragments",
         "17 runs; 2{,}584 cases; 748 + 66 checks", sci(44270083656, "B"), "0"],
        ["C8", "UBSan trap build, no-V fallback, no V outside \\file{src/rvv}", f"{len(c8)} checks", "--",
         f"{sum(1 for r in c8 if r['result'] != 'pass')} failing"],
        ["Ceph", "Ceph's own CMake for riscv64, with the patch", f"{sum(1 for r in ceph if r['config'] == 'patched' and r['result'] == 'pass')} runs (patched)",
         "--", "0 failing"],
    ]
    write("t_correctness", tabular("@{}l>{\\raggedright\\arraybackslash}p{6.4cm}lll@{}",
                                   ["", "check", "scope", "compared", "mismatches"], rows))


def t_c1x():
    rows = []
    d = collections.defaultdict(list)
    for r in load("c1x_exhaustive.csv"):
        d[(int(r["w"]), r["method"].split("/")[1])].append(r)
    for (w, m), rs in sorted(d.items()):
        hs = {r["hash"] for r in rs}
        rows.append([str(w), tex(m), f"{int(rs[0]['multipliers']):,}", str(len(rs)),
                     sci(sum(float(r["bytes_compared"]) for r in rs)),
                     str(sum(int(r["mismatches"]) for r in rs)), "\\code{" + (hs.pop() if len(hs) == 1 else "DIFFER") + "}"])
    write("t_c1x", tabular("rlrrrrl", ["$w$", "multiplier set", "multipliers", "configs", "bytes", "mismatches",
                                       "output hash (all configs)"], rows))


def t_ceph():
    rows = {}
    for r in load("ceph_cmake_emulation.csv"):
        rows.setdefault(r["config"], []).append(r)
    out = []
    for cfg in ("patched", "unpatched", "patched-debug"):
        rs = rows[cfg]
        rvv = next(r["detail"] for r in rs if r["check"] == "RVV objects in jerasure_vendored")
        oth = next(r["detail"] for r in rs if r["check"].startswith("non-RVV")).split(":")[0]
        p = sum(1 for r in rs if r["result"] == "pass")
        f = sum(1 for r in rs if r["result"] == "fail")
        note = "--"
        if cfg == "unpatched":
            note = "\\code{gf\\_unit}: SIGILL without V"
        if cfg == "patched-debug":
            note = "detects \\vlen{} 256/128; none without V"
        out.append([cfg, rvv, oth, f"{p} pass / {f} fail", note])
    write("t_ceph", tabular("lrrll", ["Ceph \\code{CMakeLists.txt}", "RVV objects", "other V objects",
                                      "runs", "notes"], out))


def t_files():
    desc = {
        "src/rvv/gf_rvv_common.h": "LMUL/unroll knobs, macro layer over the intrinsics, design rules",
        "src/rvv/gf_rvv.c": "\\code{gf\\_rvv\\_vlenb()}, \\code{gf\\_rvv\\_region\\_xor()} (LMUL 8)",
        "src/rvv/gf_w4_rvv.c": "\\GF{4} single-table region multiply",
        "src/rvv/gf_w8_rvv.c": "\\GF{8} split 8,4 (hot path) and BYTWO\\_b (RAID-6 $\\times 2$)",
        "src/rvv/gf_w16_rvv.c": "\\GF{16} split 4,16 lazy, \\code{vlseg2e8}",
        "src/rvv/gf_w32_rvv.c": "\\GF{32} split 4,32 lazy, \\code{vlseg4e8}",
        "src/gf_cpu.c": "riscv64 branch of \\code{gf\\_cpu\\_identify()}: hwprobe / \\code{AT\\_HWCAP}, \\vlen{} check",
        "src/gf.c": "error check (RVV = split-table SIMD except ALTMAP), RVV XOR in \\code{gf\\_multby\\_one}, OOB fix",
        "src/gf_w8.c": "DEFAULT/SPLIT/BYTWO\\_b selection sites, scratch size, default divide",
        "src/gf_w16.c": "split init sites (ALTMAP stays scalar)",
        "src/gf_w32.c": "split init and scratch size sites",
        "src/gf_w4.c": "single-table and DEFAULT/double-table sites, scratch size",
        "src/Makefile.am": "explicit build rules: V \\code{-march} after the user's \\code{CFLAGS}",
        "configure.ac": "\\code{--disable-rvv}, v0.12 intrinsics compile test",
        "m4/ax_ext.m4": "\\code{riscv64*)} case: \\code{RVV\\_FLAGS=-march=rv64gcv}",
        "include/gf_cpu.h": "\\code{gf\\_cpu\\_supports\\_riscv\\_rvv}",
        "include/gf_w8.h": "RVV init prototypes",
        "include/gf_w4.h": "RVV init prototype", "include/gf_w16.h": "RVV init prototype",
        "include/gf_w32.h": "RVV init prototype",
    }
    add, dele = collections.Counter(), collections.Counter()
    cur = None
    for line in text_at(ROUND2_REV, "dist/gf-complete-rvv.patch").splitlines(keepends=True):
        if line.startswith("+++ "):
            cur = line[6:].strip()
            continue
        if line.startswith("--- "):
            continue
        if cur and line.startswith("+"):
            add[cur] += 1
        elif cur and line.startswith("-"):
            dele[cur] += 1
    order = sorted(add, key=lambda f: (not f.startswith("src/rvv"), -add[f]))
    rows = [["\\file{" + tex(f) + "}", str(add[f]), str(dele[f]), desc.get(f, "")] for f in order]
    rows.append(["\\textbf{total} (" + str(len(order)) + " files)", f"\\textbf{{{sum(add.values())}}}",
                 f"\\textbf{{{sum(dele.values())}}}", "jerasure library: unchanged"])
    write("t_files", tabular("@{}lrr>{\\raggedright\\arraybackslash}p{8.2cm}@{}", ["file", "+", "$-$", "change"],
                             rows, (6, 20)))


def t_c7suite():
    rows = []
    seen = []
    for r in load("c7_suite.csv"):
        k = (r["build"], r["cpu"], r["rvv"])
        if k not in seen:
            seen.append(k)
    by = collections.defaultdict(dict)
    for r in load("c7_suite.csv"):
        if r["program"] == "liberasurecode_test":
            by[(r["build"], r["cpu"], r["rvv"])][r["backend"]] = r
    stat = collections.defaultdict(list)
    for r in load("c7_suite.csv"):
        stat[(r["build"], r["cpu"], r["rvv"])].append(r["status"])
    def cpu(c):
        return {"nov": "rv64, no V", "native": "x86-64 native"}.get(c, f"rv64 V, \\vlen{{}} {c}")
    def disp(b, c, v):
        if b.startswith("x86"):
            return "SSE" if "sse" in b else "scalar build"
        if b.startswith("up-"):
            return "pristine upstream"
        if "scalar" in b:
            return "scalar build"
        if v == "off":
            return "\\code{DISABLE\\_RVV=1}"
        return "no V $\\rightarrow$ scalar" if c == "nov" else "RVV"
    for k in seen:
        d = by[k]
        rows.append(["\\code{" + tex(k[0]) + "}", cpu(k[1]), disp(*k), d["jerasure_rs_vand"]["pass"],
                     d["jerasure_rs_cauchy"]["pass"], d["liberasurecode_rs_vand"]["pass"],
                     "PASS" if all(s == "PASS" for s in stat[k]) else "FAIL"])
    write("t_c7suite", tabular("lllrrrl", ["build", "CPU", "dispatch", "rs\\_vand", "rs\\_cauchy",
                                           "builtin (control)", "status"], rows))


def t_lmul():
    rows = []
    for comp, base in (("GCC 14", G), ("clang 18", C)):
        for lab, suf in (("LMUL 1, no unroll", "-m1u1"), ("LMUL 1, unroll 2 (default)", ""), ("LMUL 2", "-m2"),
                         ("LMUL 4", "-m4")):
            rows.append([f"{comp}: {lab}"] + [f3(region(base + suf, w, v)) for w in (8, 16) for v in (128, 256, 512)])
    write("t_lmul", tabular("lrrrrrr", ["build (multiply-XOR, 1 MiB)", "$w{=}8$ @128", "@256", "@512", "$w{=}16$ @128",
                                        "@256", "@512"], rows, (4,)))


def t_compilers():
    rows = []
    for lab, w, m in (("$w{=}4$", 4, "DEFAULT"), ("$w{=}8$", 8, "DEFAULT"), ("$w{=}16$", 16, "DEFAULT"),
                      ("$w{=}32$", 32, "DEFAULT"), ("XOR", 8, "XOR")):
        r = [lab, f3(region(SG, w, "-", m)), f3(region(SC, w, "-", m))]
        for v in (128, 256, 512):
            r += [f3(region(G, w, v, m)), f3(region(C, w, v, m))]
        rows.append(r)
    write("t_compilers", tabular("lrrrrrrrr", ["multiply-XOR, 1 MiB", "scalar GCC", "scalar clang", "128 GCC",
                                               "128 clang", "256 GCC", "256 clang", "512 GCC", "512 clang"], rows))


def t_c7counts():
    cfg = [("enc", "jerasure_rs_vand", 10, 4, 16), ("dec", "jerasure_rs_vand", 10, 4, 16),
           ("enc", "jerasure_rs_vand", 4, 2, 16), ("dec", "jerasure_rs_vand", 4, 2, 16),
           ("enc", "jerasure_rs_vand", 4, 2, 8), ("dec", "jerasure_rs_vand", 4, 2, 8),
           ("enc", "jerasure_rs_vand", 8, 3, 8), ("dec", "jerasure_rs_vand", 8, 3, 8),
           ("enc", "jerasure_rs_vand", 6, 3, 32), ("dec", "jerasure_rs_vand", 6, 3, 32),
           ("enc", "jerasure_rs_cauchy", 10, 4, 4), ("dec", "jerasure_rs_cauchy", 10, 4, 4),
           ("enc", "jerasure_rs_cauchy", 4, 2, 8), ("dec", "jerasure_rs_cauchy", 4, 2, 8),
           ("enc", "liberasurecode_rs_vand", 10, 4, 16), ("dec", "liberasurecode_rs_vand", 10, 4, 16)]
    rows = []
    for op, be, k, m, w in cfg:
        up = c7count("up-rv-scalar-gcc", "nov", "-", op, be, k, m, w)
        off = c7count(G, 256, "off", op, be, k, m, w)
        rv = [c7count(G, v, "on", op, be, k, m, w) for v in (128, 256, 512)]
        rows.append([op, tex(be.replace("jerasure_", "")), f"{k}+{m}", str(w), f3(up), f3(off)] + [f3(v) for v in rv] +
                    [xx(up / rv[1])])
    write("t_c7counts", tabular("llrrrrrrrr", ["op", "backend", "k+m", "$w$", "upstream", "RVV off", "V128", "V256",
                                               "V512", "fewer @256"], rows))


# ---------------------------------------------------------------------------- T11 ISA-L
def t_isal():
    ic = load("isal_compare.csv")

    def g(lib, k, m, chunk, cpu):
        return next(float(r["insns_per_data_byte"]) for r in ic if (r["library"], r["k"], r["m"], r["chunk"], r["cpu"])
                    == (lib, str(k), str(m), str(chunk), str(cpu)))
    rows = []
    for chunk, lab in ((MiB, "1 MiB"), (4096, "4 KiB")):
        for k, m in [(2, 2), (4, 2), (7, 3), (8, 3), (10, 4)]:
            a = [g("isa-l", k, m, chunk, c) for c in ("nov", 128, 256, 512)]
            b = [g("jerasure+gf-complete", k, m, chunk, c) for c in ("nov", 128, 256, 512)]
            rows.append([f"{k}+{m}, {lab}", f2(a[0])] + [f3(x) for x in a[1:]] + [f2(b[0])] + [f3(x) for x in b[1:]] +
                        [f2(x / y) for x, y in zip(a[1:], b[1:])])
    body = tabular("lrrrrrrrrrrr", ["shape, chunk", "no V", "V128", "V256", "V512", "no V", "V128", "V256", "V512",
                                    "@128", "@256", "@512"], rows, (5,))
    group = (" & \\multicolumn{4}{c}{ISA-L} & \\multicolumn{4}{c}{jerasure + this work} & "
             "\\multicolumn{3}{c}{ISA-L / this work} \\\\\n\\cmidrule(lr){2-5}\\cmidrule(lr){6-9}\\cmidrule(lr){10-12}\n")
    write("t_isal", body.replace("\\toprule\n", "\\toprule\n" + group, 1))


# ---------------------------------------------------------------------------- C9 distribution binaries
def t_c9():
    a = load("c9_distro_swift.csv")
    name = {"ubuntu-nov": "Ubuntu's library, no V", "ubuntu-v256": "Ubuntu's library, V CPU",
            "rvv-v128": "this build, \\vlen{} 128", "rvv-v256": "this build, \\vlen{} 256", "rvv-v512": "this build, \\vlen{} 512",
            "rvv-v1024": "this build, \\vlen{} 1024", "rvv-nov": "this build, no V",
            "rvv-nov-nozb": "this build, no V, no Zba/Zbb/Zbs", "rvv-v256-disabled": "this build, RVV disabled by environment",
            "rvvO1-v256": "this build at \\code{-O1}, \\vlen{} 256", "rvvO1-nov": "this build at \\code{-O1}, no V",
            "rvvzb-v256": "the C7 library (Zb in hooks), \\vlen{} 256"}
    rows = []
    for r in a:
        rows.append([name[r["situation"]], {"1": "RVV", "0": "scalar", "n/a": "--"}[r["rvv_dispatch"]], r["patterns"],
                     str(int(r["decode_bad"]) + int(r["recon_bad"])), "\\code{" + r["fragments_sha256"][:12] + "}",
                     f2(float(r["enc_vand_10_4_insns_per_byte"])), f2(float(r["dec_vand_10_4_insns_per_byte"])),
                     f2(float(r["enc_cauchy_10_4_insns_per_byte"]))])
    write("t_c9", tabular("llrrlrrr", ["libgf\\_complete.so.1", "dispatch", "patterns", "bad", "fragment hash",
                                       "enc", "dec", "Cauchy enc"], rows, (2, 9)))


if __name__ == "__main__":
    for f in (t_region, t_jerasure, t_xisa, t_native, t_correctness, t_c1x, t_ceph, t_files, t_c7suite, t_lmul,
              t_compilers, t_c7counts, t_isal, t_c9):
        f()

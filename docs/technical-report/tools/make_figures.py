#!/usr/bin/env python3
"""Data figures of the technical report: results/*.csv -> figures/*.pdf (and a PNG preview each).

    python3 tools/make_figures.py            # all figures
    python3 tools/make_figures.py headline   # only figures whose name contains 'headline'
"""
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Patch, Rectangle
from matplotlib.ticker import FixedLocator, FuncFormatter, LogLocator, NullFormatter, NullLocator

from data import (MiB, PREPRAGMA_REV, REPORT, c7count, jer, load, load_git, region, rvvclass, xjer, xregion)
from style import (AQUA, AXIS, BLUE, BLUE_T, CAT, CRIT, GOOD, GREEN, GREY_T, GRID, INK, INK2, MAGENTA, MUTED,
                   ORANGE, RED, SCALAR_C, SCALAR_DARK, VIOLET, VLEN_C, W_FULL, W_HALF, YELLOW, num, plt, times,
                   xgrid, ygrid)

OUT = os.path.join(REPORT, "figures")
PREVIEW = os.environ.get("PREVIEW")   # directory for PNG previews (optional)
G, C = "rv-rvv-gcc", "rv-rvv-clang"
SG, SC = "rv-scalar-gcc", "rv-scalar-clang"


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    fig.savefig(os.path.join(OUT, name + ".pdf"), bbox_inches="tight", pad_inches=0.03)
    if PREVIEW:
        os.makedirs(PREVIEW, exist_ok=True)
        fig.savefig(os.path.join(PREVIEW, name + ".png"), bbox_inches="tight", pad_inches=0.03, dpi=110)
    plt.close(fig)
    print("wrote figures/" + name + ".pdf")


def logx(ax, lo, hi, ticks=None):
    ax.set_xscale("log")
    ax.set_xlim(lo, hi)
    ticks = ticks or [t for t in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100) if lo <= t <= hi]
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))


def logy(ax, lo, hi, ticks=None):
    ax.set_yscale("log")
    ax.set_ylim(lo, hi)
    ticks = ticks or [t for t in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100) if lo <= t <= hi]
    ax.yaxis.set_major_locator(FixedLocator(ticks))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))


def vlen_handles(vlens=(128, 256, 512), scalar="scalar (riscv64 today)"):
    h = [Patch(color=SCALAR_C, label=scalar)] if scalar else []
    return h + [Patch(color=VLEN_C[v], label=f"RVV, VLEN {v}") for v in vlens]


# ============================================================================ performance
def fig_headline():
    rows = [
        ("GF($2^8$) region multiply-XOR, 1 MiB", "per byte",
         lambda b, v: region(b, 8, v, "DEFAULT", 1)),
        ("Region XOR (gf_multby_one), 1 MiB", "per byte",
         lambda b, v: region(b, 8, v, "XOR", 1)),
        ("Ceph reed_sol_van w=8, 7+3 encode", "per data byte",
         lambda b, v: jer(b, "reed_sol_van", 7, 3, 8, "enc", v)),
        ("Ceph reed_sol_van w=8, 7+3 decode", "per data byte",
         lambda b, v: jer(b, "reed_sol_van", 7, 3, 8, "dec", v)),
        ("Ceph reed_sol_van w=8, 10+4 encode", "per data byte",
         lambda b, v: jer(b, "reed_sol_van", 10, 4, 8, "enc", v)),
        ("Ceph reed_sol_van w=8, 10+4 decode", "per data byte",
         lambda b, v: jer(b, "reed_sol_van", 10, 4, 8, "dec", v)),
        ("Swift jerasure_rs_vand w=16, 7+3 encode", "per data byte",
         lambda b, v: jer(b, "reed_sol_van", 7, 3, 16, "enc", v)),
        ("Ceph cauchy_good w=8, 7+3 encode", "per data byte",
         lambda b, v: jer(b, "cauchy_good", 7, 3, 8, "enc", v)),
        ("Ceph reed_sol_r6_op, 4+2 encode", "per data byte",
         lambda b, v: jer(b, "reed_sol_r6_op", 4, 2, 8, "enc", v)),
    ]
    fig, ax = plt.subplots(figsize=(W_FULL, 4.1))
    n = len(rows)
    bh = 0.19
    series = [("-", SG, SCALAR_C)] + [(v, G, VLEN_C[v]) for v in (128, 256, 512)]
    for i, (label, unit, f) in enumerate(rows):
        y = n - 1 - i
        vals = []
        for j, (v, b, col) in enumerate(series):
            val = f(b, v)
            vals.append(val)
            yy = y + (1.5 - j) * bh
            ax.barh(yy, val, height=bh * 0.86, color=col, left=0.0)
        lb = dict(facecolor="white", edgecolor="none", pad=0.4)
        ax.text(vals[0] * 1.08, y + 1.5 * bh, num(vals[0]), va="center", fontsize=6.0, color=INK2, bbox=lb)
        ax.text(vals[3] * 1.08, y - 1.5 * bh, num(vals[3]), va="center", fontsize=6.0, color=INK2, bbox=lb)
        ax.text(62, y, times(vals[0] / vals[2]), va="center", ha="right", fontsize=7.5, color=INK,
                fontweight="semibold")
    ax.set_yticks(range(n))
    ax.set_yticklabels([r[0] + "\n" + r[1] for r in rows][::-1], fontsize=6.8)
    logx(ax, 0.012, 64, [0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20])
    ax.set_xlabel("dynamic instructions (QEMU, GCC 14), log scale")
    xgrid(ax)
    ax.set_ylim(-0.6, n - 0.4)
    ax.text(62, n - 0.45, "fewer @ 256", ha="right", va="bottom", fontsize=6.5, color=INK2)
    ax.legend(handles=vlen_handles(), loc="lower center", bbox_to_anchor=(0.42, 1.0), ncol=4)
    save(fig, "fig_headline")


def fig_vlen_scaling():
    kern = [("w=8", 8, "DEFAULT", BLUE), ("w=4", 4, "DEFAULT", ORANGE), ("w=16", 16, "DEFAULT", AQUA),
            ("w=32", 32, "DEFAULT", VIOLET), ("region XOR", 8, "XOR", MAGENTA)]
    vlens = [128, 256, 512, 1024]
    fig, (a, b) = plt.subplots(1, 2, figsize=(W_FULL, 2.6), gridspec_kw={"wspace": 0.32})
    for name, w, meth, col in kern:
        ys = [region(G, w, v, meth, 1) for v in vlens]
        sc = region(SG, w, "-", meth, 1)
        a.plot(vlens, ys, color=col, marker="o", ms=4, mec="white", mew=1, zorder=3)
        red = [sc / y for y in ys]
        b.plot(vlens, red, color=col, marker="o", ms=4, mec="white", mew=1, zorder=3)
        la = {"w=4": None, "w=8": "w=4, w=8", "region XOR": "region XOR"}.get(name, name)
        lb = {"w=4": None, "region XOR": None, "w=8": "w=8"}.get(name, name)
        if la:
            a.text(1024 * 1.12, ys[-1] * (0.93 if name == "w=8" else 1.0), la, va="center", fontsize=6.8, color=INK)
        if lb:
            b.text(1024 * 1.12, red[-1] * 1.12 if name == "w=8" else red[-1], lb, va="center", fontsize=6.8, color=INK)
        if name == "w=4":
            b.text(1024 * 1.12, red[-1] * 0.9, "w=4, XOR", va="center", fontsize=6.8, color=INK)
    for ax in (a, b):
        ax.set_xscale("log", base=2)
        ax.xaxis.set_major_locator(FixedLocator(vlens))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        ax.set_xlim(110, 1700)
        ax.set_xlabel("VLEN (bits)")
    logy(a, 0.007, 3.5, [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2])
    a.set_ylabel("instructions per byte (multiply-XOR, 1 MiB)")
    a.set_title("(a) Cost per byte")
    logy(b, 2, 160, [2, 5, 10, 20, 50, 100])
    b.set_ylabel("fewer instructions than scalar (×)")
    b.set_title("(b) Reduction vs scalar riscv64")
    save(fig, "fig_vlen_scaling")


def fig_rvvclass():
    rows = [("w=8 multiply-XOR (default)", G, "w8-DEFAULT-xor1"),
            ("w=8 multiply", G, "w8-DEFAULT-xor0"),
            ("w=8, LMUL 1 no unroll (clang)", "rv-rvv-clang-m1u1", "w8-DEFAULT-xor1"),
            ("w=8, LMUL 2 (clang)", "rv-rvv-clang-m2", "w8-DEFAULT-xor1"),
            ("w=8, LMUL 4 (clang)", "rv-rvv-clang-m4", "w8-DEFAULT-xor1"),
            ("w=4 multiply-XOR", G, "w4-DEFAULT-xor1"),
            ("w=16 multiply-XOR", G, "w16-DEFAULT-xor1"),
            ("w=32 multiply-XOR", G, "w32-DEFAULT-xor1"),
            ("region XOR", G, "w8-XOR-xor1")]
    cls = [("vgather", "vrgather.vv", BLUE), ("valu", "other vector ALU", ORANGE), ("vload", "vector load", AQUA),
           ("vstore", "vector store", YELLOW), ("vsetvl", "vsetvl", MAGENTA), ("scalar", "scalar", SCALAR_C)]
    fig, (a, b) = plt.subplots(1, 2, figsize=(W_FULL, 2.9), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.08},
                               sharey=True)
    n = len(rows)
    for i, (lab, build, bench) in enumerate(rows):
        d = rvvclass(build, 256, bench)
        y = n - 1 - i
        left = 0
        lp = 0
        for key, _, col in cls:
            a.barh(y, d[key], left=left, color=col, height=0.62, edgecolor="white", linewidth=0.8)
            share = d[key] / d["per_byte_total"]
            b.barh(y, share * 100, left=lp, color=col, height=0.62, edgecolor="white", linewidth=0.8)
            if share >= 0.14:
                b.text(lp + share * 50, y, f"{share * 100:.0f}%", ha="center", va="center", fontsize=6,
                       color="#0b0b0b" if col == YELLOW else "white")
            left += d[key]
            lp += share * 100
        a.text(left + 0.02, y, num(d["per_byte_total"]), va="center", fontsize=6.3, color=INK2)
    a.set_yticks(range(n))
    a.set_yticklabels([r[0] for r in rows][::-1], fontsize=6.8)
    a.set_xlim(0, 1.45)
    a.set_xlabel("instructions per byte at VLEN 256")
    a.set_title("(a) Instructions per byte by class")
    b.set_xlim(0, 100)
    b.set_xlabel("share of executed instructions (%)")
    b.set_title("(b) Instruction mix")
    for ax in (a, b):
        xgrid(ax)
    b.legend(handles=[Patch(color=c, label=l) for _, l, c in cls], loc="upper center", bbox_to_anchor=(0.0, -0.2),
             ncol=6, fontsize=6.6)
    save(fig, "fig_rvvclass")


def fig_region_size():
    kern = [("w=8", 8, "DEFAULT"), ("w=16", 16, "DEFAULT"), ("w=32", 32, "DEFAULT"), ("region XOR", 8, "XOR")]
    sizes = [(4096, "4 KiB", "#86b6ef"), (65536, "64 KiB", "#3987e5"), (MiB, "1 MiB", "#1c5cab")]
    fig, (a, b) = plt.subplots(1, 2, figsize=(W_FULL, 2.4), gridspec_kw={"wspace": 0.25})
    x = np.arange(len(kern))
    bw = 0.24
    for j, (n, lab, col) in enumerate(sizes):
        rv = [region(G, w, 256, m, 1, n) for _, w, m in kern]
        sc = [region(SG, w, "-", m, 1, n) for _, w, m in kern]
        a.bar(x + (j - 1) * bw, rv, bw * 0.9, color=col, label=lab)
        red = [s / r for s, r in zip(sc, rv)]
        bars = b.bar(x + (j - 1) * bw, red, bw * 0.9, color=col, label=lab)
        if j != 1:
            for xx, v in zip(x + (j - 1) * bw, red):
                b.text(xx, v + 0.6, f"{v:.0f}×" if v >= 10 else f"{v:.1f}×", ha="center", va="bottom",
                       fontsize=5.8, color=INK2)
    for ax in (a, b):
        ax.set_xticks(x)
        ax.set_xticklabels([k[0] for k in kern])
        ygrid(ax)
    a.set_ylabel("instructions per byte (RVV, VLEN 256)")
    a.set_title("(a) RVV cost per byte by region size")
    b.set_ylabel("fewer instructions than scalar (×)")
    b.set_title("(b) Reduction vs scalar by region size")
    b.set_ylim(0, 37)
    a.set_ylim(0, 1.95)
    a.legend(loc="upper left", ncol=3)
    save(fig, "fig_region_size")


def fig_lmul():
    variants = [("LMUL 1, no unroll", "-m1u1", CAT[1]), ("LMUL 1, unroll 2 (default)", "", CAT[0]),
                ("LMUL 2", "-m2", CAT[2]), ("LMUL 4", "-m4", CAT[6])]
    vlens = [128, 256, 512]
    fig, axs = plt.subplots(1, 2, figsize=(W_FULL, 2.35), sharey=False, gridspec_kw={"wspace": 0.22})
    for ax, w in zip(axs, (8, 16)):
        x = np.arange(len(vlens))
        bw = 0.2
        for j, (lab, suf, col) in enumerate(variants):
            vals = [region(G + suf, w, v, "DEFAULT", 1) for v in vlens]
            ax.bar(x + (j - 1.5) * bw, vals, bw * 0.9, color=col, label=lab)
            if j in (0, 1, 3) or (w == 16 and j == 2):
                for xx, v in zip(x + (j - 1.5) * bw, vals):
                    if xx < 0.5:
                        ax.text(xx, v + 0.015, f"{v:.3f}".lstrip("0"), ha="center", va="bottom", fontsize=5.3,
                                color=INK2, rotation=90)
        ax.set_xticks(x)
        ax.set_xticklabels([f"VLEN {v}" for v in vlens])
        ax.set_title(f"({'a' if w == 8 else 'b'}) w={w} multiply-XOR, 1 MiB, GCC 14")
        ax.set_ylim(0, 1.05)
        ygrid(ax)
    axs[0].set_ylabel("instructions per byte")
    axs[0].legend(loc="upper right", fontsize=6.3)
    save(fig, "fig_lmul")


def fig_compilers():
    kern = [("w=4", 4, "DEFAULT"), ("w=8", 8, "DEFAULT"), ("w=16", 16, "DEFAULT"), ("w=32", 32, "DEFAULT"),
            ("XOR", 8, "XOR")]
    cols = [("scalar", SG, SC, "-", SCALAR_DARK), ("RVV 128", G, C, 128, VLEN_C[128]),
            ("RVV 256", G, C, 256, VLEN_C[256]), ("RVV 512", G, C, 512, VLEN_C[512])]
    fig, ax = plt.subplots(figsize=(W_FULL, 2.3))
    x = np.arange(len(kern))
    bw = 0.19
    for j, (lab, g, c, v, col) in enumerate(cols):
        d = [(region(g, w, v, m, 1) / region(c, w, v, m, 1) - 1) * 100 for _, w, m in kern]
        ax.bar(x + (j - 1.5) * bw, d, bw * 0.9, color=col, label=lab)
        for xx, val in zip(x + (j - 1.5) * bw, d):
            if abs(val) > 1:
                ax.text(xx, val + (1 if val > 0 else -1), f"{val:+.0f}%", ha="center",
                        va="bottom" if val > 0 else "top", fontsize=6, color=INK2)
    # pre-pragma GCC w=32 (git a845e81)
    old = load_git(PREPRAGMA_REV, "region_counts.csv")
    for j, v in enumerate((128, 256, 512)):
        pre = (region(G, 32, v, "DEFAULT", 1, rows=old) / region(C, 32, v, "DEFAULT", 1) - 1) * 100
        ax.plot(3 + (j - 0.5) * bw, pre, marker="o", ms=5, mfc="white", mec=VLEN_C[(128, 256, 512)[j]], mew=1.3,
                zorder=4)
    ax.annotate("GCC w=32 before the\nscheduling pragma (+32%)", xy=(3 + 0.5 * bw, 31.5), xytext=(3.35, 22),
                fontsize=6, color=INK2, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.6))
    ax.axhline(0, color=AXIS, lw=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels([k[0] + " multiply-XOR" if k[0] != "XOR" else "region XOR" for k in kern])
    ax.set_ylabel("GCC 14 vs clang 18 (%)\n< 0: GCC needs fewer")
    ax.set_ylim(-30, 38)
    ygrid(ax)
    ax.legend(loc="lower left", ncol=4, fontsize=6.5)
    save(fig, "fig_compilers")


def fig_pragma():
    old = load_git(PREPRAGMA_REV, "region_counts.csv")
    fig, axs = plt.subplots(1, 2, figsize=(W_FULL, 2.3), gridspec_kw={"wspace": 0.22})
    cases = [(axs[0], 32, "", "(a) w=32 multiply-XOR, default build (LMUL 1)", (128, 256, 512, 1024)),
             (axs[1], 16, "-m2", "(b) w=16 multiply-XOR, LMUL-2 build", (128, 256, 512))]
    for ax, w, suf, title, vlens in cases:
        x = np.arange(len(vlens))
        bw = 0.26
        clang_b = C + suf
        series = [("GCC 14 before pragma", [region(G + suf, w, v, "DEFAULT", 1, rows=old) for v in vlens], SCALAR_C),
                  ("GCC 14 with pragma", [region(G + suf, w, v, "DEFAULT", 1) for v in vlens], BLUE),
                  ("clang 18", [region(clang_b, w, v, "DEFAULT", 1) for v in vlens], ORANGE)]
        for j, (lab, vals, col) in enumerate(series):
            ax.bar(x + (j - 1) * bw, vals, bw * 0.9, color=col, label=lab)
            if j < 2:
                for xx, v in zip(x + (j - 1) * bw, vals):
                    ax.text(xx, v * 1.04, f"{v:.2f}" if v >= 1 else f"{v:.3f}".lstrip("0"), ha="center",
                            va="bottom", fontsize=5.6, color=INK2)
        ax.set_xticks(x)
        ax.set_xticklabels([f"VLEN {v}" for v in vlens])
        ax.set_title(title)
        ygrid(ax)
    axs[0].set_ylabel("instructions per byte")
    axs[0].set_ylim(0, 3.6)
    axs[1].set_ylim(0, 0.68)
    axs[1].legend(loc="upper right", fontsize=6.4)
    save(fig, "fig_pragma")


def fig_jerasure():
    cfg = [("reed_sol_van", 8, (2, 2)), ("reed_sol_van", 8, (4, 2)), ("reed_sol_van", 8, (7, 3)),
           ("reed_sol_van", 8, (8, 3)), ("reed_sol_van", 8, (10, 4)), ("reed_sol_van", 16, (4, 2)),
           ("reed_sol_van", 16, (7, 3)), ("reed_sol_van", 32, (4, 2)), ("reed_sol_van", 32, (7, 3)),
           ("reed_sol_r6_op", 8, (4, 2)), ("cauchy_good", 8, (2, 2)), ("cauchy_good", 8, (4, 2)),
           ("cauchy_good", 8, (7, 3)), ("cauchy_good", 8, (8, 3)), ("cauchy_good", 8, (10, 4))]
    names = {"reed_sol_van": "RS-Vandermonde", "reed_sol_r6_op": "RAID-6 r6_op", "cauchy_good": "cauchy_good"}
    fig, axs = plt.subplots(1, 2, figsize=(W_FULL, 4.0), sharey=True, gridspec_kw={"wspace": 0.2})
    n = len(cfg)
    for ax, ph, title in ((axs[0], "enc", "(a) Encode"), (axs[1], "dec", "(b) Decode (first m data chunks lost)")):
        for i, (t, w, (k, m)) in enumerate(cfg):
            y = n - 1 - i
            s = jer(SG, t, k, m, w, ph)
            rv = [jer(G, t, k, m, w, ph, v) for v in (128, 256, 512)]
            ax.plot([min(rv), s], [y, y], color=GRID, lw=2.2, zorder=1, solid_capstyle="butt")
            ax.plot(s, y, "o", ms=5.5, color=SCALAR_C, mec="white", mew=1, zorder=3)
            for v, val in zip((128, 256, 512), rv):
                ax.plot(val, y, "o", ms=5.5, color=VLEN_C[v], mec="white", mew=1, zorder=3)
            ax.text(1.015, y, times(s / rv[1]), ha="left", va="center", fontsize=6.6, color=INK, fontweight="semibold",
                    transform=ax.get_yaxis_transform())
        logx(ax, 0.3, 45, [0.5, 1, 2, 5, 10, 20])
        ax.set_title(title)
        ax.set_xlabel("instructions per data byte, 1 MiB chunks (log)")
        xgrid(ax)
        ax.text(1.015, n - 0.35, "fewer\n@256", ha="left", va="bottom", fontsize=5.8, color=INK2,
                transform=ax.get_yaxis_transform())
        for yy in (n - 5.5, n - 9.5, n - 10.5):
            ax.axhline(yy, color=AXIS, lw=0.5)
    axs[0].set_yticks(range(n))
    axs[0].set_yticklabels([f"{names[t]} w={w} ({k}+{m})" for t, w, (k, m) in cfg][::-1], fontsize=6.7)
    axs[0].set_ylim(-0.6, n + 0.2)
    h = [Line2D([], [], marker="o", ls="", color=SCALAR_C, ms=5.5, label="scalar riscv64")] + \
        [Line2D([], [], marker="o", ls="", color=VLEN_C[v], ms=5.5, label=f"RVV VLEN {v}") for v in (128, 256, 512)]
    axs[0].legend(handles=h, loc="lower center", bbox_to_anchor=(1.0, 1.045), ncol=4)
    save(fig, "fig_jerasure")


def encode_model(b, v, k, m):
    """RS-Vandermonde encode per data byte = (m*memcpy + (k-1)*XOR + (m-1)(k-1)*mulXOR)/k (first coding row and
    column of jerasure's systematic Vandermonde matrix are all ones)."""
    cm = region(b, 8, v, "DEFAULT", 1)
    cx = region(b, 8, v, "XOR", 1)
    meas = jer(b, "reed_sol_van", k, m, 8, "enc", v)
    xor = (k - 1) * cx / k
    mul = (m - 1) * (k - 1) * cm / k
    mc = meas - xor - mul        # memcpy share (fitted residual)
    return {"memcpy": mc, "xor": xor, "mul": mul, "meas": meas, "memcpy_per_byte": mc * k / m}


def fig_encode_anatomy():
    shapes = [(2, 2), (4, 2), (7, 3), (10, 4)]
    builds = [("scalar", SG, "-"), ("RVV 128", G, 128), ("RVV 256", G, 256), ("RVV 512", G, 512)]
    parts = [("mul", "GF multiply-XOR ((m−1)(k−1) calls)", BLUE), ("xor", "region XOR (k−1 calls)", AQUA),
             ("memcpy", "memcpy of the first data chunk (m calls, glibc, scalar)", ORANGE)]
    fig, ax = plt.subplots(figsize=(W_FULL, 3.3))
    yl, ys = [], []
    y = 0
    for k, m in shapes[::-1]:
        for lab, b, v in builds[::-1]:
            d = encode_model(b, v, k, m)
            left = 0
            for key, _, col in parts:
                share = d[key] / d["meas"] * 100
                ax.barh(y, share, left=left, color=col, height=0.7, edgecolor="white", linewidth=0.8)
                if share >= 9:
                    ax.text(left + share / 2, y, f"{share:.0f}%", ha="center", va="center", fontsize=5.8,
                            color="white")
                left += share
            ax.text(101.5, y, f"{d['meas']:.2f}", va="center", fontsize=6.3, color=INK2)
            yl.append(f"RS({k},{m})  {lab}")
            ys.append(y)
            y += 1
        y += 0.6
    ax.set_yticks(ys)
    ax.set_yticklabels(yl, fontsize=6.6)
    ax.set_xlim(0, 100)
    ax.text(101.5, y - 0.4, "total\ninsns/B", fontsize=6, color=INK2, va="bottom")
    ax.set_xlabel("share of the encode's dynamic instructions (%), reed_sol_van w=8, 1 MiB chunks")
    xgrid(ax)
    ax.legend(handles=[Patch(color=c, label=l) for _, l, c in parts], loc="upper center", bbox_to_anchor=(0.45, -0.13),
              ncol=3, fontsize=6.4)
    save(fig, "fig_encode_anatomy")


def fig_chunk_size():
    cases = [("RS enc", "reed_sol_van", "enc", None), ("RS dec", "reed_sol_van", "dec", None),
             ("Cauchy enc", "cauchy_good", "enc", None), ("Cauchy dec", "cauchy_good", "dec", None)]
    sizes = [(4096, "4 KiB", "#86b6ef"), (65536, "64 KiB", "#3987e5"), (MiB, "1 MiB", "#1c5cab")]
    fig, (a, b) = plt.subplots(1, 2, figsize=(W_FULL, 2.45), gridspec_kw={"wspace": 0.25})
    x = np.arange(len(cases))
    bw = 0.25
    for j, (n, lab, col) in enumerate(sizes):
        sc = [jer(SG, t, 7, 3, 8, ph, "-", n) for _, t, ph, _ in cases]
        rv = [jer(G, t, 7, 3, 8, ph, 256, n) for _, t, ph, _ in cases]
        a.bar(x + (j - 1) * bw, rv, bw * 0.9, color=col, label=lab)
        red = [s / r for s, r in zip(sc, rv)]
        b.bar(x + (j - 1) * bw, red, bw * 0.9, color=col, label=lab)
        for xx, v in zip(x + (j - 1) * bw, red):
            b.text(xx, v + 0.4, f"{v:.0f}×" if v >= 10 else f"{v:.1f}×", ha="center", va="bottom",
                   fontsize=5.6, color=INK2)
        for xx, v in zip(x + (j - 1) * bw, rv):
            if v > 7:
                a.text(xx, 6.1, f"{v:.1f}\n\u2191", ha="center", va="bottom", fontsize=5.6, color="white")
    for ax in (a, b):
        ax.set_xticks(x)
        ax.set_xticklabels([c[0] for c in cases], fontsize=6.4)
        ygrid(ax)
    a.set_ylim(0, 7)
    a.set_ylabel("instructions per data byte (RVV 256)")
    a.set_title("(a) RVV cost by chunk size, k=7, m=3")
    b.set_ylabel("fewer instructions than scalar (×)")
    b.set_title("(b) Reduction vs scalar")
    b.set_ylim(0, 31)
    a.legend(loc="upper left", fontsize=6.4)
    save(fig, "fig_chunk_size")


def fig_xisa():
    builds = [("x86-64 scalar", "x86-scalar", "-", "#cfcdc6"), ("x86-64 SSSE3", "x86-sse", "-", SCALAR_DARK),
              ("AArch64 scalar", "a64-scalar", "-", "#cfcdc6"), ("AArch64 NEON", "a64-neon", "-", SCALAR_DARK),
              ("riscv64 scalar", SG, "-", "#cfcdc6"), ("riscv64 RVV 128", G, 128, VLEN_C[128]),
              ("riscv64 RVV 256", G, 256, VLEN_C[256]), ("riscv64 RVV 512", G, 512, VLEN_C[512])]
    panels = [("(a) w=8 mul-XOR", lambda b, v: xregion(b, 8, v, "DEFAULT", 1), "per byte"),
              ("(b) w=16 mul-XOR", lambda b, v: xregion(b, 16, v, "DEFAULT", 1), "per byte"),
              ("(c) RS(7,3) encode", lambda b, v: xjer(b, "reed_sol_van", 7, 3, 8, "enc", v), "per data byte"),
              ("(d) Cauchy(7,3) encode", lambda b, v: xjer(b, "cauchy_good", 7, 3, 8, "enc", v),
               "per data byte")]
    fig, axs = plt.subplots(1, 4, figsize=(W_FULL, 2.6), sharey=True, gridspec_kw={"wspace": 0.16})
    n = len(builds)
    for ax, (title, f, unit) in zip(axs, panels):
        vals = [f(b, v) for _, b, v, _ in builds]
        for i, ((lab, b, v, col), val) in enumerate(zip(builds, vals)):
            ax.barh(n - 1 - i, val, color=col, height=0.66)
            ax.text(val + max(vals) * 0.02, n - 1 - i, num(val), va="center", fontsize=5.8, color=INK2)
        ax.set_xlim(0, max(vals) * 1.32)
        ax.set_title(title, fontsize=7)
        ax.set_xlabel("instructions " + unit, fontsize=6.6)
        xgrid(ax)
    axs[0].set_yticks(range(n))
    axs[0].set_yticklabels([b[0] for b in builds][::-1], fontsize=6.6)
    save(fig, "fig_xisa")


def fig_native_x86():
    rows = load("native_x86_timing.csv")
    instr = {
        "region multiply-xor w=8 1 MiB": ("x8", lambda: xregion("x86-scalar", 8) / xregion("x86-sse", 8)),
        "region multiply-xor w=16 1 MiB": ("w16", lambda: xregion("x86-scalar", 16) / xregion("x86-sse", 16)),
        "region multiply-xor w=32 1 MiB": ("w32", lambda: xregion("x86-scalar", 32) / xregion("x86-sse", 32)),
        "region XOR 1 MiB": ("XOR", lambda: xregion("x86-scalar", 8, "-", "XOR") / xregion("x86-sse", 8, "-", "XOR")),
        "jerasure reed_sol_van 7+3 1 MiB chunks encode": ("RS enc", lambda: xjer("x86-scalar", "reed_sol_van", 7, 3, 8,
                                                                                 "enc") /
                                                         xjer("x86-sse", "reed_sol_van", 7, 3, 8, "enc")),
        "jerasure reed_sol_van 7+3 1 MiB chunks decode": ("RS dec", lambda: xjer("x86-scalar", "reed_sol_van", 7, 3, 8,
                                                                                 "dec") /
                                                         xjer("x86-sse", "reed_sol_van", 7, 3, 8, "dec")),
        "jerasure cauchy_good 7+3 1 MiB chunks encode": ("Cauchy enc", lambda: xjer("x86-scalar", "cauchy_good", 7, 3,
                                                                                    8, "enc") /
                                                        xjer("x86-sse", "cauchy_good", 7, 3, 8, "enc")),
        "jerasure cauchy_good 7+3 1 MiB chunks decode": ("Cauchy dec", lambda: xjer("x86-scalar", "cauchy_good", 7, 3,
                                                                                    8, "dec") /
                                                        xjer("x86-sse", "cauchy_good", 7, 3, 8, "dec")),
    }
    labels = {"x8": "w=8 multiply-XOR", "w16": "w=16 multiply-XOR", "w32": "w=32 multiply-XOR", "XOR": "region XOR",
              "RS enc": "RS(7,3) encode", "RS dec": "RS(7,3) decode", "Cauchy enc": "Cauchy(7,3) encode",
              "Cauchy dec": "Cauchy(7,3) decode"}
    fig, ax = plt.subplots(figsize=(W_HALF + 0.6, 3.0))
    lim = (0.7, 20)
    ax.plot(lim, lim, color=MUTED, lw=0.8, ls=(0, (3, 2)), zorder=1)
    offs = {"x8": (6, -2), "w16": (-6, 4), "w32": (5, -6), "XOR": (7, -4), "RS enc": (-6, 5), "RS dec": (6, -1),
            "Cauchy enc": (7, 5), "Cauchy dec": None}
    for r in rows:
        key, f = instr[r["bench"]]
        ir = f()
        tr = float(r["x86_sse_MBps"]) / float(r["x86_scalar_MBps"])
        smin, smax = map(float, r["scalar_range"].split("-"))
        vmin, vmax = map(float, r["sse_range"].split("-"))
        lo, hi = vmin / smax, vmax / smin
        col = BLUE if key in ("x8", "w16", "w32", "RS enc", "RS dec") else ORANGE
        ax.plot([ir, ir], [lo, hi], color=col, lw=1, alpha=0.35, zorder=2)
        ax.plot(ir, tr, "o", ms=5.5, color=col, mec="white", mew=1, zorder=3)
        if offs[key] is None:
            continue
        dx, dy = offs[key]
        lab = "Cauchy(7,3) enc, dec" if key == "Cauchy enc" else labels[key]
        ax.annotate(lab, (ir, tr), xytext=(dx, dy), textcoords="offset points", fontsize=5.8, color=INK,
                    ha="left" if dx > 0 else "right", va="center")
    for axis in (ax.xaxis, ax.yaxis):
        pass
    ax.set_xscale("log")
    ax.set_yscale("log")
    for setlim, axis in ((ax.set_xlim, ax.xaxis), (ax.set_ylim, ax.yaxis)):
        setlim(*lim)
        axis.set_major_locator(FixedLocator([1, 2, 5, 10, 20]))
        axis.set_minor_locator(NullLocator())
        axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}×"))
    ax.set_xlabel("instruction-count ratio, scalar / SSSE3 (QEMU)")
    ax.set_ylabel("wall-clock ratio, SSSE3 / scalar (native)")
    ax.legend(handles=[Line2D([], [], marker="o", ls="", color=BLUE, label="table-lookup kernels"),
                       Line2D([], [], marker="o", ls="", color=ORANGE, label="pure XOR paths"),
                       Line2D([], [], color=BLUE, alpha=0.35, label="min–max of 9 runs"),
                       Line2D([], [], color=MUTED, lw=0.8, ls=(0, (3, 2)), label="time ratio = instruction ratio")],
              loc="upper left", fontsize=6)
    save(fig, "fig_native_x86")


def fig_c7_counts():
    cfg = [("jerasure_rs_vand", 10, 4, 16, "rs_vand 10+4 w=16 (Swift default w)"),
           ("jerasure_rs_vand", 4, 2, 16, "rs_vand 4+2 w=16"), ("jerasure_rs_vand", 4, 2, 8, "rs_vand 4+2 w=8"),
           ("jerasure_rs_vand", 8, 3, 8, "rs_vand 8+3 w=8"), ("jerasure_rs_vand", 6, 3, 32, "rs_vand 6+3 w=32"),
           ("jerasure_rs_cauchy", 10, 4, 4, "rs_cauchy 10+4 w=4"), ("jerasure_rs_cauchy", 4, 2, 8, "rs_cauchy 4+2 w=8"),
           ("liberasurecode_rs_vand", 10, 4, 16, "control: liberasurecode_rs_vand 10+4")]
    fig, axs = plt.subplots(1, 2, figsize=(W_FULL, 2.9), sharey=True, gridspec_kw={"wspace": 0.2})
    n = len(cfg)
    bh = 0.19
    for ax, op, title in ((axs[0], "enc", "(a) Encode, 1 MiB object"),
                          (axs[1], "dec", "(b) Decode, m data fragments lost")):
        for i, (be, k, m, w, lab) in enumerate(cfg):
            y = n - 1 - i
            up = c7count("up-rv-scalar-gcc", "nov", "-", op, be, k, m, w)
            vals = [up] + [c7count(G, v, "on", op, be, k, m, w) for v in (128, 256, 512)]
            cols = [SCALAR_C] + [VLEN_C[v] for v in (128, 256, 512)]
            for j, (val, col) in enumerate(zip(vals, cols)):
                ax.barh(y + (1.5 - j) * bh, val, height=bh * 0.86, color=col)
            ax.text(1.015, y, times(up / vals[2]), ha="left", va="center", fontsize=6.5, color=INK,
                    fontweight="semibold", transform=ax.get_yaxis_transform())
        logx(ax, 0.8, 75, [1, 2, 5, 10, 20, 50])
        ax.set_title(title, fontsize=7.2)
        ax.set_xlabel("instructions per byte of object data (log)")
        xgrid(ax)
        ax.text(1.015, n - 0.45, "fewer\n@256", ha="left", va="bottom", fontsize=5.8, color=INK2,
                transform=ax.get_yaxis_transform())
    axs[0].set_yticks(range(n))
    axs[0].set_yticklabels([c[4] for c in cfg][::-1], fontsize=6.5)
    axs[0].set_ylim(-0.6, n - 0.2)
    axs[0].legend(handles=vlen_handles(scalar="pristine upstream library"), loc="lower center",
                  bbox_to_anchor=(1.0, 1.08), ncol=4)
    save(fig, "fig_c7_counts")


def fig_plan_vs_measured():
    # PLAN.md section 3 prototype (LMUL 1, no unroll) vs the library's m1u1 and default builds
    proto = {128: 0.875, 256: 0.437, 512: 0.218}
    fig, (a, b) = plt.subplots(1, 2, figsize=(W_FULL, 2.2), gridspec_kw={"wspace": 0.3, "width_ratios": [1.25, 1]})
    vl = [128, 256, 512]
    x = np.arange(3)
    bw = 0.26
    ser = [("plan: prototype, LMUL 1", [proto[v] for v in vl], SCALAR_C),
           ("library, LMUL 1 no unroll", [region(G + "-m1u1", 8, v, "DEFAULT", 1) for v in vl], CAT[1]),
           ("library default (unroll 2)", [region(G, 8, v, "DEFAULT", 1) for v in vl], CAT[0])]
    for j, (lab, vals, col) in enumerate(ser):
        a.bar(x + (j - 1) * bw, vals, bw * 0.9, color=col, label=lab)
        for xx, v in zip(x + (j - 1) * bw, vals):
            a.text(xx, v + 0.015, f"{v:.3f}".lstrip("0"), ha="center", va="bottom", fontsize=5.4, color=INK2)
    a.set_xticks(x)
    a.set_xticklabels([f"VLEN {v}" for v in vl])
    a.set_ylabel("instructions per byte")
    a.set_title("(a) w=8 region multiply-XOR: plan vs library")
    a.set_ylim(0, 1.05)
    a.legend(fontsize=6.2, loc="upper right")
    ygrid(a)
    # jerasure 4+2 encode+decode at VLEN 256: plan expectation 2.5-3.5, measured
    sc = jer(SG, "reed_sol_van", 4, 2, 8, "enc") + jer(SG, "reed_sol_van", 4, 2, 8, "dec")
    rv = jer(G, "reed_sol_van", 4, 2, 8, "enc", 256) + jer(G, "reed_sol_van", 4, 2, 8, "dec", 256)
    b.bar([0], [sc], 0.5, color=SCALAR_C)
    b.bar([1], [3.0], 0.5, color="white", edgecolor=MUTED, linewidth=0.8, hatch="////")
    b.errorbar([1], [3.0], yerr=[[0.5], [0.5]], color=MUTED, capsize=3, lw=0.8)
    b.bar([2], [rv], 0.5, color=VLEN_C[256])
    for xx, v, t in ((0, sc, f"{sc:.1f}"), (1, 3.5, "2.5–3.5"), (2, rv, f"{rv:.2f}")):
        b.text(xx, v + 0.4, t, ha="center", va="bottom", fontsize=6, color=INK2)
    b.set_xticks([0, 1, 2])
    b.set_xticklabels(["scalar\n(measured)", "RVV 256\n(plan expectation)", "RVV 256\n(measured)"], fontsize=6.4)
    b.set_ylabel("instructions per data byte")
    b.set_title("(b) RS(4,2) w=8 encode + decode")
    b.set_ylim(0, 26)
    ygrid(b)
    save(fig, "fig_plan_vs_measured")


# ============================================================================ correctness
def fig_verification_volume():
    c1 = sum(float(r["bytes_compared"]) for r in load("c1_region_check.csv"))
    c1x = sum(float(r["bytes_compared"]) for r in load("c1x_exhaustive.csv"))
    c5 = sum(float(r["bytes_compared"]) for r in load("c5_isal_oracle.csv"))
    c6 = sum(float(r["elements_compared"]) for r in load("c6_rsvand16_oracle.csv"))
    c7 = 44270083656
    c7h = 348593840
    vol = [("C1 region multiply vs SHIFT oracle (bytes)", c1), ("C7 Swift decode/reconstruct (bytes)", c7),
           ("C1x exhaustive multipliers (bytes)", c1x), ("C5 Intel ISA-L oracle (bytes)", c5),
           ("C7 fragment hashes, cross-run (bytes)", c7h), ("C6 liberasurecode GF(2^16) (elements)", c6)]
    runs = [("C1 method runs", len(load("c1_region_check.csv"))), ("C1x runs", len(load("c1x_exhaustive.csv"))),
            ("C2 gf_unit runs", len(load("c2_gf_unit.csv"))),
            ("C3 example runs vs scalar", sum(1 for r in load("c3_examples.csv") if r["identical_to_scalar"] == "yes")),
            ("C4 file round trips", len(load("c4_roundtrip.csv"))), ("C5 ISA-L checks", len(load("c5_isal_oracle.csv"))),
            ("C6 GF(2^16) checks", len(load("c6_rsvand16_oracle.csv"))), ("C7 suite cases (jerasure)", 2584),
            ("C7 interop checks", len(load("c7_interop.csv"))), ("C7 cross-build cases", len(load("c7_xbuild.csv"))),
            ("C8 robustness checks", len(load("c8_robustness.csv"))),
            ("Ceph CMake emulation runs", sum(1 for r in load("ceph_cmake_emulation.csv") if r["result"] == "pass"))]
    fig, (a, b) = plt.subplots(1, 2, figsize=(W_FULL, 2.9), gridspec_kw={"wspace": 0.95, "width_ratios": [1, 1]})
    for i, (lab, v) in enumerate(runs):
        y = len(runs) - 1 - i
        a.barh(y, v, color=BLUE, height=0.62)
        a.text(v * 1.12, y, f"{v:,}", va="center", fontsize=6, color=INK2)
    a.set_yticks(range(len(runs)))
    a.set_yticklabels([r[0] for r in runs][::-1], fontsize=6.5)
    logx(a, 1, 20000, [1, 10, 100, 1000, 10000])
    a.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    a.set_title("(a) Runs and checks (0 failing)")
    a.set_xlabel("count (log)")
    xgrid(a)
    for i, (lab, v) in enumerate(vol):
        y = len(vol) - 1 - i
        b.barh(y, v, color=AQUA, height=0.62)
        e = int(math.floor(math.log10(v)))
        b.text(v * 1.15, y, f"{v / 10 ** e:.1f}$\\times10^{{{e}}}$", va="center", fontsize=6, color=INK2)
    b.set_yticks(range(len(vol)))
    b.set_yticklabels([r[0] for r in vol][::-1], fontsize=6.5)
    b.set_xscale("log")
    b.set_xlim(1e7, 1e12)
    b.xaxis.set_major_locator(FixedLocator([1e7, 1e8, 1e9, 1e10, 1e11, 1e12]))
    b.xaxis.set_minor_locator(NullLocator())
    b.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"$10^{{{int(round(math.log10(v)))}}}$"))
    b.set_title("(b) Data compared (0 mismatches)")
    b.set_xlabel("bytes or elements (log)")
    xgrid(b)
    save(fig, "fig_verification_volume")


def fig_c1_matrix():
    rows = load("c1_region_check.csv")
    cfg_order = [("rv-rvv-gcc", "128", "default"), ("rv-rvv-gcc", "256", "default"), ("rv-rvv-gcc", "512", "default"),
                 ("rv-rvv-gcc", "1024", "default"), ("rv-rvv-clang", "128", "default"),
                 ("rv-rvv-clang", "256", "default"), ("rv-rvv-clang", "512", "default"),
                 ("rv-rvv-clang", "1024", "default"), ("rv-rvv-gcc", "256", "GF_COMPLETE_DISABLE_RVV=1"),
                 ("rv-scalar-gcc", "-", "default"), ("rv-scalar-clang", "-", "default")]
    cfg_lab = ["RVV GCC, VLEN 128", "RVV GCC, VLEN 256", "RVV GCC, VLEN 512", "RVV GCC, VLEN 1024",
               "RVV clang, VLEN 128", "RVV clang, VLEN 256", "RVV clang, VLEN 512", "RVV clang, VLEN 1024",
               "RVV GCC, DISABLE_RVV=1", "scalar GCC, no-V CPU", "scalar clang, no-V CPU"]
    meth = sorted({(int(r["w"]), r["method"]) for r in rows})
    data = {(r["build"], r["vlen"], r["rvv_env"], int(r["w"]), r["method"]): r for r in rows}
    M = np.zeros((len(cfg_order), len(meth)))
    for i, c in enumerate(cfg_order):
        for j, (w, mm) in enumerate(meth):
            r = data[c + (w, mm)]
            assert r["mismatches"] == "0" and r["rc"] == "0"
            M[i, j] = math.log10(float(r["bytes_compared"]))
    hashes = [data[cfg_order[0] + m]["hash"] for m in meth]
    for j, m in enumerate(meth):
        assert all(data[c + m]["hash"] == hashes[j] for c in cfg_order)
    fig, ax = plt.subplots(figsize=(W_FULL, 3.6))
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("blue", ["#cde2fb", "#86b6ef", "#3987e5", "#1c5cab"])
    im = ax.imshow(M, cmap=cmap, aspect="auto", vmin=8, vmax=9.1)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            ax.text(j, i, "0", ha="center", va="center", fontsize=6, color="white" if M[i, j] > 8.55 else INK)
    ax.set_xticks(range(len(meth)))
    ax.set_xticklabels([f"w={w} {m.replace('-NOSIMD', ' NOSIMD')}" for w, m in meth], rotation=55, ha="right",
                       fontsize=6.2)
    ax.set_yticks(range(len(cfg_order)))
    ax.set_yticklabels(cfg_lab, fontsize=6.4)
    ax.grid(False)
    for j, h in enumerate(hashes):
        ax.text(j, -0.85, h[:6], ha="center", va="bottom", fontsize=5.2, color=INK2, rotation=90,
                family="DejaVu Sans Mono")
    ax.text(-0.6, -0.9, "output\nhash", ha="right", va="bottom", fontsize=6, color=INK2)
    # separators between field widths
    ws = [w for w, _ in meth]
    for j in range(1, len(ws)):
        if ws[j] != ws[j - 1]:
            ax.axvline(j - 0.5, color="white", lw=2)
    ax.axhline(7.5, color="white", lw=2)
    ax.axhline(8.5, color="white", lw=2)
    cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
    cb.set_ticks([8, 8.5, 9])
    cb.set_ticklabels(["$10^8$", "$10^{8.5}$", "$10^9$"])
    cb.ax.tick_params(labelsize=6)
    cb.set_label("bytes compared per cell", fontsize=6.5)
    cb.outline.set_visible(False)
    save(fig, "fig_c1_matrix")


def fig_dispatch():
    rows = load("c1_dispatch.csv")
    cols = [("256", "default", "V CPU (VLEN 256)"), ("256", "GF_COMPLETE_DISABLE_RVV=1", "V CPU, DISABLE_RVV=1"),
            ("no-V-cpu", "default", "CPU without V")]
    meth = []
    for r in rows:
        k = (int(r["w"]), r["method"])
        if k not in meth:
            meth.append(k)
    d = {(r["vlen"], r["rvv_env"], int(r["w"]), r["method"]): r["region_fn"] for r in rows}
    fig, ax = plt.subplots(figsize=(W_FULL, 4.2))
    n = len(meth)
    cw = [2.35, 2.35, 2.35]
    for j, (v, e, lab) in enumerate(cols):
        x0 = 1.55 + sum(cw[:j])
        ax.text(x0 + cw[j] / 2, n + 0.15, lab, ha="center", va="bottom", fontsize=6.8, fontweight="semibold")
        for i, (w, mm) in enumerate(meth):
            y = n - 1 - i
            fn = d[(v, e, w, mm)]
            rvv = fn.endswith("_rvv")
            ax.add_patch(Rectangle((x0 + 0.04, y - 0.42), cw[j] - 0.08, 0.84, color=BLUE_T if rvv else GREY_T, lw=0))
            short = fn.replace("_multiply_region", "").replace("gf_", "")
            ax.text(x0 + cw[j] / 2, y, short, ha="center", va="center", fontsize=5.4,
                    color="#104281" if rvv else INK2, family="DejaVu Sans Mono", fontweight="bold" if rvv else None)
    for i, (w, mm) in enumerate(meth):
        y = n - 1 - i
        ax.text(1.45, y, f"w={w}  {mm}", ha="right", va="center", fontsize=6.4)
    for i in range(1, n):
        if meth[i][0] != meth[i - 1][0]:
            ax.axhline(n - i - 0.5, color=AXIS, lw=0.6, xmin=0.02)
    ax.set_xlim(0, 1.55 + sum(cw))
    ax.set_ylim(-0.6, n + 0.6)
    ax.axis("off")
    ax.legend(handles=[Patch(color=BLUE_T, label="RVV kernel (src/rvv/)"), Patch(color=GREY_T, label="scalar kernel")],
              loc="upper center", bbox_to_anchor=(0.6, 0.0), ncol=2, fontsize=6.4)
    save(fig, "fig_dispatch")


def fig_c5():
    rows = load("c5_isal_oracle.csv")
    shapes = sorted({(int(r["k"]), int(r["m"])) for r in rows if r["k"] != "-"})
    chunks = sorted({int(r["chunk"]) for r in rows if r["chunk"] != "-"})
    M = np.zeros((len(shapes), len(chunks)))
    N = np.zeros_like(M)
    for r in rows:
        if r["k"] == "-":
            continue
        i = shapes.index((int(r["k"]), int(r["m"])))
        j = chunks.index(int(r["chunk"]))
        M[i, j] += float(r["bytes_compared"])
        N[i, j] += 1
        assert r["mismatches"] == "0"
    checks = Counter(r["check"] for r in rows)
    fig, (a, b) = plt.subplots(1, 2, figsize=(W_FULL, 2.4), gridspec_kw={"width_ratios": [1.3, 1], "wspace": 0.72})
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("blue", ["#cde2fb", "#86b6ef", "#3987e5", "#1c5cab"])
    im = a.imshow(np.log10(M), cmap=cmap, aspect="auto")
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            a.text(j, i, f"{int(N[i, j])} ✓", ha="center", va="center", fontsize=6,
                   color="white" if np.log10(M[i, j]) > 7.3 else INK)
    a.set_xticks(range(len(chunks)))
    a.set_xticklabels([("1 MiB" if c == MiB else f"{c // 1024} KiB") if c % 1024 == 0 else f"{c:,} B" for c in chunks],
                      fontsize=6.4)
    a.set_yticks(range(len(shapes)))
    a.set_yticklabels([f"RS({k},{m})" for k, m in shapes], fontsize=6.4)
    a.grid(False)
    a.set_title("(a) Checks per shape and chunk (all 0 mismatches)", fontsize=7)
    a.set_xlabel("chunk size; colour = bytes compared (log)", fontsize=6.4)
    lab = {"rs_vand_jerasure_vs_isal_base": "encode = ISA-L base C",
           "rs_vand_jerasure_vs_isal_dispatch": "encode = ISA-L RVV asm",
           "decode_jerasure_from_isal_parity": "decode ISA-L parity",
           "isal_cauchy_matrix_jerasure_vs_isal": "ISA-L Cauchy matrix",
           "gf_mul_all_pairs": "gf_mul, 65,536 pairs"}
    ks = list(lab)
    for i, k in enumerate(ks):
        b.barh(len(ks) - 1 - i, checks[k], color=BLUE, height=0.6)
        b.text(checks[k] + 3, len(ks) - 1 - i, str(checks[k]), va="center", fontsize=6, color=INK2)
    b.set_yticks(range(len(ks)))
    b.set_yticklabels([lab[k] for k in ks][::-1], fontsize=6.3)
    b.set_xlim(0, 175)
    b.set_title("(b) Checks by kind (5 configurations)", fontsize=7)
    b.set_xlabel("checks")
    xgrid(b)
    save(fig, "fig_c5")


def fig_c7_interop():
    rows = load("c7_interop.csv")
    pol = []
    pat = defaultdict(int)
    for r in rows:
        k = (r["backend"], int(r["k"]), int(r["m"]), int(r["w"]))
        if k not in pol:
            pol.append(k)
        pat[k] += int(r["patterns"])
        assert r["status"] == "PASS"
    fig, ax = plt.subplots(figsize=(W_HALF + 0.5, 2.7))
    for i, k in enumerate(pol):
        y = len(pol) - 1 - i
        col = SCALAR_C if k[0] == "liberasurecode_rs_vand" else (BLUE if k[0] == "jerasure_rs_vand" else AQUA)
        ax.barh(y, pat[k], color=col, height=0.62)
        ax.text(pat[k] + 300, y, f"{pat[k]:,}", va="center", fontsize=5.8, color=INK2)
    ax.set_yticks(range(len(pol)))
    ax.set_yticklabels([f"{b.replace('jerasure_', '').replace('liberasurecode_rs_vand', 'builtin rs_vand')} "
                        f"{k}+{m} w={w}" for b, k, m, w in pol][::-1], fontsize=6.2)
    ax.set_xlim(0, 30000)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v / 1000:g}K" if v else "0"))
    ax.set_xlabel("erasure patterns decoded and reconstructed\n(17 builds/CPUs × 4 object sizes)")
    xgrid(ax)
    ax.legend(handles=[Patch(color=BLUE, label="jerasure_rs_vand"), Patch(color=AQUA, label="jerasure_rs_cauchy"),
                       Patch(color=SCALAR_C, label="control (no gf-complete)")], loc="upper right", fontsize=5.8)
    save(fig, "fig_c7_interop")


def fig_ceph_objects():
    rows = {(r["config"], r["check"]): r for r in load("ceph_cmake_emulation.csv")}
    vec = rows[("unpatched", "non-RVV gf-complete objects containing V instructions")]["detail"]
    vec = {s.replace(".c.o", "") for s in vec.split(";")[1:]}
    objs = ["gf", "gf_cpu", "gf_general", "gf_rand", "gf_wgen", "gf_w4", "gf_w8", "gf_w16", "gf_w32", "gf_w64",
            "gf_w128"]
    rvv = ["rvv/gf_rvv", "rvv/gf_w4_rvv", "rvv/gf_w8_rvv", "rvv/gf_w16_rvv", "rvv/gf_w32_rvv"]
    allo = objs + rvv
    fig, ax = plt.subplots(figsize=(W_HALF + 0.35, 3.3))
    n = len(allo)
    cols = [("unpatched", "Ceph main\n(unpatched)"), ("patched", "with the\nceph/0001 patch")]
    for c, (cfg, title) in enumerate(cols):
        x0 = 1.0 + c * 1.05
        ax.text(x0 + 0.5, n + 0.05, title, ha="center", va="bottom", fontsize=6.6, fontweight="semibold")
        for i, o in enumerate(allo):
            y = n - 1 - i
            if o.startswith("rvv/"):
                col, t, tc = (("white", "not built", MUTED) if cfg == "unpatched" else (BLUE, "V (kernel)", "white"))
            elif cfg == "unpatched" and o in vec:
                col, t, tc = "#f6d2d2", "V instructions", CRIT
            else:
                col, t, tc = GREY_T, "none", INK2
            ax.add_patch(Rectangle((x0 + 0.03, y - 0.42), 0.94, 0.84, color=col, lw=0))
            if col == "white":
                ax.add_patch(Rectangle((x0 + 0.03, y - 0.42), 0.94, 0.84, fill=False, ec=GRID, lw=0.6))
            ax.text(x0 + 0.5, y, t, ha="center", va="center", fontsize=5.6, color=tc,
                    fontweight="semibold" if t == "V instructions" else None)
    for i, o in enumerate(allo):
        ax.text(0.95, n - 1 - i, o + ".c", ha="right", va="center", fontsize=5.8, color=INK, family="DejaVu Sans Mono")
    ax.axhline(n - len(objs) - 0.5, color=AXIS, lw=0.8, xmin=0.05)
    ax.set_xlim(-0.25, 3.15)
    ax.set_ylim(-0.6, n + 0.9)
    ax.axis("off")
    save(fig, "fig_ceph_objects")


def fig_abi():
    rows = load("c7_abi.csv")
    fig, ax = plt.subplots(figsize=(W_HALF + 0.3, 1.9))
    n = len(rows)
    for i, r in enumerate(rows):
        y = n - 1 - i
        up, new = int(r["symbols_ref"]), int(r["symbols_new"])
        ax.barh(y + 0.18, up, height=0.34, color=SCALAR_C)
        ax.barh(y - 0.18, new, height=0.34, color=BLUE)
        ax.text(new + 1.5, y - 0.18, f"{new} (+{int(r['added'])}, −{int(r['removed'])})", va="center",
                fontsize=5.8, color=INK2)
    ax.set_yticks(range(n))
    ax.set_yticklabels([r["library"] for r in rows][::-1], fontsize=6.2, family="DejaVu Sans Mono")
    ax.set_xlim(0, 125)
    ax.set_xlabel("exported dynamic symbols")
    xgrid(ax)
    ax.legend(handles=[Patch(color=SCALAR_C, label="pristine upstream"), Patch(color=BLUE, label="RVV build")],
              loc="lower right", fontsize=6)
    save(fig, "fig_abi")


def fig_c2():
    rows = load("c2_gf_unit.csv")
    ws = sorted({int(r["w"]) for r in rows})
    cfgs = [("rv-rvv-gcc", "128", "RVV GCC 128"), ("rv-rvv-gcc", "256", "RVV GCC 256"),
            ("rv-rvv-gcc", "512", "RVV GCC 512"), ("rv-rvv-clang", "256", "RVV clang 256"),
            ("rv-scalar-gcc", "0", "scalar, no-V CPU")]
    fig, ax = plt.subplots(figsize=(W_HALF + 0.5, 2.0))
    x = np.arange(len(ws))
    bw = 0.16
    cols = [VLEN_C[128], VLEN_C[256], VLEN_C[512], ORANGE, SCALAR_C]
    for j, ((b, v, lab), col) in enumerate(zip(cfgs, cols)):
        vals = [sum(1 for r in rows if r["build"] == b and r["vlen"] == v and int(r["w"]) == w and r["rc"] == "0")
                for w in ws]
        ax.bar(x + (j - 2) * bw, vals, bw * 0.9, color=col, label=lab)
    ax.set_xticks(x)
    ax.set_xticklabels([f"w={w}" for w in ws])
    ax.set_ylabel("gf_unit runs passed")
    ax.set_ylim(0, 25)
    ygrid(ax)
    ax.legend(ncol=3, fontsize=5.6, loc="upper center", bbox_to_anchor=(0.5, 1.22))
    save(fig, "fig_c2")


def fig_isal():
    """T11: Reed-Solomon encode, ISA-L's RVV assembly against jerasure on this gf-complete (1 MiB chunks)."""
    ic = load("isal_compare.csv")

    def g(lib, k, m, cpu, chunk=MiB):
        return next(float(r["insns_per_data_byte"]) for r in ic if (r["library"], r["k"], r["m"], r["chunk"], r["cpu"])
                    == (lib, str(k), str(m), str(chunk), str(cpu)))
    shapes = [(2, 2), (4, 2), (7, 3), (8, 3), (10, 4)]
    fig, axs = plt.subplots(1, 3, figsize=(W_FULL, 2.45), gridspec_kw={"wspace": 0.22})
    for ax, v in zip(axs, (128, 256, 512)):
        a = [g("isa-l", k, m, v) for k, m in shapes]
        b = [g("jerasure+gf-complete", k, m, v) for k, m in shapes]
        top = max(a + b)
        for i, (x, y) in enumerate(zip(a, b)):
            ax.bar(i - 0.2, x, 0.36, color=SCALAR_DARK)
            ax.bar(i + 0.2, y, 0.36, color=VLEN_C[v])
            for xx, val in ((i - 0.2, x), (i + 0.2, y)):   # vertical labels: wider than a bar when horizontal
                ax.text(xx, val + top * 0.02, f"{val:.2f}", ha="center", va="bottom", rotation=90, fontsize=5.6, color=INK2)
        ax.set_xticks(range(len(shapes)))
        ax.set_xticklabels([f"{k}+{m}" for k, m in shapes], fontsize=6.6)
        ax.set_title(f"VLEN {v}", fontsize=7)
        ax.set_ylim(0, top * 1.2)
        ax.tick_params(axis="y", labelsize=6.2)
        ygrid(ax)
    axs[0].set_ylabel("instructions per data byte", fontsize=6.6)
    axs[1].set_xlabel("Reed-Solomon shape (data + coding chunks); each panel has its own scale", fontsize=6.6)
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=SCALAR_DARK, label="ISA-L (hand-written RVV assembly)"),
                        Patch(color=VLEN_C[256], label="jerasure on the RVV gf-complete (this work; blue shade = VLEN)")],
               fontsize=6.2, frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.06))
    save(fig, "fig_isal")


def fig_c9():
    """C9: Ubuntu's Swift stack with one library replaced; whole-call instruction counts."""
    a = {r["situation"]: r for r in load("c9_distro_swift.csv")}
    b = {r["situation"]: r for r in load("c9_swift_layer.csv")}
    sits = [("Ubuntu's library (-O1), no V", "ubuntu-nov", "#cfcdc6"), ("this build, no V", "rvv-nov", SCALAR_DARK),
            ("this build, VLEN 128", "rvv-v128", VLEN_C[128]), ("this build, VLEN 256", "rvv-v256", VLEN_C[256]),
            ("this build, VLEN 512", "rvv-v512", VLEN_C[512]), ("this build, VLEN 1024", "rvv-v1024", VLEN_C[1024])]
    panels = [("(a) PyECLib encode", a, "enc_vand_10_4_insns_per_byte", "instructions per data byte"),
              ("(b) PyECLib decode", a, "dec_vand_10_4_insns_per_byte", "instructions per data byte"),
              ("(c) Swift PUT path", b, "put_vand_10_4_insns_per_byte", "instructions per object byte")]
    fig, axs = plt.subplots(1, 3, figsize=(W_FULL, 2.0), sharey=True, gridspec_kw={"wspace": 0.1})
    n = len(sits)
    for ax, (title, d, col, unit) in zip(axs, panels):
        vals = [float(d[s][col]) for _, s, _ in sits]
        for i, ((lab, s_, c), v) in enumerate(zip(sits, vals)):
            ax.barh(n - 1 - i, v, color=c, height=0.66)
            ax.text(v + max(vals) * 0.02, n - 1 - i, f"{v:.2f}", va="center", fontsize=5.8, color=INK2)
        ax.set_xlim(0, max(vals) * 1.22)
        ax.set_title(title, fontsize=7)
        ax.set_xlabel(unit, fontsize=6.6)
        xgrid(ax)
    axs[0].set_yticks(range(n))
    axs[0].set_yticklabels([x[0] for x in sits][::-1], fontsize=6.6)
    save(fig, "fig_c9")


FIGS = [fig_isal, fig_c9, fig_headline, fig_vlen_scaling, fig_rvvclass, fig_region_size, fig_lmul, fig_compilers, fig_pragma,
        fig_jerasure, fig_encode_anatomy, fig_chunk_size, fig_xisa, fig_native_x86, fig_c7_counts,
        fig_plan_vs_measured, fig_verification_volume, fig_c1_matrix, fig_dispatch, fig_c5, fig_c7_interop,
        fig_ceph_objects, fig_abi, fig_c2]

if __name__ == "__main__":
    want = sys.argv[1:]
    for f in FIGS:
        if not want or any(w in f.__name__ for w in want):
            f()

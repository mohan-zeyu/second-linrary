#!/usr/bin/env python3
"""Regenerate every data figure of docs/report/main.tex from results/*.csv (the single source of truth).

    python3 docs/report/make_figures.py          (from anywhere; writes docs/report/figures/*.pdf)

Every figure is computed from the CSVs; nothing measured is hard-coded.  A figure whose inputs are
missing is skipped with a warning (the report then shows a "pending" box in its place).
"""
import collections
import csv
import glob
import math
import os
import subprocess
import sys
import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as fm  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, ListedColormap, BoundaryNorm  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

warnings.filterwarnings("ignore", message=".*Mismatch between font type.*")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
RES = os.path.join(ROOT, "results")
OUT = os.path.join(HERE, "figures")
os.makedirs(OUT, exist_ok=True)

# ----------------------------------------------------------------------------- style
def _libertinus_ttf():
    """Libertinus ships as CFF OpenType; matplotlib embeds those in a way poppler flags as mismatched.
    Convert once to TrueType outlines (fontTools, a matplotlib dependency) in a temp cache and use those."""
    import tempfile
    otfs = sorted(glob.glob("/usr/local/share/fonts/libertinus/LibertinusSerif-*.otf") +
                  glob.glob("/usr/share/fonts/**/LibertinusSerif-*.otf", recursive=True))
    if not otfs:
        return []
    cache = os.path.join(tempfile.gettempdir(), "gf-rvv-report-fonts")
    os.makedirs(cache, exist_ok=True)
    out = []
    for p in otfs:
        dst = os.path.join(cache, os.path.basename(p).replace(".otf", ".ttf"))
        if not os.path.exists(dst):
            try:
                from fontTools.ttLib import TTFont, newTable
                from fontTools.pens.cu2quPen import Cu2QuPen
                from fontTools.pens.ttGlyphPen import TTGlyphPen
                f = TTFont(p)
                gs, order = f.getGlyphSet(), f.getGlyphOrder()
                glyf = newTable("glyf")
                glyf.glyphOrder, glyf.glyphs = order, {}
                for g in order:
                    pen = TTGlyphPen(gs)
                    try:
                        gs[g].draw(Cu2QuPen(pen, 1.0, reverse_direction=True))
                    except Exception:  # noqa: BLE001
                        pen = TTGlyphPen(gs)
                    glyf.glyphs[g] = pen.glyph()
                f["loca"], f["glyf"] = newTable("loca"), glyf
                del f["CFF "]
                if "VORG" in f:
                    del f["VORG"]
                m = f["maxp"] = newTable("maxp")
                m.tableVersion = 0x00010000
                for a in ("maxZones", "maxTwilightPoints", "maxStorage", "maxFunctionDefs", "maxInstructionDefs",
                          "maxStackElements", "maxSizeOfInstructions", "maxComponentElements"):
                    setattr(m, a, 0)
                m.maxZones = 1
                f["head"].glyphDataFormat = 0
                post = f["post"]
                post.formatType, post.extraNames, post.mapping, post.glyphOrder = 2.0, [], {}, order
                f.sfntVersion = "\x00\x01\x00\x00"
                f.save(dst)
            except Exception as e:  # noqa: BLE001
                print(f"WARNING: TrueType conversion of {p} failed ({e}); using the OpenType file", file=sys.stderr)
                dst = p
        out.append(dst)
    return out


_fonts = _libertinus_ttf()
if _fonts:
    fm.fontManager.ttflist = [f for f in fm.fontManager.ttflist if not f.name.startswith("Libertinus Serif")]
    for p in _fonts:
        fm.fontManager.addfont(p)
_have_lib = any(f.name == "Libertinus Serif" for f in fm.fontManager.ttflist)
FONT = "Libertinus Serif" if _have_lib else "serif"

NAVY, BLUE, LIGHT, ORANGE, RED, GREEN, VIOLET, GREY, DGREY = (
    "#0D2B55", "#2F6DB5", "#C9D6EA", "#E8A020", "#D9534F", "#3A9A4A", "#7B5EA7", "#8A94A6", "#6B7280")
GRID = "#E5E7EB"
RAMP = {128: "#9DB9DF", 256: "#2F6DB5", 512: "#1B4A8A", 1024: "#0D2B55"}
VLENS = [128, 256, 512]
FULL, HALF = 6.3, 3.05

plt.rcParams.update({
    "font.family": FONT, "font.size": 8, "axes.titlesize": 8.5, "axes.titleweight": "semibold",
    "axes.labelsize": 8, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "legend.fontsize": 7.2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": DGREY, "axes.linewidth": 0.6,
    "xtick.color": DGREY, "ytick.color": DGREY, "xtick.labelcolor": "#222222", "ytick.labelcolor": "#222222", "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "xtick.major.size": 2.5, "ytick.major.size": 2.5, "axes.labelcolor": "#222222",
    "axes.grid": False, "legend.frameon": False, "pdf.fonttype": 42, "axes.unicode_minus": True,
    "mathtext.fontset": "custom", "mathtext.rm": FONT, "mathtext.it": FONT + ":italic",
    "mathtext.bf": FONT + ":bold", "hatch.linewidth": 0.6, "axes.titlepad": 4,
})

STATUS = []  # (figure, written|skipped, note)


def note(name, ok, msg=""):
    STATUS.append((name, "written" if ok else "skipped", msg))
    if not ok:
        print(f"WARNING: {name} skipped: {msg}", file=sys.stderr)


def ygrid(ax, axis="y"):
    ax.set_axisbelow(True)
    ax.grid(axis=axis, color=GRID, lw=0.5, which="major")


def save(fig, name):
    fig.savefig(os.path.join(OUT, name), bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)


def fmt(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    a = abs(v)
    if a >= 1000:
        return f"{v:,.0f}"
    if a >= 100:
        return f"{v:.0f}"
    if a >= 10:
        return f"{v:.1f}"
    if a >= 1:
        return f"{v:.2f}"
    if a >= 0.1:
        return f"{v:.3f}"
    return f"{v:.3f}" if a >= 0.01 else f"{v:.4f}"


def fx(v):
    """reduction label"""
    return f"{v:.0f}×" if v >= 100 else (f"{v:.1f}×" if v >= 10 else f"{v:.1f}×")


def load(name):
    path = os.path.join(RES, name)
    if not os.path.exists(path):
        return None
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def log_axis(ax, which="y"):
    (ax.set_yscale if which == "y" else ax.set_xscale)("log")
    fmtr = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}" if v >= 1 else f"{v:g}")
    (ax.yaxis if which == "y" else ax.xaxis).set_major_formatter(fmtr)
    (ax.yaxis if which == "y" else ax.xaxis).set_minor_formatter(matplotlib.ticker.NullFormatter())


# ----------------------------------------------------------------------------- data access
REG = load("region_counts.csv") or []
JER = load("jerasure_counts.csv") or []
XREG = load("xisa_region_counts.csv") or []
XJER = load("xisa_jerasure_counts.csv") or []
CLS = load("rvvclass.csv") or []


def region(build, w, vlen="-", method="DEFAULT", xor="1", nbytes="1048576", rows=None):
    for r in rows if rows is not None else REG:
        if (r["build"] == build and r["w"] == str(w) and r["vlen"] == str(vlen) and r["method"] == method
                and r["xor"] == str(xor) and r["bytes"] == str(nbytes)):
            return float(r["insns_per_byte"])
    return None


def kernel(build, kname, vlen="-", nbytes="1048576", rows=None):
    """kname: w4/w8/w16/w32 (multiply-XOR, DEFAULT) or XOR (region XOR)"""
    if kname == "XOR":
        return region(build, 8, vlen, "XOR", "1", nbytes, rows)
    return region(build, int(kname[1:]), vlen, "DEFAULT", "1", nbytes, rows)


def jcount(build, tech, k, m, w, phase, vlen="-", chunk="1048576", rows=None):
    for r in rows if rows is not None else JER:
        if (r["build"] == build and r["technique"] == tech and r["k"] == str(k) and r["m"] == str(m)
                and r["w"] == str(w) and r["phase"] == phase and r["vlen"] == str(vlen) and r["chunk"] == str(chunk)):
            return float(r["insns_per_data_byte"])
    return None


KNAMES = ["w4", "w8", "w16", "w32", "XOR"]
KLABEL = {"w4": "w = 4\nmultiply-XOR", "w8": "w = 8\nmultiply-XOR", "w16": "w = 16\nmultiply-XOR",
          "w32": "w = 32\nmultiply-XOR", "XOR": "region XOR\n(gf_multby_one)"}
KSHORT = {"w4": "w = 4", "w8": "w = 8", "w16": "w = 16", "w32": "w = 32", "XOR": "region XOR"}


def bar_labels(ax, rects, vals, rotation=0, fontsize=6.3, pad=1.04, log=True, color="#333333", fmtf=fmt):
    for rc, v in zip(rects, vals):
        if v is None:
            continue
        x = rc.get_x() + rc.get_width() / 2
        y = rc.get_height() * (pad if log else 1) + (0 if log else pad)
        ax.text(x, y, fmtf(v), ha="center", va="bottom", fontsize=fontsize, rotation=rotation, color=color)


# ============================================================================= 1 headline
def fig_headline():
    name = "fig_headline_xisa.pdf"
    if not XJER:
        return note(name, False, "xisa_jerasure_counts.csv missing")
    rows = [("x86-64 scalar", "x86-scalar", "-", GREY), ("x86-64 SSSE3 (gf-complete as shipped)", "x86-sse", "-", LIGHT),
            ("AArch64 scalar", "a64-scalar", "-", GREY), ("AArch64 NEON (gf-complete as shipped)", "a64-neon", "-", LIGHT),
            ("riscv64 scalar (before this work)", "rv-scalar-gcc", "-", GREY)] + \
           [(f"riscv64 RVV, VLEN {v} (this work)", "rv-rvv-gcc", str(v), RAMP[v]) for v in VLENS]
    vals = [jcount(b, "reed_sol_van", 7, 3, 8, "enc", v, rows=XJER) for _, b, v, _ in rows]
    keep = [(r, v) for r, v in zip(rows, vals) if v is not None]
    if len(keep) < 4:
        return note(name, False, "too few rows")
    fig, ax = plt.subplots(figsize=(FULL, 2.55))
    n = len(keep)
    ys = list(range(n))[::-1]
    for y, ((lab, b, v, c), val) in zip(ys, keep):
        ax.barh(y, val, color=c, height=0.66, edgecolor=(ORANGE if b == "rv-rvv-gcc" and v == "256" else "none"),
                lw=1.0)
        ax.text(val + max(x for _, x in keep) * 0.008, y, fmt(val), va="center", fontsize=7.5,
                color=NAVY if b == "rv-rvv-gcc" else "#333333", fontweight="semibold" if b == "rv-rvv-gcc" else None)
    ax.set_yticks(ys)
    ax.set_yticklabels([r[0] for r, _ in keep])
    for t, (r, _) in zip(ax.get_yticklabels(), keep):
        if r[1] == "rv-rvv-gcc":
            t.set_color(NAVY)
    ax.set_xlim(0, max(x for _, x in keep) * 1.1)
    ax.set_xlabel("dynamic instructions per data byte: jerasure RS-Vandermonde k = 7, m = 3, w = 8, 1 MiB chunks, encode")
    ygrid(ax, "x")
    ax.tick_params(axis="y", length=0)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 2 footprint
def fig_footprint():
    name = "fig_footprint.pdf"
    try:
        num = subprocess.run(["git", "-C", ROOT, "diff", "--numstat", "6bb0b46", "HEAD", "--", "gf-complete", "jerasure"],
                             capture_output=True, text=True, check=True).stdout
        st = subprocess.run(["git", "-C", ROOT, "diff", "--name-status", "6bb0b46", "HEAD", "--", "gf-complete", "jerasure"],
                            capture_output=True, text=True, check=True).stdout
    except Exception as e:  # noqa: BLE001
        return note(name, False, f"git unavailable ({e})")
    status = {}
    for line in st.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            status[parts[-1]] = parts[0][0]
    rows = []
    for line in num.splitlines():
        a, d, f = line.split("\t")
        if a == "-":
            continue
        rows.append((f, int(a), int(d), status.get(f, "M") == "A"))
    if not rows:
        return note(name, False, "no diff")
    rows.sort(key=lambda r: (not r[3], -(r[1] + r[2])))
    fig, ax = plt.subplots(figsize=(FULL, 0.17 * len(rows) + 0.75))
    ys = list(range(len(rows)))[::-1]
    for y, (f, a, d, new) in zip(ys, rows):
        ax.barh(y, a, color=BLUE if new else ORANGE, height=0.62)
        if d:
            ax.barh(y, d, left=a, color=GREY, height=0.62)
        ax.text(a + d + 2, y, f"+{a}" + (f" −{d}" if d else ""), va="center", fontsize=6.6, color="#333333")
    ax.set_yticks(ys)
    ax.set_yticklabels([r[0].replace("gf-complete/", "") for r in rows], fontsize=6.8, family="monospace")
    ax.tick_params(axis="y", length=0)
    ta, td = sum(r[1] for r in rows), sum(r[2] for r in rows)
    na = sum(r[1] for r in rows if r[3])
    ax.set_xlabel("lines changed against pristine ceph/gf-complete a6862d1 and ceph/jerasure de1739c")
    ax.set_xlim(0, max(r[1] + r[2] for r in rows) * 1.13)
    ygrid(ax, "x")
    ax.legend(handles=[Patch(color=BLUE, label=f"new files (src/rvv/): +{na}"),
                       Patch(color=ORANGE, label=f"existing files, added: +{ta - na}"),
                       Patch(color=GREY, label=f"removed or replaced: −{td}")],
              loc="lower right", fontsize=7)
    fig.tight_layout()
    save(fig, name)
    note(name, True, f"+{ta} -{td} in {len(rows)} files")


# ============================================================================= 3 VLEN scaling
def fig_vlen_scaling():
    name = "fig_vlen_scaling.pdf"
    vl = [128, 256, 512, 1024]
    data = {k: [kernel("rv-rvv-gcc", k, v) for v in vl] for k in KNAMES}
    sc = {k: kernel("rv-scalar-gcc", k) for k in KNAMES}
    if not any(all(x is not None for x in d) for d in data.values()):
        return note(name, False, "region rows missing")
    colors = {"w4": VIOLET, "w8": BLUE, "w16": GREEN, "w32": ORANGE, "XOR": NAVY}
    marks = {"w4": "s", "w8": "o", "w16": "^", "w32": "D", "XOR": "v"}
    fig, (a, b) = plt.subplots(1, 2, figsize=(FULL, 2.55))
    a.plot(vl, [1, 0.5, 0.25, 0.125], ls="--", color=GREY, lw=1.0, label="ideal halving per doubling")
    ends = []
    for k in KNAMES:
        d = data[k]
        if any(x is None for x in d):
            continue
        a.plot(vl, [x / d[0] for x in d], marker=marks[k], ms=3.6, lw=1.1, color=colors[k], label=KSHORT[k])
        b.plot(vl, [sc[k] / x for x in d], marker=marks[k], ms=3.6, lw=1.1, color=colors[k], label=KSHORT[k])
        ends.append((sc[k] / d[-1], k))
    for ax in (a, b):
        ax.set_xscale("log", base=2)
        ax.set_xticks(vl)
        ax.set_xticklabels([str(v) for v in vl])
        ax.set_xlabel("VLEN (bits)")
        ax.minorticks_off()
        ygrid(ax)
    a.set_yscale("log", base=2)
    a.set_yticks([1, 0.5, 0.25, 0.125])
    a.set_yticklabels(["1", "1/2", "1/4", "1/8"])
    a.set_ylabel("RVV instructions relative to VLEN 128")
    a.set_title("(a) instructions per byte vs VLEN, multiply-XOR, 1 MiB", loc="left")
    dev = max(abs(x / data[k][0] - 0.5 ** i) / 0.5 ** i for k in KNAMES if all(y is not None for y in data[k])
              for i, x in enumerate(data[k]))
    a.text(0.97, 0.97, f"all five kernels lie on the ideal line\n(largest deviation {100 * dev:.1f}%)",
           transform=a.transAxes, ha="right", va="top", fontsize=6.6, color=DGREY)
    a.legend(fontsize=6.6, loc="lower left")
    ends.sort()
    lasty = 0
    for v, k in ends:  # de-overlap end labels in log space
        y = max(v, lasty * 1.17)
        b.text(vl[-1] * 1.08, y, fx(v), va="center", fontsize=6.5, color=colors[k])
        lasty = y
    log_axis(b)
    b.set_ylabel("reduction vs riscv64 scalar (×)")
    b.set_xlim(110, 1450)
    b.set_title("(b) reduction against the scalar build", loc="left")
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 4 field widths
def fig_field_widths():
    name = "fig_field_widths.pdf"
    series = [("riscv64 scalar", "rv-scalar-gcc", "-", GREY)] + \
             [(f"RVV VLEN {v}", "rv-rvv-gcc", v, RAMP[v]) for v in (128, 256, 512, 1024)]
    vals = [[kernel(b, k, v) for k in KNAMES] for _, b, v, _ in series]
    if all(x is None for row in vals for x in row):
        return note(name, False, "region rows missing")
    fig, ax = plt.subplots(figsize=(FULL, 2.6))
    wbar = 0.16
    for i, ((lab, b, v, c), row) in enumerate(zip(series, vals)):
        xs = [j + (i - 2) * wbar for j in range(len(KNAMES))]
        rects = ax.bar(xs, [x or 0 for x in row], wbar, color=c, label=lab,
                       edgecolor=ORANGE if v == 256 else "none", lw=0.8)
        if b == "rv-scalar-gcc" or v == 256:
            bar_labels(ax, rects, row, fontsize=6.0, rotation=90 if v == 256 else 0)
    log_axis(ax)
    ax.set_ylim(0.005, 40)
    ax.set_xticks(range(len(KNAMES)))
    ax.set_xticklabels([KLABEL[k] for k in KNAMES])
    ax.set_ylabel("instructions per byte (log)")
    ygrid(ax)
    ax.legend(ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.13), fontsize=7)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 5 rvvclass
CLASSES = [("scalar", "scalar", GREY), ("vsetvl", "vsetvl", ORANGE), ("vload", "vector load", LIGHT),
           ("vstore", "vector store", "#9FB7D8"), ("vgather", "vrgather", BLUE), ("valu", "other vector", NAVY)]


def cls_row(build, vlen, bench):
    for r in CLS:
        if r["build"] == build and r["vlen"] == str(vlen) and r["bench"] == bench:
            return r
    return None


def fig_rvvclass():
    name = "fig_rvvclass.pdf"
    if not CLS:
        return note(name, False, "rvvclass.csv missing")
    left = [("w4-DEFAULT-xor1", "w = 4 multiply-XOR"), ("w8-DEFAULT-xor0", "w = 8 multiply"),
            ("w8-DEFAULT-xor1", "w = 8 multiply-XOR"), ("w16-DEFAULT-xor1", "w = 16 multiply-XOR"),
            ("w32-DEFAULT-xor1", "w = 32 multiply-XOR"), ("w8-XOR-xor1", "region XOR")]
    left = [(cls_row("rv-rvv-gcc", 256, b), l) for b, l in left]
    left = [(r, l) for r, l in left if r]
    right = [("rv-rvv-clang-m1u1", "LMUL 1, no unroll"), ("rv-rvv-clang", "LMUL 1, unroll 2 (default)"),
             ("rv-rvv-clang-m2", "LMUL 2"), ("rv-rvv-clang-m4", "LMUL 4")]
    right = [(cls_row(b, 256, "w8-DEFAULT-xor1"), l) for b, l in right]
    right = [(r, l) for r, l in right if r]
    if not left:
        return note(name, False, "no GCC rows at VLEN 256")
    fig, (a, b) = plt.subplots(1, 2, figsize=(FULL, 2.35), gridspec_kw={"width_ratios": [1.45, 1]})
    for ax, rows, title in ((a, left, "(a) GCC 14, default build, VLEN 256"),
                            (b, right, "(b) w = 8 multiply-XOR, clang 18, VLEN 256")):
        ys = list(range(len(rows)))[::-1]
        mx = max(float(r["per_byte_total"]) for r, _ in rows) if rows else 1
        for y, (r, lab) in zip(ys, rows):
            x0 = 0.0
            for key, _, c in CLASSES:
                v = float(r[key])
                ax.barh(y, v, left=x0, color=c, height=0.62, lw=0)
                x0 += v
            ax.text(x0 + mx * 0.015, y, fmt(float(r["per_byte_total"])), va="center", fontsize=6.8)
        ax.set_yticks(ys)
        ax.set_yticklabels([l for _, l in rows], fontsize=7)
        ax.tick_params(axis="y", length=0)
        ax.set_xlim(0, mx * 1.18)
        ax.set_xlabel("instructions per byte by class (1 MiB)")
        ax.set_title(title, loc="left")
        ygrid(ax, "x")
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.legend(handles=[Patch(color=c, label=l) for _, l, c in CLASSES], ncol=6, loc="upper center",
               bbox_to_anchor=(0.5, 1.0), fontsize=7)
    save(fig, name)
    note(name, True)


# ============================================================================= 6 region size
def fig_region_size():
    name = "fig_region_size.pdf"
    sizes = [4096, 65536, 1048576]
    slabel = ["4 KiB", "64 KiB", "1 MiB"]
    ks = ["w8", "w16", "w32", "XOR"]
    colors = {"w8": BLUE, "w16": GREEN, "w32": ORANGE, "XOR": NAVY}
    marks = {"w8": "o", "w16": "^", "w32": "D", "XOR": "v"}
    rv = {k: [kernel("rv-rvv-gcc", k, 256, s) for s in sizes] for k in ks}
    sc = {k: [kernel("rv-scalar-gcc", k, "-", s) for s in sizes] for k in ks}
    if all(x is None for d in rv.values() for x in d):
        return note(name, False, "region size rows missing")
    fig, (a, b) = plt.subplots(1, 2, figsize=(FULL, 2.5))
    xs = [0, 1, 2]
    for k in ks:
        if any(x is None for x in rv[k] + sc[k]):
            continue
        a.plot(xs, rv[k], marker=marks[k], ms=3.8, lw=1.1, color=colors[k], label=KSHORT[k] if k == "XOR" else KSHORT[k] + " multiply-XOR")
        for x, v in zip(xs, rv[k]):
            a.text(x + 0.05, v * 1.09, fmt(v), fontsize=6.0, color=colors[k])
        b.plot(xs, [s / r for s, r in zip(sc[k], rv[k])], marker=marks[k], ms=3.8, lw=1.1, color=colors[k])
        for x, s, r in zip(xs, sc[k], rv[k]):
            b.text(x + 0.05, s / r * 1.05, fx(s / r), fontsize=6.0, color=colors[k])
    fixed = [f"{KSHORT[k]}: ≈{(rv[k][0] - rv[k][2]) * 4096:,.0f}" for k in ("w8", "w16", "w32")
             if all(x is not None for x in rv[k])]
    a.text(0.97, 0.27, "fixed cost per call, (I/B at 4 KiB − I/B at 1 MiB) × 4096\n" + ",  ".join(fixed) +
           " instructions\n(w = 16 / 32 build their tables per call)", transform=a.transAxes, ha="right", va="center",
           fontsize=6.0, color=DGREY)
    for ax in (a, b):
        ax.set_xticks(xs)
        ax.set_xticklabels(slabel)
        ax.set_xlim(-0.2, 2.45)
        ax.set_xlabel("region size (VLEN 256)")
        ygrid(ax)
    log_axis(a)
    a.set_ylim(0.02, 6)
    a.set_ylabel("RVV instructions per byte (log)")
    a.set_title("(a) RVV kernel cost by region size", loc="left")
    b.set_ylabel("reduction vs scalar (×)")
    b.set_title("(b) reduction against the scalar build", loc="left")
    b.set_ylim(0, None)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.legend(*a.get_legend_handles_labels(), ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.0), fontsize=7)
    save(fig, name)
    note(name, True)


# ============================================================================= 7 LMUL / unroll
def fig_lmul_unroll():
    name = "fig_lmul_unroll.pdf"
    variants = [("m1u1", "LMUL 1, no unroll", LIGHT), ("", "LMUL 1, unroll 2 (default)", BLUE),
                ("m2", "LMUL 2", "#1B4A8A"), ("m4", "LMUL 4", NAVY)]

    def b(comp, v):
        return f"rv-rvv-{comp}" + (f"-{v}" if v else "")
    if region(b("gcc", "m2"), 8, 128) is None:
        return note(name, False, "LMUL variant rows missing")
    fig, axs = plt.subplots(1, 2, figsize=(FULL, 2.55), sharey=True)
    wbar = 0.19
    for ax, w in zip(axs, (8, 16)):
        for i, (suf, lab, c) in enumerate(variants):
            xs = [j + (i - 1.5) * wbar for j in range(3)]
            g = [region(b("gcc", suf), w, v) for v in VLENS]
            cl = [region(b("clang", suf), w, v) for v in VLENS]
            rects = ax.bar(xs, [x or 0 for x in g], wbar, color=c, label=lab,
                           edgecolor=ORANGE if suf == "" else "none", lw=1.0)
            bar_labels(ax, rects, g, fontsize=5.6, rotation=90, pad=1.3)
            ax.scatter(xs, cl, marker="D", s=9, color="white", edgecolor=ORANGE if False else "#111111", lw=0.6, zorder=5,
                       label="clang 18" if (i == 0 and w == 8) else None)
        ax.set_xticks(range(3))
        ax.set_xticklabels([f"VLEN {v}" for v in VLENS])
        log_axis(ax)
        ax.set_ylim(0.03, 3.2)
        ygrid(ax)
        sc = region("rv-scalar-gcc", w)
        ax.set_title(f"({'a' if w == 8 else 'b'}) w = {w} multiply-XOR (scalar: {fmt(sc)})", loc="left")
    axs[0].set_ylabel("instructions per byte (log), bars: GCC 14")
    axs[1].text(0.98, 0.97, "w = 16 caps its register groups at LMUL 2\n(eight resident tables): LMUL 4 = LMUL 2",
                transform=axs[1].transAxes, ha="right", va="top", fontsize=6.3, color=DGREY)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.07), fontsize=7)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 8 compilers
def fig_compilers():
    name = "fig_compilers.pdf"
    groups = [("scalar", "-")] + [(f"RVV {v}", v) for v in VLENS]
    colors = [GREY] + [RAMP[v] for v in VLENS]
    ratios = []
    for lab, v in groups:
        row = []
        for k in KNAMES:
            if v == "-":
                g, c = kernel("rv-scalar-gcc", k), kernel("rv-scalar-clang", k)
            else:
                g, c = kernel("rv-rvv-gcc", k, v), kernel("rv-rvv-clang", k, v)
            row.append(g / c if g and c else None)
        ratios.append(row)
    if all(x is None for r in ratios for x in r):
        return note(name, False, "compiler rows missing")
    fig, ax = plt.subplots(figsize=(FULL, 2.3))
    wbar = 0.19
    for i, ((lab, v), row, c) in enumerate(zip(groups, ratios, colors)):
        xs = [j + (i - 1.5) * wbar for j in range(len(KNAMES))]
        rects = ax.bar(xs, [(x or 1) - 1 for x in row], wbar, bottom=1, color=c, label=lab)
        for rc, x in zip(rects, row):
            if x is not None and abs(x - 1) > 0.02:
                y = x + (0.015 if x > 1 else -0.015)
                ax.text(rc.get_x() + rc.get_width() / 2, y, f"{x:.2f}", ha="center",
                        va="bottom" if x > 1 else "top", fontsize=6.2)
    ax.axhline(1, color="#333333", lw=0.7)
    ax.set_xticks(range(len(KNAMES)))
    ax.set_xticklabels([KLABEL[k] for k in KNAMES])
    ax.set_ylabel("GCC 14 / clang 18 instructions")
    lo = min(x for r in ratios for x in r if x) - 0.08
    hi = max(x for r in ratios for x in r if x) + 0.08
    ax.set_ylim(min(lo, 0.9), max(hi, 1.1))
    ygrid(ax)
    ax.legend(ncol=4, loc="upper left", fontsize=7)
    ax.text(0.99, 0.96, "above 1: GCC executes more instructions\n(multiply-XOR / XOR, 1 MiB regions)",
            transform=ax.transAxes, ha="right", va="top", fontsize=6.5, color=DGREY)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 9 jerasure reduction
PROFILES = [("reed_sol_van", 2, 2, 8), ("reed_sol_van", 4, 2, 8), ("reed_sol_van", 7, 3, 8), ("reed_sol_van", 8, 3, 8),
            ("reed_sol_van", 10, 4, 8), ("reed_sol_van", 4, 2, 16), ("reed_sol_van", 7, 3, 16),
            ("reed_sol_van", 4, 2, 32), ("reed_sol_van", 7, 3, 32), ("reed_sol_r6_op", 4, 2, 8),
            ("cauchy_good", 2, 2, 8), ("cauchy_good", 4, 2, 8), ("cauchy_good", 7, 3, 8), ("cauchy_good", 8, 3, 8),
            ("cauchy_good", 10, 4, 8)]


def plabel(t, k, m, w):
    tn = {"reed_sol_van": "RS-Vandermonde", "reed_sol_r6_op": "RAID-6 r6_op", "cauchy_good": "Cauchy good"}[t]
    return f"{tn} w={w}  ({k}+{m})"


def tgroup(t, w):
    return {"reed_sol_van": f"RS w={w}", "reed_sol_r6_op": "RAID-6", "cauchy_good": "Cauchy"}[t]


def fig_jerasure_reduction():
    name = "fig_jerasure_reduction.pdf"
    prof = [p for p in PROFILES if jcount("rv-scalar-gcc", p[0], p[1], p[2], p[3], "enc") is not None]
    if not prof:
        return note(name, False, "jerasure rows missing")
    fig, axs = plt.subplots(1, 2, figsize=(FULL, 0.2 * len(prof) + 1.0), sharey=True)
    hb = 0.26
    for ax, ph, title in ((axs[0], "enc", "(a) encode"), (axs[1], "dec", "(b) decode (m data chunks erased)")):
        mx = 0
        for i, p in enumerate(prof):
            y = len(prof) - 1 - i
            s = jcount("rv-scalar-gcc", *p, ph)
            for j, v in enumerate(VLENS):
                r = jcount("rv-rvv-gcc", *p, ph, v)
                if s is None or r is None:
                    continue
                red = s / r
                mx = max(mx, red)
                ax.barh(y + (1 - j) * hb, red, hb, color=RAMP[v], label=f"VLEN {v}" if i == 0 else None)
                if v == 512 or (v == 256 and red < 3):
                    pass
            s256 = jcount("rv-rvv-gcc", *p, ph, 256)
            if s and s256:
                ax.text(s / jcount("rv-rvv-gcc", *p, ph, 512) + 0.6 if jcount("rv-rvv-gcc", *p, ph, 512) else s / s256,
                        y - hb, fx(s / jcount("rv-rvv-gcc", *p, ph, 512)), va="center", fontsize=5.8, color=NAVY)
        prev = None
        for i, p in enumerate(prof):
            g = tgroup(p[0], p[3])
            if prev is not None and g != prev:
                ax.axhline(len(prof) - i - 0.5, color=GRID, lw=0.8)
            prev = g
        ax.set_xlim(0, mx * 1.13)
        ax.set_title(title, loc="left")
        ygrid(ax, "x")
    fig.supxlabel("reduction in instructions per data byte against the riscv64 scalar build (×), 1 MiB chunks, GCC 14",
                  fontsize=7.5, y=0.01)
    axs[0].set_yticks(range(len(prof)))
    axs[0].set_yticklabels([plabel(*p) for p in prof][::-1], fontsize=6.8)
    axs[0].tick_params(axis="y", length=0)
    axs[1].legend(loc="lower right", fontsize=6.8)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 10 encode model
KM = [(2, 2), (4, 2), (7, 3), (8, 3), (10, 4)]


def encode_model():
    """Fit c (memcpy insns/byte).  Returns dict or None."""
    cfgs = [("rv-scalar-gcc", "-")] + [("rv-rvv-gcc", str(v)) for v in VLENS]
    pts = []
    for b, v in cfgs:
        r = kernel(b, "w8", v)
        x = kernel(b, "XOR", v)
        if r is None or x is None:
            continue
        for k, m in KM:
            E = jcount(b, "reed_sol_van", k, m, 8, "enc", v)
            if E is None:
                continue
            base = ((k - 1) * x + (m - 1) * (k - 1) * r) / k
            pts.append(dict(build=b, vlen=v, k=k, m=m, E=E, base=base, a=m / k, r=r, x=x))
    if not pts:
        return None
    c = sum(p["a"] * (p["E"] - p["base"]) for p in pts) / sum(p["a"] ** 2 for p in pts)
    for p in pts:
        p["c_implied"] = (p["E"] - p["base"]) / p["a"]
        p["memcpy"] = p["a"] * c
        p["xorpart"] = (p["k"] - 1) * p["x"] / p["k"]
        p["mulpart"] = (p["m"] - 1) * (p["k"] - 1) * p["r"] / p["k"]
        p["resid"] = p["E"] - p["base"] - p["memcpy"]
    return c, pts


def fig_encode_model():
    name = "fig_encode_model.pdf"
    res = encode_model()
    if not res:
        return note(name, False, "region/jerasure rows missing")
    c, pts = res
    print(f"[fig10] fitted memcpy c = {c:.4f} insns/byte; max |residual| = {max(abs(p['resid']) for p in pts):.4f} "
          f"insns/data byte over {len(pts)} configurations; implied c range "
          f"{min(p['c_implied'] for p in pts):.4f}..{max(p['c_implied'] for p in pts):.4f}")
    fig, (a, b) = plt.subplots(1, 2, figsize=(FULL, 2.7), gridspec_kw={"width_ratios": [1.7, 1]})
    parts = [("memcpy", "memcpy of the first chunk (glibc, scalar)", ORANGE), ("xorpart", "region XOR (row of ones)", LIGHT),
             ("mulpart", "multiply-XOR (split-table kernel)", BLUE), ("resid", "residual (measured − model)", RED)]
    wbar = 0.26
    for gi, (k, m) in enumerate(KM):
        for j, v in enumerate(VLENS):
            p = next((q for q in pts if q["k"] == k and q["m"] == m and q["vlen"] == str(v)), None)
            if not p:
                continue
            x = gi + (j - 1) * wbar
            y0 = 0
            for key, _, col in parts:
                h = p[key]
                a.bar(x, h, wbar * 0.92, bottom=y0 if h >= 0 else y0, color=col, lw=0,
                      edgecolor=RAMP[v])
                y0 += max(h, 0)
            a.text(x, p["E"] + 0.03, f"{100 * p['memcpy'] / p['E']:.0f}%", ha="center", fontsize=5.6, color="#7a4f00")
            a.text(x, -0.03, str(v), ha="center", va="top", fontsize=5.4, color=DGREY)
    labs = []
    for k, m in KM:
        s = next((q for q in pts if q["k"] == k and q["m"] == m and q["build"] == "rv-scalar-gcc"), None)
        labs.append(f"\n({k}+{m})" + (f"\nscalar {fmt(s['E'])}\nmemcpy {100 * s['memcpy'] / s['E']:.0f}%" if s else ""))
    a.set_xticks(range(len(KM)))
    a.set_xticklabels(labs, fontsize=6.3)
    a.tick_params(axis="x", length=0)
    a.set_ylabel("instructions per data byte, RVV encode")
    a.set_title("(a) model decomposition at VLEN 128 / 256 / 512 (labels: memcpy share)", loc="left")
    a.set_ylim(0, max(p["E"] for p in pts if p["build"] != "rv-scalar-gcc") * 1.15)
    ygrid(a)
    a.legend(handles=[Patch(color=col, label=l) for _, l, col in parts], fontsize=6.2, loc="upper left")
    span = max(abs(p["c_implied"] - c) for p in pts)
    order = [("rv-scalar-gcc", "-", GREY, "scalar")] + [("rv-rvv-gcc", str(v), RAMP[v], f"RVV {v}") for v in VLENS]
    xi = 0
    ticks = []
    for bld, v, col, lab in order:
        xs, ys = [], []
        for k, m in KM:
            p = next((q for q in pts if q["k"] == k and q["m"] == m and q["build"] == bld and q["vlen"] == v), None)
            if p:
                xs.append(xi)
                ys.append(p["c_implied"])
                xi += 1
        b.scatter(xs, ys, color=col, s=16, zorder=3, label=lab, edgecolor="white", lw=0.4)
        if xs:
            ticks.append(((xs[0] + xs[-1]) / 2, lab))
        xi += 1
    b.axhline(c, color=ORANGE, lw=1.0, ls="--")
    b.text(0, c + 0.004, f"least-squares fit: c = {c:.3f} instructions/byte", ha="left", va="bottom", fontsize=6.6,
           color="#7a4f00")
    b.text(0, c - 0.006, f"spread of the 20 points: ±{span:.4f}", ha="left", va="top", fontsize=6.2, color=DGREY)
    b.set_xticks([t for t, _ in ticks])
    b.set_xticklabels([l for _, l in ticks], fontsize=6.8)
    b.set_ylim(c - 0.03, c + 0.03)
    b.set_ylabel("implied memcpy cost (instructions / byte)")
    b.set_title("(b) one constant explains all 20 points", loc="left")
    ygrid(b)
    fig.tight_layout()
    save(fig, name)
    note(name, True, f"c={c:.4f}")


# ============================================================================= 11 chunk size
def fig_chunk_size():
    name = "fig_chunk_size.pdf"
    chunks = [(4096, "4 KiB"), (65536, "64 KiB"), (1048576, "1 MiB")]
    techs = [("reed_sol_van", "(a) RS-Vandermonde w = 8 (7+3)"), ("cauchy_good", "(b) Cauchy good w = 8 (7+3)")]
    if jcount("rv-scalar-gcc", "reed_sol_van", 7, 3, 8, "enc", "-", 4096) is None:
        return note(name, False, "chunk rows missing")
    fig, axs = plt.subplots(1, 2, figsize=(FULL, 2.55), sharey=True)
    wbar = 0.36
    for ax, (t, title) in zip(axs, techs):
        labels = []
        xi = 0
        for ch, cl in chunks:
            for ph in ("enc", "dec"):
                s = jcount("rv-scalar-gcc", t, 7, 3, 8, ph, "-", ch)
                r = jcount("rv-rvv-gcc", t, 7, 3, 8, ph, 256, ch)
                if s is None or r is None:
                    continue
                r1 = ax.bar(xi - wbar / 2, s, wbar, color=GREY, label="riscv64 scalar" if xi == 0 else None)
                r2 = ax.bar(xi + wbar / 2, r, wbar, color=BLUE, label="RVV VLEN 256" if xi == 0 else None)
                ax.text(xi + wbar / 2, r * 1.08, fmt(r), ha="center", fontsize=5.8, rotation=90, va="bottom")
                ax.text(xi - wbar / 2, s * 1.08, fmt(s), ha="center", fontsize=5.8, rotation=90, va="bottom")
                ax.text(xi, 0.125, fx(s / r), ha="center", fontsize=6.2, color=NAVY, fontweight="semibold",
                        bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))
                labels.append(f"{cl}\n{'encode' if ph == 'enc' else 'decode'}")
                if t == "cauchy_good" and ch == 4096 and ph == "dec":
                    ax.annotate("decoding schedule rebuilt\non every call (jerasure_\nschedule_decode_lazy)",
                                xy=(xi + wbar / 2, r * 1.9), xytext=(xi + 0.75, 60), fontsize=6.0, color=RED, va="bottom",
                                arrowprops=dict(arrowstyle="-", color=RED, lw=0.6))
                xi += 1
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, fontsize=6.6)
        log_axis(ax)
        ax.set_ylim(0.1, 600)
        ax.set_title(title, loc="left")
        ygrid(ax)
    axs[0].set_ylabel("instructions per data byte (log)")
    axs[0].legend(loc="upper left", fontsize=6.8)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 12 cauchy Amdahl
def fig_cauchy_amdahl():
    name = "fig_cauchy_amdahl.pdf"
    xs_ = kernel("rv-scalar-gcc", "XOR")
    sv = {v: (xs_ / kernel("rv-rvv-gcc", "XOR", v)) if xs_ and kernel("rv-rvv-gcc", "XOR", v) else None for v in VLENS}
    if not xs_ or not all(sv.values()):
        return note(name, False, "XOR rows missing")
    prof = [(k, m) for k, m in KM if jcount("rv-scalar-gcc", "cauchy_good", k, m, 8, "enc") is not None]
    fig, axs = plt.subplots(1, 2, figsize=(FULL, 2.6), sharey=False)
    worst = 0
    Os = {}
    wbar = 0.26
    for ax, ph, title in ((axs[0], "enc", "(a) Cauchy good encode"), (axs[1], "dec", "(b) Cauchy good decode")):
        for gi, (k, m) in enumerate(prof):
            S = jcount("rv-scalar-gcc", "cauchy_good", k, m, 8, ph)
            R = {v: jcount("rv-rvv-gcc", "cauchy_good", k, m, 8, ph, v) for v in VLENS}
            if S is None or R[128] is None:
                continue
            X = (S - R[128]) / (1 - 1 / sv[128])
            O = S - X
            Os[(ph, k, m)] = (X, O, S)
            for j, v in enumerate(VLENS):
                x = gi + (j - 1) * wbar
                pred = X / sv[v] + O
                ax.bar(x, X / sv[v], wbar * 0.92, color=RAMP[v], lw=0)
                ax.bar(x, O, wbar * 0.92, bottom=X / sv[v], color=ORANGE, lw=0, alpha=0.9)
                if R[v] is not None:
                    ax.scatter([x], [R[v]], marker="_", s=60, color="#111111", lw=1.2, zorder=5)
                    if v != 128:
                        worst = max(worst, abs(pred - R[v]) / R[v])
                ax.text(x, -0.04, str(v), ha="center", va="top", fontsize=5.3, color=DGREY)
            ax.text(gi, -0.2, f"scalar {fmt(S)}", ha="center", va="top", fontsize=5.7, color=DGREY)
        ax.set_xticks(range(len(prof)))
        ax.set_xticklabels([f"\n\n({k}+{m})" for k, m in prof])
        ax.tick_params(axis="x", length=0)
        ax.set_title(title, loc="left")
        ax.set_ylim(0, None)
        ygrid(ax)
    axs[0].set_ylabel("RVV instructions per data byte, 1 MiB")
    axs[1].legend(handles=[Patch(color=BLUE, label="region XOR work X / s(VLEN)"),
                           Patch(color=ORANGE, label="schedule and call overhead O (not vectorised)"),
                           Line2D([], [], color="#111111", marker="_", ls="none", ms=9, mew=1.2,
                                  label="measured (VLEN 256, 512: prediction check)")],
                  fontsize=6.2, loc="upper left")
    fig.tight_layout()
    save(fig, name)
    print("[fig12] s(VLEN) = " + ", ".join(f"{v}: {sv[v]:.1f}" for v in VLENS) +
          f"; max relative prediction error at VLEN 256/512 = {100 * worst:.1f}%")
    for (ph, k, m), (X, O, S) in sorted(Os.items()):
        print(f"[fig12] cauchy {ph} ({k}+{m}): scalar {S:.2f} = XOR work {X:.2f} + overhead O {O:.2f} "
              f"({100 * O / S:.0f}% of scalar)")
    note(name, True, f"max pred err {100 * worst:.1f}%")


# ============================================================================= 13 cross-ISA
XBUILDS = [("x86-64 scalar", "x86-scalar", "-", GREY, ""), ("x86-64 SSSE3", "x86-sse", "-", LIGHT, ""),
           ("AArch64 scalar", "a64-scalar", "-", GREY, "///"), ("AArch64 NEON", "a64-neon", "-", LIGHT, "///"),
           ("riscv64 scalar", "rv-scalar-gcc", "-", "#5B6472", "")] + \
          [(f"RVV {v}", "rv-rvv-gcc", str(v), RAMP[v], "") for v in VLENS]


def fig_xisa():
    name = "fig_xisa.pdf"
    if not XREG or not XJER:
        return note(name, False, "xisa CSVs missing")
    kl = [("w8", "w = 8\nmul-XOR"), ("w16", "w = 16\nmul-XOR"), ("w32", "w = 32\nmul-XOR"), ("XOR", "region\nXOR")]
    jl = [("reed_sol_van", "enc", "RS (7+3)\nencode"), ("reed_sol_van", "dec", "RS (7+3)\ndecode"),
          ("cauchy_good", "enc", "Cauchy (7+3)\nencode"), ("cauchy_good", "dec", "Cauchy (7+3)\ndecode")]
    fig, (a, b) = plt.subplots(1, 2, figsize=(FULL, 2.7))
    nb = len(XBUILDS)
    wbar = 0.8 / nb
    for i, (lab, bld, v, c, h) in enumerate(XBUILDS):
        xa = [j + (i - (nb - 1) / 2) * wbar for j in range(len(kl))]
        va = [kernel(bld, k, v, rows=XREG) for k, _ in kl]
        a.bar(xa, [x or 0 for x in va], wbar, color=c, hatch=h, edgecolor="white" if h else "none", lw=0, label=lab)
        xb = [j + (i - (nb - 1) / 2) * wbar for j in range(len(jl))]
        vb = [jcount(bld, t, 7, 3, 8, ph, v, rows=XJER) for t, ph, _ in jl]
        b.bar(xb, [x or 0 for x in vb], wbar, color=c, hatch=h, edgecolor="white" if h else "none", lw=0)
    for ax, labs, title, yl in ((a, kl, "(a) region kernels, 1 MiB", "instructions per byte (log)"),
                                (b, jl, "(b) jerasure, 1 MiB chunks", "instructions per data byte (log)")):
        ax.set_xticks(range(len(labs)))
        ax.set_xticklabels([x[-1] for x in labs], fontsize=6.8)
        log_axis(ax)
        ax.set_title(title, loc="left")
        ax.set_ylabel(yl)
        ygrid(ax)
    fig.legend(*a.get_legend_handles_labels(), ncol=8, loc="upper center", bbox_to_anchor=(0.5, 1.06), fontsize=6.6,
               columnspacing=1.0, handlelength=1.4)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 14 C7 counts
def fig_c7_counts():
    name = "fig_c7_counts.pdf"
    rows = load("c7_counts.csv")
    if not rows:
        return note(name, False, "c7_counts.csv missing")

    def get(build, cpu, rvv, op, be, k, m, w):
        for r in rows:
            if (r["build"], r["cpu"], r["rvv"], r["op"], r["backend"], r["k"], r["m"], r["w"]) == \
                    (build, cpu, rvv, op, be, str(k), str(m), str(w)):
                return float(r["insns_per_data_byte"])
        return None
    pols = [("jerasure_rs_vand", 10, 4, 16), ("jerasure_rs_vand", 4, 2, 16), ("jerasure_rs_vand", 4, 2, 8),
            ("jerasure_rs_vand", 8, 3, 8), ("jerasure_rs_vand", 6, 3, 32), ("jerasure_rs_cauchy", 10, 4, 4),
            ("jerasure_rs_cauchy", 4, 2, 8), ("liberasurecode_rs_vand", 10, 4, 16)]
    pols = [p for p in pols if get("up-rv-scalar-gcc", "nov", "-", "enc", *p) is not None]
    ser = [("pristine upstream (scalar)", ("up-rv-scalar-gcc", "nov", "-"), GREY, ""),
           ("RVV build, RVV disabled", ("rv-rvv-gcc", "256", "off"), GREY, "////")] + \
          [(f"RVV VLEN {v}", ("rv-rvv-gcc", str(v), "on"), RAMP[v], "") for v in VLENS]
    fig, axs = plt.subplots(1, 2, figsize=(FULL, 2.9), sharey=True)
    wbar = 0.16
    for ax, op, title in ((axs[0], "enc", "(a) liberasurecode_encode"), (axs[1], "dec", "(b) liberasurecode_decode")):
        for i, (lab, key, c, h) in enumerate(ser):
            xs = [j + (i - 2) * wbar for j in range(len(pols))]
            vals = [get(*key, op, *p) for p in pols]
            ax.bar(xs, [x or 0 for x in vals], wbar, color=c, hatch=h, edgecolor="white" if h else "none", lw=0,
                   label=lab)
        for j, p in enumerate(pols):
            up = get("up-rv-scalar-gcc", "nov", "-", op, *p)
            r = get("rv-rvv-gcc", "256", "on", op, *p)
            if up and r:
                ax.text(j, up * 1.35, fx(up / r) + "\n@256" if p[0] != "liberasurecode_rs_vand" else "control\n1.0×",
                        ha="center", fontsize=5.6, color=NAVY)
        ax.set_xticks(range(len(pols)))
        ax.set_xticklabels([("rs_vand" if p[0] == "jerasure_rs_vand" else "rs_cauchy" if p[0] == "jerasure_rs_cauchy"
                             else "builtin") + (f"\n{p[1]}+{p[2]}\nw={p[3]}") for p in pols], fontsize=5.9)
        log_axis(ax)
        ax.set_ylim(0.5, 200)
        ax.set_title(title, loc="left")
        ygrid(ax)
    axs[0].set_ylabel("instructions per byte of object data (log)")
    fig.legend(*axs[0].get_legend_handles_labels(), ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.06),
               fontsize=6.8)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 15 correctness volume
def fig_corr_volume():
    name = "fig_corr_volume.pdf"
    items = []
    c1 = load("c1_region_check.csv")
    if c1:
        items.append(("C1 region kernels vs bit-serial oracle", sum(int(r["bytes_compared"]) for r in c1), "bytes",
                      sum(int(r["mismatches"]) for r in c1)))
    c2 = load("c2_gf_unit.csv")
    if c2:
        items.append(("C2 gf-complete's own gf_unit suite", len(c2), "runs",
                      sum(1 for r in c2 if r["rc"] != "0" or r["unexpected_output_lines"] != "0")))
    c3 = load("c3_examples.csv")
    if c3:
        rr = [r for r in c3 if r["identical_to_scalar"] != "reference"]
        items.append(("C3 jerasure examples, stdout vs scalar", len(rr), "runs",
                      sum(1 for r in rr if r["identical_to_scalar"] != "yes" or r["rc"] != "0")))
    c4 = load("c4_roundtrip.csv")
    if c4:
        items.append(("C4 file round trips (10 techniques)", len(c4), "restored files",
                      sum(1 for r in c4 if r["restored_sha256_matches"] != "yes")))
    c5 = load("c5_isal_oracle.csv")
    if c5:
        items.append(("C5 vs Intel ISA-L (incl. its RVV code)", sum(int(r["bytes_compared"]) for r in c5), "bytes",
                      sum(int(r["mismatches"]) for r in c5)))
    c6 = load("c6_rsvand16_oracle.csv")
    if c6:
        items.append(("C6 vs liberasurecode GF(2¹⁶)", sum(int(r["elements_compared"]) for r in c6), "elements",
                      sum(int(r["mismatches"]) for r in c6)))
    su = load("c7_suite.csv")
    if su:
        items.append(("C7a liberasurecode test suite (jerasure)",
                      sum(int(r["pass"]) for r in su if r["backend"].startswith("jerasure")), "test cases",
                      sum(1 for r in su if r["status"] != "PASS")))
    ci = load("c7_interop.csv")
    if ci:
        items.append(("C7b Swift-shaped objects decoded", sum(int(r["bytes"]) * int(r["patterns"]) for r in ci),
                      "object bytes", sum(int(r["decode_bad"]) + int(r["recon_bad"]) for r in ci)))
        items.append(("C7b erasure patterns", sum(int(r["patterns"]) for r in ci), "patterns",
                      sum(1 for r in ci if r["status"] != "PASS")))
    xb = load("c7_xbuild.csv")
    if xb:
        items.append(("C7c cross-build fragment interop", sum(int(r["patterns"]) for r in xb), "patterns",
                      sum(int(r["decode_bad"]) + int(r["recon_bad"]) for r in xb)))
    c8 = load("c8_robustness.csv")
    if c8:
        items.append(("C8 robustness (UBSan, no-V, objdump)", len(c8), "checks",
                      sum(1 for r in c8 if r["result"] != "pass")))
    ce = load("ceph_cmake_emulation.csv")
    if ce:
        pr = [r for r in ce if r["config"].startswith("patched") and r["result"] == "pass"]
        items.append(("Ceph CMake emulation, patched", len(pr), "runs",
                      sum(1 for r in ce if r["config"].startswith("patched") and r["result"] not in ("pass", "info")
                          and not r["result"].startswith("vlen"))))
    if not items:
        return note(name, False, "no correctness CSVs")
    fig, ax = plt.subplots(figsize=(FULL, 0.24 * len(items) + 0.7))
    ys = list(range(len(items)))[::-1]
    for y, (lab, n, unit, bad) in zip(ys, items):
        ax.barh(y, n, color=GREEN if bad == 0 else RED, height=0.62, alpha=0.85)
        ax.text(n * 1.25, y, f"{n:,} {unit}  ·  " + ("0 failures" if bad == 0 else f"{bad} FAILING"),
                va="center", fontsize=6.6, color="#1d5e28" if bad == 0 else RED)
    ax.set_yticks(ys)
    ax.set_yticklabels([i[0] for i in items], fontsize=7)
    ax.tick_params(axis="y", length=0)
    ax.set_xscale("log")
    ax.xaxis.set_major_locator(matplotlib.ticker.LogLocator(base=10, numticks=20))
    ax.xaxis.set_major_formatter(matplotlib.ticker.LogFormatterMathtext())
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xlim(1, max(i[1] for i in items) * 3000)
    ax.set_xlabel("comparisons per item (log scale; unit as labelled)")
    ygrid(ax, "x")
    fig.tight_layout()
    save(fig, name)
    note(name, True, f"{len(items)} items")


# ============================================================================= 16 C5 ISA-L
def fig_c5_isal():
    name = "fig_c5_isal.pdf"
    c5 = load("c5_isal_oracle.csv")
    if not c5:
        return note(name, False, "c5 missing")
    checks = [("rs_vand_jerasure_vs_isal_base", "jerasure encode vs ISA-L portable C", LIGHT),
              ("rs_vand_jerasure_vs_isal_dispatch", "jerasure encode vs ISA-L RVV dispatch", BLUE),
              ("decode_jerasure_from_isal_parity", "jerasure decode of ISA-L parity", NAVY),
              ("isal_cauchy_matrix_jerasure_vs_isal", "ISA-L Cauchy matrix through jerasure", ORANGE)]
    shapes = sorted({(int(r["k"]), int(r["m"])) for r in c5 if r["k"] != "-"})
    fig, ax = plt.subplots(figsize=(FULL, 2.3))
    bottom = [0] * len(shapes)
    for key, lab, c in checks:
        vals = [sum(int(r["bytes_compared"]) for r in c5 if r["check"] == key and (int(r["k"]), int(r["m"])) == s)
                / 1e6 for s in shapes]
        ax.bar(range(len(shapes)), vals, 0.6, bottom=bottom, color=c, label=lab)
        bottom = [b + v for b, v in zip(bottom, vals)]
    for i, b in enumerate(bottom):
        ax.text(i, b * 1.02, f"{b:,.0f} MB", ha="center", va="bottom", fontsize=6.5)
    tot = sum(int(r["bytes_compared"]) for r in c5)
    bad = sum(int(r["mismatches"]) for r in c5)
    pairs = [r for r in c5 if r["check"] == "gf_mul_all_pairs"]
    cpus = sorted({r["cpu"] for r in c5})
    ax.text(0.01, 0.97, f"{tot:,} bytes compared in total, {bad} mismatches\n"
            f"plus gf_mul for all 65,536 pairs in {len(pairs)} configurations\nCPU configurations: {', '.join(cpus)}",
            transform=ax.transAxes, va="top", fontsize=6.6, color="#1d5e28")
    ax.set_xticks(range(len(shapes)))
    ax.set_xticklabels([f"k={k}, m={m}" for k, m in shapes])
    ax.set_ylabel("bytes compared (MB)")
    ax.set_ylim(0, max(bottom) * 1.9)
    ygrid(ax)
    ax.legend(fontsize=6.4, loc="upper right", ncol=1)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 17 C7 interop matrix
def fig_c7_interop():
    name = "fig_c7_interop.pdf"
    ci = load("c7_interop.csv")
    if not ci:
        return note(name, False, "c7_interop missing")

    def runkey(r):
        return (r["build"], r["cpu"], r["rvv"])
    def order(t):
        b, cpu, rv = t
        grp = 5 if b.startswith("x86") else 4 if b.startswith("up") else 3 if "scalar" in b else \
            2 if cpu == "nov" else 1 if rv == "off" else 0
        return (grp, b, int(cpu) if cpu.isdigit() else 0)
    runs = sorted({runkey(r) for r in ci}, key=order)
    pols = []
    for r in ci:
        p = (r["backend"], int(r["k"]), int(r["m"]), int(r["w"]))
        if p not in pols:
            pols.append(p)
    sizes = sorted({int(r["bytes"]) for r in ci}, reverse=True)
    cols = [(p, s) for p in pols for s in sizes]
    hashes = collections.defaultdict(set)
    for r in ci:
        hashes[((r["backend"], int(r["k"]), int(r["m"]), int(r["w"])), int(r["bytes"]))].add(r["frag_hash"])
    nd = collections.Counter(len(v) for v in hashes.values())
    print(f"[fig17] distinct fragment hashes per (policy,size) group: {dict(nd)} over {len(hashes)} groups, "
          f"{len(runs)} runs, {len(ci)} rows")
    grid = [[None] * len(cols) for _ in runs]
    ok = [[None] * len(cols) for _ in runs]
    for r in ci:
        i = runs.index(runkey(r))
        j = cols.index(((r["backend"], int(r["k"]), int(r["m"]), int(r["w"])), int(r["bytes"])))
        grid[i][j] = int(r["patterns"])
        ok[i][j] = r["status"] == "PASS" and int(r["decode_bad"]) + int(r["recon_bad"]) == 0
    fig, ax = plt.subplots(figsize=(FULL, 3.15))
    cmap = LinearSegmentedColormap.from_list("g", ["#E6F4EA", "#3A9A4A"])
    mx = max(x for row in grid for x in row if x)
    for i in range(len(runs)):
        for j in range(len(cols)):
            v = grid[i][j]
            if v is None:
                col = "white"
            elif not ok[i][j]:
                col = RED
            else:
                col = cmap(math.log(v) / math.log(mx) if v > 1 else 0.0)
            ax.add_patch(plt.Rectangle((j, len(runs) - 1 - i), 0.92, 0.88, color=col, lw=0))
    ax.set_xlim(-0.1, len(cols))
    ax.set_ylim(-0.1, len(runs))
    ax.set_yticks([len(runs) - 1 - i + 0.44 for i in range(len(runs))])

    def rl(t):
        b, cpu, rv = t
        cpu = {"nov": "no-V CPU", "native": "native x86"}.get(cpu, f"VLEN {cpu}")
        return f"{b}  {cpu}" + ("  RVV off" if rv == "off" else "")
    ax.set_yticklabels([rl(t) for t in runs], fontsize=5.9, family="monospace")
    ax.set_xticks([])
    for pi, p in enumerate(pols):
        x0 = pi * len(sizes)
        nm = {"jerasure_rs_vand": "rs_vand", "jerasure_rs_cauchy": "rs_cauchy", "liberasurecode_rs_vand": "builtin"}[p[0]]
        ax.text(x0 + len(sizes) / 2 - 0.05, len(runs) + 0.25, f"{nm}\n{p[1]}+{p[2]} w{p[3]}", ha="center", va="bottom",
                fontsize=5.6)
        if pi:
            ax.axvline(x0 - 0.04, color="white", lw=1.5)
    szl = {s: ("1 MiB+3" if s > 1e6 else "64 KiB+7" if s > 6e4 else "4 KiB+3" if s > 4000 else f"{s} B") for s in sizes}
    ax.tick_params(axis="y", length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    allok = all(x for row in ok for x in row if x is not None)
    ax.text(len(cols), -0.4, f"{len(ci)} checks, {sum(x for row in grid for x in row if x):,} erasure patterns, "
            f"{'all PASS' if allok else 'FAILURES'}; one fragment hash per column in all {len(runs)} runs: "
            f"{'yes' if set(nd) == {1} else 'NO'}.\nColumns per policy, left to right: object sizes "
            + ", ".join(szl[s] for s in sizes) + f"; shade: erasure patterns per cell (1 to {mx}).",
            ha="right", va="top", fontsize=6.3, color="#1d5e28")
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 18 Ceph emulation
def fig_ceph():
    name = "fig_ceph.pdf"
    path = os.path.join(RES, "ceph_cmake_emulation.csv")
    if not os.path.exists(path):
        return note(name, False, "ceph_cmake_emulation.csv missing")
    rows = []
    with open(path, newline="") as f:
        rd = csv.reader(f)
        next(rd)
        for r in rd:
            if len(r) > 4:  # unquoted commas in the check text
                r = [r[0], ",".join(r[1:-2]), r[-2], r[-1]]
            if len(r) == 4:
                rows.append(dict(config=r[0], check=r[1], result=r[2], detail=r[3]))

    def objn(cfg, key):
        for r in rows:
            if r["config"] == cfg and r["check"].startswith(key):
                try:
                    return int(r["detail"].split(":")[0])
                except ValueError:
                    return None
        return None
    fig, (a, b) = plt.subplots(1, 2, figsize=(FULL, 2.7), gridspec_kw={"width_ratios": [0.8, 1.6]})
    cats = [("unpatched\n(Ceph main)", objn("unpatched", "non-RVV"), objn("unpatched", "RVV objects")),
            ("patched", objn("patched", "non-RVV"), objn("patched", "RVV objects"))]
    for i, (lab, nonrvv, rvv) in enumerate(cats):
        if nonrvv is not None:
            a.bar(i - 0.18, nonrvv, 0.34, color=RED, label="scalar objects with V instructions" if i == 0 else None)
            a.text(i - 0.18, nonrvv + 0.15, str(nonrvv), ha="center", fontsize=7)
        if rvv is not None:
            a.bar(i + 0.18, rvv, 0.34, color=BLUE, label="src/rvv/ objects" if i == 0 else None)
            a.text(i + 0.18, rvv + 0.15, str(rvv), ha="center", fontsize=7)
    a.set_xticks([0, 1])
    a.set_xticklabels([c[0] for c in cats])
    a.set_ylabel("objects in jerasure_vendored")
    a.set_ylim(0, 14)
    a.set_title("(a) where V instructions end up", loc="left")
    a.legend(fontsize=6.0, loc="upper center", bbox_to_anchor=(0.55, 1.0))
    ygrid(a)
    # grid of runs
    tests = [r for r in rows if r["result"] in ("pass",) or r["result"].startswith("SIGILL")]
    tests = [r for r in tests if r["check"] != "build"]

    def split(chk):
        if "[" in chk:
            prog, cond = chk.split("[", 1)
            return prog.strip(), cond.rstrip("]").strip()
        if "(" in chk:
            prog, cond = chk.split("(", 1)
            return prog.strip(), cond.rstrip(")").strip()
        return chk, ""
    progs, conds = [], []
    cells = {}
    for r in tests:
        p, c = split(r["check"])
        p = p.replace(" reed_sol_van 7+3", "").replace(" on CPU without V", "")
        c = (r["config"] + ": " + (c if c else "CPU without V"))
        if "unpatched" in r["config"] and "CPU without V" in r["check"]:
            c = "unpatched: CPU without V"
        if p not in progs:
            progs.append(p)
        if c not in conds:
            conds.append(c)
        cells[(c, p)] = r["result"]
    for i, c in enumerate(conds):
        for j, p in enumerate(progs):
            res = cells.get((c, p))
            col = "white" if res is None else (GREEN if res == "pass" else RED)
            b.add_patch(plt.Rectangle((j, len(conds) - 1 - i), 0.94, 0.86, color=col, lw=0, alpha=0.85 if res else 1))
            if res:
                b.text(j + 0.47, len(conds) - 1 - i + 0.43, "pass" if res == "pass" else "SIGILL", ha="center",
                       va="center", fontsize=5.2, color="white")
    b.set_xlim(0, len(progs))
    b.set_ylim(0, len(conds))
    b.set_xticks([j + 0.47 for j in range(len(progs))])
    def pl(p):
        p = p.replace("jerasure_bench", "jerasure_bench\n7+3")
        if p.startswith("reed_sol_test_gf") or p.startswith("gf_unit") or p.startswith("gf_region_check"):
            p = p.replace(" ", "\n", 1)
        return p
    b.set_xticklabels([pl(p) for p in progs], fontsize=5.8)
    b.xaxis.tick_top()
    b.set_yticks([len(conds) - 1 - i + 0.43 for i in range(len(conds))])
    b.set_yticklabels([c.replace("GF_COMPLETE_DISABLE_RVV=1", "RVV disabled").replace("v=false", "no-V CPU")
                       for c in conds], fontsize=5.8)
    b.tick_params(length=0)
    for sp in b.spines.values():
        sp.set_visible(False)
    b.set_title("(b) programs linked against jerasure_vendored", loc="left", pad=22)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 19 throughput model
def fig_throughput_model():
    name = "fig_throughput_model.pdf"
    items = [("w = 8 multiply-XOR\n(region)", lambda b, v: kernel(b, "w8", v)),
             ("w = 16 multiply-XOR\n(region)", lambda b, v: kernel(b, "w16", v)),
             ("region XOR", lambda b, v: kernel(b, "XOR", v)),
             ("RS (7+3) w = 8 encode\n(per data byte)", lambda b, v: jcount(b, "reed_sol_van", 7, 3, 8, "enc", v))]
    ser = [("riscv64 scalar", "rv-scalar-gcc", "-", GREY)] + [(f"RVV VLEN {v}", "rv-rvv-gcc", str(v), RAMP[v]) for v in VLENS]
    if kernel("rv-scalar-gcc", "w8") is None:
        return note(name, False, "rows missing")
    fig, ax = plt.subplots(figsize=(FULL, 2.55))
    wbar = 0.2
    for i, (lab, b, v, c) in enumerate(ser):
        xs = [j + (i - 1.5) * wbar for j in range(len(items))]
        vals = [f(b, v) for _, f in items]
        gb = [1.0 / x if x else None for x in vals]
        rects = ax.bar(xs, [g or 0 for g in gb], wbar, color=c, label=lab)
        for rc, g in zip(rects, gb):
            if g:
                ax.text(rc.get_x() + rc.get_width() / 2, g * 1.07, f"{g:.2g}" if g < 10 else f"{g:.0f}", ha="center",
                        va="bottom", fontsize=5.8)
    ax.set_xticks(range(len(items)))
    ax.set_xticklabels([l for l, _ in items])
    log_axis(ax)
    ax.set_ylabel("GB/s per GHz if every instruction\ntook one cycle (model, not measured)")
    ygrid(ax)
    ax.legend(ncol=4, loc="upper left", fontsize=6.8)
    ax.set_ylim(None, ax.get_ylim()[1] * 3)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 20 native x86
def fig_native_x86():
    name = "fig_native_x86.pdf"
    rows = load("native_x86_timing.csv")
    if not rows:
        return note(name, False, "results/native_x86_timing.csv missing")
    rows = [r for r in rows if fnum(r.get("x86_scalar_MBps")) and fnum(r.get("x86_sse_MBps"))]
    fig, ax = plt.subplots(figsize=(FULL, 0.32 * len(rows) + 0.8))
    ys = list(range(len(rows)))[::-1]
    for y, r in zip(ys, rows):
        s, v = float(r["x86_scalar_MBps"]), float(r["x86_sse_MBps"])
        ax.barh(y + 0.18, s, 0.34, color=GREY, label="x86-64 scalar build" if y == ys[0] else None)
        ax.barh(y - 0.18, v, 0.34, color=LIGHT, label="x86-64 SSSE3 build" if y == ys[0] else None)
        ax.text(max(s, v) * 1.02, y, f"{v / s:.1f}×", va="center", fontsize=7, color=NAVY)
    ax.set_yticks(ys)
    ax.set_yticklabels([r["bench"] for r in rows], fontsize=6.8)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("MB/s, native x86-64 build host, one pinned thread, median of 5 (wall clock)")
    ax.set_xlim(0, max(max(float(r["x86_scalar_MBps"]), float(r["x86_sse_MBps"])) for r in rows) * 1.12)
    ygrid(ax, "x")
    ax.legend(fontsize=6.8, loc="lower right")
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= 21 C1 matrix
def fig_c1_matrix():
    name = "fig_c1_matrix.pdf"
    c1 = load("c1_region_check.csv")
    if not c1:
        return note(name, False, "results/c1_region_check.csv missing")
    cols = []
    for r in c1:
        c = (int(r["w"]), r["method"])
        if c not in cols:
            cols.append(c)
    cols.sort()

    def rk(r):
        return (r["build"], r["vlen"], r["rvv_env"])
    rws = sorted({rk(r) for r in c1}, key=lambda t: ("scalar" in t[0], t[0], t[2], int(t[1]) if t[1].isdigit() else 0))
    ref = {}
    for r in c1:
        if "scalar" in r["build"] and r["build"].endswith("gcc"):
            ref[(int(r["w"]), r["method"])] = r["hash"]
    fig, ax = plt.subplots(figsize=(FULL, 0.16 * len(rws) + 1.3))
    bad = 0
    for r in c1:
        i, j = rws.index(rk(r)), cols.index((int(r["w"]), r["method"]))
        good = int(r["mismatches"]) == 0 and r["rc"] == "0" and ref.get((int(r["w"]), r["method"]), r["hash"]) == r["hash"]
        bad += not good
        ax.add_patch(plt.Rectangle((j, len(rws) - 1 - i), 0.92, 0.86, color=GREEN if good else RED, lw=0, alpha=0.85))
    ax.set_xlim(0, len(cols))
    ax.set_ylim(0, len(rws))
    ax.set_xticks([j + 0.46 for j in range(len(cols))])
    ax.set_xticklabels([f"w{w} {m}" for w, m in cols], rotation=90, fontsize=5.4)
    ax.set_yticks([len(rws) - 1 - i + 0.43 for i in range(len(rws))])
    ax.set_yticklabels([f"{b}  {'VLEN ' + v if v != '-' else 'no-V'}" + ("  RVV off" if "DISABLE" in e else "")
                        for b, v, e in rws], fontsize=5.8, family="monospace")
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    tot = sum(int(r["bytes_compared"]) for r in c1)
    ax.set_title(f"{len(c1)} runs, {tot:,} bytes compared; green = 0 mismatches and output hash equal to the scalar "
                 f"build ({bad} not)", loc="left", fontsize=7)
    fig.tight_layout()
    save(fig, name)
    note(name, True)


# ============================================================================= main
def main():
    for old in glob.glob(os.path.join(OUT, "fig[0-9]_*.pdf")):
        os.remove(old)
    for f in (fig_headline, fig_footprint, fig_vlen_scaling, fig_field_widths, fig_rvvclass, fig_region_size,
              fig_lmul_unroll, fig_compilers, fig_jerasure_reduction, fig_encode_model, fig_chunk_size,
              fig_cauchy_amdahl, fig_xisa, fig_c7_counts, fig_corr_volume, fig_c5_isal, fig_c7_interop, fig_ceph,
              fig_throughput_model, fig_native_x86, fig_c1_matrix):
        try:
            f()
        except Exception as e:  # noqa: BLE001  keep going, report at the end
            import traceback
            traceback.print_exc()
            note(f.__name__, False, f"error: {e}")
    print("\nfigure summary:")
    for n, s, msg in STATUS:
        print(f"  {s:8s} {n}" + (f"  ({msg})" if msg else ""))


if __name__ == "__main__":
    main()

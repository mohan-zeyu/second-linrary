#!/usr/bin/env python3
"""Regenerate every figure of docs/report/main.tex from results/*.csv (single source of truth)."""
import csv, os, collections
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.path.join(os.path.dirname(__file__), "figures")
NAVY, BLUE, ORANGE, GREY, LIGHT = "#0d2b55", "#2f6db5", "#e8a020", "#8a94a6", "#c9d6ea"
plt.rcParams.update({"font.family": "serif", "font.size": 8.5, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#555555", "pdf.fonttype": 42})

def rows(name):
    return list(csv.DictReader(open(os.path.join(ROOT, "results", name))))

def save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name))
    plt.close(fig)

# ---- data -----------------------------------------------------------------
reg = rows("region_counts.csv")
xreg = rows("xisa_region_counts.csv")
jer = rows("jerasure_counts.csv")
xjer = rows("xisa_jerasure_counts.csv")
cls = rows("rvvclass.csv")

def region(build, w, vlen="-", method="DEFAULT", xor="1", nbytes="1048576"):
    for r in reg:
        if (r["build"], r["w"], r["vlen"], r["method"], r["xor"], r["bytes"]) == (build, str(w), str(vlen), method, xor, nbytes):
            return float(r["insns_per_byte"])
    raise KeyError((build, w, vlen, method, xor, nbytes))

def jcount(build, tech, k, m, w, phase, vlen="-", chunk="1048576", src=jer):
    for r in src:
        if (r["build"], r["technique"], r["k"], r["m"], r["w"], r["phase"], r["vlen"], r["chunk"]) == \
           (build, tech, str(k), str(m), str(w), phase, str(vlen), chunk):
            return float(r["insns_per_data_byte"])
    raise KeyError((build, tech, k, m, w, phase, vlen, chunk))

def xj(build, k, m, phase, vlen="-"):
    return jcount(build, "reed_sol_van", k, m, 8, phase, vlen, src=xjer)

# ---- Fig 1: headline cross-ISA, jerasure RS(7,3) w=8 encode ---------------
labels = ["x86-64 scalar", "x86-64 SSSE3 (gf-complete as shipped)", "aarch64 scalar",
          "aarch64 NEON (gf-complete as shipped)", "riscv64 scalar (before)",
          "riscv64 RVV, VLEN 128", "riscv64 RVV, VLEN 256", "riscv64 RVV, VLEN 512"]
vals = [xj("x86-scalar", 7, 3, "enc"), xj("x86-sse", 7, 3, "enc"), xj("a64-scalar", 7, 3, "enc"),
        xj("a64-neon", 7, 3, "enc"), xj("rv-scalar-gcc", 7, 3, "enc"),
        jcount("rv-rvv-gcc", "reed_sol_van", 7, 3, 8, "enc", 128), jcount("rv-rvv-gcc", "reed_sol_van", 7, 3, 8, "enc", 256),
        jcount("rv-rvv-gcc", "reed_sol_van", 7, 3, 8, "enc", 512)]
colors = [GREY, LIGHT, GREY, LIGHT, GREY, BLUE, BLUE, BLUE]
fig, ax = plt.subplots(figsize=(6.3, 2.6))
y = range(len(labels))[::-1]
ax.barh(list(y), vals, color=colors, height=0.62)
for yi, v in zip(y, vals):
    ax.text(v + 0.25, yi, f"{v:.2f}", va="center", fontsize=8)
ax.set_yticks(list(y)); ax.set_yticklabels(labels)
ax.set_xlabel("dynamic instructions per data byte (RS-Vandermonde k=7, m=3, w=8, 1 MiB, encode)")
ax.set_xlim(0, max(vals) * 1.12)
save(fig, "fig1_headline_xisa.pdf")

# ---- Fig 2: w=8 region multiply, VLEN x LMUL ------------------------------
fig, ax = plt.subplots(figsize=(6.3, 2.5))
vl = [128, 256, 512]
series = [("LMUL 1 (unroll 1)", "rv-rvv-gcc-m1u1", LIGHT), ("LMUL 1 (unroll 2, shipped default)", "rv-rvv-gcc", BLUE),
          ("LMUL 2", "rv-rvv-gcc-m2", NAVY), ("LMUL 4", "rv-rvv-gcc-m4", ORANGE)]
wbar = 0.2
for i, (lab, b, c) in enumerate(series):
    v = [region(b, 8, x) for x in vl]
    xs = [j + (i - 1.5) * wbar for j in range(len(vl))]
    ax.bar(xs, v, wbar, color=c, label=lab)
    for xx, vv in zip(xs, v):
        ax.text(xx, vv * 1.05, f"{vv:.3f}", ha="center", fontsize=6.5, rotation=90)
sc = region("rv-scalar-gcc", 8)
ax.axhline(sc, color=GREY, ls="--", lw=0.8)
ax.text(2.45, sc * 0.82, f"scalar (before): {sc:.1f}", ha="right", fontsize=7.5, color="#444")
ax.set_yscale("log"); ax.set_ylim(0.03, 30)
ax.set_xticks(range(len(vl))); ax.set_xticklabels([f"VLEN {x}" for x in vl])
ax.set_ylabel("instructions / byte (log)")
ax.legend(fontsize=7, ncol=2, frameon=False, loc="upper right", bbox_to_anchor=(1.0, 0.86))
save(fig, "fig2_w8_vlen_lmul.pdf")

# ---- Fig 3: field widths, scalar vs RVV per VLEN --------------------------
fig, ax = plt.subplots(figsize=(6.3, 2.4))
ws = [4, 8, 16, 32]
ser = [("riscv64 scalar", lambda w: region("rv-scalar-gcc", w), GREY)] + \
      [(f"RVV VLEN {v}", (lambda v: (lambda w: region("rv-rvv-gcc", w, v)))(v), c)
       for v, c in [(128, LIGHT), (256, BLUE), (512, NAVY), (1024, ORANGE)]]
wbar = 0.16
for i, (lab, f, c) in enumerate(ser):
    v = [f(w) for w in ws]
    xs = [j + (i - 2) * wbar for j in range(len(ws))]
    ax.bar(xs, v, wbar, color=c, label=lab)
ax.set_yscale("log")
ax.set_xticks(range(len(ws))); ax.set_xticklabels([f"w = {w}" for w in ws])
ax.set_ylabel("instructions / byte (log)")
ax.legend(fontsize=7, ncol=5, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.18))
save(fig, "fig3_field_widths.pdf")

# ---- Fig 4: jerasure end-to-end reduction across (k,m) and techniques ----
cfgs = [("reed_sol_van", 2, 2, 8), ("reed_sol_van", 4, 2, 8), ("reed_sol_van", 7, 3, 8), ("reed_sol_van", 8, 3, 8),
        ("reed_sol_van", 10, 4, 8), ("reed_sol_van", 4, 2, 16), ("reed_sol_van", 7, 3, 16),
        ("reed_sol_van", 4, 2, 32), ("reed_sol_van", 7, 3, 32), ("cauchy_good", 4, 2, 8), ("cauchy_good", 7, 3, 8),
        ("cauchy_good", 10, 4, 8)]
fig, axs = plt.subplots(1, 2, figsize=(6.3, 2.7), sharey=True)
for ax, phase, title in [(axs[0], "enc", "encode"), (axs[1], "dec", "decode (worst-case m erasures)")]:
    lab = []
    for i, (t, k, m, w) in enumerate(cfgs):
        s = jcount("rv-scalar-gcc", t, k, m, w, phase)
        for j, (v, c) in enumerate([(128, LIGHT), (256, BLUE), (512, NAVY)]):
            r = s / jcount("rv-rvv-gcc", t, k, m, w, phase, v)
            ax.barh(len(cfgs) - 1 - i + (1 - j) * 0.26, r, 0.26, color=c, label=f"VLEN {v}" if i == 0 else None)
        lab.append(f"{'RS-Van' if t=='reed_sol_van' else 'Cauchy'} k={k} m={m} w={w}")
    ax.set_title(title, fontsize=8.5)
    ax.set_xlabel("reduction vs scalar (×)")
axs[0].set_yticks(range(len(cfgs))); axs[0].set_yticklabels(lab[::-1], fontsize=7)
axs[1].legend(fontsize=7, frameon=False, loc="lower right")
save(fig, "fig4_jerasure_reduction.pdf")

# ---- Fig 5: instruction classes (librvvclass) -----------------------------
pick = [r for r in cls if r["build"] == "rv-rvv-gcc" and r["vlen"] == "256" and r["bench"] in
        ("w4-DEFAULT-xor1", "w8-DEFAULT-xor1", "w16-DEFAULT-xor1", "w32-DEFAULT-xor1")]
if not pick:
    pick = [r for r in cls if r["vlen"] == "256" and r["bench"].endswith("DEFAULT-xor1")][:4]
pick.sort(key=lambda r: int(r["bench"].split("-")[0][1:]))
parts = [("scalar", GREY), ("vsetvl", ORANGE), ("vload", LIGHT), ("vstore", "#9fb7d8"), ("vgather", BLUE), ("valu", NAVY)]
fig, ax = plt.subplots(figsize=(6.3, 1.9))
for i, r in enumerate(pick):
    left = 0
    for p, c in parts:
        v = float(r[p]); ax.barh(i, v, color=c, label=p if i == 0 else None, height=0.6); left += v
    ax.text(left + 0.02, i, f"{float(r['per_byte_total']):.3f}", va="center", fontsize=7.5)
ax.set_yticks(range(len(pick))); ax.set_yticklabels([r["bench"].replace("-DEFAULT-xor1", "") + f" ({r['build']})" for r in pick], fontsize=7)
ax.set_xlabel("instructions / byte by class, VLEN 256, multiply-accumulate (xor = 1)")
ax.legend(fontsize=7, ncol=6, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.32))
save(fig, "fig5_rvvclass.pdf")

# ---- numbers quoted in the text --------------------------------------------
print("region w8 xor1 scalar", region("rv-scalar-gcc", 8), [region("rv-rvv-gcc", 8, v) for v in (128, 256, 512, 1024)],
      "m4@512", region("rv-rvv-gcc-m4", 8, 512))
print("headline", dict(zip(labels, vals)))
print("rvvclass picks", [(r["build"], r["bench"]) for r in pick])

#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Draw the plots of the report from the result files: results/*.csv -> figures/*.pdf.

Set the environment variable PREVIEW to a directory to get PNG files as well.
"""

import argparse

import data
from data import CORES, ISAL, SCALAR, SINGLE, THIS, call, cost, gains
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
from style import AQUA, BLUE, HALF, INK, INK2, MUTED, ORANGE, SMALL, VLEN, WIDTH, plt, save
from style import SCALAR as GREY

FIGURES = data.REPORT / "figures"


def core_panels(labels: list[str], height: float, left: float):
    """One panel for each core, always in the same order, with common rows from top to bottom.
    A label that begins with '#' is the heading of the rows below it."""
    fig, axes = plt.subplots(1, len(CORES), sharey=True, figsize=(WIDTH, height))
    fig.subplots_adjust(left=left / WIDTH, right=0.995, top=1 - 0.3 / height, bottom=0.34 / height, wspace=0.09)
    rows = range(len(labels))
    for ax, core in zip(axes, CORES, strict=True):
        about = data.assumed_core(core)
        ax.set_title(CORES[core], pad=4)
        ax.text(1, 1.012, f"{about['vlen']} bits", transform=ax.transAxes, ha="right", va="bottom", fontsize=SMALL, color=MUTED)
        ax.grid(False, axis="y")
        ax.spines["left"].set_visible(False)
    axes[0].set_ylim(len(labels) - 0.4, -0.6)
    axes[0].set_yticks([r for r in rows if not labels[r].startswith("#")], [s for s in labels if not s.startswith("#")])
    for r in rows:
        if labels[r].startswith("#"):
            axes[0].text(-left / axes[0].get_position().width / WIDTH + 0.01, r + 0.12, labels[r][1:], transform=axes[0].get_yaxis_transform(),
                         va="center", fontsize=7.3, fontweight="semibold", color=INK)
    return fig, axes


def gain_panels(rows: list[tuple[str, tuple | None]], name: str, xmax: float, row_height: float = 0.185, left: float = 2.2) -> None:
    """How many times faster than scalar code: a bar and its value for each call and core."""
    fig, axes = core_panels([label for label, _ in rows], 0.64 + row_height * len(rows), left)
    for ax, core in zip(axes, CORES, strict=True):
        for y, (_, shape) in enumerate(rows):
            if shape is None:
                continue
            value = cost(shape, SCALAR, core) / cost(shape, THIS, core)
            ax.barh(y, value, height=0.62, color=BLUE)
            ax.text(value + 0.012 * xmax, y + 0.03, f"{value:.1f}", va="center", fontsize=6.9, color=INK)
        ax.axvline(1, color=INK2, linewidth=0.8)
        ax.set_xlim(0, xmax)
        ax.xaxis.set_major_locator(FixedLocator([0, 5, 10, 15]))
    fig.text(0.5 * (left / WIDTH + 0.995), 0.012, "times faster than scalar code (line: 1, the same speed)", ha="center", fontsize=7.5, color=INK2)
    save(fig, FIGURES / f"{name}.pdf")


def headline() -> None:
    gain_panels(data.HEADLINE, "headline", 15.8)


def encoding() -> None:
    gain_panels(data.ENCODING, "encoding", 17.6)


def decoding() -> None:
    gain_panels(data.DECODING, "decoding", 16.4)


def instruction_costs() -> None:
    """Cycles per vector register of the instructions that the kernels are made of."""
    rows = [
        ("#Moving data", None, None, 1),
        ("load, one register", "vle8.v", "e8m1", 1),
        ("load, four registers", "vle8.v", "e8m4", 4),
        ("load and separate 2 bytes", "vlseg2e8.v", "e8m1", 2),
        ("load and separate 4 bytes", "vlseg4e8.v", "e8m1", 4),
        ("store, one register", "vse8.v", "e8m1", 1),
        ("#Computing", None, None, 1),
        ("look-up, one register", "vrgather.vv", "e8m1", 1),
        ("look-up, two registers", "vrgather.vv", "e8m2", 2),
        ("look-up, four registers", "vrgather.vv", "e8m4", 4),
        ("XOR", "vxor.vv", "e8m1", 1),
    ]
    xmax = 11.6
    fig, axes = core_panels([row[0] for row in rows], 0.64 + 0.18 * len(rows), 1.85)
    for ax, core in zip(axes, CORES, strict=True):
        for y, (_, mnemonic, group, registers) in enumerate(rows):
            if mnemonic is None:
                continue
            value = data.instruction_cost(core, mnemonic, group) / registers
            shown = min(value, xmax * 0.84)
            colour = BLUE if y > 6 else ORANGE
            ax.barh(y, shown, height=0.62, color=colour)
            if shown < value:  # a gap says that the bar is cut
                ax.barh(y, 0.18, left=shown - 0.7, height=0.7, color="white")
            ax.text(shown + 0.13, y + 0.03, f"{value:.1f}", va="center", fontsize=6.9, color=INK)
        ax.set_xlim(0, xmax)
        ax.xaxis.set_major_locator(FixedLocator([0, 4, 8]))
    fig.text(0.5 * (1.85 / WIDTH + 0.995), 0.012, "cycles per register (reciprocal throughput)", ha="center", fontsize=7.5, color=INK2)
    save(fig, FIGURES / "instruction_costs.pdf")


def where_cycles_go() -> None:
    """The four parts of the estimate, stacked, for five encoders."""
    seven = call("encode", 7, 3, 8, data.MIB)
    rows = [
        ("#Reed–Solomon 7+3, 8-bit words", None, None),
        ("region by region", seven, SINGLE),
        ("one pass", seven, THIS),
        ("#Other encoders, one pass", None, None),
        ("Reed–Solomon 10+4, 16-bit words", call("encode", 10, 4, 16, 104858), THIS),
        ("RAID-6, 8+2", call("raid6", 8, 2, 8, 4096), THIS),
        ("Cauchy code 7+3", call("schedule", 7, 3, 8, data.MIB), THIS),
    ]
    parts = [
        ("vector arithmetic", ("varith",), BLUE),
        ("vector loads", ("vload",), ORANGE),
        ("vector stores", ("vstore",), AQUA),
        ("scalar instructions", ("scalar_memory", "scalar_other"), GREY),
    ]
    height = 0.86 + 0.19 * len(rows)
    fig, axes = core_panels([label for label, _, _ in rows], height, 2.0)
    fig.subplots_adjust(top=1 - 0.5 / height)
    xmax = 4.1
    for ax, core in zip(axes, CORES, strict=True):
        for y, (_, shape, code) in enumerate(rows):
            if shape is None:
                continue
            left = 0.0
            for name, columns, colour in parts:
                value = sum(cost(shape, code, core, column) for column in columns)
                ax.barh(y, value, left=left, height=0.62, color=colour, edgecolor="white", linewidth=0.5, label=name)
                left += value
            ax.text(left + 0.05, y + 0.03, f"{left:.2f}", va="center", fontsize=6.9, color=INK)
        ax.set_xlim(0, xmax)
        ax.xaxis.set_major_locator(FixedLocator([0, 1, 2, 3]))
    handles = dict(zip(*reversed(axes[0].get_legend_handles_labels()), strict=True))
    fig.legend(handles.values(), handles.keys(), ncol=4, loc="upper right", bbox_to_anchor=(0.998, 1.0), columnspacing=1.6)
    fig.text(0.5 * (2.0 / WIDTH + 0.995), 0.012, "estimated cycles per byte of data", ha="center", fontsize=7.5, color=INK2)
    save(fig, FIGURES / "where_cycles_go.pdf")


def chunk_sizes() -> None:
    """Cycles per byte of a 7+3 encoder from messages of 128 bytes to chunks of 1 MiB."""
    sizes = [128, 512, 4096, 65536, data.MIB]
    names = {128: "128", 512: "512", 4096: "4 Ki", 65536: "64 Ki", data.MIB: "1 Mi"}
    lines = [(SCALAR, "scalar code", GREY, 1.13), (ISAL, "ISA-L, assembly", ORANGE, 1.13), (THIS, "this work", BLUE, 0.78)]
    fig, axes = plt.subplots(1, len(CORES), sharey=True, figsize=(WIDTH, 2.05))
    fig.subplots_adjust(left=0.4 / WIDTH, right=0.99, top=0.885, bottom=0.2, wspace=0.1)
    for ax, core in zip(axes, CORES, strict=True):
        about = data.assumed_core(core)
        ax.set_title(CORES[core], pad=4)
        ax.text(1, 1.012, f"{about['vlen']} bits", transform=ax.transAxes, ha="right", va="bottom", fontsize=SMALL, color=MUTED)
        for code, label, colour, offset in lines:
            values = [cost(call("encode", 7, 3, 8, size), code, core) for size in sizes]
            ax.plot(sizes, values, color=colour, marker="o", markersize=4.2, markeredgecolor="white", markeredgewidth=0.8, clip_on=False)
            if ax is axes[0]:
                ax.text(sizes[2], values[2] * offset, label, ha="center", va="bottom" if offset > 1 else "top", fontsize=7.3, color=INK)
        ax.set_xscale("log", base=2)
        ax.set_yscale("log")
        ax.set_ylim(0.5, 32)
        ax.set_xlim(90, 1.5 * data.MIB)
        ax.xaxis.set_major_locator(FixedLocator(sizes))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: names.get(int(v), "")))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.yaxis.set_major_locator(FixedLocator([0.5, 1, 2, 5, 10, 20]))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        ax.yaxis.set_minor_locator(NullLocator())
        ax.tick_params(axis="x", labelsize=SMALL)
        ax.grid(False, axis="x")
    axes[0].set_ylabel("cycles per byte of data")
    fig.text(0.5, 0.015, "bytes per chunk", ha="center", fontsize=7.5, color=INK2)
    save(fig, FIGURES / "chunk_sizes.pdf")


def overlap() -> None:
    """The same ratios under the two extreme assumptions about the units of a core."""
    rows = data.HEADLINE
    xmax = 21.5
    fig, axes = core_panels([label for label, _ in rows], 0.84 + 0.185 * len(rows), 2.2)
    fig.subplots_adjust(top=1 - 0.5 / (0.84 + 0.185 * len(rows)))
    for ax, core in zip(axes, CORES, strict=True):
        for y, (_, shape) in enumerate(rows):
            if shape is None:
                continue
            index = list(CORES).index(core)
            one_by_one, overlapped = gains(shape)[index], gains(shape, column="cycles_overlapped")[index]
            ax.plot([one_by_one, overlapped], [y, y], color="#cde2fb", linewidth=3.4, zorder=2)
            ax.plot(one_by_one, y, "o", color=BLUE, markersize=5, markeredgecolor="white", markeredgewidth=0.8, zorder=4)
            ax.plot(overlapped, y, "o", color="white", markersize=4.4, markeredgecolor=BLUE, markeredgewidth=1.2, zorder=3)
        ax.axvline(1, color=INK2, linewidth=0.8)
        ax.set_xlim(0, xmax)
        ax.xaxis.set_major_locator(FixedLocator([0, 5, 10, 15, 20]))
    marks = [plt.Line2D([], [], marker="o", linestyle="", color=BLUE, markersize=5, markeredgecolor="white", label="one instruction after the other"),
             plt.Line2D([], [], marker="o", linestyle="", color="white", markersize=4.4, markeredgecolor=BLUE, markeredgewidth=1.2, label="units overlap perfectly")]
    fig.legend(handles=marks, ncol=2, loc="upper right", bbox_to_anchor=(0.998, 1.0), columnspacing=1.6, handletextpad=0.4)
    fig.text(0.5 * (2.2 / WIDTH + 0.995), 0.012, "times faster than scalar code (line: 1, the same speed)", ha="center", fontsize=7.5, color=INK2)
    save(fig, FIGURES / "overlap.pdf")


def vector_lengths() -> None:
    """Instructions of a 7+3 encoder against the length of the registers."""
    size = {"k": 7, "m": 3, "chunk": data.MIB}
    ours = {"technique": "reed_sol_van", "w": 8, "phase": "enc", **size}
    lengths = [128, 256, 512]
    fig, ax = plt.subplots(figsize=(HALF, 2.35))
    fig.subplots_adjust(left=0.36 / HALF, right=0.99, top=0.985, bottom=0.36 / 2.35)
    this = [data.instructions("instructions jerasure", build="rv-rvv-gcc", vlen=v, **ours) for v in lengths]
    isal = [data.instructions("isal instructions", library="isa-l", cpu=v, **size) for v in lengths]
    for values, colour in ((isal, ORANGE), (this, BLUE)):
        ax.plot(lengths, values, color=colour, marker="o", markersize=5, markeredgecolor="white", markeredgewidth=0.8)
    ax.text(268, isal[1] * 1.1, "ISA-L, RVV assembly", fontsize=7.3, color=INK)
    ax.text(250, this[1] * 0.93, "this work", ha="right", va="top", fontsize=7.3, color=INK)
    for build, name in (("x86-sse", "x86-64, SSSE3"), ("a64-neon", "AArch64, NEON")):
        value = data.instructions("instructions jerasure other", build=build, **ours)
        ax.plot(128, value, "D", color=INK2, markersize=4.6, markeredgecolor="white", markeredgewidth=0.8)
        ax.text(119, value, name, ha="right", va="center", fontsize=7.3, color=INK)
    ax.set_xscale("log", base=2)
    ax.set_yscale("log", base=2)
    ax.set_xlim(52, 640)
    ax.set_ylim(0.22, 2.75)
    ax.xaxis.set_major_locator(FixedLocator(lengths))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}"))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_locator(FixedLocator([0.25, 0.5, 1, 2]))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.grid(False, axis="x")
    ax.set_xlabel("bits per vector register")
    ax.set_ylabel("instructions per byte of data")
    save(fig, FIGURES / "vector_lengths.pdf")


def native_x86() -> None:
    """What the vector kernels of x86-64 gain in instructions and in measured time."""
    region = {"xor": 1, "bytes": data.MIB}
    seven = {"k": 7, "m": 3, "w": 8, "chunk": data.MIB}
    rows = [
        ("multiply, 8 bits", "region multiply-xor w=8", "regions", {"w": 8, "method": "DEFAULT", **region}),
        ("multiply, 16 bits", "region multiply-xor w=16", "regions", {"w": 16, "method": "DEFAULT", **region}),
        ("multiply, 32 bits", "region multiply-xor w=32", "regions", {"w": 32, "method": "DEFAULT", **region}),
        ("encode 7+3", "reed_sol_van 7+3", "jerasure", {"technique": "reed_sol_van", "phase": "enc", **seven}),
        ("decode 7+3", "reed_sol_van 7+3", "jerasure", {"technique": "reed_sol_van", "phase": "dec", **seven}),
        ("Cauchy encode", "cauchy_good 7+3", "jerasure", {"technique": "cauchy_good", "phase": "enc", **seven}),
    ]
    phases = {"enc": "encode", "dec": "decode"}
    fig, ax = plt.subplots(figsize=(HALF, 2.0))
    fig.subplots_adjust(left=1.02 / HALF, right=0.985, top=0.87, bottom=0.36 / 2.0)
    for y, (_, bench, kind, wanted) in enumerate(rows):
        scalar, vector = (data.instructions(f"instructions {kind} other", build=b, **wanted) for b in ("x86-scalar", "x86-sse"))
        phase = phases.get(wanted.get("phase"), "")
        time = next(r for r in data.load("native x86") if bench in r["bench"] and r["bench"].endswith(phase))
        slow, fast = ([float(v) for v in time[c].split("-")] for c in ("scalar_range", "sse_range"))
        ratio = float(time["x86_sse_MBps"]) / float(time["x86_scalar_MBps"])
        ax.plot([fast[0] / slow[1], fast[1] / slow[0]], [y, y], color="#cde2fb", linewidth=3.4, zorder=1)
        ax.plot(scalar / vector, y, "o", color="white", markersize=4.6, markeredgecolor=INK2, markeredgewidth=1.1, zorder=2)
        ax.plot(ratio, y, "o", color=BLUE, markersize=5, markeredgecolor="white", markeredgewidth=0.8, zorder=3)
    ax.set_yticks(range(len(rows)), [row[0] for row in rows])
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set_xscale("log", base=2)
    ax.set_xlim(0.8, 20)
    ax.xaxis.set_major_locator(FixedLocator([1, 2, 4, 8, 16]))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}×"))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.grid(False, axis="y")
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("scalar build / SSSE3 build")
    marks = [plt.Line2D([], [], marker="o", linestyle="", color=BLUE, markersize=5, markeredgecolor="white", label="time"),
             plt.Line2D([], [], marker="o", linestyle="", color="white", markersize=4.6, markeredgecolor=INK2, markeredgewidth=1.1, label="instructions")]
    fig.legend(handles=marks, ncol=2, loc="upper right", bbox_to_anchor=(0.99, 1.0), columnspacing=1.4, handletextpad=0.4)
    save(fig, FIGURES / "native_x86.pdf")


def ubuntu() -> None:
    """Instructions of a whole call of PyECLib in Ubuntu's stack, with one library replaced."""
    rows = [
        ("Ubuntu's library", "ubuntu-nov", GREY),
        ("this library, no V", "rvv-nov", GREY),
        ("registers of 128 bits", "rvv-v128", VLEN[128]),
        ("256 bits", "rvv-v256", VLEN[256]),
        ("512 bits", "rvv-v512", VLEN[512]),
    ]
    fig, ax = plt.subplots(figsize=(HALF, 1.55))
    fig.subplots_adjust(left=1.2 / HALF, right=0.985, top=0.99, bottom=0.36 / 1.55)
    counts = {r["situation"]: float(r["enc_vand_10_4_insns_per_byte"]) for r in data.load("ubuntu")}
    for y, (_, situation, colour) in enumerate(rows):
        ax.barh(y, counts[situation], height=0.62, color=colour)
        ax.text(counts[situation] + 0.4, y + 0.03, f"{counts[situation]:.1f}", va="center", fontsize=6.9, color=INK)
    ax.set_yticks(range(len(rows)), [row[0] for row in rows])
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set_xlim(0, 28)
    ax.grid(False, axis="y")
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("instructions per byte of data")
    save(fig, FIGURES / "ubuntu.pdf")


FIGURE = {
    f.__name__: f
    for f in (
        headline,
        instruction_costs,
        encoding,
        decoding,
        where_cycles_go,
        chunk_sizes,
        overlap,
        vector_lengths,
        native_x86,
        ubuntu,
    )
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("figure", nargs="*", choices=[[], *FIGURE], help="only these figures (default: all)")
    for name in parser.parse_args().figure or FIGURE:
        FIGURE[name]()
        print(f"figures/{name}.pdf")


if __name__ == "__main__":
    main()

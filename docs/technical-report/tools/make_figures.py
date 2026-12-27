#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Draw the plots of the report from the result files of the working tree.

Each function below makes one file in figures/. The diagrams are TikZ code in diagrams/.
"""

import argparse
import sys
from collections.abc import Callable, Iterable, Sequence
from functools import partial
from pathlib import Path

import matplotlib.pyplot as plt
import style
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

import results
from results import CORES, KIB, MIB, Call

FIGURES = results.REPORT / "figures"
HALF_WIDTH = 0.485 * style.TEXT_WIDTH  # of a plot with its caption beside it

# what the axis of every plot with ratios says
AXIS_LABEL = "times as fast as the scalar code (estimated cycles, logarithmic scale)"

# a line of text above the rows that it stands for
type Groups = dict[str, dict[str, Call]]


def core_titles() -> list[str]:
    """The heading of the panel of a core: its name, and the length of its registers."""
    return [f"{name}, {results.core_model(k).vlen} bits" for k, name in CORES.items()]


def ratio_axis(ax: Axes, limits: tuple[float, float], ticks: Sequence[float]) -> None:
    """A logarithmic axis for ratios, with a line at 1."""
    ax.set_xscale("log", base=2)
    ax.set_xlim(limits)
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}×"))
    ax.axvline(1, color=style.INK2, linewidth=0.8, zorder=1.5)


def write(ax: Axes, text: str, x: float, y: float, *, dx: float = 3, dy: float = 0, **more) -> None:
    """A short text beside a point of the plot; dx, dy: distance in points of print."""
    options = {"va": "center", "fontsize": 6.8, "color": style.INK, **more}
    ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", **options)


def legend_above(fig: Figure, handles: Sequence, **more) -> None:
    """One legend in a row above all panels."""
    options = {"loc": "upper center", "bbox_to_anchor": (0.5, 1.01), "columnspacing": 1.8, **more}
    fig.legend(handles=handles, ncols=len(handles), handletextpad=0.5, **options)


def axis_below(fig: Figure, text: str) -> None:
    """One name for the horizontal axes of all panels."""
    middle = (fig.subplotpars.left + fig.subplotpars.right) / 2
    low = 0.09 / fig.get_figheight()
    fig.supxlabel(text, fontsize=7.5, color=style.INK2, x=middle, y=low)


def rows_and_cores(
    groups: dict[str, Iterable[str]], *, left: float = 0.33, above: float = 0.24
) -> tuple[Figure, list[Axes], list[float]]:
    """A panel for each core, with common rows under headings.

    left: part of the width for the names of the rows; above: inches for titles and a legend.
    Returns also the position of each row.
    """
    position, y, headings, names = -0.2, [], [], []
    for heading, rows in groups.items():
        headings.append((heading, position + 0.2))
        position += 1.05
        for name in rows:
            names.append(name)
            y.append(position)
            position += 1
        position += 0.2
    height = above + 0.172 * position + 0.42
    fig, axes = plt.subplots(1, len(CORES), figsize=(style.TEXT_WIDTH, height), sharey=True)
    fig.subplots_adjust(left=left, right=0.995, top=1 - above / height, bottom=0.42 / height)
    fig.subplots_adjust(wspace=0.09)
    for ax, title in zip(axes, core_titles(), strict=True):
        ax.set_title(title, pad=4)
        ax.grid(False, axis="y")
        ax.spines["left"].set_visible(False)
    axes[0].set_yticks(y, names, color=style.INK)
    axes[0].set_ylim(y[-1] + 0.65, -0.65)
    for heading, at in headings:
        first = axes[0].get_yaxis_transform()
        start = -left / axes[0].get_position().width
        axes[0].text(start, at, heading, transform=first, va="center", fontweight="semibold")
    return fig, list(axes), y


# ---- the figures, in the order of the report ----


def gains(groups: Groups, limits: tuple[float, float]) -> Figure:
    """Bars that begin at 1, the scalar code: one row per call and one panel per core."""
    cycles = results.Cycles()
    fig, axes, y = rows_and_cores(groups)
    for ax, core in zip(axes, CORES, strict=True):
        ratio_axis(ax, limits, (1, 2, 4, 8, 16))
        for at, call in zip(y, results.in_order(groups), strict=True):
            ratio = cycles.ratio(call, core)
            colour = style.ENGINE if ratio >= 1 else style.SLOWER
            ax.barh(at, ratio - 1, left=1, height=0.62, color=colour)
            write(ax, f"{ratio:.2f}" if ratio < 10 else f"{ratio:.1f}", max(ratio, 1), at)
    axis_below(fig, AXIS_LABEL)
    return fig


def typical_calls() -> Figure:
    """Seven calls that Ceph and Swift make."""
    return gains(results.TYPICAL_CALLS, (0.96, 30))


def encoding() -> Figure:
    return gains(results.ENCODERS, (0.86, 34))


def decoding() -> Figure:
    return gains(results.DECODERS, (0.96, 34))


def instruction_costs() -> Figure:
    """Cycles per register of the instructions that the kernels are made of."""
    instructions = {
        "Moving data": {
            "load, one register": ("vle8.v", "e8m1", 1),
            "load, four registers at once": ("vle8.v", "e8m4", 4),
            "load, two bytes of a word apart": ("vlseg2e8.v", "e8m1", 2),
            "load, four bytes of a word apart": ("vlseg4e8.v", "e8m1", 4),
            "store, one register": ("vse8.v", "e8m1", 1),
        },
        "Computing": {
            "look-up, one register": ("vrgather.vv", "e8m1", 1),
            "look-up, two registers at once": ("vrgather.vv", "e8m2", 2),
            "look-up, four registers at once": ("vrgather.vv", "e8m4", 4),
            "XOR": ("vxor.vv", "e8m1", 1),
        },
    }
    fig, axes, y = rows_and_cores(instructions, left=0.3)
    of_rows = [i for rows in instructions.values() for i in rows.values()]
    for ax, core in zip(axes, CORES, strict=True):
        for at, (mnemonic, group, registers) in zip(y, of_rows, strict=True):
            cost = results.costs(core)[mnemonic][group] / registers
            ax.barh(at, cost, height=0.62, color=style.COST)
            write(ax, f"{cost:.1f}", cost, at)
        ax.set_xlim(0, 19.5)
        ax.xaxis.set_major_locator(FixedLocator((0, 5, 10, 15)))
    axis_below(fig, "cycles per register (reciprocal throughput)")
    return fig


def ubuntu() -> Figure:
    """Whole calls from Python in Ubuntu's packages, with one library replaced."""
    situations = {
        "Ubuntu's gf-complete": ("ubuntu-nov", style.SCALAR),
        "this work, no vectors": ("rvv-nov", style.SCALAR),
        "registers of 128 bits": ("rvv-v128", style.ENGINE),
        "256 bits": ("rvv-v256", style.ENGINE),
        "512 bits": ("rvv-v512", style.ENGINE),
    }
    calls = results.UBUNTU_CALLS
    fig, axes = plt.subplots(1, len(calls), figsize=(style.TEXT_WIDTH, 1.62), sharey=True)
    fig.subplots_adjust(left=0.195, right=0.995, top=0.875, bottom=0.255, wspace=0.09)
    for ax, call in zip(axes, calls, strict=True):
        for at, (situation, colour) in enumerate(situations.values()):
            number = results.ubuntu_instructions(call, situation)
            ax.barh(at, number, height=0.62, color=colour)
            write(ax, f"{number:.1f}", number, at)
        ax.set_title(call, pad=4)
        ax.set_xlim(0, 36)
        ax.xaxis.set_major_locator(FixedLocator((0, 10, 20, 30)))
        ax.grid(False, axis="y")
        ax.spines["left"].set_visible(False)
    axes[0].set_yticks(range(len(situations)), situations, color=style.INK)
    axes[0].set_ylim(len(situations) - 0.5, -0.5)
    axis_below(fig, "instructions per byte of data")
    return fig


def where_cycles_go() -> Figure:
    """Cycles by kind of instruction, for kernels that go region by region and for one pass."""
    codes = {
        "Reed–Solomon 7+3, 8 bits, 1 MiB": Call("encode", 7, 3, 8, MIB),
        "Swift, 10+4, 16 bits, 1 MiB": results.TYPICAL_CALLS[
            "Swift, 10+4 with 16-bit words, 1 MiB"
        ]["encode a segment"],
        "RAID-6, 8+2, 4 KiB": Call("raid6", 8, 2, 8, 4 * KIB),
        "Cauchy code, 7+3, 16 KiB": Call("schedule", 7, 3, 8, 16 * KIB, "-", 2048),
    }
    ways = {"region by region": "1.1", "one pass": "present"}
    parts = {
        "vload": "vector loads",
        "vstore": "vector stores",
        "varith": "vector arithmetic",
        "scalar_memory": "scalar loads and stores",
        "scalar_other": "other scalar instructions",
    }
    cycles = results.Cycles()
    fig, axes, y = rows_and_cores(dict.fromkeys(codes, ways), left=0.27, above=0.47)
    bars = [(call, code) for call in codes.values() for code in ways.values()]
    for ax, core in zip(axes, CORES, strict=True):
        for at, (call, code) in zip(y, bars, strict=True):
            start = 0.0
            for column, colour in zip(parts, style.PARTS, strict=True):
                width = cycles.get(call, code, core, column)
                look = {"color": colour, "edgecolor": "white", "linewidth": 0.4}
                ax.barh(at, width, left=start, height=0.68, **look)
                start += width
            write(ax, f"{start:.2f}", start, at)
        ax.set_xlim(0, 5.4)
        ax.xaxis.set_major_locator(FixedLocator(range(5)))
    keys = [plt.Rectangle((0, 0), 1, 1, color=c) for c in style.PARTS]
    for key, name in zip(keys, parts.values(), strict=True):
        key.set_label(name)
    legend_above(fig, keys)
    axis_below(fig, "estimated cycles per byte of data")
    return fig


def chunk_sizes() -> Figure:
    """Encoding 7+3 from messages of 128 bytes to chunks of 1 MiB, against ISA-L."""
    names = {128: "128", 512: "512", 4 * KIB: "4 Ki", 64 * KIB: "64 Ki", MIB: "1 Mi"}
    lines = {
        "scalar": ("scalar code", style.SCALAR, 5),
        "isa-l": ("ISA-L, RVV assembly", style.OTHER, 5),
        "present": ("this work", style.ENGINE, -6),
    }
    cycles = results.Cycles()
    fig, axes = plt.subplots(1, len(CORES), figsize=(style.TEXT_WIDTH, 2.1), sharey=True)
    fig.subplots_adjust(left=0.055, right=0.99, top=0.885, bottom=0.2, wspace=0.09)
    for ax, core, title in zip(axes, CORES, core_titles(), strict=True):
        for code, (name, colour, dy) in lines.items():
            costs = [cycles.get(Call("encode", 7, 3, 8, n), code, core) for n in names]
            look = {"marker": "o", "markersize": 4.2, "markeredgecolor": "white"}
            ax.plot(list(names), costs, color=colour, markeredgewidth=0.7, clip_on=False, **look)
            if ax is axes[0]:
                va = "bottom" if dy > 0 else "top"
                write(ax, name, 8 * KIB, costs[2], dx=0, dy=dy, ha="center", va=va, fontsize=7.2)
        ax.set_title(title, pad=4)
        ax.set_xscale("log", base=2)
        ax.set_yscale("log")
        ax.set_xlim(80, 2.4 * MIB)
        ax.set_ylim(0.5, 30)
        ax.xaxis.set_major_locator(FixedLocator(list(names)))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: names[int(v)]))
        ax.yaxis.set_major_locator(FixedLocator((0.5, 1, 2, 5, 10, 20)))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_minor_locator(NullLocator())
        ax.grid(False, axis="x")
    axes[0].set_ylabel("cycles per byte of data")
    axis_below(fig, "bytes per chunk")
    return fig


def small_regions() -> Figure:
    """The gain by the size of the regions, for four kinds of calls."""
    names = {16: "16", 128: "128", 1 * KIB: "1 Ki", 8 * KIB: "8 Ki", 64 * KIB: "64 Ki", MIB: "1 Mi"}
    cycles = results.Cycles()
    lines = {
        "encode 7+3": (style.ENGINE, "-", [c for c in cycles.of("encode") if c[1:4] == (7, 3, 8)]),
        "multiply one region": (style.COST, "-", [c for c in cycles.of("multiply") if c.w == 8]),
        "restore one chunk of 7+3": (
            style.OLDER,
            "-",
            [c for c in cycles.of("decode") if c[1:4] == (7, 3, 8) and c.devices == "0"],
        ),
        "XOR one region": (style.INK2, "--", cycles.of("xor")),
    }
    fig, axes = plt.subplots(1, len(CORES), figsize=(style.TEXT_WIDTH, 2.1), sharey=True)
    fig.subplots_adjust(left=0.05, right=0.99, top=0.79, bottom=0.2, wspace=0.09)
    for ax, core, title in zip(axes, CORES, core_titles(), strict=True):
        for colour, dashes, calls in lines.values():
            calls = sorted(calls, key=lambda c: c.bytes)
            ratios = [cycles.ratio(c, core) for c in calls]
            look = {"marker": "o", "markersize": 4.2, "markeredgecolor": "white", "ls": dashes}
            ax.plot([c.bytes for c in calls], ratios, color=colour, markeredgewidth=0.7, **look)
        ax.set_title(title, pad=4)
        ax.axhline(1, color=style.INK2, linewidth=0.8, zorder=1.5)
        for axis, ticks in ((ax.xaxis, list(names)), (ax.yaxis, (0.5, 1, 2, 4, 8, 16))):
            getattr(ax, f"set_{axis.axis_name}scale")("log", base=2)
            axis.set_major_locator(FixedLocator(ticks))
            axis.set_minor_locator(NullLocator())
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: names[int(v)]))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}×"))
        ax.set_xlim(9, 1.9 * MIB)
        ax.set_ylim(0.45, 18)
        ax.grid(False, axis="x")
    keys = [
        Line2D([], [], color=c, ls=d, marker="o", ms=4.2, label=name)
        for name, (c, d, _) in lines.items()
    ]
    legend_above(fig, keys)
    axis_below(fig, "bytes per region")
    return fig


def memory_traffic() -> Figure:
    """Bytes from and to main memory for an encoder with chunks that do not fit into the caches."""
    call = Call("encode", 7, 3, 8, MIB)
    ways = {"scalar code": ("scalar", style.SCALAR), "this work": ("present", style.ENGINE)}
    cycles = results.Cycles()
    fig, ax = plt.subplots(figsize=(HALF_WIDTH, 1.75))
    fig.subplots_adjust(left=0.15, right=0.96, top=0.88, bottom=0.21)
    for row, core in enumerate(CORES):
        for shift, (code, colour) in zip((-0.2, 0.2), ways.values(), strict=True):
            traffic = cycles.get(call, code, core, "dram_bytes")
            ax.barh(row + shift, traffic, height=0.34, color=colour)
            write(ax, f"{traffic:.1f}", traffic, row + shift)
    ax.set_yticks(range(len(CORES)), CORES.values(), color=style.INK)
    ax.set_ylim(len(CORES) - 0.45, -0.55)
    ax.set_xlim(0, 10)
    ax.set_xlabel("bytes per byte of data")
    ax.grid(False, axis="y")
    ax.spines["left"].set_visible(False)
    keys = [plt.Rectangle((0, 0), 1, 1, color=c, label=name) for name, (_, c) in ways.items()]
    legend_above(fig, keys, bbox_to_anchor=(0.55, 1.03))
    return fig


def overlap() -> Figure:
    """The ratios of typical_calls under the two extreme assumptions about the units of a core."""
    groups = results.TYPICAL_CALLS
    cycles = results.Cycles()
    fig, axes, y = rows_and_cores(groups, above=0.47)
    dots = {
        "cycles": ("one instruction after the other", {"color": style.ENGINE}),
        "cycles_overlapped": (
            "units overlap perfectly",
            {"color": "white", "markeredgecolor": style.ENGINE, "markeredgewidth": 1.2},
        ),
    }
    for ax, core in zip(axes, CORES, strict=True):
        ratio_axis(ax, (0.8, 28), (1, 2, 4, 8, 16))
        for at, call in zip(y, results.in_order(groups), strict=True):
            ends = [cycles.ratio(call, core, column=c) for c in dots]
            ax.plot(ends, (at, at), color=style.AXIS, linewidth=1.4, zorder=2)
            for end, (_, look) in zip(ends, dots.values(), strict=True):
                ax.plot(end, at, "o", markersize=4.8, zorder=3, **look)
    keys = [Line2D([], [], marker="o", ls="", ms=4.8, label=t, **look) for t, look in dots.values()]
    legend_above(fig, keys)
    axis_below(fig, AXIS_LABEL)
    return fig


def native_x86() -> Figure:
    """What the SSSE3 kernels of gf-complete gain in time and in numbers of instructions."""
    fig, ax = plt.subplots(figsize=(HALF_WIDTH, 2.0))
    fig.subplots_adjust(left=0.36, right=0.97, top=0.88, bottom=0.185)
    look = {"markersize": 4.8, "marker": "o", "linestyle": ""}
    time = {**look, "color": style.ENGINE, "label": "time"}
    count = {**look, "color": "white", "markeredgecolor": style.INK2, "label": "instructions"}
    for at, name in enumerate(results.NATIVE):
        gain = results.native(name)
        ax.plot((gain.lowest, gain.highest), (at, at), color=style.OLDER, linewidth=3, zorder=2)
        ax.plot(gain.instructions, at, zorder=3, **count)
        ax.plot(gain.time, at, zorder=4, **time)
    ax.set_yticks(range(len(results.NATIVE)), results.NATIVE, color=style.INK)
    ax.set_ylim(len(results.NATIVE) - 0.5, -0.5)
    ratio_axis(ax, (0.85, 20), (1, 2, 4, 8, 16))
    ax.set_xlabel("scalar build / build with SSSE3")
    ax.grid(False, axis="y")
    ax.spines["left"].set_visible(False)
    legend_above(fig, [Line2D([], [], **time), Line2D([], [], **count)], bbox_to_anchor=(0.7, 1.02))
    return fig


def register_lengths() -> Figure:
    """Instructions of a 7+3 encoder against the length of a vector register."""
    lengths = (128, 256, 512)
    lines = {
        "ISA-L, RVV assembly": (style.OTHER, results.isal_instructions),
        "this work": (style.ENGINE, partial(results.encoder_instructions, "rv-rvv-gcc")),
    }
    fig, ax = plt.subplots(figsize=(HALF_WIDTH, 2.1))
    fig.subplots_adjust(left=0.13, right=0.985, top=0.97, bottom=0.175)
    for name, (colour, count) in lines.items():
        counts = [count(vlen) for vlen in lengths]
        look = {"marker": "o", "markersize": 5, "markeredgecolor": "white"}
        ax.plot(lengths, counts, color=colour, **look)
        write(ax, name, 181, counts[0] / 2**0.5, dx=4, dy=2, va="bottom", fontsize=7.2)
    for name, build in {"x86-64, SSSE3": "x86-sse", "AArch64, NEON": "a64-neon"}.items():
        value = results.encoder_instructions(build)
        ax.plot(128, value, "D", color=style.INK2, markersize=4.6, markeredgecolor="white")
        write(ax, name, 128, value, dx=-6, ha="right", fontsize=7.2)
    for axis, ticks in ((ax.xaxis, lengths), (ax.yaxis, (0.25, 0.5, 1, 2))):
        getattr(ax, f"set_{axis.axis_name}scale")("log", base=2)
        axis.set_major_locator(FixedLocator(ticks))
        axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        axis.set_minor_locator(NullLocator())
    ax.set_xlim(52, 620)
    ax.set_ylim(0.22, 2.8)
    ax.grid(False, axis="x")
    ax.set_xlabel("bits per vector register")
    ax.set_ylabel("instructions per byte of data")
    return fig


def both_libraries() -> Figure:
    """What a new gf-complete gives alone, and what the new jerasure adds to it."""
    groups = results.BOTH_LIBRARIES
    cycles = results.Cycles()
    fig, axes, y = rows_and_cores(groups, left=0.31, above=0.47)
    dots = {
        "1.1": ("gf-complete alone: region by region", {"color": style.OLDER}),
        "present": ("both libraries: one pass", {"color": style.ENGINE}),
    }
    for ax, core in zip(axes, CORES, strict=True):
        ratio_axis(ax, (0.55, 30), (1, 2, 4, 8, 16))
        for at, call in zip(y, results.in_order(groups), strict=True):
            ends = [cycles.ratio(call, core, fast=code) for code in dots]
            ax.plot(ends, (at, at), color=style.AXIS, linewidth=1.4, zorder=2)
            for end, (_, look) in zip(ends, dots.values(), strict=True):
                ax.plot(end, at, "o", markersize=5, zorder=3, **look)
            write(ax, f"{ends[1]:.1f}", ends[1], at, dx=5)
    keys = [Line2D([], [], marker="o", ls="", ms=5, label=t, **look) for t, look in dots.values()]
    legend_above(fig, keys)
    axis_below(fig, AXIS_LABEL)
    return fig


def two_measures() -> Figure:
    """Swift's encoder in version 2.0 relative to version 1.1: instructions and cycles."""
    call = results.TYPICAL_CALLS["Swift, 10+4 with 16-bit words, 1 MiB"]["encode a segment"]
    cycles = results.Cycles()
    measures = {
        "instructions": ("instructions", {"color": "white", "markeredgecolor": style.INK2}),
        "cycles": ("cycles", {"color": style.ENGINE}),
    }
    fig, ax = plt.subplots(figsize=(HALF_WIDTH, 1.6))
    fig.subplots_adjust(left=0.27, right=0.97, top=0.87, bottom=0.235)
    for row, core in enumerate(CORES):
        for column, look in measures.values():
            ratio = cycles.ratio(call, core, "present", "1.1", column)
            ax.plot(ratio, row, "o", markersize=5, zorder=3, **look)
            side = {"dx": 6} if ratio > 1 else {"dx": -6, "ha": "right"}
            write(ax, f"{ratio:.2f}", ratio, row, **side)
    ax.axvline(1, color=style.INK2, linewidth=0.8, zorder=1.5)
    ax.set_yticks(range(len(CORES)), core_titles(), color=style.INK)
    ax.set_ylim(len(CORES) - 0.5, -0.5)
    ax.set_xlim(0.62, 1.28)
    ax.set_xlabel("version 2.0 / version 1.1")
    ax.grid(False, axis="y")
    ax.spines["left"].set_visible(False)
    keys = [Line2D([], [], marker="o", ls="", ms=5, label=n, **k) for n, (_, k) in measures.items()]
    legend_above(fig, keys, bbox_to_anchor=(0.62, 1.03))
    return fig


FIGURE_MAKERS: dict[str, Callable[[], Figure]] = {
    f.__name__: f
    for f in (
        typical_calls,
        instruction_costs,
        ubuntu,
        encoding,
        decoding,
        where_cycles_go,
        memory_traffic,
        chunk_sizes,
        overlap,
        native_x86,
        register_lengths,
        small_regions,
        both_libraries,
        two_measures,
    )
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("figure", nargs="*", help="names of figures (default: all)")
    parser.add_argument("--directory", type=Path, default=FIGURES, help="where the files go")
    args = parser.parse_args()
    unknown = set(args.figure) - set(FIGURE_MAKERS)
    if unknown:
        parser.error(
            f"no figure {', '.join(sorted(unknown))}; there are: {', '.join(FIGURE_MAKERS)}"
        )
    args.directory.mkdir(parents=True, exist_ok=True)
    for name in args.figure or FIGURE_MAKERS:
        figure = FIGURE_MAKERS[name]()
        # without a date, so that the same results give the same file
        figure.savefig(args.directory / f"{name}.pdf", metadata={"CreationDate": None})
        plt.close(figure)
        print(f"figures/{name}.pdf")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except results.MissingResult as e:
        sys.exit(f"make_figures.py: {e}")

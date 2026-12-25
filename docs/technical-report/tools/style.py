# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""The look of the plots: fonts, colours, sizes, and the form with one panel for each core.

The colours are those of style.tex.  They are a validated palette: neighbouring categories stay apart
for readers with colour-blindness, and blue tones go from light to dark with the vector length.
"""

import os
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from matplotlib import font_manager

INTER = Path("/usr/share/fonts/opentype/inter")
FONT_CACHE = Path(__file__).resolve().parent / ".fontcache"

INK, INK2, MUTED = "#0b0b0b", "#52514e", "#898781"  # text: normal, secondary, in the background
GRID, AXIS = "#e1e0d9", "#c3c2b7"
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"  # this work, another library, a third category
SCALAR = "#a8a69e"  # scalar code
VLEN = {128: "#86b6ef", 256: "#3987e5", 512: "#1c5cab", 1024: "#0d366b"}

WIDTH = 6.5  # inches: the width of the text; plots are drawn in the size in which they are printed
HALF = 3.15  # inches: a plot with text beside it
SMALL = 6.6  # points: the smallest text in a plot


def _truetype(source: Path, target: Path) -> None:
    """Inter comes with cubic outlines (CFF), which matplotlib embeds in a form that some readers of
    PDF files complain about.  This converts a font to TrueType outlines, under a name of its own."""
    font = TTFont(source)
    glyphs = font.getGlyphSet()
    table = newTable("glyf")
    table.glyphOrder = font.getGlyphOrder()
    table.glyphs = {}
    for name in font.getGlyphOrder():
        pen = TTGlyphPen(glyphs)
        glyphs[name].draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=True))
        table[name] = pen.glyph()
    font["glyf"] = table
    font["loca"] = newTable("loca")
    maxp = font["maxp"]
    maxp.tableVersion = 0x00010000
    for field in (
        "maxTwilightPoints",
        "maxStorage",
        "maxFunctionDefs",
        "maxInstructionDefs",
        "maxStackElements",
        "maxSizeOfInstructions",
        "maxComponentElements",
    ):
        setattr(maxp, field, 0)
    maxp.maxZones = 1
    font["head"].glyphDataFormat = 0
    font["head"].indexToLocFormat = 0
    for obsolete in ("CFF ", "VORG"):
        if obsolete in font:
            del font[obsolete]
    font.sfntVersion = "\x00\x01\x00\x00"
    for record in font["name"].names:
        if record.nameID in (1, 4, 16):
            record.string = record.toUnicode().replace("Inter", "Inter TT", 1)
    font.save(target)


def _register_inter() -> None:
    FONT_CACHE.mkdir(exist_ok=True)
    for weight in ("Regular", "Medium", "SemiBold"):
        source, target = INTER / f"Inter-{weight}.otf", FONT_CACHE / f"Inter-{weight}.ttf"
        if not source.exists():
            raise SystemExit(f"{source} is missing: install the font Inter (package fonts-inter)")
        if not target.exists():
            _truetype(source, target)
        font_manager.fontManager.addfont(target)


_register_inter()
plt.rcParams.update(
    {
        "font.family": "Inter TT",
        "font.size": 7.5,
        "axes.titlesize": 8,
        "axes.titleweight": "semibold",
        "axes.titlelocation": "left",
        "axes.labelsize": 7.5,
        "axes.labelcolor": INK2,
        "axes.edgecolor": AXIS,
        "axes.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "grid.linewidth": 0.5,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7.3,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "xtick.minor.size": 0,
        "ytick.minor.size": 0,
        "legend.fontsize": 7.3,
        "legend.frameon": False,
        "legend.handlelength": 1.2,
        "legend.handleheight": 0.8,
        "legend.borderaxespad": 0.2,
        "lines.linewidth": 1.6,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "patch.linewidth": 0,
        "pdf.fonttype": 42,
        "figure.dpi": 150,
    }
)


def save(fig, path: Path) -> None:
    """Write a PDF file in the size of the figure, and a PNG file for a quick look if the environment
    variable PREVIEW names a directory."""
    path.parent.mkdir(exist_ok=True)
    fig.savefig(path, metadata={"CreationDate": None})
    if preview := os.environ.get("PREVIEW"):
        Path(preview).mkdir(parents=True, exist_ok=True)
        fig.savefig(Path(preview, path.stem + ".png"), dpi=170)
    plt.close(fig)

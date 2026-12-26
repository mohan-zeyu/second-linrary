# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the pocketfft-rvv and gf-complete-rvv authors
"""The look of the plots: fonts, colours and sizes, the same as in style.tex.

The reports of pocketfft-rvv and gf-complete-rvv use the same look, so that both read as one series.
"""

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from matplotlib import font_manager

matplotlib.use("Agg")

# ---- colours: a palette whose neighbours differ for colour-blind readers, too ----

SCALAR = "#a8a69e"  # upstream's scalar code: grey everywhere
ENGINE = "#2a78d6"  # this work: blue everywhere
OLDER = "#86b6ef"  # an earlier version of it
COST = "#104281"  # properties of a processor: dark blue
SLOWER = "#eb6834"  # what is slower than the scalar code
OTHER = "#1baf7a"  # somebody else's vector code

INK = "#0b0b0b"
INK2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"

# parts of a sum, in the order in which they are stacked
PARTS = ("#1c5cab", "#86b6ef", "#1baf7a", "#6f6d67", "#c3c2b7")

TEXT_WIDTH = 16.5 / 2.54  # inches, as in style.tex: figures are printed at their own size

# ---- fonts ----

CACHE = Path(__file__).with_name(".fontcache")
WEIGHTS = ("Regular", "Medium", "SemiBold")
FAMILY = "Inter TT"


def to_truetype(source: Path, target: Path) -> None:
    """Convert an OpenType font with cubic outlines to a TrueType font with the family name FAMILY.

    matplotlib embeds the former in a way that PDF readers warn about.
    """
    font = TTFont(source, recalcTimestamp=False)  # the same file each time
    glyphs = font.getGlyphSet()
    table = newTable("glyf")
    table.glyphOrder = font.getGlyphOrder()
    table.glyphs = {}
    for name in table.glyphOrder:
        pen = TTGlyphPen(glyphs)
        glyphs[name].draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=True))
        table[name] = pen.glyph()
    font["glyf"] = table
    font["loca"] = newTable("loca")
    limits = font["maxp"]
    limits.tableVersion = 0x00010000
    for field in (
        "maxTwilightPoints",
        "maxStorage",
        "maxFunctionDefs",
        "maxInstructionDefs",
        "maxStackElements",
        "maxSizeOfInstructions",
        "maxComponentElements",
    ):
        setattr(limits, field, 0)
    limits.maxZones = 1
    font["head"].glyphDataFormat = 0
    font["head"].indexToLocFormat = 0
    for name in ("CFF ", "VORG"):
        if name in font:
            del font[name]
    font.sfntVersion = "\x00\x01\x00\x00"
    # another name, so that matplotlib does not take the system's font instead
    for record in font["name"].names:
        if record.nameID in (1, 4, 16):
            record.string = record.toUnicode().replace("Inter", FAMILY, 1)
    font.save(target)


def register_fonts() -> None:
    """Make Inter known to matplotlib under the name FAMILY."""
    installed = {Path(f).name: Path(f) for f in font_manager.findSystemFonts(fontext="otf")}
    CACHE.mkdir(exist_ok=True)
    for weight in WEIGHTS:
        name = f"Inter-{weight}"
        target = CACHE / f"{name}.ttf"
        if not target.exists():
            if f"{name}.otf" not in installed:
                raise SystemExit(f"the font {name}.otf is not installed (Ubuntu: fonts-inter)")
            to_truetype(installed[f"{name}.otf"], target)
        font_manager.fontManager.addfont(target)


register_fonts()

# ---- defaults of matplotlib ----

plt.rcParams.update(
    {
        "font.family": FAMILY,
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
        "ytick.labelsize": 7,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "xtick.minor.size": 0,
        "ytick.minor.size": 0,
        "legend.fontsize": 7,
        "legend.frameon": False,
        "legend.handlelength": 1.2,
        "legend.handleheight": 0.8,
        "legend.borderaxespad": 0.2,
        "lines.linewidth": 1.6,
        "lines.solid_capstyle": "round",
        "patch.linewidth": 0,
        "pdf.fonttype": 42,
        "svg.fonttype": "none",
    }
)

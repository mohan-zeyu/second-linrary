"""Matplotlib house style for the report (print, light surface).

Palette: the validated reference palette of the dataviz method (categorical slots in fixed order,
one-hue blue ordinal ramp for VLEN, neutral grey for the scalar 'before' state).
"""
import glob

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

def _inter_ttf():
    """Inter ships as CFF OpenType; matplotlib embeds that as CID Type 0C, which some PDF readers flag. Convert the
    needed weights once to TrueType outlines (fontTools cu2qu) in a cache directory and register those."""
    import os
    from fontTools.ttLib import TTFont, newTable
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    cache = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".fontcache")
    os.makedirs(cache, exist_ok=True)
    out = []
    for w in ("Regular", "Medium", "SemiBold", "Bold", "Italic"):
        src = f"/usr/share/fonts/opentype/inter/Inter-{w}.otf"
        dst = os.path.join(cache, f"Inter-{w}.ttf")
        if not os.path.exists(src):
            continue
        if not os.path.exists(dst):
            font = TTFont(src)
            gs = font.getGlyphSet()
            glyf = newTable("glyf"); glyf.glyphOrder = font.getGlyphOrder(); glyf.glyphs = {}
            for name in font.getGlyphOrder():
                pen = TTGlyphPen(gs)
                gs[name].draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=True))
                glyf[name] = pen.glyph()
            font["glyf"] = glyf
            font["loca"] = newTable("loca")
            font["maxp"].tableVersion = 0x00010000
            for k in ("maxZones", "maxTwilightPoints", "maxStorage", "maxFunctionDefs", "maxInstructionDefs",
                      "maxStackElements", "maxSizeOfInstructions", "maxComponentElements"):
                setattr(font["maxp"], k, 0)
            font["maxp"].maxZones = 1
            font["head"].glyphDataFormat = 0
            font["head"].indexToLocFormat = 0
            del font["CFF "]
            if "VORG" in font:
                del font["VORG"]
            font.sfntVersion = "\x00\x01\x00\x00"
            for rec in font["name"].names:   # distinct family name, so the system OTF is never picked instead
                if rec.nameID in (1, 4, 16):
                    rec.string = rec.toUnicode().replace("Inter", "Inter TT", 1)
            font.save(dst)
        out.append(dst)
    return out


try:
    for f in _inter_ttf():
        font_manager.fontManager.addfont(f)
except Exception as e:  # fall back to the OpenType files
    print("Inter TTF conversion failed:", e)
    for f in glob.glob("/usr/share/fonts/opentype/inter/Inter-*.otf"):
        font_manager.fontManager.addfont(f)

# ---- colour roles
SURFACE = "#ffffff"
INK = "#0b0b0b"
INK2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
CAT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED = CAT
VLEN_C = {128: "#86b6ef", 256: "#3987e5", 512: "#1c5cab", 1024: "#0d366b"}
SCALAR_C = "#a8a69e"          # 'today' / before state (de-emphasis)
SCALAR_DARK = "#6f6d67"
GOOD = "#0ca30c"
CRIT = "#d03b3b"
BLUE_T = "#e3eefb"            # tints for table-like grids
GREY_T = "#f0efec"

W_FULL = 6.4                  # inches: text width of the report
W_HALF = 3.1

plt.rcParams.update({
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
    "grid.linestyle": "-",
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
    "lines.solid_joinstyle": "round",
    "patch.linewidth": 0,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
    "pdf.fonttype": 42,
    "figure.dpi": 150,
})


def ygrid(ax):
    ax.grid(False, axis="x")
    ax.grid(True, axis="y")


def xgrid(ax):
    ax.grid(False, axis="y")
    ax.grid(True, axis="x")


def times(v):
    return f"{v:.1f}×" if v < 100 else f"{v:.0f}×"


def num(v):
    if v >= 100:
        return f"{v:.0f}"
    if v >= 10:
        return f"{v:.1f}"
    if v >= 1:
        return f"{v:.2f}"
    return f"{v:.3f}"

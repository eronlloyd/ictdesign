"""Reference sheet: horizontal pathways, how many horizontal cables fit in each EMT trade size
and how far apart open supports go, from ``pathways.conduit`` (NEC Chapter 9 fill),
``cabling.cables`` (typical cable diameters) and ``pathways.components``
(``data/pathway_components.toml``).

Each count is the most cables of one kind that ``pathways.conduit.calculate`` passes in that
size: no count is typed by hand.
"""

from ..cabling.cables import CABLE_TYPES, CableLine
from ..draw import Drawing
from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..pathways.components import products
from ..pathways.conduit import CONDUIT_TYPES, calculate, fill_limit
from ..pathways.jhooks import hook_count, hook_ratings, size_text, sizes_in
from ..pathways.sizes import TRADE_SIZES
from ..precision import fmt
from ..units import in_to_mm
from .data import DataTable, Field, Value
from .data import Row as DataRow
from .layout import ReferenceSheet

CONDUIT = "emt"
SIZES = (16, 21, 27, 35, 41, 53, 63)  # metric designators, 1/2 in to 2-1/2 in
CABLES = ("cat5e", "cat6", "cat6a", "cat6a-s", "rg6")
_CHARTED = ("cat5e", "cat6", "cat6a")
COLORS = {"cat5e": "#7f7f7f", "cat6": "#257de0", "cat6a": "#d2691e"}
FONT_MM = 3.6
GAP_MM = 14.0
CHART_W_MM, CHART_H_MM = 190.0, 140.0
_HOOK_CABLES = ("cat5e", "cat6", "cat6a")
_MAKERS = {"nvent": "nVent", "panduit": "Panduit", "eaton": "Eaton"}
_SEARCH = 1000  # more cables than any charted size holds


def most(cable: str, size: int) -> int:
    """The most ``cable`` cables an EMT of metric designator ``size`` holds within its fill
    limit.

    >>> most("cat6a", 27), most("cat6", 27)
    (4, 8)
    """
    best = 0
    for n in range(1, _SEARCH):
        if calculate(CONDUIT, size, [CableLine.of(cable, n)]).passes:
            best = n
        elif n > 3:  # past the one- and two-cable limits, fill only grows
            break
    return best


def trade(size: int) -> str:
    """A metric designator's trade size, in inches."""
    return f"{TRADE_SIZES[size].trade} in"


def count_rows() -> list[tuple[str, ...]]:
    """Each cable: its typical diameter and how many fit in each size.

    >>> count_rows()[2][:4]
    ('Cat 6A UTP', '7.6 mm', '1', '3')
    """
    return [(CABLE_TYPES[c].label, f"{CABLE_TYPES[c].od_mm:.1f} mm",
             *(str(most(c, s)) for s in SIZES)) for c in CABLES]  # fmt: skip


def support_rows() -> list[tuple[str, ...]]:
    """The J-hooks the library has: size, spacing, the lowest count of each cable among their
    makers, the lowest load rating, and those makers.

    >>> support_rows()[3]
    ('2 in J-hook', '1.22 m (4 ft)', '55', '46', '25', '13.6 kg', 'nVent, Panduit, Eaton')
    """
    out: list[tuple[str, ...]] = []
    for p in products().values():
        if p.slug.startswith("jhook-") and p.spacing_m:
            size = min(sizes_in(), key=lambda s: abs(in_to_mm(s) - p.width_mm))
            rated = hook_ratings(size)
            out.append((f"{size_text(size)} J-hook",
                        f"{p.spacing_m:.2f} m ({p.spacing_m / 0.3048:.0f} ft)",
                        *(str(hook_count(size, c)) for c in _HOOK_CABLES),
                        fmt(min(h.load_kg for h in rated), "kg"),
                        ", ".join(_MAKERS[h.maker] for h in rated)))  # fmt: skip
    return out


def _count_chart() -> BarChart:
    """Cables per EMT trade size for the charted categories."""
    return BarChart(
        tuple(trade(s) for s in SIZES),
        tuple(Series(CABLE_TYPES[c].label, tuple(most(c, s) for s in SIZES), color=COLORS[c])
              for c in _CHARTED),
        value_axis=Axis("Cables that fit (NEC Chapter 9 fill)"),
        category_title="EMT trade size",
        title="Horizontal cables per EMT conduit", value_labels=True, bar_mm=5.0, legend=True,
        width_mm=CHART_W_MM, height_mm=CHART_H_MM, font_mm=FONT_MM,
    )  # fmt: skip


def _pathways_drawing() -> Drawing:
    """The chart on the left, the counts and supports tables on the right."""
    sz = FONT_MM
    chart = _count_chart()
    cx, cy, cw, ch = chart.drawing().view
    counts = Table(f"Cables per {CONDUIT_TYPES[CONDUIT].label} trade size (in)",
                   [Column("Cable", 36), Column("OD", 18, "end"),
                    *(Column(TRADE_SIZES[s].trade, 15, "end") for s in SIZES)],
                   count_rows(), size=sz)  # fmt: skip
    supports = Table("Open supports (J-hooks)",
                     [Column("Support", 32), Column("Spaced", 28),
                      *(Column(CABLE_TYPES[c].label.removesuffix(" UTP"), 17, "end")
                        for c in _HOOK_CABLES),
                      Column("Rated", 18, "end"), Column("Lowest of", counts.width - 129)],
                     support_rows(), size=sz)  # fmt: skip
    x_r = cw + GAP_MM
    right_h = counts.height() + GAP_MM * 0.8 + supports.height()
    d = Drawing(view=(0, 0, x_r + counts.width, max(ch, right_h)), units="mm", stroke=0.25,
                font=sz, layers=chart.layers(), title="Horizontal pathways")  # fmt: skip
    d.add(chart.group(-cx, -cy))
    d.add(*counts.draw(x_r, 0))
    d.add(*supports.draw(x_r, counts.height() + GAP_MM * 0.8))
    return d


def counts_table() -> DataTable:
    """The counts, as data.

    >>> counts_table().rows[2]["emt_27"]
    4
    """
    rows: list[DataRow] = []
    for c in CABLES:
        row: dict[str, Value] = {
            "id": c, "cable": CABLE_TYPES[c].label, "od_mm": round(CABLE_TYPES[c].od_mm, 2),
            "source": f"NEC Chapter 9 Tables 1 and 4 ({CONDUIT_TYPES[CONDUIT].reference}); "
                      "typical cable diameter (cabling.cables)"}  # fmt: skip
        for s in SIZES:
            row[f"emt_{s}"] = most(c, s)
        rows.append(row)
    return DataTable("counts", "Cables per EMT size", "cable",
                     (Field("cable", "Cable"), Field("od_mm", "Outside diameter", "mm"),
                      *(Field(f"emt_{s}", f"EMT {trade(s)} (metric {s})") for s in SIZES)),
                     tuple(rows))  # fmt: skip


def horizontal_pathways() -> ReferenceSheet:
    """How many horizontal cables fit in each EMT size, and J-hook spacing.

    >>> s = horizontal_pathways()
    >>> s.title
    'Horizontal pathways: how many cables fit in a conduit'
    """
    one = trade(21)
    alt = (
        f"A bar chart and a table of the most cables each {CONDUIT_TYPES[CONDUIT].label} trade "
        "size holds within the NEC Chapter 9 fill limits: "
        + "; ".join(f"{r[0]} ({r[1]}): " + ", ".join(f"{trade(s)} {n}"
                                                     for s, n in zip(SIZES, r[2:], strict=True))
                    for r in count_rows())
        + ". Open supports: " + "; ".join(f"{a} every {b}, {n} Cat 6 cables or {load}"
                                         for a, b, _, n, _, load, _ in support_rows()) + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="horizontal-pathways",
        revision=5,  # r5: every J-hook size, with its count and load
        title="Horizontal pathways: how many cables fit in a conduit",
        lede=(
            f"A conduit takes {fill_limit(1):.0%} of its area for one cable, {fill_limit(2):.0%} "
            f"for two and {fill_limit(3):.0%} for three or more, so a {one} EMT drop holds "
            f"{most('cat6', 21)} Cat 6 but only {most('cat6a', 21)} Cat 6A: size drops for the "
            "cable you will install."
        ),
        body=_pathways_drawing(),
        alt=alt,
        notes=(
            "Counts use typical diameters: take the maker's for a design, and a bend or a long "
            "pull may need a larger size (pathways.pull). A two-cable count can be lower than "
            "a three-cable one, since two cables may fill only 31%. ANSI/TIA-569 also limits "
            "bends between pull points and open-support spacing (at most 1.5 m).",
        ),
        sources=(
            "NEC Chapter 9, Tables 1 and 4 (NEC Art. 358 for EMT)",
            "Typical cable diameters (cabling.cables)",
            "J-hook counts and loads by maker, the lowest of each (data/jhooks.toml): nVent F1185B "
            "(2018), Panduit WACB23 (2015) and FAQ (2008), Eaton B-Line catalog",
            "J-hook spacing: ANSI/TIA-569-E, as the makers cite it",
        ),  # fmt: skip
        verify=(
            "NEC Chapter 9, the edition the AHJ has adopted",
            "ANSI/TIA-569 pathway rules (#571)",
            "J-hook figures, against the product bought (#1092)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(counts_table(),),
        category="Pathways and spaces",
    )

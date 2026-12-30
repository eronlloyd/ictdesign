"""Reference sheet: copper certification parameters, from ``copper.transmission`` (each
category's channel limits across frequency, ``data/copper_links.toml``) and ``copper.testing``
(tester accuracy levels, grading and a worked report). The limits are charted on log
frequency axes (``draw.chart``), the way a field tester plots them.
"""

from typing import TYPE_CHECKING

from ..copper.testing import Reading, accuracy_level, certify
from ..copper.transmission import limits
from ..draw.chart import Axis, LineChart, Series
from ..draw.sheets import Column, Table
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.4
CATEGORIES = ("Cat 5e", "Cat 6", "Cat 6A")
COLORS = ("#7f7f7f", "#257de0", "#d2691e")
MHZ = (1.0, 2.0, 4.0, 8.0, 10.0, 16.0, 20.0, 25.0, 31.25, 62.5, 100.0, 200.0, 250.0, 300.0,
       400.0, 500.0)  # fmt: skip
CHARTS = (("il_db", "Insertion loss (dB), at most"), ("next_db", "NEXT (dB), at least"),
          ("return_loss_db", "Return loss (dB), at least"))  # fmt: skip
PARAMETERS = (
    ("Wire map", "Each pin reaches its pin at the far end; no opens, shorts, crossed or "
     "reversed pairs", "pass or fail"),
    ("Length", "The longest pair, from its delay and the cable's NVP", "at most 100 m"),
    ("Insertion loss", "Signal lost along the pair", "at most the limit"),
    ("NEXT, PSNEXT", "Crosstalk coupled onto other pairs at the near end", "at least the limit"),
    ("ACRF, PSACRF", "Far-end crosstalk, relative to the signal that arrives",
     "at least the limit"),
    ("Return loss", "Signal reflected back by impedance changes (information only where "
     "insertion loss is under 3 dB)", "at least the limit"),
    ("Delay, skew", "Travel time on the slowest pair, and the spread between pairs",
     "at most the limit"),
    ("PSANEXT, PSAACRF", "Alien crosstalk from neighboring links (Category 6A)",
     "at least the limit"),
)  # fmt: skip
_READINGS = (Reading("insertion_loss", 450, 39.1), Reading("next", 330, 31.2),
            Reading("return_loss", 2.0, 19.5, insertion_loss_db=2.1))  # fmt: skip


def series(key: str) -> tuple[Series, ...]:
    """Each category's channel limit for ``key`` at each charted frequency, None past its
    highest.

    >>> s = series("il_db")
    >>> s[2].name, s[2].values[-1], s[0].values[-1]
    ('Cat 6A', 49.3, None)
    """
    out = []
    for cat, color in zip(CATEGORIES, COLORS, strict=True):
        lim = limits(cat)
        out.append(Series(cat, tuple(lim.at(f)[key] if f <= lim.max_mhz else None for f in MHZ),
                          color=color, dash=cat == "Cat 6A"))  # fmt: skip
    return tuple(out)


def _limit_chart(key: str, title: str) -> LineChart:
    """One parameter's limits on log axes."""
    return LineChart(MHZ, series(key), x_axis=Axis("Frequency (MHz)", lo=1, hi=500, log=True,
                                                 ticks=(1, 2, 5, 10, 20, 50, 100, 200, 500)),
                     y_axis=Axis(title, log=key == "il_db"), title=title.split(" (")[0],
                     width_mm=105.0, height_mm=82.0, font_mm=FONT_MM, markers=False,
                     legend=True)  # fmt: skip


def report_lines() -> list[str]:
    """A worked Category 6A certification, as a tester's summary reads.

    >>> report_lines()[0]
    'TR1-A-014: Category 6A channel, PASS*'
    """
    r = certify("TR1-A-014", "Cat 6A", list(_READINGS), wiremap=[1, 2, 3, 4, 5, 6, 7, 8],
                accuracy_db={"next": 1.0}, length_m=63.4, tester_level="IIIe")  # fmt: skip
    return list(r.lines())


def level_rows() -> list[tuple[str, str, str]]:
    """The tester accuracy level each category needs.

    >>> level_rows()[2]
    ('Category 6A', 'IIIe', '500 MHz')
    """
    out = []
    for cat in CATEGORIES:
        lv = accuracy_level(cat)
        out.append((limits(cat).category.name, lv.level, f"{lv.max_mhz:g} MHz"))
    return out


def _cert_drawing() -> "Drawing":
    """The three charts across the top; the parameters, levels and a worked report under."""
    params = Table("What a certification measures",
                   [Column("Parameter", 34), Column("What it is", 104), Column("Passes", 34)],
                   list(PARAMETERS), size=FONT_MM)  # fmt: skip
    levels = Table("Tester accuracy (ANSI/TIA-1152-A)",
                   [Column("Category", 30), Column("Level", 16), Column("To", 20, "end")],
                   level_rows(), size=FONT_MM)  # fmt: skip
    lines = report_lines()
    report = column([paragraph(lines[0], 120.0, FONT_MM * 0.9,
                               heading="A worked report (Category 6A channel)"),
                     *(paragraph(ln.strip(), 120.0, FONT_MM * 0.9) for ln in lines[1:])],
                    FONT_MM * 0.2)  # fmt: skip
    how = paragraph(
        "A result within the tester's accuracy of a limit is marginal: PASS* inside it, "
        "FAIL* outside. A FAIL* fails the link; a PASS* passes it but is worth a look. "
        "Limits tighten with frequency, so the worst margin is usually near the top of the "
        "category's range. Category 6 and 6A share their NEXT and return loss limits up to "
        "250 MHz, so the dashed 6A line runs over the 6 line there.",
        120.0, FONT_MM, heading="How to read it")  # fmt: skip
    charts = [chart(_limit_chart(k, t)) for k, t in CHARTS]
    return compose([charts, [table(params), column([table(levels), report, how], GAP_MM)]],
                   "Copper certification parameters")  # fmt: skip


def _spot_table() -> DataTable:
    """Each category's channel limits at 100 MHz, as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": cat.lower().replace(" ", ""), "category": limits(cat).category.name,
         **{k: limits(cat).at(100.0)[k] for k, _ in CHARTS}, "source": limits(cat).source}
        for cat in CATEGORIES)  # fmt: skip
    return DataTable("limits", "Channel limits at 100 MHz", "category",
                     (Field("category", "Category"), Field("il_db", "Insertion loss", "dB"),
                      Field("next_db", "NEXT", "dB"),
                      Field("return_loss_db", "Return loss", "dB")), rows)  # fmt: skip


def copper_certification() -> ReferenceSheet:
    """Copper certification parameters.

    >>> s = copper_certification()
    >>> s.slug, s.category
    ('copper-certification', 'Testing and OTDR')
    """
    alt = ("Three charts on log frequency axes of channel limits for Category 5e, 6 and 6A: "
           "insertion loss, NEXT and return loss. A table of the parameters a certification "
           "measures: " + "; ".join(f"{a}: {b}, {c}" for a, b, c in PARAMETERS)
           + ". Tester levels: " + "; ".join(" ".join(r) for r in level_rows())
           + ". Worked report: " + "; ".join(report_lines()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="copper-certification",
        title="Copper certification parameters: what a field tester measures, and its limits",
        lede=(
            "A certification tester sweeps each pair across the category's frequencies and "
            "compares every reading with the channel's limit: insertion loss must stay under "
            "it, crosstalk and return loss above it, all on log frequency axes."
        ),
        body=_cert_drawing(),
        alt=alt,
        notes=(
            "Channel limits; a permanent link has its own, a little tighter. Readings are the "
            "worst case a tester reports for each parameter.",
        ),
        sources=tuple(
            dict.fromkeys(
                [*(limits(c).source for c in CATEGORIES), accuracy_level("Cat 6A").source]
            )
        ),  # fmt: skip
        verify=("ANSI/TIA-568.2 channel limits and ANSI/TIA-1152-A accuracy levels",),
        formats=("wide", "letter", "a4"),
        data=(_spot_table(),),
        category="Testing and OTDR",
        revision=3,  # r3: IBM Plex and the new logo
    )

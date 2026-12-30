"""Reference sheet: cable tray fill and spans, from ``pathways.tray``: how many cables of each
kind a tray holds at the NEC limit and the TIA initial target, what they weigh against a
NEMA VE 1 load class, and how a class's rating falls when the supports are farther apart than
its span."""

import math
from typing import TYPE_CHECKING

from ..cabling.cables import CABLE_TYPES, CableLine
from ..draw.chart import Axis, LineChart, Series
from ..draw.sheets import Column, Table
from ..pathways import tray
from ..precision import EPS
from ..units import in_to_mm
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
_DEPTH_IN = 4
WIDTHS_IN = (6, 12, 18, 24)
CABLES = ("cat6", "cat6a", "cat6a-s")
CLASSES = ("12A", "12B", "12C")
SPANS_M = (1.5, 2.0, 2.5, 3.0, 3.66, 4.0, 4.5, 5.0, 5.5, 6.0)
NAMES = {"cat6": "Cat 6", "cat6a": "Cat 6A", "cat6a-s": "Cat 6A shielded"}


def _per_cable_pct(cable: str, width_in: float) -> float:
    r = tray.calculate("nec", "ladder", in_to_mm(width_in), in_to_mm(_DEPTH_IN),
                       [CableLine.of(cable, 1)])  # fmt: skip
    return r.fill_pct


def most(cable: str, width_in: float, pct: float) -> int:
    """The most cables of ``cable`` a ladder tray ``width_in`` wide and 4 in deep holds within
    ``pct`` percent fill.

    >>> most("cat6a", 12, 50), most("cat6a", 12, 25)
    (339, 169)
    """
    return math.floor(pct / _per_cable_pct(cable, width_in) + EPS)


def fill_rows() -> list[tuple[str, ...]]:
    """Each cable: the most cables at each width, at the NEC 50 % limit and the TIA 25 %
    initial target.

    >>> fill_rows()[1]
    ('Cat 6A', '169 / 84', '339 / 169', '509 / 254', '679 / 339')
    """
    return [(NAMES[c], *(f"{most(c, w, 50)} / {most(c, w, 25)}" for w in WIDTHS_IN))
            for c in CABLES]  # fmt: skip


def weight_rows() -> list[tuple[str, ...]]:
    """Each cable: what a full 12 in tray of it weighs per meter, against the 12-ft classes.

    >>> weight_rows()[1][:2]
    ('Cat 6A', '20.2 kg/m')
    """
    out: list[tuple[str, ...]] = []
    for c in CABLES:
        kg = most(c, 12, 50) * CABLE_TYPES[c].weight_kg_per_m
        shares = (kg / tray.LOAD_CLASSES[k].load_kg_per_m * 100 for k in CLASSES)
        out.append((NAMES[c], f"{kg:.1f} kg/m", *(f"{p:.0f} %" for p in shares)))
    return out


def rating(cls: str, span_m: float) -> float:
    """The working load of NEMA VE 1 class ``cls`` at ``span_m``: its own at its span or any
    shorter one, reduced by the square of the spans beyond it.

    >>> round(rating("12A", 4.5), 1)
    49.2
    """
    c = tray.LOAD_CLASSES[cls]
    return tray.rating_at_span(c.load_kg_per_m, c.span_m, span_m)


def _span_chart() -> LineChart:
    """Each 12-ft class's working load against the support span."""
    return LineChart(SPANS_M, tuple(Series(f"Class {k}", tuple(round(rating(k, s), 1)
                                                               for s in SPANS_M))
                                    for k in CLASSES),
                     x_axis=Axis("Support span (m)"), y_axis=Axis("Working load (kg/m)", lo=0),
                     width_mm=140.0, height_mm=80.0, font_mm=FONT_MM)  # fmt: skip


def span_table() -> DataTable:
    """The span ratings as data.

    >>> span_table().rows[0]["load_at_6m_kg_per_m"]
    27.7
    """
    rows: tuple[Row, ...] = tuple(
        {"id": k.lower(), "class": k, "span_m": round(tray.LOAD_CLASSES[k].span_m, 2),
         **{f"load_at_{s:g}m_kg_per_m".replace(".", "_"): round(rating(k, s), 1)
            for s in SPANS_M},
         "source": "NEMA BI 50015 (formerly VE 1) load/span classes, data/nema_ve1.toml"}
        for k in CLASSES)  # fmt: skip
    return DataTable("spans", "NEMA VE 1 working load by support span", "class",
                     (Field("class", "Class"), Field("span_m", "Rated span", "m"),
                      *(Field(f"load_at_{s:g}m_kg_per_m".replace(".", "_"), f"At {s:g} m",
                              "kg/m") for s in SPANS_M)), rows)  # fmt: skip


def _tray_drawing() -> "Drawing":
    """The fill and weight tables beside the span chart."""
    fill = Table(f"Cables per {_DEPTH_IN} in deep ladder tray",
                 [Column("50 % / 25 %", 34), *(Column(f"{w} in", 26, "end") for w in WIDTHS_IN)],
                 fill_rows(), size=FONT_MM)  # fmt: skip
    weight = Table("A full 12 in tray against each class",
                   [Column("Cable", 34), Column("Weight", 24, "end"),
                    *(Column(k, 22, "end") for k in CLASSES)], weight_rows(),
                   size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Fill is the cables' cross-section against the tray's: NEC 392.22(A) allows 50 % in "
        "ladder and ventilated tray for control and signal cables, and TIA-569 practice aims "
        "for 25 % at first so cables can be added. A load class such as 12B carries its load "
        "(75 lb/ft, 111.6 kg/m) at its span (12 ft, 3.66 m). Spread the supports farther and "
        "the rating falls with the square of the span: confirm a longer span with the maker.",
        fill.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[column([table(fill), table(weight), how], GAP_MM), chart(_span_chart())]],
                   "Cable tray fill and spans")  # fmt: skip


def tray_fill_and_spans() -> ReferenceSheet:
    """Tray fill by cable and width, and load against span.

    >>> s = tray_fill_and_spans()
    >>> s.slug, s.category
    ('tray-fill-and-spans', 'Pathways and spaces')
    """
    alt = (f"Table of the most cables a {_DEPTH_IN} in deep ladder tray holds at the NEC 50 % "
           "limit and the TIA 25 % target, at "
           + ", ".join(f"{w} in" for w in WIDTHS_IN) + " wide: "
           + "; ".join(f"{r[0]} {', '.join(r[1:])}" for r in fill_rows())
           + ". Table of a full 12 in tray's weight against classes " + ", ".join(CLASSES) + ": "
           + "; ".join(f"{r[0]} {r[1]}, {', '.join(r[2:])}" for r in weight_rows())
           + ". Line chart of each class's working load from 1.5 to 6 m spans, flat to its "
           "3.66 m span and falling with the square of the span beyond.")  # fmt: skip
    return ReferenceSheet(
        slug="tray-fill-and-spans",
        revision=4,  # r2: NEMA BI 50015, the new number of VE 1; r4: IBM Plex and the new logo
        title="Cable tray fill and spans: how many cables, how far between supports",
        lede=(
            "A tray fills by area long before most communications cable gets heavy, but the "
            "supports still set the limit: stretch a 12 ft load class to 15 ft and it carries "
            "only about two thirds of its rating."
        ),
        body=_tray_drawing(),
        alt=alt,
        notes=(
            "Counts are by cross-section only, with the cable diameters in data/cables.toml; "
            "a real tray loses some space to the lay of the cables. Spans shorter than a "
            "class's own take no credit.",
        ),
        sources=(
            tray.STANDARDS["nec"].reference,
            tray.STANDARDS["tia"].reference,
            "NEMA BI 50015 (formerly VE 1) load/span classes, data/nema_ve1.toml",
        ),  # fmt: skip
        verify=("NEC 392.22(A), TIA-569 fill practice and NEMA BI 50015 (formerly VE 1) classes",),
        formats=("wide", "letter", "a4"),
        data=(span_table(),),
        category="Pathways and spaces",
    )

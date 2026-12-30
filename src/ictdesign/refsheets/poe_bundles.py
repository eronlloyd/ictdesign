"""Reference sheet: PoE bundle limits, from ``power.poe``: the most cables a bundle may hold for
each PSE type and gauge, in air or tray and in conduit, and how much a hot bundle shortens a
link."""

from typing import TYPE_CHECKING

from ..copper import poe as cpoe
from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..power import poe
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
TYPES = ("Type 1", "Type 2", "Type 3", "Type 4")
AWGS = (22, 23, 24, 26)
PLACES = ("air", "conduit")
_AMBIENT_C = 30.0


def most(t: str, awg: int, place: str) -> int:
    """The most cables of ``awg`` a bundle may hold with every cable at ``t``'s full current.

    >>> most("Type 4", 23, "air"), most("Type 4", 23, "conduit")
    (80, 48)
    """
    p = cpoe.pse_type(t)
    return poe.max_bundle(p.max_current_a, awg=awg, installed_in=place, ambient_c=_AMBIENT_C,
                          powered_pairs=4 if p.pairs == 4 else 2)  # fmt: skip


def _cap(n: int) -> str:
    return f"{n}" if n < poe.MAX_BUNDLE else f"{poe.MAX_BUNDLE}+"


def bundle_rows() -> list[tuple[str, ...]]:
    """Each type and place: the most cables at each gauge.

    >>> bundle_rows()[6]
    ('Type 4', 'air', '101', '80', '61', '37')
    """
    return [(t, place, *(_cap(most(t, a, place)) for a in AWGS)) for t in TYPES
            for place in PLACES]  # fmt: skip


def bundle_table() -> DataTable:
    """The limits as data.

    >>> bundle_table().rows[7]["awg_24"]
    38
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"{cpoe.pse_type(t).slug}-{place}", "type": t, "installed_in": place,
         "current_per_pair_a": cpoe.pse_type(t).max_current_a,
         **{f"awg_{a}": most(t, a, place) for a in AWGS},
         "source": cpoe.pse_type(t).source} for t in TYPES for place in PLACES)  # fmt: skip
    return DataTable("bundles", "Most cables in a PoE bundle", "type",
                     (Field("type", "PSE type"), Field("installed_in", "Installed in"),
                      Field("current_per_pair_a", "Current per pair", "A"),
                      *(Field(f"awg_{a}", f"{a} AWG", "cables") for a in AWGS)),
                     rows)  # fmt: skip


def _bundle_chart() -> BarChart:
    """Type 3 and 4 limits by gauge, in air and in conduit."""
    labels = tuple(f"{a} AWG" for a in AWGS)
    series = tuple(Series(f"{t}, {place}", tuple(most(t, a, place) for a in AWGS))
                   for t in ("Type 3", "Type 4") for place in PLACES)  # fmt: skip
    return BarChart(labels, series, value_axis=Axis("Most cables in the bundle"),
                    value_labels=True, bar_mm=5.0, width_mm=150.0, height_mm=85.0,
                    font_mm=FONT_MM)  # fmt: skip


def worked() -> str:
    """The hot bundle from the power.poe docs.

    >>> worked()[:44]
    '96 cables of 23 AWG at Type 4 in 30 °C air: '
    """
    hot = poe.bundle(96, 0.96, awg=23, ambient_c=_AMBIENT_C)
    return (f"96 cables of 23 AWG at Type 4 in {_AMBIENT_C:g} °C air: the center rises "
            f"{hot.rise_c:.1f} °C to {hot.conductor_c:.1f} °C, past the 15 °C TSB-184-A "
            f"advises, and NEC allows {hot.nec_limit_a:g} A per conductor against the "
            f"{hot.current_per_conductor_a:g} A it carries. At that temperature a horizontal "
            f"link shortens to {poe.derated_horizontal_m(hot.conductor_c):.1f} m.")  # fmt: skip


def _bundles_drawing() -> "Drawing":
    """The limits table beside the chart and the worked example."""
    tbl = Table(f"Most cables per bundle at {_AMBIENT_C:g} °C",
                [Column("PSE type", 22), Column("In", 20),
                 *(Column(f"{a} AWG", 20, "end") for a in AWGS)], bundle_rows(),
                size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Power heats each cable by its I²R loss, and a bundle holds the heat in: the center "
        "warms with every cable added, and conduit holds more heat than open tray. The limit "
        "is the most cables that keep the rise within 15 °C, the cable's temperature rating "
        "and NEC Table 725.144. Thicker conductors carry more; fewer powered pairs carry "
        "less current. " + worked(), 150.0, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[column([table(tbl)], GAP_MM), column([chart(_bundle_chart()), how],
                                                          GAP_MM)]],
                   "PoE bundle limits")  # fmt: skip


def poe_bundle_limits() -> ReferenceSheet:
    """The most cables in a PoE bundle, by type, gauge and place.

    >>> s = poe_bundle_limits()
    >>> s.slug, s.category
    ('poe-bundle-limits', 'Copper')
    """
    alt = ("Table of the most cables a PoE bundle may hold with every cable at full current "
           f"in {_AMBIENT_C:g} °C ambient, by PSE type and in air or conduit, at "
           + ", ".join(f"{a} AWG" for a in AWGS) + ": "
           + "; ".join(f"{r[0]} in {r[1]} {', '.join(r[2:])}" for r in bundle_rows())
           + ". Bar chart of Type 3 and Type 4 limits by gauge. " + worked())  # fmt: skip
    return ReferenceSheet(
        slug="poe-bundle-limits",
        title="PoE bundle limits: how many powered cables a bundle holds",
        lede=(
            "Every PoE cable warms the bundle it sits in. With every cable at Type 4's full "
            "current, a bundle of 23 AWG cable holds about 80 cables in open tray and about "
            "50 in conduit before it runs too hot."
        ),
        body=_bundles_drawing(),
        alt=alt,
        notes=(
            "The bundle model is a simple one calibrated to the rises TSB-184-A reports; its "
            "tables and a maker's data for a particular cable are better where they are to "
            f"hand. Counts stop at {poe.MAX_BUNDLE}.",
        ),
        sources=tuple(dict.fromkeys(cpoe.pse_type(t).source for t in TYPES)),
        verify=("TIA TSB-184-A bundle rises and NFPA 70 Table 725.144 (#82)",),
        formats=("wide", "letter", "a4"),
        data=(bundle_table(),),
        category="Copper",
        revision=3,  # r3: IBM Plex and the new logo
    )

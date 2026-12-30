"""Reference sheet: units for ICT, from ``power.conductors``, ``pathways.sizes``,
``network.wireless.rf`` and ``units``: AWG sizes with their area, diameter, resistance and the
nearest metric size; conduit trade sizes and metric designators; decibel arithmetic; and the
conversions a designer reaches for most."""

from typing import TYPE_CHECKING

from .. import units
from ..draw.sheets import Column, Table
from ..network.wireless import rf
from ..pathways.sizes import TRADE_SIZES
from ..power import conductors
from ..power.ups import W_TO_BTU_PER_H
from .blocks import GAP_MM, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
_GAUGES = ("26", "24", "23", "22", "18", "16", "14", "12", "10", "8", "6", "4", "2", "1/0")
_DB_STEPS = (1, 3, 6, 10, 20, 30)
NEAR = 1.25  # the most one area may exceed the other for a "nearest" metric size
_DBM_STEPS = (-30, 0, 10, 20, 30, 40)


def _awg() -> list[conductors.Size]:
    by = {s.gauge: s for s in conductors.sizes("awg")}
    return [by[g] for g in _GAUGES]


def nearest_metric(s: conductors.Size) -> conductors.Size | None:
    """The metric size whose area is nearest the AWG size's, if one is within 25 %.

    >>> nearest_metric(_awg()[7]).text, nearest_metric(_awg()[1])
    ('4 mm²', None)
    """
    m = min(conductors.sizes("metric"), key=lambda m: abs(m.area_mm2 - s.area_mm2))
    return m if max(m.area_mm2, s.area_mm2) / min(m.area_mm2, s.area_mm2) <= NEAR else None


def _near(s: conductors.Size) -> str:
    m = nearest_metric(s)
    return m.text if m else "—"


def awg_rows() -> list[tuple[str, ...]]:
    """Each gauge: area, solid diameter, copper resistance at 20 °C and nearest metric size.

    >>> awg_rows()[1]
    ('24 AWG', '0.205 mm²', '0.511 mm', '84.2 Ω/km', '—')
    """
    out: list[tuple[str, ...]] = []
    for s in _awg():
        ohm = conductors.conductor(f"{s.text} Cu").ohm_per_km_20c
        out.append((s.text, f"{s.area_mm2:.3g} mm²", f"{s.diameter_mm or 0:.3g} mm",
                    f"{ohm:.3g} Ω/km", _near(s)))  # fmt: skip
    return out


def awg_table() -> DataTable:
    """The gauges as data.

    >>> awg_table().rows[0]["gauge"]
    '26'
    """
    rows: tuple[Row, ...] = tuple(
        {"id": s.slug, "gauge": s.gauge or "", "area_mm2": round(s.area_mm2, 4),
         "diameter_mm": round(s.diameter_mm or 0, 3),
         "ohm_per_km_20c": round(conductors.conductor(f"{s.text} Cu").ohm_per_km_20c, 3),
         "nearest_metric": _near(s), "source": s.source} for s in _awg())  # fmt: skip
    return DataTable("awg", "AWG sizes", "gauge",
                     (Field("gauge", "AWG"), Field("area_mm2", "Area", "mm²"),
                      Field("diameter_mm", "Diameter, solid", "mm"),
                      Field("ohm_per_km_20c", "Copper resistance at 20 °C", "Ω/km"),
                      Field("nearest_metric", "Nearest metric size")), rows)  # fmt: skip


def trade_rows() -> list[tuple[str, str]]:
    """Each conduit trade size and its metric designator.

    >>> trade_rows()[2]
    ('1', '27')
    """
    return [(t.trade, f"{t.metric}") for t in TRADE_SIZES.values()]


def db_rows() -> list[tuple[str, str]]:
    """Each decibel step and the power ratio it stands for.

    >>> db_rows()[1]
    ('3 dB', '× 2.00')
    """
    return [(f"{d} dB", f"× {10 ** (d / 10):.2f}" if d < 10 else f"× {10 ** (d / 10):,.0f}")
            for d in _DB_STEPS]  # fmt: skip


def dbm_rows() -> list[tuple[str, str]]:
    """Each dBm level in milliwatts or watts.

    >>> dbm_rows()[0], dbm_rows()[-1]
    (('-30 dBm', '1 µW'), ('40 dBm', '10 W'))
    """
    out = []
    for d in _DBM_STEPS:
        mw = rf.dbm_to_mw(d)
        out.append((f"{d} dBm", f"{mw * 1000:g} µW" if mw < 1 else f"{mw:g} mW" if mw < 1000
                    else f"{mw / 1000:g} W"))  # fmt: skip
    return out


def conversion_rows() -> list[tuple[str, str]]:
    """The conversions used most, from ``units``.

    >>> conversion_rows()[0]
    ('1 in', '25.4 mm')
    """
    return [("1 in", f"{units.in_to_mm(1):g} mm"), ("1 ft", f"{units.ft_to_m(1):g} m"),
            ("1 lb/ft", f"{units.lb_per_ft_to_kg_per_m(1):.3f} kg/m"),
            ("1 lbf", f"{units.lbf_to_n(1):.2f} N"), ("1 in²", f"{units.in2_to_mm2(1):g} mm²"),
            ("1 lb", f"{units.lb_to_kg(1):.3f} kg"), ("1 US gal", f"{units.L_PER_US_GAL:.3f} L"),
            ("1 W", f"{W_TO_BTU_PER_H:.3f} BTU/h")]  # fmt: skip


def _units_drawing() -> "Drawing":
    """The four tables and the dB rules."""
    awg = Table("AWG sizes", [Column("Gauge", 22), Column("Area", 24, "end"),
                              Column("Solid dia.", 22, "end"), Column("Copper", 26, "end"),
                              Column("Nearest metric", 30, "end")], awg_rows(),
                size=FONT_MM)  # fmt: skip
    trade = Table("Trade sizes", [Column("Trade", 20), Column("Metric", 18, "end")],
                  trade_rows(), size=FONT_MM)  # fmt: skip
    db = Table("Decibels", [Column("Gain", 18), Column("Power", 22, "end")], db_rows(),
               size=FONT_MM)  # fmt: skip
    dbm = Table("dBm", [Column("Level", 22), Column("Power", 20, "end")], dbm_rows(),
                size=FONT_MM)  # fmt: skip
    conv = Table("Conversions", [Column("Unit", 24), Column("Is", 28, "end")],
                 conversion_rows(), size=FONT_MM)  # fmt: skip
    two = rf.power_sum_dbm([0, 0])
    how = paragraph(
        "Decibels add where ratios multiply: a 3 dB loss halves the power, 10 dB leaves a "
        "tenth. dBm is power against 1 mW, so 0 dBm is 1 mW and 30 dBm is 1 W. Two signals "
        f"add as powers, not as dB: two at 0 dBm make {two:.2f} dBm. Three AWG steps halve a "
        "conductor's area and double its resistance. A trade size is a name, not a "
        "dimension: metric 27 is trade size 1.", 110.0, FONT_MM,
        heading="How to read it")  # fmt: skip
    return compose([[table(awg), column([table(db), table(dbm)], GAP_MM),
                     column([table(trade)], GAP_MM), column([table(conv), how], GAP_MM)]],
                   "Units for ICT")  # fmt: skip


def units_for_ict() -> ReferenceSheet:
    """AWG, trade sizes, dB and conversions.

    >>> s = units_for_ict()
    >>> s.slug, s.category
    ('units-for-ict', 'Standards and units')
    """
    alt = ("Table of AWG sizes: " + "; ".join(", ".join(r) for r in awg_rows())
           + ". Conduit trade sizes and metric designators: "
           + "; ".join(f"{a} is {b}" for a, b in trade_rows())
           + ". Decibels: " + "; ".join(f"{a} {b}" for a, b in db_rows())
           + ". dBm: " + "; ".join(f"{a} {b}" for a, b in dbm_rows())
           + ". Conversions: " + "; ".join(f"{a} = {b}" for a, b in conversion_rows())
           + ".")  # fmt: skip
    return ReferenceSheet(
        slug="units-for-ict",
        title="Units for ICT: AWG and mm², trade sizes, decibels and conversions",
        lede=(
            "The conversions a designer reaches for most: wire gauges in mm² and ohms, conduit "
            "trade sizes in metric designators, and decibels as power."
        ),
        body=_units_drawing(),
        alt=alt,
        notes=(
            "Resistance is solid copper at 20 °C; stranded conductors run a little higher. "
            "The nearest metric size is by area and is not a substitute without checking "
            "ampacity and fit.",
        ),
        sources=tuple(
            dict.fromkeys(
                [
                    _awg()[0].source,
                    "NEC 300.1(C) metric designators",
                    "SI and US customary definitions (NIST SP 811)",
                ]
            )
        ),  # fmt: skip
        verify=("NEC 300.1(C) and NIST SP 811 conversions",),
        formats=("wide", "letter", "a4"),
        data=(awg_table(),),
        category="Standards and units",
        revision=3,  # r3: IBM Plex and the new logo
    )

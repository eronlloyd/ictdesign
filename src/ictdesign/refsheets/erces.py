"""Reference sheet: ERCES at a glance, the public safety bands a building carries and what the
two fire codes ask of in-building coverage, from ``network.wireless.bands`` and
``network.wireless.erces`` (``data/rf_bands.toml``, ``data/erces.toml``).

Emergency responder communication enhancement systems (ERCES) were formerly called emergency
responder radio coverage systems (ERRCS). Every code value is cited by section and marked
needs validation in the library; the sheet cites, it does not quote.
"""

from ..draw import Drawing, Group, Line, Rect, Text, translate
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..network.wireless.bands import Band, bands
from ..network.wireless.erces import Profile, profiles
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

FONT_MM = 3.6
GAP_MM = 14.0
AXIS_LO, AXIS_HI = 140.0, 880.0
AXIS_W_MM = 190.0
ROW_H_MM = 13.0
DOWN, UP, BOTH = "#257de0", "#d2691e", "#7f7f7f"


def _mhz(v: float) -> str:
    return f"{v:g}"


def _pct(v: float | None) -> str:
    return "" if v is None else f"{v:g} %"


def _or(v, fmt: str = "{}", missing: str = "not set") -> str:
    return missing if v is None else fmt.format(v)


def band_strip() -> list:
    """Each public safety band on one frequency axis: paired bands as a downlink and an
    uplink bar, the others as one bar where both directions share the channels."""
    sz = FONT_MM * 0.85
    k = AXIS_W_MM / (AXIS_HI - AXIS_LO)
    label_w = max(text_width(b.name, sz) for b in bands("public-safety")) + 4

    def x(mhz: float) -> float:
        return label_w + (mhz - AXIS_LO) * k

    out: list = []
    found: list[Band] = list(bands("public-safety"))
    for i, b in enumerate(found):
        y = i * ROW_H_MM
        out.append(Text(label_w - 3, y + ROW_H_MM / 2, b.name, sz, color=INK, anchor="end"))
        pieces = ([(b.downlink_mhz, DOWN, "down"), (b.uplink_mhz, UP, "up")]
                  if b.downlink_mhz and b.uplink_mhz
                  else [((b.low_mhz, b.high_mhz), BOTH, "")])  # fmt: skip
        for (lo, hi), color, _ in pieces:
            out.append(
                Rect(
                    x(lo),
                    y + 3,
                    max((hi - lo) * k, 0.8),
                    ROW_H_MM - 6,
                    fill=color,
                    stroke=color,
                    title=f"{b.name}: {_mhz(lo)}–{_mhz(hi)} MHz",
                )
            )
        text = " · ".join(f"{d} {_mhz(lo)}–{_mhz(hi)}" if d else f"{_mhz(lo)}–{_mhz(hi)}"
                          for (lo, hi), _, d in pieces) + " MHz"  # fmt: skip
        right = max(x(hi) for (_, hi), _, _ in pieces) + 2
        left = min(x(lo) for (lo, _), _, _ in pieces) - 2
        if right + text_width(text, sz * 0.85) <= x(AXIS_HI):
            out.append(Text(right, y + ROW_H_MM / 2, text, sz * 0.85, color=MUTED,
                            anchor="start"))  # fmt: skip
        else:
            out.append(Text(left, y + ROW_H_MM / 2, text, sz * 0.85, color=MUTED,
                            anchor="end"))  # fmt: skip
    base = len(found) * ROW_H_MM + 2
    out.append(Line(x(AXIS_LO), base, x(AXIS_HI), base, stroke=INK, width=0.25))
    for f in range(200, 900, 100):
        out.append(Line(x(f), base, x(f), base + 1.5, stroke=INK, width=0.25))
        out.append(Text(x(f), base + sz * 1.6, _mhz(f), sz * 0.9, color=MUTED))
    out.append(Text(x((AXIS_LO + AXIS_HI) / 2), base + sz * 3.4, "Frequency (MHz)", sz,
                    color=INK))  # fmt: skip
    # the key
    ky = base + sz * 5.4
    kx = label_w
    for color, name in ((DOWN, "Downlink (to the radio)"), (UP, "Uplink (from the radio)"),
                        (BOTH, "Both directions, same channels")):  # fmt: skip
        out.append(Rect(kx, ky - 1.8, 7, 3.6, fill=color, stroke=color))
        out.append(Text(kx + 9, ky, name, sz, color=INK, anchor="start"))
        kx += 9 + text_width(name, sz) + 8
    return out


def profile_rows() -> list[tuple[str, ...]]:
    """What each code asks, a row per requirement, a column per profile.

    >>> profile_rows()[0]
    ('Coverage, general areas', '95 %', '95 %')
    >>> profile_rows()[2]
    ('Least downlink signal', '−95 dBm', 'not set (by DAQ)')
    """
    ps: list[Profile] = profiles()

    def row(label: str, get) -> tuple[str, ...]:
        return (label, *(get(p) for p in ps))

    return [
        row("Coverage, general areas", lambda p: _pct(p.general_pct)),
        row("Coverage, critical areas", lambda p: _pct(p.critical_pct)),
        row("Least downlink signal", lambda p: _or(p.downlink_dbm, "{:g} dBm",
                                                   "not set (by DAQ)").replace("-", "−")),
        row("Delivered audio quality (DAQ)", lambda p: f"{p.daq:g}"
            + (f" (design {p.design_daq:g})" if p.design_daq else "")),
        row("Battery standby", lambda p: f"{p.battery_h:g} h"),
        row("Donor isolation margin", lambda p: f"{p.isolation_margin_db:g} dB"),
        row("Booster, battery enclosures", lambda p: f"NEMA {p.booster_nema}, "
            f"NEMA {p.battery_nema}"),
        row("Test grid on a floor", lambda p: f"{p.grid_cells} areas"
            + (f", {p.grid_min_m:.1f}–{p.grid_max_m:.1f} m a side"
               f" ({p.grid_min_m / 0.3048:.0f}–{p.grid_max_m / 0.3048:.0f} ft)"
               if p.grid_min_m and p.grid_max_m
               else "")),
        row("Failed areas allowed", lambda p: f"{p.allowed_failures}"
            + (f" ({p.retest_allowed_failures} of {p.retest_cells} on retest)"
               if p.retest_cells else "")),
        row("Pathway survivability", lambda p: " or ".join(
            f"level {n}" for n in p.pathway_levels) or "not set"),
        row("Signals monitored", lambda p: f"{len(p.monitoring)}"),
        row("Where it says so", lambda p: p.source),
    ]  # fmt: skip


def erces_drawing() -> Drawing:
    """The band strip on the left and the code table on the right, placed from their
    measured extents."""
    sz = FONT_MM
    strip = band_strip()
    box = Drawing(view=(0, 0, 1, 1)).add(*strip).bounds()
    assert box is not None
    sx0, _, sx1, sy1 = box
    title = Text(0, sz, "PUBLIC SAFETY BANDS (US)", sz * 1.1, color=INK, anchor="start",
                 valign="baseline")  # fmt: skip
    top = sz * 3
    table = Table("What the codes ask (each needs validation, and an AHJ may amend it)",
                  [Column("Requirement", 52), *(Column(p.name, 62) for p in profiles())],
                  profile_rows(), size=sz)  # fmt: skip
    x_r = sx1 + GAP_MM
    d = Drawing(view=(0, 0, x_r + table.width, max(top + sy1, table.height())), units="mm",
                stroke=0.25, font=sz, title="ERCES at a glance")  # fmt: skip
    d.add(title)
    d.add(Group(tuple(strip), transform=translate(-sx0, top)))
    d.add(*table.draw(x_r - sx0, 0))
    return d


def band_table() -> DataTable:
    """The public safety bands as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": b.slug, "band": b.name, "low_mhz": b.low_mhz, "high_mhz": b.high_mhz,
         "downlink": "–".join(map(_mhz, b.downlink_mhz)) if b.downlink_mhz else "",
         "uplink": "–".join(map(_mhz, b.uplink_mhz)) if b.uplink_mhz else "",
         "source": b.source} for b in bands("public-safety"))  # fmt: skip
    return DataTable("bands", "Public safety bands", "band",
                     (Field("band", "Band"), Field("low_mhz", "From", "MHz"),
                      Field("high_mhz", "To", "MHz"), Field("downlink", "Downlink", "MHz"),
                      Field("uplink", "Uplink", "MHz")), rows)  # fmt: skip


def profile_table() -> DataTable:
    """Each code profile's values as data.

    >>> profile_table().rows[0]["downlink_dbm"]
    -95.0
    """
    rows: tuple[DataRow, ...] = tuple(
        {"id": p.slug, "profile": p.name, "general_pct": p.general_pct,
         "critical_pct": p.critical_pct, "downlink_dbm": p.downlink_dbm, "daq": p.daq,
         "battery_h": p.battery_h, "isolation_margin_db": p.isolation_margin_db,
         "grid_cells": p.grid_cells, "allowed_failures": p.allowed_failures,
         "source": p.source} for p in profiles())  # fmt: skip
    return DataTable("profiles", "Fire code profiles", "profile",
                     (Field("profile", "Profile"), Field("general_pct", "General areas", "%"),
                      Field("critical_pct", "Critical areas", "%"),
                      Field("downlink_dbm", "Least downlink", "dBm"), Field("daq", "DAQ"),
                      Field("battery_h", "Battery standby", "h"),
                      Field("isolation_margin_db", "Donor isolation margin", "dB"),
                      Field("grid_cells", "Test grid areas"),
                      Field("allowed_failures", "Failed areas allowed")), rows)  # fmt: skip


def erces_at_a_glance() -> ReferenceSheet:
    """The public safety bands and what IFC 2021 and NFPA 1225 ask of in-building coverage.

    >>> s = erces_at_a_glance()
    >>> s.title
    'ERCES at a glance: public safety bands and what the codes ask'
    >>> s.item("band-14")[1]["downlink"]
    '758–768'
    """
    ps = profiles()
    ifc = ps[0]
    alt = (
        "Public safety bands on one frequency axis: "
        + "; ".join(f"{b.name} " + (f"downlink {_mhz(b.downlink_mhz[0])}–"
                                    f"{_mhz(b.downlink_mhz[1])} MHz, uplink "
                                    f"{_mhz(b.uplink_mhz[0])}–{_mhz(b.uplink_mhz[1])} MHz"
                                    if b.downlink_mhz and b.uplink_mhz
                                    else f"{_mhz(b.low_mhz)}–{_mhz(b.high_mhz)} MHz")
                    for b in bands("public-safety"))
        + ". A table of what each code asks: "
        + "; ".join(f"{r[0]}: " + ", ".join(f"{p.name} {v}" for p, v in zip(ps, r[1:],
                                                                           strict=True))
                    for r in profile_rows()[:-1])
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="erces-at-a-glance",
        title="ERCES at a glance: public safety bands and what the codes ask",
        lede=(
            "An emergency responder communication enhancement system (ERCES, formerly ERRCS) "
            f"carries the radios fire and police use into the building: {ifc.general_pct:g} % "
            f"of each floor and {ifc.critical_pct:g} % of its critical areas, tested on a grid "
            "and kept running on battery."
        ),
        body=erces_drawing(),
        alt=alt,
        notes=(
            "The AHJ sets which bands a building carries and may amend any value; NFPA 1225 "
            "grades by delivered audio quality rather than a signal level. A prediction grades "
            "signal strength only: DAQ is measured. Bands are the US rules (FCC Part 90, "
            "3GPP band 14 for FirstNet).",
        ),
        sources=tuple(
            dict.fromkeys(
                [
                    *(p.source for p in ps),
                    *(b.source.split(" (")[0] for b in bands("public-safety")),
                ]
            )
        ),
        verify=(
            "IFC 2021 section 510 and NFPA 1225 (2022) chapter 18, clause by clause (#373)",
            "the AHJ's amendments",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(band_table(), profile_table()),
        category="Wireless and DAS",
        revision=2,  # the ictdesign.dev logo in the footer
    )

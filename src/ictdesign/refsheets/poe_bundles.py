"""Reference sheet: PoE bundle limits, the most cables a bundle may hold for each PSE type's
current, conductor gauge and installation, and what a Type 4 bundle does to its cable as it
grows, from ``power.poe`` (TIA TSB-184-A's rise and NEC Table 725.144)."""

from ..copper.poe import pse_type
from ..draw import Drawing
from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..power.poe import (
    MAX_BUNDLE,
    TEMPERATURE_RISE_LIMIT_C,
    bundle,
    derated_horizontal_m,
    max_bundle,
)
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

GAUGES = (22, 24, 26)
INSTALLATIONS = ("air", "conduit")
GROWTH = (24, 48, 61, 96)  # cables in the Type 4 bundle of the second table
FONT_MM = 3.6
GAP_MM = 10.0


def cases() -> list[tuple[str, float, int]]:
    """Each PSE type's name, current per pair and pairs powered."""
    out = []
    for n in range(1, 5):
        t = pse_type(n)
        out.append((t.name, t.max_current_a, t.pairs))
    return out


def _count(n: int) -> str:
    return f"{MAX_BUNDLE:,}+" if n >= MAX_BUNDLE else f"{n:,}"


def limit_rows() -> list[tuple[str, ...]]:
    """A row for each PSE type: its current and the most cables for each gauge in air and in
    conduit, 60 °C cable at 30 °C ambient.

    >>> limit_rows()[3]
    ('Type 4', '0.96 A × 4', '101', '61', '61', '38', '37', '24')
    """
    out = []
    for name, amps, pairs in cases():
        counts = [_count(max_bundle(amps, awg, installed_in=inst, powered_pairs=pairs))
                  for awg in GAUGES for inst in INSTALLATIONS]  # fmt: skip
        out.append((name, f"{amps:g} A × {pairs}", *counts))
    return out


def growth_rows() -> list[tuple[str, ...]]:
    """A Type 4 bundle of 24 AWG as it grows, in air and in conduit: the rise, the conductor
    temperature, the 90 m link's derated length and the verdict.

    >>> growth_rows()[3]
    ('48', 'Conduit', '18.8 °C', '48.8 °C', '79.4 m', 'Over the rise')
    """
    _, amps, pairs = cases()[3]
    out: list[tuple[str, ...]] = []
    for n in GROWTH:
        for inst in INSTALLATIONS:
            b = bundle(n, amps, awg=24, installed_in=inst, powered_pairs=pairs)
            try:
                length = f"{derated_horizontal_m(b.conductor_c):g} m"
            except ICTDesignError:
                length = "over 60 °C"
            verdict = ("Passes" if b.passes else "Over the rise"
                       if b.rise_c > TEMPERATURE_RISE_LIMIT_C else "Over NEC")  # fmt: skip
            out.append((f"{n}", inst.capitalize(), f"{b.rise_c:.1f} °C", f"{b.conductor_c:g} °C",
                        length, verdict))  # fmt: skip
    return out


def bundles_drawing() -> Drawing:
    """The limits table above the growth table."""
    limits_t = Table(
        "Most cables in a bundle (60 °C cable, 30 °C ambient)",
        [Column("PSE", 20), Column("Current", 26, "middle"),
         *(Column(f"{awg} AWG {inst}", 30, "end") for awg in GAUGES for inst in INSTALLATIONS)],
        limit_rows(), size=FONT_MM)  # fmt: skip
    growth_t = Table(
        "A Type 4 bundle of 24 AWG as it grows",
        [Column("Cables", 18, "end"), Column("Installed", 22), Column("Rise", 22, "end"),
         Column("Conductor", 26, "end"), Column("A 90-meter link keeps", 40, "end"),
         Column("Verdict", 30)],
        growth_rows(), size=FONT_MM)  # fmt: skip
    width = max(limits_t.width, growth_t.width)
    y = limits_t.height() + GAP_MM
    d = Drawing(view=(0, 0, width, y + growth_t.height()), units="mm", stroke=0.25,
                font=FONT_MM, title="PoE bundle limits")  # fmt: skip
    d.add(*limits_t.draw(0, 0))
    d.add(*growth_t.draw(0, y))
    return d


def limit_table() -> DataTable:
    """The most cables in a bundle, one item for each type, gauge and installation.

    >>> limit_table().rows[0]["id"], limit_table().rows[0]["max_cables"]
    ('type-1-22awg-air', 1000)
    """
    data: list[Row] = []
    for name, amps, pairs in cases():
        for awg in GAUGES:
            for inst in INSTALLATIONS:
                data.append({"id": f"{name.lower().replace(' ', '-')}-{awg}awg-{inst}",
                             "name": f"{name}, {awg} AWG in {inst}", "current_per_pair_a": amps,
                             "powered_pairs": pairs, "awg": awg, "installed_in": inst,
                             "max_cables": max_bundle(amps, awg, installed_in=inst,
                                                      powered_pairs=pairs),
                             "source": "power.poe.max_bundle: TIA TSB-184-A 15 °C rise, NFPA 70 "
                                       "Table 725.144 at 60 °C"})  # fmt: skip
    return DataTable("limits", "Most cables in a bundle", "name",
                     (Field("name", "Case"), Field("current_per_pair_a", "Current per pair", "A"),
                      Field("powered_pairs", "Pairs powered"), Field("awg", "AWG"),
                      Field("installed_in", "Installed in"),
                      Field("max_cables", "Most cables")), tuple(data))  # fmt: skip


def poe_bundle_limits() -> ReferenceSheet:
    """The most cables in a PoE bundle and what a growing Type 4 bundle does to its cable.

    >>> s = poe_bundle_limits()
    >>> s.title
    'PoE bundle limits: cables per bundle by type, gauge and pathway'
    >>> s.item("type-4-24awg-conduit")[1]["max_cables"]
    38
    """
    alt = (
        "Table of the most cables in a bundle, 60 °C cable at 30 °C ambient, by PSE type, for "
        + ", ".join(f"{awg} AWG in {inst}" for awg in GAUGES for inst in INSTALLATIONS) + ": "
        + "; ".join(f"{r[0]} at {r[1]}: {', '.join(r[2:])}" for r in limit_rows())
        + ". Table of a Type 4 bundle of 24 AWG as it grows: "
        + "; ".join(f"{r[0]} cables in {r[1].lower()}, rise {r[2]}, conductor {r[3]}, a 90 m "
                    f"link derated to {r[4]}, {r[5].lower()}" for r in growth_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="poe-bundle-limits",
        title="PoE bundle limits: cables per bundle by type, gauge and pathway",
        lede=(
            "At Type 4 current a bundle heats from its center: keep the rise within "
            f"{TEMPERATURE_RISE_LIMIT_C:g} °C, which conduit reaches with about a third fewer "
            "cables than open air, and expect a hot link to lose length."
        ),
        body=bundles_drawing(),
        alt=alt,
        notes=(
            "A bundle passes while its center rises no more than 15 °C (TIA TSB-184-A), the "
            "cable stays under its rating, and the current per conductor is within NEC Table "
            "725.144; the count is capped at 1,000, and 26 AWG stops at 91 because the NEC "
            "table allows no larger bundle of it. LP-rated cable is checked by its own "
            "marking instead.",
            "Derated length is the horizontal cable that keeps the insertion loss of 90 m at "
            "20 °C (TIA-568.2-D temperature derating).",
        ),
        sources=(
            "TIA TSB-184-A, guidelines for supporting power delivery over balanced twisted-pair "
            "cabling (15 °C rise), through power.poe.bundle",
            "NFPA 70 (2017) Table 725.144, as reproduced in IEEE 802.3bt public file "
            "yseboodt_01_0716_nfpa (July 2016)",
            "TIA-568.2-D insertion loss temperature derating, through copper.media",
            *dict.fromkeys(pse_type(n).source for n in range(1, 5)),
        ),
        verify=("TIA TSB-184-A and NFPA 70 Table 725.144 (#82, #324)",),
        formats=("letter-portrait", "a4-portrait"),
        data=(limit_table(),),
        category="Copper",
    )

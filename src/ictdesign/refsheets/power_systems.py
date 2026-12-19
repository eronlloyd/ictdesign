"""Reference sheet: power for ICT side by side, PoE, PoDL, NEC Class 2 and 3, Class 4 fault
managed power and −48 V and 380 V DC plants, with the voltage and power each carries, its
cable, what it powers and what governs it, from ``data/power_systems.toml`` and the modules
that compute each system."""

from ..copper.poe import power_class, pse_type
from ..data import by_slug, rows
from ..draw import Drawing
from ..draw.sheets import Column, Table
from ..power.dc import window
from ..power.fmp import rule, transmitters
from ..power.podl import podl_classes
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6


def ratings() -> dict[str, tuple[str, str]]:
    """The voltage and power of each system, from the library.

    >>> ratings()["poe"]
    ('52–57 V DC', '90 W a port (71.3 W at the device)')
    >>> ratings()["class-4"][0]
    'Up to 450 V peak'
    """
    t4, c8 = pse_type(4), power_class(8)
    top = max(podl_classes(), key=lambda c: c.pd_w)
    limited = by_slug("power_systems", "power_limited")
    fmp = transmitters()[0]
    out = {
        "poe": (f"{t4.min_v:g}–{t4.max_v:g} V DC",
                f"{c8.pse_w:g} W a port ({c8.pd_w:g} W at the device)"),
        "podl": (f"{top.pse_min_v:g}–{top.pse_max_v:g} V DC",
                 f"{top.pd_w:g} W at the device (class {top.number})"),
        "class-2": (f"Up to {limited['class-2']['max_v']:g} V DC",
                    f"{limited['class-2']['max_va']:g} VA a source"),
        "class-3": (f"{limited['class-2']['max_v']:g}–{limited['class-3']['max_v']:g} V DC",
                    f"{limited['class-3']['max_va']:g} VA a source"),
        "class-4": (f"Up to {rule('max-voltage-peak-v'):g} V peak",
                    f"Set by the listed system ({fmp.maker} {fmp.model}: "
                    f"{fmp.total_kw:g} kW in {fmp.channels} channels)"),
    }  # fmt: skip
    for slug, system in (("dc-48v", "-48v"), ("dc-380v", "380v")):
        w = window(system)
        out[slug] = (f"{w.min_v:g}–{w.max_v:g} V at the equipment", "Set by the feed's fuse")
    return out


def systems() -> list[dict]:
    """The systems in ``data/power_systems.toml``, in the sheet's order."""
    return list(rows("power_systems", "system"))


def system_rows() -> list[tuple[str, ...]]:
    """A row for each system: name, voltage, power, cable, uses and what governs it."""
    r = ratings()
    return [(s["name"], *r[s["slug"]], s["cable"], s["uses"], s["governs"]) for s in systems()]


def systems_drawing() -> Drawing:
    """The systems as one table."""
    t = Table(
        "Ways to power ICT equipment",
        [Column("System", 34), Column("Voltage", 32), Column("Power", 40), Column("Cable", 42),
         Column("Typical uses", 46), Column("Governed by", 40)],
        system_rows(), size=FONT_MM)  # fmt: skip
    d = Drawing(view=(0, 0, t.width, t.height()), units="mm", stroke=0.25, font=FONT_MM,
                title="Power for ICT side by side")  # fmt: skip
    d.add(*t.draw(0, 0))
    return d


def system_table() -> DataTable:
    """The systems as data.

    >>> system_table().rows[2]["voltage"]
    'Up to 60 V DC'
    """
    r = ratings()
    data: tuple[Row, ...] = tuple(
        {"id": s["slug"], "name": s["name"], "voltage": r[s["slug"]][0],
         "power": r[s["slug"]][1], "cable": s["cable"], "uses": s["uses"],
         "governs": s["governs"], "source": s["source"]}
        for s in systems())  # fmt: skip
    return DataTable("systems", "Ways to power ICT equipment", "name",
                     (Field("name", "System"), Field("voltage", "Voltage"),
                      Field("power", "Power"), Field("cable", "Cable"),
                      Field("uses", "Typical uses"), Field("governs", "Governed by")),
                     data)  # fmt: skip


def power_side_by_side() -> ReferenceSheet:
    """PoE, PoDL, Class 2 and 3, Class 4 and DC plants in one table.

    >>> s = power_side_by_side()
    >>> s.title
    'Power for ICT side by side: PoE, Class 2 and 3, Class 4 and DC'
    >>> s.item("dc-48v")[1]["voltage"]
    '40.5–57 V at the equipment'
    """
    alt = "Table of the ways to power ICT equipment: " + "; ".join(
        f"{r[0]}: {r[1]}, {r[2]}, on {r[3].lower()}, for {r[4].lower()}, governed by {r[5]}"
        for r in system_rows()) + "."  # fmt: skip
    return ReferenceSheet(
        slug="power-side-by-side",
        title="Power for ICT side by side: PoE, Class 2 and 3, Class 4 and DC",
        lede=(
            "Power-limited circuits stay safe by limiting the source; Class 4 fault managed "
            "power stays safe by watching the line and shutting off within milliseconds of a "
            "fault, which lets it carry kilowatts over long runs of light cable."
        ),
        body=systems_drawing(),
        alt=alt,
        notes=(
            "Class 2 and 3 limits are for DC sources in dry locations; Class 2 drops to 30 V "
            "in wet ones. A Class 4 transmitter and its receivers are listed together, so a "
            "design pairs one maker's.",
            "PoE and PoDL sources are usually listed as Class 2, and a PoE bundle follows NEC "
            "725.144.",
        ),
        sources=tuple(
            dict.fromkeys(
                [
                    *(s["source"] for s in systems()),
                    *(r["source"] for r in rows("power_systems", "power_limited")),
                ]
            )
        ),  # fmt: skip
        verify=("NFPA 70 Articles 725 and 726 and Chapter 9 Table 11(B) (#324)",),
        formats=("wide", "letter", "a4"),
        data=(system_table(),),
        category="Power",
    )

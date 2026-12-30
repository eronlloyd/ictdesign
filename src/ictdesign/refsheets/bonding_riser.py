"""The bonding and grounding riser sheet: a three-story building's ANSI/TIA-607 bonding drawn
as a riser by ``schematic.models.from_bonding``, sized and checked by ``spaces.bonding``, with
the parts of the system and what each room's busbar bonds.
"""

from typing import TYPE_CHECKING

from ..draw.sheets import Column, Table
from ..schematic.models import from_bonding
from ..spaces.bonding import (
    Backbone,
    BondedRoom,
    BondingReport,
    Building,
    bonding_report,
    minimum_size,
)
from .blocks import GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
SCALE = 1.7
#: The parts of a TIA-607 bonding system: abbreviation, name, former name, what it does.
PARTS = (
    ("PBB", "Primary bonding busbar", "TMGB", "The one point every space bonds to, usually "
     "in the entrance room"),
    ("TBC", "Telecom bonding conductor", "BCT", "PBB to the electrical service's grounding "
     "electrode system"),
    ("SBB", "Secondary bonding busbar", "TGB", "One in each other telecom room"),
    ("TBB", "Telecom bonding backbone", "TBB", "From the PBB up through the SBBs, sized by "
     "its length"),
    ("BBC", "Backbone bonding conductor", "GE", "Joins two or more TBBs: top floor and at "
     "least every third floor"),
    ("RBC", "Rack bonding conductor", "", "Each rack or cabinet to its room's busbar"),
    ("SBG", "Supplementary bonding grid", "", "A mesh under a data hall, bonded to its busbar"),
)  # fmt: skip
#: What each room's busbar bonds, as ``minimum_size`` names it.
BONDS = (("panel", "Panelboard ACEG bus"), ("steel", "Accessible building steel"),
         ("rbc", "Each rack or cabinet (RBC)"), ("pathway", "Cable tray, runway, conduit"),
         ("tbb", "Busbar to busbar (TBB)"))  # fmt: skip


def building() -> Building:
    """A three-story building: an entrance room with the PBB and two TRs on each floor above
    it, on two TBBs joined by a BBC on the top floor.

    >>> b = building()
    >>> [r.name for r in b.rooms]
    ['ER-1', 'TR-2A', 'TR-2B', 'TR-3A', 'TR-3B']
    """
    b = Building("Building 1", service="Main switchboard MSB", bbc_floors=(3,))
    b.rooms.append(BondedRoom("ER-1", 1, kind="entrance-room", busbar="PBB", panel=True,
                              steel=True, racks=4, grid=True))  # fmt: skip
    for floor in (2, 3):
        for side in "AB":
            b.rooms.append(BondedRoom(f"TR-{floor}{side}", floor, panel=True, steel=True,
                                      racks=2))  # fmt: skip
    b.backbones += [Backbone("TBB-A", ("ER-1", "TR-2A", "TR-3A"), length_m=11),
                    Backbone("TBB-B", ("ER-1", "TR-2B", "TR-3B"), length_m=24)]  # fmt: skip
    return b


def report() -> BondingReport:
    """The building's check: the size each conductor needs, and no problems.

    >>> r = report()
    >>> r.tbb_sizes, r.tbc_size, r.bbc_size, r.problems
    ({'TBB-A': '1 AWG', 'TBB-B': '3/0 AWG'}, '3/0 AWG', '3/0 AWG', ())
    """
    return bonding_report(building())


def size_rows() -> list[tuple[str, str, str]]:
    """Each conductor of the worked building, its length and the size it needs.

    >>> size_rows()[-1]
    ('TBC', 'PBB to service', '3/0 AWG')
    """
    b, r = building(), report()
    out = [(t.name, f"{t.length_m:g} m", r.tbb_sizes[t.name]) for t in b.backbones]
    out.append(("BBC", f"Floor {', '.join(map(str, r.bbc_floors))}", r.bbc_size))
    out.append(("TBC", "PBB to service", r.tbc_size))
    return out


def bond_rows() -> list[tuple[str, str]]:
    """What a room's busbar bonds, and the smallest conductor for each.

    >>> bond_rows()[0]
    ('Panelboard ACEG bus', '6 AWG')
    """
    return [(name, minimum_size(slug)) for slug, name in BONDS]


def _riser_drawing() -> "Drawing":
    """The riser on the left; the parts, the sizes and the bonds on the right."""
    d = from_bonding(building(), report()).drawing()
    parts = Table("The parts",
                  [Column("Part", 14), Column("What it is", 108)],
                  [(a, f"{n}{f' (was {was})' if was and was != a else ''}: {what}")
                   for a, n, was, what in PARTS], size=FONT_MM)  # fmt: skip
    sizes = Table("This building's conductors",
                  [Column("Conductor", 30), Column("Run", 34), Column("Size", 22, "end")],
                  size_rows(), size=FONT_MM)  # fmt: skip
    bonds = Table("Each room's busbar bonds",
                  [Column("What", 58), Column("At least", 22, "end")],
                  bond_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Green dashed lines are bonds, #6 is 6 AWG, and the I is accessible building steel. "
        "Follow any rack to earth: its RBC to the room's SBB, the TBB down the riser to the "
        "PBB, and the TBC to the service's grounding electrode system. A TBB is sized by its "
        "length, and the BBC and TBC take the largest TBB's size, because a bonding "
        "conductor never gets smaller on its way to earth. Bonding equalizes potential "
        "between systems; it does not replace the electrical equipment ground.",
        parts.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[drawing(d, SCALE),
                     column([table(parts), table(sizes), table(bonds), how], GAP_MM)]],
                   "Bonding and grounding riser")  # fmt: skip


def parts_table() -> DataTable:
    """The parts of the bonding system, as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": a.lower(), "part": a, "name": n, "former": was, "role": what,
         "source": "ANSI/TIA-607-E, terms and definitions"}
        for a, n, was, what in PARTS
    )  # fmt: skip
    return DataTable("parts", "Parts of a TIA-607 bonding system", "part",
                     (Field("part", "Part"), Field("name", "Name"), Field("former", "Former name"),
                      Field("role", "What it does")), rows)  # fmt: skip


def bonding_and_grounding_riser() -> ReferenceSheet:
    """Bonding and grounding riser.

    >>> s = bonding_and_grounding_riser()
    >>> s.slug, s.category
    ('bonding-riser', 'Pathways and spaces')
    """
    alt = ("A telecommunications bonding riser for a three-story building: the PBB in ER-1 "
           "bonded to the main switchboard by the TBC, two TBBs rising through TR-2A, TR-3A "
           "and TR-2B, TR-3B to their SBBs, a BBC joining the SBBs on floor 3, and each "
           "room's panelboard, steel, racks and grid bonded to its busbar. Conductors: "
           + "; ".join(" ".join(r) for r in size_rows()) + ". Parts: "
           + "; ".join(f"{a} {n}" for a, n, _, _ in PARTS) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="bonding-riser",
        revision=4,  # r2: each part names itself on hover in the SVG; r4: IBM Plex and the new logo
        title="Bonding and grounding riser: TIA-607 from rack to earth",
        lede=(
            "Every telecommunications space bonds to one busbar, the PBB, which bonds to the "
            "electrical service's ground; backbones rise from it through each room's busbar, "
            "sized by their length, and each room's busbar bonds what is around it."
        ),
        body=_riser_drawing(),
        alt=alt,
        notes=(
            "A worked design, checked by spaces.bonding; sizes come from the TIA-607 TBB "
            "sizing table in data/bonding.toml. Bond with listed connectors, and keep bonds "
            "short and straight.",
        ),
        sources=(
            "ANSI/TIA-607-E, Generic Telecommunications Bonding and Grounding (Earthing)"
            " for Customer Premises",
            "NFPA 70 (NEC) 2023, Article 250 and 800.100",
        ),
        verify=("TBB sizes and minimum bond sizes in data/bonding.toml (#178)",),
        formats=("letter", "a4"),
        data=(parts_table(),),
        category="Pathways and spaces",
    )

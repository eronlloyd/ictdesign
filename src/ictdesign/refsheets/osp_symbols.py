"""Reference sheet: the symbols of an outside plant plan and how to read a maintenance hole's
butterfly, both drawn by ``spaces.site_plan`` (``legend``, and ``butterfly`` of a small site
built here)."""

from ..cabling.osp import Placement
from ..draw import INK, MUTED, Drawing, Group, Text, scale, translate
from ..pathways.locates import color, colors
from ..pathways.structures import Structure
from ..pathways.underground import DuctRoute
from ..spaces.site import Site
from ..spaces.site_plan import LEGEND, butterfly
from ..spaces.site_plan import legend as site_legend
from .data import DataTable, Field
from .layout import ReferenceSheet

FONT_MM = 4.0
_BUTTERFLY_FONT_MM = 185.0  # the butterfly's text, in the maintenance hole's mm
HH = "handhole-30x48x36-t22"


def _butterfly_site() -> Site:
    """A maintenance hole with a duct bank in through its west wall, a route on out through its
    east wall and a lateral to the north, and cables assigned through them."""
    site = Site("Butterfly", structures=[
        Structure("MH-1", 0, 0, "mh-6x12x7-h20", "roadway"),
        Structure("MH-2", 120000, 0, "mh-4x6x7-h20", "roadway"),
        Structure("HH-1", -100000, 0, HH),
        Structure("HH-2", 0, -60000, HH),
    ])  # fmt: skip
    site.pathways += [
        DuctRoute("D-1", ((-100000, 0), (0, 0)), a="HH-1", b="MH-1", ducts=4, rows=2,
                  elevation_mm=-760),
        DuctRoute("D-2", ((0, 0), (120000, 0)), a="MH-1", b="MH-2", ducts=2, elevation_mm=-760),
        DuctRoute("D-3", ((0, 0), (0, -60000)), a="MH-1", b="HH-2", elevation_mm=-610),
    ]  # fmt: skip
    site.cables += [
        Placement("F-1", "loose-tube-144", ("D-1", "D-2"), a="HH-1"),
        Placement("F-2", "loose-tube-72", ("D-1", "D-3"), a="HH-1"),
    ]
    return site


def butterfly_drawing() -> Drawing:
    """MH-1's butterfly, as ``spaces.site_plan`` draws it, with text large enough to read at
    the sheet's scale."""
    return butterfly(_butterfly_site(), "MH-1", font_mm=_BUTTERFLY_FONT_MM)


_READING = (
    "The floor in plan, each wall unfolded out",
    "from its edge, seen from inside. A route's",
    "ducts sit on the wall it comes in through, at",
    "their depth below the ceiling, each named by",
    "its wall's letter and its number on the wall",
    "from the left (W1, W2), an innerduct after a",
    "dot (W1.2). The cables in each duct are",
    "listed beside it.",
)


def _osp_symbols_drawing() -> Drawing:
    """The legend over how to read a butterfly, beside the butterfly, each under a heading."""
    legend, fly = site_legend(font_mm=FONT_MM), butterfly_drawing()
    lx, ly, lw, lh = legend.view
    bx, by, _bw, bh = fly.view
    head = FONT_MM * 1.3
    reading_y = 14 + lh + 12
    left_h = reading_y + 12 + len(_READING) * FONT_MM * 1.5
    k = (left_h - 14) / bh  # the butterfly as tall as the left column
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, layers=legend.layers,
                title="Outside plant symbols and the butterfly")  # fmt: skip
    d.styles.update(fly.styles)
    d.styles.update(legend.styles)
    d.add(Text(0, 2, "On the plan", head, anchor="start", valign="top", color=INK))
    d.add(Group(tuple(legend.items), translate(-lx, 14 - ly)))
    d.add(Text(0, reading_y, "Reading a butterfly", head, anchor="start", valign="top",
               color=INK))  # fmt: skip
    for i, text in enumerate(_READING):
        d.add(Text(0, reading_y + 12 + i * FONT_MM * 1.5, text, FONT_MM, anchor="start",
                   color=MUTED))  # fmt: skip
    left = max(lw, FONT_MM * 0.55 * max(len(t) for t in _READING)) + 20
    d.add(Text(left, 2, "MH-1, a maintenance hole's butterfly", head, anchor="start",
               valign="top", color=INK))  # fmt: skip
    d.add(Group(tuple(fly.items), translate(left - bx * k, 14 - by * k) @ scale(k)))
    return d.fit(1)


def symbol_table() -> DataTable:
    """A row for each symbol of the site plan's legend.

    >>> symbol_table().rows[0]["id"]
    'structure'
    """
    source = "spaces.site_plan, as the library draws it"
    rows = tuple({"id": slug, "meaning": label, "source": source} for slug, label in LEGEND)
    return DataTable("symbols", "Outside plant symbols", "meaning",
                     (Field("meaning", "Symbol"),), rows)  # fmt: skip


def color_table() -> DataTable:
    """A row for each utility of the uniform locate color code.

    >>> [r["id"] for r in color_table().rows][:2]
    ['electric', 'communication']
    """
    rows = tuple({"id": c.slug, "color": c.color, "hex": c.hex, "marks": c.marks,
                  "source": c.source} for c in colors() if c.utility)  # fmt: skip
    return DataTable("colors", "Locate colors", "marks",
                     (Field("marks", "Utility"), Field("color", "Color"), Field("hex", "Hex")),
                     rows)  # fmt: skip


def outside_plant_symbols() -> ReferenceSheet:
    """The symbols of an outside plant plan and how to read a butterfly, as
    ``spaces.site_plan`` draws them.

    >>> s = outside_plant_symbols()
    >>> s.title
    'Outside plant symbols and the maintenance hole butterfly'
    >>> butterfly_drawing().font
    185.0
    """
    rows = [label for _, label in LEGEND] + [
        f"{c.marks.split(',')[0]} ({c.color})" for c in colors() if c.utility]  # fmt: skip
    alt = (
        "A legend of the symbols on an outside plant plan, each drawn as the library draws "
        "it: " + "; ".join(rows) + ". Beside it, the butterfly of a maintenance hole: its floor "
        "with the four walls unfolded about it, D-1's four ducts on the west wall, D-2's two on "
        "the east wall and D-3's one on the north wall, each named by its wall letter and "
        "number, with cables F-1 and F-2 in them."
    )
    return ReferenceSheet(
        slug="outside-plant-symbols",
        title="Outside plant symbols and the maintenance hole butterfly",
        revision=5,  # r3: ducts named by wall and number (W1); r5: IBM Plex and the new logo
        lede=(
            "Underground plant is drawn in orange, the communication locate color; aerial strand "
            "dashed between its poles; other utilities dashed in their uniform locate colors. A "
            "butterfly shows each wall of a maintenance hole as the splicer inside sees it."
        ),
        body=_osp_symbols_drawing(),
        alt=alt,
        notes=(
            "Maintenance holes and hand holes are drawn to scale where the plan is large "
            "enough to show them, and as the square symbol where it is not. Line weights and "
            "text scale with the site. Locate colors follow the APWA uniform color code.",
        ),
        sources=(color("communication").source,),
        verify=("APWA uniform color code, current edition (#670)",),
        formats=("wide", "letter", "a4"),
        data=(symbol_table(), color_table()),
        category="Outside plant",
    )

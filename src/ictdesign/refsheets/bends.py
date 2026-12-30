"""Reference sheet: bend radius and G.657 classes, from ``cabling.bends``
(``data/bend_radius.toml``) and ``optical.media``: the least radius each cable family bends to,
installed and while pulled, one drawn to scale, and the macrobend loss each bend-insensitive
fiber class allows."""

from ..cabling.bends import bend_radii, bend_rules, bends_side_by_side
from ..draw import Drawing, Group, Text, translate
from ..draw.drawing import INK
from ..draw.sheets import Column, Table
from ..optical import media
from .blocks import GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
EXAMPLE = "fiber-indoor-2-4"
CLASSES = ("G.652.D", "G.657.A1", "G.657.A2", "G.657.B3")


def _limit(limit, od: float) -> str:
    if limit is None:
        return "maker's"
    r, basis = limit.radius_for(od)
    return basis if "OD" not in basis else f"{basis} ({r:g} mm)"


def rule_rows() -> list[tuple[str, str, str, str]]:
    """Each cable family's least bend radius installed and while pulled, with a typical cable's
    radius in mm.

    >>> rule_rows()[0]
    ('4-pair twisted pair (Cat 5e, 6, 6A)', '7.6 mm', '4 × OD (30.4 mm)', '8 × OD (60.8 mm)')
    """
    return [(r.label, f"{r.example_od_mm:g} mm", _limit(r.installed, r.example_od_mm),
             _limit(r.pulling, r.example_od_mm)) for r in bend_rules()]  # fmt: skip


def rule_table() -> DataTable:
    """The rules as data, worked for each family's example cable.

    >>> rule_table().rows[4]["installed_mm"]
    105.0
    """
    rows: list[Row] = []
    for r in bend_rules():
        b = bend_radii(r.slug, r.example_od_mm)
        rows.append({"id": r.slug, "cable": r.label, "example_od_mm": r.example_od_mm,
                     "installed_mm": b.installed.radius_mm, "installed_basis": b.installed.basis,
                     "pulling_mm": b.pulling.radius_mm if b.pulling else None,
                     "source": r.source})  # fmt: skip
    return DataTable("rules", "Least bend radius by cable", "cable",
                     (Field("cable", "Cable"), Field("example_od_mm", "Example OD", "mm"),
                      Field("installed_mm", "Installed", "mm"),
                      Field("installed_basis", "Rule"),
                      Field("pulling_mm", "While pulling", "mm")), tuple(rows))  # fmt: skip


def class_rows() -> list[tuple[str, ...]]:
    """Each fiber class's macrobend limits at its tightest radius, at 1550 and 1625 nm.

    >>> class_rows()[3]
    ('G.657.B3', '5 mm', '1', '0.15 dB', '0.45 dB')
    """
    out: list[tuple[str, ...]] = []
    for name in CLASSES:
        f = media.fiber(name)
        r = f.min_bend_radius_mm
        at = {b.nm: b for b in f.macrobend if b.radius_mm == r}
        turns = next(iter(at.values())).turns
        out.append((name, f"{r:g} mm", f"{turns}",
                    f"{at[1550].max_db:g} dB" if 1550 in at else "—",
                    f"{at[1625].max_db:g} dB" if 1625 in at else "—"))  # fmt: skip
    return out


def class_table() -> DataTable:
    """Every macrobend limit of the classes, as data.

    >>> class_table().rows[0]["radius_mm"]
    30
    """
    rows: list[Row] = []
    for name in CLASSES:
        f = media.fiber(name)
        for b in f.macrobend:
            slug = f"{f.slug}-{b.radius_mm:g}mm-{b.nm:g}nm".replace(".", "-")
            rows.append({"id": slug, "fiber": name, "radius_mm": b.radius_mm,
                         "turns": b.turns, "wavelength_nm": b.nm, "max_db": b.max_db,
                         "source": f.source})  # fmt: skip
    return DataTable("macrobend", "Macrobend loss limits", "fiber",
                     (Field("fiber", "Fiber"), Field("radius_mm", "Radius", "mm"),
                      Field("turns", "Turns"), Field("wavelength_nm", "Wavelength", "nm"),
                      Field("max_db", "Most loss", "dB")), tuple(rows))  # fmt: skip


def _bends_to_scale() -> Drawing:
    """The example cable's least bends, installed and while pulling, side by side, in mm."""
    r = next(x for x in bend_rules() if x.slug == EXAMPLE)
    radii = bend_radii(EXAMPLE, r.example_od_mm)
    bends = bends_side_by_side(radii, font_mm=FONT_MM, gap_mm=GAP_MM)
    head = Text(0, 0, f"{r.label}, OD {r.example_od_mm:g} mm, to scale", FONT_MM, color=INK,
                anchor="start", valign="top", layer="notes")  # fmt: skip
    top = FONT_MM * 2
    d = Drawing(view=(0, 0, bends.view[2], top + bends.view[3]), units="mm", stroke=0.25,
                font=FONT_MM, styles=bends.styles, title="Bends to scale")  # fmt: skip
    return d.add(head, Group(tuple(bends.items), translate(0, top)))


def _bends_drawing() -> Drawing:
    """The rules table, the bends to scale, and the fiber classes."""
    rules = Table("Least bend radius (inside of the bend)",
                  [Column("Cable", 74), Column("Example OD", 24, "end"),
                   Column("Installed", 40), Column("While pulling", 40)],
                  rule_rows(), size=FONT_MM)  # fmt: skip
    classes = Table("Bend-insensitive fiber: tightest radius",
                    [Column("Fiber", 26), Column("Radius", 20, "end"), Column("Turns", 16, "end"),
                     Column("1550 nm", 22, "end"), Column("1625 nm", 22, "end")],
                    class_rows(), size=FONT_MM)  # fmt: skip
    scaled = _bends_to_scale()
    classes_note = paragraph(
        "The cable's radius protects the jacket and the fibers' strain; the fiber class sets "
        "how much light leaks at a tight bend inside a closure or a patch panel. G.657.A "
        "fibers splice to G.652.D; B classes trade that for tighter bends.", classes.width,
        FONT_MM)  # fmt: skip
    return compose([[table(rules), drawing(scaled)],
                    [column([table(classes), classes_note], GAP_MM)]],
                   "Bend radius")  # fmt: skip


def bend_radius() -> ReferenceSheet:
    """Bend radius by cable family and G.657 classes.

    >>> s = bend_radius()
    >>> s.slug, s.category
    ('bend-radius', 'Fiber and optical')
    """
    r = next(x for x in bend_rules() if x.slug == EXAMPLE)
    b = bend_radii(EXAMPLE, r.example_od_mm)
    pull = f"{b.pulling.radius_mm:g}" if b.pulling else "the maker's"
    alt = (
        "Table of least bend radius by cable family, installed and while pulling: "
        + "; ".join(f"{a}, example {o}: installed {i}, pulling {p}" for a, o, i, p in rule_rows())
        + f". A to-scale drawing of a {r.example_od_mm:g} mm indoor fiber cable bent at "
        f"{b.installed.radius_mm:g} mm installed and {pull} mm while pulling. "
        "Table of the tightest macrobend radius of each fiber class: "
        + "; ".join(f"{c[0]} {c[1]}, {c[2]} turns, {c[3]} at 1550 nm, {c[4]} at 1625 nm"
                    for c in class_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="bend-radius",
        title="Bend radius and G.657 fiber classes",
        revision=5,  # r5: lines end inside their arrowheads
        lede=(
            "A bend radius is measured to the inside of the bend. A cable is pulled at a larger "
            "radius than it rests at, because tension presses it into the bend: twice as large "
            "for fiber."
        ),
        body=_bends_drawing(),
        alt=alt,
        notes=(
            "Where no value is published while pulling, the cable maker's data sheet gives it. "
            "A gauge to print at full size and the calculator are in cabling.bends.",
        ),
        sources=tuple(
            dict.fromkeys(
                [*(x.source for x in bend_rules()), *(media.fiber(n).source for n in CLASSES)]
            )
        ),  # fmt: skip
        verify=(
            "ANSI/TIA-568.2-D and 568.3-D bend radius (#77)",
            "NFPA 70 articles 300, 330 and 336",
            "ITU-T G.657 (08/2024) (#78)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(rule_table(), class_table()),
        category="Fiber and optical",
    )

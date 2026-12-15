"""Reference sheet: ANSI/TIA-606 identifiers, from ``ictdesign.identifiers``: a port's
identifier taken apart, each form with an example the library builds, how the horizontal cable
reads at both ends, and the four administration classes.

The forms follow ANSI/TIA-606-B table 1 and annex A as ``identifiers`` cites them; the sheet
cites the document and does not reproduce its tables.
"""

from ..cabling.horizontal import Jack, Outlet
from ..draw import Drawing, Group, Line, Rect, Text, translate
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..identifiers import ADMINISTRATION_CLASSES, Cable, Panel, Port, Rack, Space
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

FONT_MM = 3.6
GAP_MM = 12.0
ID_MM = 11.0  # the anatomy's identifier text size
PARTS = (("2", "floor", "#257de0"), ("TR", "space", "#6cbf3c"), (".", "", ""),
         ("AD02", "rack: grid column, row", "#d2691e"), ("-", "", ""),
         ("35", "panel: top unit", "#9b4fc4"), (":", "", ""),
         ("01", "port", "#14b1b8"))  # fmt: skip
TAG = "#fff7cc"

ROOM = Space("2TR")
PANEL = Panel(Rack("AD", "02", ROOM), "35")
PORT = Port(PANEL, "01")
FAR = Port(Panel(Rack("AG", "13", Space("1ER")), "07"), "A1")


def examples() -> list[tuple[str, ...]]:
    """Each form: what it names, the form, and an example the library builds and reads back.

    >>> examples()[3]
    ('Port', 'fs.xy-r:p', '2TR.AD02-35:01')
    >>> examples()[5][2]
    'AD02-35:01 \\\\ AD02-37:01'
    """
    cord = Cable(PORT.short(), Port(Panel(Rack("AD", "02"), "37"), "01"), cord=True)
    rows: list[tuple[str, ...]] = [
        ("Telecommunications space", "fs", str(ROOM)),
        ("Cabinet or rack", "fs.xy", str(PANEL.rack)),
        ("Patch panel", "fs.xy-r", str(PANEL)),
        ("Port", "fs.xy-r:p", str(PORT)),
        ("Backbone cable, near / far", "near / far", str(Cable(PORT, FAR).short())),
        ("Patch cord, near \\ far", "near \\ far", str(cord)),
        ("Range of ports", "fs.xy-r:p-p2", str(Port(PANEL, "01", "24"))),
        ("Campus and building (class 3, 4)", "c-b-fs", str(Space("2TR", "B1", "C1"))),
    ]  # fmt: skip
    # each example reads back to itself, so the sheet shows only forms the library accepts
    for parse, (_, _, text) in zip((Space.parse, Rack.parse, Panel.parse, Port.parse,
                                    Cable.parse, Cable.parse, Port.parse, Space.parse), rows,
                                   strict=True):  # fmt: skip
        assert str(parse(text)) == text, text
    return rows


def outlet() -> Outlet:
    """The work area outlet on the sheet, its two jacks cabled from the panel above."""
    jacks = (Jack("cat6a", str(PORT)), Jack("cat6a", str(Port(PANEL, "02"))))
    return Outlet("201-A", 0, 0, served_from=str(ROOM), jacks=jacks)


def anatomy() -> list:
    """A port's identifier, large, each part colored and named under it."""
    out: list = []
    x = 0.0
    sz = FONT_MM * 0.9
    for i, (text, name, color) in enumerate(PARTS):
        w = text_width(text, ID_MM)
        out.append(Text(x, ID_MM, text, ID_MM, color=color or MUTED, anchor="start",
                        valign="baseline"))  # fmt: skip
        if name:
            y = ID_MM + 7.5 + (sz * 1.6 if i in (1, 5) else 0)
            out.append(
                Line(x + 0.4, ID_MM + 5.5, x + w - 0.4, ID_MM + 5.5, stroke=color, width=0.6)
            )
            out.append(Line(x + w / 2, ID_MM + 5.5, x + w / 2, y + sz * 0.2, stroke=color,
                            width=0.25))  # fmt: skip
            out.append(Text(x + w / 2, y + sz * 1.1, name, sz, color=INK, valign="baseline"))
        x += w
    return out


def ends() -> list:
    """The horizontal cable drawn from its panel port to the outlet, with the label read at
    each end: both ends carry the panel port, so the outlet and the panel read the same."""
    sz = FONT_MM * 0.9
    o = outlet()
    label = o.labels()[0]
    out: list = [
        Rect(0, 0, 34, 14, fill="#e9eef6", stroke=INK, width=0.3),
        Text(17, 5, "Patch panel 35", sz, color=INK), Text(17, 10, "port 01", sz * 0.85,
                                                           color=MUTED),
        Line(34, 7, 120, 7, stroke="#5b8c3a", width=1.1),
        Rect(120, 0, 34, 14, fill="#ffffff", stroke=INK, width=0.3),
        Text(137, 5, f"Outlet {o.tag}", sz, color=INK), Text(137, 10, "jack 1", sz * 0.85,
                                                             color=MUTED),
    ]  # fmt: skip
    for x in (36, 82):
        w = text_width(label, sz) + 4
        out.append(Rect(x, 9, w, 6, fill=TAG, stroke=INK, width=0.2))
        out.append(Text(x + w / 2, 12, label, sz, color=INK))
    out.append(Text(77, 21, "The same label at both ends of the horizontal cable, and on the jack",
                    sz * 0.85, color=MUTED))  # fmt: skip
    return out


def labels_drawing() -> Drawing:
    """The anatomy and the cable's ends on the left, the forms and classes on the right, placed
    from their measured extents."""
    sz = FONT_MM
    forms = Table("Identifier forms, built and read back by the library",
                  [Column("What it names", 62), Column("Form", 34), Column("Example", 58)],
                  examples(), size=sz)  # fmt: skip
    classes = Table("Administration classes",
                    [Column("Class", 16, "middle"), Column("For", 70)],
                    [(str(k), v) for k, v in ADMINISTRATION_CLASSES.items()], size=sz)  # fmt: skip
    left: list = [Text(0, sz, "A PORT'S IDENTIFIER, PART BY PART", sz * 1.1, color=INK,
                       anchor="start", valign="baseline")]  # fmt: skip
    a = anatomy()
    left.append(Group(tuple(a), transform=translate(0, sz * 3)))
    y = sz * 3 + ID_MM + 18 + GAP_MM
    left.append(Text(0, y, "THE HORIZONTAL CABLE, LABELED", sz * 1.1, color=INK, anchor="start",
                     valign="baseline"))  # fmt: skip
    left.append(Group(tuple(ends()), transform=translate(0, y + sz * 2)))
    y += sz * 2 + 24 + GAP_MM
    left += classes.draw(0, y)
    left_h = y + classes.height()
    box = Drawing(view=(0, 0, 1, 1)).add(*left).bounds()
    assert box is not None
    left_w = box[2]
    x_r = left_w + GAP_MM * 1.5
    d = Drawing(view=(0, 0, x_r + forms.width, max(left_h, forms.height())), units="mm",
                stroke=0.25, font=sz, title="TIA-606 identifiers")  # fmt: skip
    d.add(*left)
    d.add(*forms.draw(x_r, 0))
    return d


def forms_table() -> DataTable:
    """The forms and their examples, as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": f"form-{i + 1}", "what": w, "form": f, "example": e,
         "source": "ANSI/TIA-606-B table 1 and annex A, as ictdesign.identifiers cites them; "
                   "needs validation against the edition a project names"}
        for i, (w, f, e) in enumerate(examples()))  # fmt: skip
    return DataTable("forms", "Identifier forms", "what",
                     (Field("what", "What it names"), Field("form", "Form"),
                      Field("example", "Example")), rows)  # fmt: skip


def tia_606_identifiers() -> ReferenceSheet:
    """ANSI/TIA-606 identifiers for spaces, racks, panels, ports, cables and cords.

    >>> s = tia_606_identifiers()
    >>> s.title
    'TIA-606 identifiers: spaces, racks, panels, ports and cables'
    >>> s.item("form-4")[1]["example"]
    '2TR.AD02-35:01'
    """
    o = outlet()
    alt = (
        f"The port identifier {PORT} taken apart: 2 is the floor, TR the space, AD02 the rack "
        "by its grid column and row, 35 the panel by its top unit, 01 the port. The horizontal "
        f"cable from that port to outlet {o.tag} carries the label {o.labels()[0]} at both ends "
        "and on the jack. A table of forms: "
        + "; ".join(f"{w}, {f}, for example {e}" for w, f, e in examples())
        + ". Administration classes: "
        + "; ".join(f"class {k} for {v}" for k, v in ADMINISTRATION_CLASSES.items())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="tia-606-identifiers",
        title="TIA-606 identifiers: spaces, racks, panels, ports and cables",
        lede=(
            "Each identifier is built from the one before it, space to rack to panel to port, "
            "so a label read anywhere says where its other end is. The outlet's jack carries "
            "the panel port its cable lands on."
        ),
        body=labels_drawing(),
        alt=alt,
        notes=(
            "f is the floor (left out in a one-floor building), s the space, x and y the "
            "rack's floor grid tile, r the panel's top unit counted from the bottom of the "
            "rack's usable space and p the port. Only letters, digits and - . : _ / \\ are used, "
            "so identifiers pass through CSV and DCIM imports; where a unit uses letters, I, O "
            "and Q are left out.",
        ),
        sources=(
            "ANSI/TIA-606-B, table 1 and annex A (identifier forms and delimiters)",
            "ictdesign.identifiers and cabling.horizontal",
        ),  # fmt: skip
        verify=(
            "ANSI/TIA-606, the edition the project names (606-C and 606-D keep the same "
            "delimiters) (#571)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(forms_table(),),
        category="Standards and units",
    )

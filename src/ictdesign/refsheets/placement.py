"""Reference sheet: placing racks by statements. The lines a room plan is written in, the
statements that place things in it, the edges they name, and what is checked, from
``spaces.placing``, with a small room worked out from them."""

from typing import TYPE_CHECKING, Any

from ..draw import Dim, Line, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..spaces import placing
from .blocks import GAP_MM, Block, column, compose, drawing, paragraph, table
from .data import DataTable, Field
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing

FONT_MM = 3.6
TRAY = "#0b6e4f"
LINES = (
    ("room", "room TR-1, 12 ft x 10 ft", "East to west, then north to south"),
    ("outline", "outline 0 in x 0 in, 12 ft x 0 in, ...", "Corners of any other outline"),
    ("door", "door D1, south wall, 36 in, 12 in from east wall", "Then: swings in, hinge east"),
    ("tiles", "tiles 24 in x 24 in, AC05 at 6 in from west wall, ...", "A tile's northwest corner"),
    ("guide", "guide G1, 48 in from north wall", "A line to place things from"),
    ("rack", "rack R1, generic-2-post-45u, facing south", "Then: clearance front 36 in"),
    ("panel", "panel LP-1, 20 in x 6 in, facing west", "Has NEC working space in front"),
    ("box", "box UPS-1, 24 in x 30 in, facing south", "Anything else on the floor"),
    ("tray", "tray T1, ladder, 12 in wide, 90 in above floor, facing east", "Faces along its run"),
    ("keep", "keep R1 front 48 in from south wall", "A least distance, checked"),
    ("lock", "lock R1", "No edit moves it"),
    ("fire-rated", "fire-rated north wall, 1 h", "Shown on the plan"),
)  # fmt: skip
STATEMENTS = (
    ("gap", "left 6 in from R1 right", "A gap to another item"),
    ("in-line", "front aligned with R1 front", "In line with another item"),
    ("from-wall", "rear 24 in from north wall", "A distance from a wall"),
    ("numbered-wall", "front 36 in from wall 3", "A wall of a room with an outline"),
    ("room-center", "center aligned with room center", "In the middle of the room"),
    ("on-guide", "front aligned with G1", "On a guide"),
    ("tile-column", "left aligned with tile AC west", "On a side of a column of tiles"),
    ("tile-row", "front 2 in from tile 05 north", "Off a row of tiles"),
    ("reason", "left 6 in from R1 right, because they share a manager", "Why, kept with the plan"),
)  # fmt: skip
CHECKS = (
    ("Overlaps, walls, door swings", "Error"),
    ("NEC 110.26 working space", "Error"),
    ("Tray too low for a rack under it", "Error"),
    ("Other clearances", "Warning"),
    ("Distances you asked to keep", "Warning"),
)
EXAMPLE = """\
room TR-1, 9 ft x 7 ft
door D1, south wall, 36 in, 4 in from west wall, swings out, hinge west
rack R1, generic-2-post-45u, facing south, clearance front 36 in
  rear 24 in from north wall
  left 30 in from west wall
rack R2, generic-2-post-45u, facing south, clearance front 36 in
  left 6 in from R1 right
  front aligned with R1 front
tray T1, ladder, 12 in wide, 90 in above floor, facing east
  rear 0 in from west wall
  front aligned with R2 right
  center aligned with R1 middle"""


def _edges() -> Block:
    """A rack from above with the names of its edges and center lines."""
    w, h, left, top = 44.0, 30.0, 24.0, 16.0

    def parts(x: float, y: float) -> list[Any]:
        x0, y0 = x + left, y + top
        x1, y1, mx, my = x0 + w, y0 + h, x0 + w / 2, y0 + h / 2
        out: list[Any] = [
            Text(x, y, "The edges of a rack that faces south", FONT_MM, color=INK, anchor="start",
                 valign="top", layer="notes"),
            Rect(x0, y0, w, h, fill="#e9ecef", stroke=INK, width=0.4, layer="data"),
            Line(x0, y1, x1, y1, stroke=INK, width=1.4, layer="data"),
            Line(mx, y0 - 3, mx, y1 + 3, stroke=MUTED, width=0.25, dash=True, layer="data"),
            Line(x0 - 3, my, x1 + 3, my, stroke=MUTED, width=0.25, dash=True, layer="data"),
        ]  # fmt: skip
        names = (
            ("rear", mx - 8, y0 - 3.5, "end"),
            ("front", mx - 8, y1 + 4.5, "end"),
            ("center", mx + 2, y0 - 3.5, "start"),
            ("left", x0 - 4, my - 6, "end"),
            ("right", x1 + 4, my - 6, "start"),
            ("middle", x1 + 4, my, "start"),
        )
        out += [Text(tx, ty, name, FONT_MM, color=INK, anchor=anchor, layer="notes")
                for name, tx, ty, anchor in names]  # fmt: skip
        return out

    return Block(left + w + 24.0, top + h + 8.0, parts)


def _room(width: float) -> Block:
    """The example's room from above, its items where the library places them."""
    plan = placing.from_text(EXAMPLE)
    at = placing.positions(plan)
    wall, head = 2.0, 7.0
    scale = (width - 2 * wall) / plan.width_mm
    w, h = plan.width_mm * scale, plan.depth_mm * scale
    door = plan.doors[0]
    clearance_mm = placing.length_mm("36 in")

    def parts(x: float, y: float) -> list[Any]:
        x0, y0 = x + wall, y + head + wall

        def box(name: str) -> tuple[float, float, float, float]:
            left, top, right, bottom = (v * scale for v in at[name])
            return x0 + left, y0 + top, x0 + right, y0 + bottom

        def note(tx: float, ty: float, text: str, color: str = INK) -> Text:
            return Text(tx, ty, text, FONT_MM, color=color, layer="notes")

        out: list[Any] = [
            Text(x, y, "A room from the lines on the right", FONT_MM, color=INK, anchor="start",
                 valign="top", layer="notes"),
            Rect(x0 - wall / 2, y0 - wall / 2, w + wall, h + wall, stroke=INK, width=wall,
                 layer="data"),
        ]  # fmt: skip
        dx = x0 + door.offset_mm * scale
        out.append(Rect(dx, y0 + h, door.width_mm * scale, wall, fill="#ffffff", stroke=MUTED,
                        width=0.25, title=door.name, layer="data"))  # fmt: skip
        out.append(note(dx + door.width_mm * scale / 2, y0 + h - 3, door.name))
        for item in plan.items:
            left, top, right, bottom = box(item.name)
            if item.is_tray:
                out.append(Rect(left, top, right - left, bottom - top, stroke=TRAY, width=0.5,
                                dash=True, title=item.name, layer="data"))  # fmt: skip
                out.append(note((left + box("R1")[0]) / 2, (top + bottom) / 2, item.name, TRAY))
                continue
            front = clearance_mm * scale
            out += [
                Rect(left, bottom, right - left, front, fill="#e7f1fb", stroke="#257de0",
                     width=0.25, dash=True, layer="data"),
                Rect(left, top, right - left, bottom - top, fill="#e9ecef", stroke=INK, width=0.4,
                     title=item.name, layer="data"),
                Line(left, bottom, right, bottom, stroke=INK, width=1.2, layer="data"),
                note((left + right) / 2, (top + bottom) / 2, item.name),
                note((left + right) / 2, bottom + front / 2, "36 in"),
            ]  # fmt: skip
        r1, r2 = box("R1"), box("R2")
        mid = (r1[0] + r1[2]) / 2
        out += [
            Dim(x0, r1[1], r1[0], r1[1], "30 in", 5, size=FONT_MM),
            Dim(r1[2], r1[1], r2[0], r1[1], "6 in", 5, size=FONT_MM),
            Dim(mid, y0, mid, r1[1], "24 in", 0, vertical=True, size=FONT_MM),
        ]
        return out

    return Block(width, head + h + 2 * wall, parts)


def _lines(width: float) -> Block:
    """The example as it is written."""
    size = FONT_MM * 0.95
    text = EXAMPLE
    for part in (", swings", ", clearance", ", facing east"):  # the longer lines go on in the next
        text = text.replace(part, f",\n  {part[2:]}")
    rows = text.split("\n")

    def parts(x: float, y: float) -> list[Text]:
        return [
            Text(x + (4 if row.startswith(" ") else 0), y + i * size * 1.5, row.strip(), size,
                 color=INK, anchor="start", valign="top", layer="notes")
            for i, row in enumerate(rows)
        ]  # fmt: skip

    return Block(width, len(rows) * size * 1.5, parts)


def _placing_drawing() -> "Drawing":
    """The tables beside the room the example's statements make."""
    lines = Table("Lines of a plan", [Column("Write", 98), Column("What it is", 66)],
                  [r[1:] for r in LINES], size=FONT_MM)  # fmt: skip
    said = Table("Statements, indented under what they place",
                 [Column("Write", 98), Column("What it does", 66)],
                 [r[1:] for r in STATEMENTS], size=FONT_MM)  # fmt: skip
    checks = Table("Checked, never forced", [Column("What", 62), Column("As", 20)], list(CHECKS),
                   size=FONT_MM)  # fmt: skip
    how = paragraph(
        "A rack, panel or box has two statements: one side to side, one front to back. A tray has "
        "three: its two ends, and one across it. Move R1, and what is placed from it follows.",
        170, FONT_MM, heading="How a plan works out")  # fmt: skip
    room = compose([[_room(100), _lines(70)]], "A room from its lines", gap=6)
    low = compose([[_edges(), table(checks)]], "Edges and checks")
    left = column([table(lines), table(said)], GAP_MM / 2)
    right = column([drawing(room), how, drawing(low)], GAP_MM)
    return compose([[left, right]], "Placing racks by statements")


def _table(slug: str, title: str, rows: tuple[tuple[str, str, str], ...]) -> DataTable:
    return DataTable(slug, title, "id",
                     (Field("id", "ID"), Field("write", "Write"), Field("means", "What it is")),
                     tuple({"id": r[0], "write": r[1], "means": r[2],
                            "source": "ictdesign.spaces.placing"} for r in rows))  # fmt: skip


def placing_by_statements() -> ReferenceSheet:
    """The lines and statements of a room plan.

    >>> s = placing_by_statements()
    >>> s.slug, s.category
    ('placing-by-statements', 'Pathways and spaces')
    """
    alt = (
        "Table of the lines of a room plan: " + "; ".join(f"“{w}”, {m}" for _, w, m in LINES)
        + ". Table of statements: " + "; ".join(f"“{w}”, {m}" for _, w, m in STATEMENTS)
        + ". A room drawn from statements: two racks side by side with a tray over them from the "
        "west wall, and the 36 in kept clear in front. The edges of a rack: front, rear, left, "
        "right, and its center and middle lines. What is checked: "
        + "; ".join(f"{w}, {s.lower()}" for w, s in CHECKS) + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="placing-by-statements",
        title="Placing racks by statements",
        lede="Say where a rack stands, and it stays true when what it stands by moves.",
        body=_placing_drawing(),
        alt=alt,
        notes=(
            "Lengths can be in inches, feet and inches or mm. Left and right are as you see them "
            "facing the front.",
            "In the room's lines, one that ends with a comma goes on in the next.",
        ),
        sources=("ictdesign.spaces.placing",),
        formats=("wide", "letter", "a4"),
        data=(
            _table("lines", "Lines of a room plan", LINES),
            _table("statements", "Statements that place something", STATEMENTS),
        ),
        category="Pathways and spaces",
    )

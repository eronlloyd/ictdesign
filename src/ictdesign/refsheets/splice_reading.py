"""Reference sheet: reading a splice diagram, from ``cabling.splices``: a small closure plan (a
feeder cable, a splitter and two distribution cables) drawn as the library draws every splice
diagram, a key to what each part of it means, and the first rows of its splice schedule."""

from typing import TYPE_CHECKING

from ..cabling.splices import FiberCable, SplicePlan, Splitter, schedule, splice_diagram
from ..draw.sheets import Column, Table
from .blocks import GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
SOURCE = ("Splice.me proposal for a splice diagram standard (layout), TIA-598-D colors, by "
          "reference (cabling.splices)")  # fmt: skip
KEY = (
    (
        "A side, left",
        "The feeder from the source, and here a distribution cable that the "
        "splitter's outputs feed. Each heading names the cable and its fiber count; under it, "
        "each buffer tube and each fiber in its color, with the tray and slot of its splice.",
    ),
    (
        "B side, right",
        "The cables and equipment opposite, the same way. A splitter is drawn "
        "like a cable, its input pigtails first, then its outputs.",
    ),
    (
        "Lines between",
        "One line per splice, joining an A fiber to a B fiber. Nothing else is "
        "drawn between the columns, so a line is always a splice.",
    ),
    (
        "Tray and slot",
        "Each splice sits in a numbered tray and slot, filled in order; the "
        "schedule lists them that way for the splicer.",
    ),
    (
        "Spare fibers",
        "Fibers with no line are spare, left uncut in the tube (express) or stored for later.",
    ),
)


def _plan() -> SplicePlan:
    """The example closure: fibers 1 to 4 of a 24-fiber feeder spliced through to a 12-fiber
    cable, fiber 5 feeding a 1 × 8 splitter, and its eight outputs spliced to a second 12-fiber
    cable."""
    feeder, d1, d2 = FiberCable("F-101", 24), FiberCable("D-201", 12), FiberCable("D-202", 12)
    sp = Splitter("SPL-1", 8)
    # Every splice joins an A fiber to a B fiber: the splitter sits on the B side for its
    # input, so its outputs go to a cable on the A side.
    p = SplicePlan([feeder, d2], [d1, sp], tray_capacity=12, name="Closure SC-1")
    p.join(feeder, 1, d1, 1, count=4)
    p.join(feeder, 5, sp, sp.input(1))
    for k in range(1, 9):
        p.join(d2, k, sp, sp.output(k))
    return p


def schedule_rows() -> list[tuple[str, ...]]:
    """The schedule's rows, as text.

    >>> schedule_rows()[0]
    ('1', '1', 'F-101', '1 Blue', '1 Blue', 'D-201', '1 Blue', '1 Blue')
    """
    return [(str(r[0]), str(r[1]), r[2], r[3], f"{r[4]} {r[5]}", r[6], r[7], f"{r[8]} {r[9]}")
            for r in schedule(_plan())]  # fmt: skip


def schedule_table() -> DataTable:
    """The schedule as data.

    >>> len(schedule_table().rows)
    13
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"tray-{r[0]}-slot-{r[1]}", "tray": r[0], "slot": r[1], "a_cable": r[2],
         "a_fiber": str(r[4]), "a_color": r[5], "b_cable": r[6], "b_fiber": str(r[8]),
         "b_color": r[9], "kind": r[10], "source": SOURCE} for r in schedule(_plan()))  # fmt: skip
    return DataTable("schedule", "Splice schedule", "a_fiber",
                     (Field("tray", "Tray"), Field("slot", "Slot"), Field("a_cable", "A cable"),
                      Field("a_fiber", "A fiber"), Field("a_color", "A color"),
                      Field("b_cable", "B cable"), Field("b_fiber", "B fiber"),
                      Field("b_color", "B color"), Field("kind", "Splice")), rows)  # fmt: skip


def _reading_drawing() -> "Drawing":
    """The diagram beside its key and the first rows of its schedule."""
    diagram = splice_diagram(_plan())
    k = min(1.0, 230.0 / diagram.view[2], 170.0 / diagram.view[3])
    key = column([paragraph(text, 110.0, FONT_MM, heading=f"{i}. {name}")
                  for i, (name, text) in enumerate(KEY, 1)], GAP_MM / 2)  # fmt: skip
    rows = schedule_rows()
    sched = Table("Splice schedule (first rows)",
                  [Column("Tray", 12, "end"), Column("Slot", 12, "end"), Column("A cable", 20),
                   Column("A tube", 18), Column("A fiber", 24), Column("B cable", 20),
                   Column("B tube", 18), Column("B fiber", 24)],
                  rows[:8], size=FONT_MM * 0.9)  # fmt: skip
    return compose([[drawing(diagram, k), column([key, table(sched)], GAP_MM)]],
                   "Reading a splice diagram")  # fmt: skip


def reading_a_splice_diagram() -> ReferenceSheet:
    """How to read a splice diagram, on a small closure.

    >>> s = reading_a_splice_diagram()
    >>> s.slug, s.category
    ('reading-a-splice-diagram', 'Fiber and optical')
    """
    alt = (
        "A splice diagram of closure SC-1: on the left the 24-fiber feeder F-101 and the "
        "12-fiber cable D-202, on the right the 12-fiber cable D-201 and a 1 by 8 splitter "
        "SPL-1. Fibers 1 to 4 of F-101 splice to fibers 1 to 4 of D-201; fiber 5 feeds the "
        "splitter's input; its eight outputs splice to fibers 1 to 8 of D-202. A key explains "
        + "; ".join(f"{n}: {t}" for n, t in KEY)
        + ". A schedule lists each splice by tray and slot."
    )
    return ReferenceSheet(
        slug="reading-a-splice-diagram",
        revision=4,  # r2: each part names itself on hover in the SVG; r4: IBM Plex and the new logo
        title="Reading a splice diagram",
        lede=(
            "A splice diagram shows every cable that enters a closure, in two columns, with "
            "one line for each splice between them, each fiber in its TIA-598 color. Follow a "
            "fiber along its line to find what it is spliced to."
        ),
        body=_reading_drawing(),
        alt=alt,
        notes=(
            "The library computes the diagram from the splice plan; nothing is placed by "
            "hand, so the diagram and the schedule always agree.",
        ),  # fmt: skip
        sources=(SOURCE,),
        verify=("TIA-598-D colors (#81)",),
        formats=("letter", "a4"),
        data=(schedule_table(),),
        category="Fiber and optical",
    )

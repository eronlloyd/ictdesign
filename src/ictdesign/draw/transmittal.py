"""The transmittal that goes with an issue of a drawing set: who it goes to and why, the sheets
issued at that revision, remarks, and lines for the sender and the receiver to sign.

``transmittal(sheet_set, Transmittal(...))`` draws it from the set itself, so its list of
sheets is the set's: every sheet issued at the revision (a sheet whose ``revisions`` names it,
or that names none), with its title. It is drawn portrait on letter paper for a set in US units
and A4 for a metric one, on more pages when the list is long; ``SheetSet.pdf(pages)`` puts it
in front of the set's PDF.

>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet
>>> from ictdesign.draw.store import Revision
>>> ss = SheetSet(Project("Example"), [Sheet("T-101", "Plan")],
...               revisions=[Revision("A", "2026-12-15", note="Issued for review")])
>>> pages = transmittal(ss, Transmittal("TR-001", "Owner's representative"))
>>> pages[0].title
'TR-001 Transmittal'
>>> [r[0] for r in transmittal_rows(ss, "A")]
['T-000', 'T-001', 'T-101']
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from .drawing import INK, MUTED, Drawing, Layer, standard_layers
from .shapes import Line, Rect, Text
from .text import text_width, wrap

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .sheets import SheetSet


PURPOSES = ("For review", "For approval", "For bid", "For construction", "For record",
            "As requested")  # fmt: skip
MARGIN_MM = 19.0


class TransmittalError(ICTDesignError, ValueError):
    """A transmittal that can't be drawn: an unknown purpose or a revision the set lacks."""


@dataclass
class Transmittal:
    """One transmittal: its ``number``, who it goes ``to`` (lines split by newlines), its
    ``purpose`` (one of ``PURPOSES``), the set ``revision`` it sends (the latest when empty),
    its ``date`` (that revision's when empty), who sends it (``sender``, the project's firm
    when empty), the ``copies`` and ``format`` of each sheet, and ``remarks``."""

    number: str
    to: str
    purpose: str = "For review"
    revision: str = ""
    date: str = ""
    sender: str = ""
    copies: int = 1
    format: str = "PDF"
    remarks: list[str] = field(default_factory=list)


def _revision(ss, name: str):
    if not ss.revisions:
        if name:
            raise TransmittalError(f"The set has no revisions, so none named {name!r}.")
        return None
    if not name:
        return ss.revisions[-1]
    for r in ss.revisions:
        if r.name == name:
            return r
    raise TransmittalError(f"The set has no revision {name!r}; use one of "
                           f"{', '.join(r.name for r in ss.revisions)}.")  # fmt: skip


def transmittal_rows(ss: "SheetSet", revision: str = "") -> list[tuple[str, str, str]]:
    """The sheets of ``ss`` issued at ``revision`` (the latest when empty), in set order: each
    sheet's number, title and that revision's name."""
    r = _revision(ss, revision)
    name = r.name if r is not None else ""
    return [(s.number, s.title, name) for s in ss.ordered()
            if not s.revisions or name in s.revisions]  # fmt: skip


def _size(ss) -> tuple[float, float]:
    return (215.9, 279.4) if ss.system == "imperial" else (210.0, 297.0)


def _field(x: float, y: float, label: str, value: str, width: float) -> tuple[list, float]:
    out: list = [Text(x, y + 2.0, label.upper(), 1.8, color=MUTED, anchor="start")]
    yy = y + 5.6
    for part in (value or "").split("\n"):
        for line in wrap(part, 2.4, width) or [""]:
            out.append(Text(x, yy, line, 2.4, color=INK, anchor="start"))
            yy += 3.2
    return out, yy - y


def transmittal(ss: "SheetSet", t: Transmittal) -> list[Drawing]:
    """The pages of transmittal ``t`` for sheet set ``ss``: a heading with the project, who it
    goes to and from, the purpose checked, the sheets issued, the remarks, and lines to sign."""
    from .sheets import Column, Table, notes_block

    if t.purpose not in PURPOSES:
        raise TransmittalError(f"No purpose {t.purpose!r}; use one of {', '.join(PURPOSES)}.")
    rev = _revision(ss, t.revision)
    pr = ss.project
    date = t.date or (rev.issued if rev is not None else "") or pr.date
    w, h = _size(ss)
    x0, x1 = MARGIN_MM, w - MARGIN_MM
    tw = x1 - x0
    cols = [Column("Sheet", 24), Column("Title", tw - 24 - 14 - 16 - 18),
            Column("Rev", 14, "middle"), Column("Copies", 16, "end"),
            Column("Format", 18, "middle")]  # fmt: skip
    rows = [(n, title, r, str(t.copies), t.format)
            for n, title, r in transmittal_rows(ss, t.revision)]  # fmt: skip
    table = Table("Sheets transmitted", cols, rows, 2.2)

    def page(n: int) -> Drawing:
        d = Drawing(view=(0, 0, w, h), units="mm", stroke=0.25, font=2.5,
                    title=f"{t.number} Transmittal" + (f" ({n})" if n > 1 else ""),
                    layers=standard_layers("notes"),
                    desc=f"{pr.name}: transmittal {t.number}.")  # fmt: skip
        d.layers["frame"] = Layer(7, label="Frame and heading", locked=True)
        return d

    first = page(1)
    y = MARGIN_MM
    first.add(Text(x0, y + 4.0, pr.firm, 3.2, color=INK, anchor="start", layer="frame"),
              Text(x0, y + 8.5, pr.firm_address, 2.2, color=MUTED, anchor="start",
                   layer="frame"),
              Text(x1, y + 5.0, "TRANSMITTAL", 6.0, color=INK, anchor="end", layer="frame"),
              Text(x1, y + 10.5, f"NO. {t.number}", 2.8, color=INK, anchor="end",
                   layer="frame"),
              Line(x0, y + 14, x1, y + 14, stroke=INK, width=0.7, layer="frame"))  # fmt: skip
    y += 19
    half = tw / 2 - 4
    left = [("Project", pr.name), ("Project no.", pr.number), ("To", t.to)]
    right = [("Date", date), ("From", t.sender or pr.firm),
             ("Revision", f"{rev.name} · {rev.note}" if rev is not None and rev.note
              else (rev.name if rev is not None else ""))]  # fmt: skip
    ys = []
    for x, fields in ((x0, left), (x0 + tw / 2 + 4, right)):
        yy = y
        for label, value in fields:
            shapes, fh = _field(x, yy, label, value, half)
            first.add(*shapes)
            yy += fh + 1.5
        ys.append(yy)
    y = max(ys) + 2
    first.add(Text(x0, y + 2.0, "ISSUED", 1.8, color=MUTED, anchor="start"))
    y += 4.5
    bx = x0
    for p in PURPOSES:
        first.add(Rect(bx, y, 3.0, 3.0, stroke=INK, width=0.25))
        if p == t.purpose:
            first.add(
                Line(bx + 0.5, y + 0.5, bx + 2.5, y + 2.5, stroke=INK, width=0.35),
                Line(bx + 2.5, y + 0.5, bx + 0.5, y + 2.5, stroke=INK, width=0.35),
            )
        first.add(Text(bx + 4.2, y + 1.5, p, 2.2, color=INK, anchor="start"))
        bx += 4.2 + text_width(p, 2.2) + 5.0
    y += 9
    sign_h = 22.0
    pages = [first]
    parts = table.split(h - MARGIN_MM - y - sign_h - 30) if rows else []
    d = first
    for i, part in enumerate(parts):
        if i:
            d = page(len(pages) + 1)
            pages.append(d)
            y = MARGIN_MM
        d.add(*part.draw(x0, y))
        y += part.height() + 6
    if t.remarks:
        shapes, rh = notes_block("Remarks", t.remarks, x0, y, tw, size=2.2)
        if y + rh > h - MARGIN_MM - sign_h:
            d = page(len(pages) + 1)
            pages.append(d)
            y = MARGIN_MM
            shapes, rh = notes_block("Remarks", t.remarks, x0, y, tw, size=2.2)
        d.add(*shapes)
    ys0 = h - MARGIN_MM - 10
    for x, label in ((x0, "Sent by"), (x0 + tw / 2 + 4, "Received by")):
        d.add(
            Line(x, ys0, x + half * 0.62, ys0, stroke=INK, width=0.25),
            Line(x + half * 0.68, ys0, x + half, ys0, stroke=INK, width=0.25),
            Text(x, ys0 + 3.0, label.upper(), 1.8, color=MUTED, anchor="start"),
            Text(x + half * 0.68, ys0 + 3.0, "DATE", 1.8, color=MUTED, anchor="start"),
        )
    for i, pg in enumerate(pages, 1):
        pg.add(Text(x1, h - MARGIN_MM / 2, f"{t.number} · PAGE {i} OF {len(pages)}", 1.8,
                    color=MUTED, anchor="end", layer="frame"))  # fmt: skip
    return pages

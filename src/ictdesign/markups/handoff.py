"""Markups on a design, sent out on a PDF and read back: for a reviewer who has Revu or Acrobat
and not the design.

``mark_up`` puts the markups of a design (``design.DesignMarkup``) on a PDF of its drawings as real
annotations, so whoever gets it can answer, move and add to them in the program they already use.
``answers`` reads what they did: their replies, tied to the markup each is on, and the markups they
added, as points in the design's own drawing. Nothing is applied: what to make of an answer is for
whoever sent the file.

The PDF needs a part map that says where each drawing is (``SheetSet.pdf`` writes one), and each
``draw.sheets.View`` a ``ref`` that names its drawing, made with ``view_ref``. The drawings are in
millimeters.

>>> from ictdesign.draw import Drawing, Rect
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> from ictdesign.markups.design import DesignMarkup, DesignMarkups
>>> room = Drawing(view=(0, 0, 4000, 3000)).add(Rect(600, 600, 600, 1070))
>>> ask = DesignMarkup(1, "cloud", ((500, 500), (1300, 1800)), comment="Is 36 in enough here?")
>>> sheets = SheetSet(Project("TR-1"), [], "ANSI B", cover=False, index_number="")
>>> sheets.sheets.append(Sheet("T-401", "Room", [View(room, sheets.area, ref=view_ref())]))
>>> pdf = mark_up(sheets.pdf(), [ask])

Somebody answers it in Revu, here with ``add_markup``:

>>> from ictdesign.markups import add_markup
>>> back = add_markup(pdf, kind="note", box_mm=(100, 100, 5, 5), text="Add a light", author="Lee")
>>> found = answers(back, DesignMarkups((ask,)))
>>> [(m.number, m.kind, m.comment, m.by) for m in found.new]
[(2, 'dot', 'Add a light', 'Lee')]

This module is provisional: names may change before it is released.
"""

import io
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from math import hypot
from pathlib import Path
from typing import Any

from ..draw.partmap import PartMap
from ..draw.partmap import View as MapView
from ..units import length_text
from .design import SYMBOLS, DesignMarkup, DesignMarkups, MarkupReply, Status
from .partmap import _upright, read_part_map
from .read import Markup, MarkupError, Reply, _pypdf, read_markups
from .write import HELV_EM, _wrap, add_to

__all__ = ["Answers", "answers", "mark_up", "view_ref"]

SENT = "/IctdesignMarkups"  # in the document information: the numbers put on it
ID = "ictdesign-"  # how the name of an annotation made here starts, before the markup's number
_NAME = re.compile(rf"{ID}(\d+)(?:\.(\d+))?$")
_REPLY = re.compile(rf"{ID}\d+-\d+$")
MOVED_MM = 1.0  # on the sheet: a viewer rounds what it saves
TEXT_MM = 60.0  # the most a text box takes across the sheet
PT_MM = 25.4 / 72
_WRITE = {"dot": "note", "count": "ellipse", "angle": "polyline"}  # the rest go by their own names
_READ: dict[str, str] = {
    "note": "dot", "attachment": "dot", "caret": "dot", "measurement": "dimension",
    "underline": "highlight", "strikeout": "highlight", "image": "rectangle",
    "redaction": "rectangle", "flattened": "rectangle",
}  # fmt: skip
_BOX = ("cloud", "rectangle", "highlight", "ellipse")
_THROUGH = ("line", "arrow", "dimension", "polyline", "polygon", "pen", "angle")
_STATE = {"done": "Completed", "closed": "Accepted", "declined": "Rejected"}
# What a review status means for the markup's author: it is dealt with, or it needs them.
_STATUS: dict[str, Status] = {
    "Completed": "done", "Accepted": "done", "Rejected": "waiting", "Cancelled": "waiting",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Answers:
    """What came back on a PDF: ``replies``, each with the number of the markup it is on; the
    ``new`` markups, numbered on from the last one there was; and the numbers of those whose words
    were changed (``reworded``), that were ``moved``, or that are no longer in the file
    (``missing``)."""

    replies: tuple[tuple[int, MarkupReply], ...] = ()
    new: tuple[DesignMarkup, ...] = ()
    reworded: tuple[int, ...] = ()
    moved: tuple[int, ...] = ()
    missing: tuple[int, ...] = ()


def view_ref(rack: str = "", face: str = "front", floor: str = "", building: str = "",
             building_id: str = "") -> str:  # fmt: skip
    """What to call the ``View`` of a design's drawing on a sheet, so that ``mark_up`` finds it.

    Parameters
    ----------
    rack
        The rack whose elevation it is; none for the drawing of the whole design.
    face
        The rack's face, ``front`` or ``rear``.
    floor
        The floor it is the plan of.
    building
        The file of the floor's building.
    building_id
        The id of that building's model.

    Returns
    -------
    str
        The view's ``ref``.

    Examples
    --------
    >>> view_ref("R1", "rear")
    '{"rack": "R1", "face": "rear"}'
    """
    if floor:
        return json.dumps({"floor": floor, "building": building, "building_id": building_id})
    return json.dumps({"rack": rack, "face": face} if rack else {"design": True})


def _ref_of(m: DesignMarkup) -> str:
    return view_ref(m.rack, m.face, m.floor, m.building, m.building_id)


def _size(m: DesignMarkup) -> str:
    """What is lettered on a dimension, or how many a count is of."""
    if m.kind == "dimension":
        return length_text(m.length_mm, words=True)
    if m.kind == "angle":
        return f"{m.angle_deg:.1f}°"
    if m.kind != "count":
        return ""
    n = len(m.points_mm)
    return f"{n} counted" + (f": {SYMBOLS[m.symbol]}" if m.symbol else "")


def _said(m: DesignMarkup) -> str:
    return "\n".join(filter(None, (_size(m), m.comment)))


def _lettered(m: DesignMarkup, nth: int = 0) -> str:
    """What one of the annotations a markup becomes says: only the first has the comment, but for
    the box of a cloud's words."""
    said = m.comment if m.kind == "cloud-callout" and nth else "" if nth else _said(m)
    return "\n".join(filter(None, (m.labels[nth] if m.labels else "", said)))


def _when(date: str) -> datetime | None:
    try:
        return datetime.fromisoformat(date) if date else None
    except ValueError:
        return None


def _places(m: DesignMarkup, view: MapView) -> list[dict]:
    """Where a markup goes on the sheet, as ``add_markup`` takes it: more than once for a
    count."""
    a, b, c, d, e, f = view.transform
    points = [(a * x + c * y + e, b * x + d * y + f) for x, y in m.points_mm]
    (x0, *_), (y0, *_) = (sorted(v) for v in zip(*points, strict=True))
    x1, y1 = max(p[0] for p in points), max(p[1] for p in points)
    if m.kind == "cloud-callout":  # the cloud, and its words with a leader to it
        (a, b), (c, d), (x, y) = points
        (x0, x1), (y0, y1) = sorted((a, c)), sorted((b, d))
        if not m.comment:
            return [{"kind": "cloud", "box_mm": (x0, y0, x1 - x0, y1 - y0)}]
        near = min(max(x, x0), x1), min(max(y, y0), y1)
        box = _words_box(m.comment, x, y)
        return [{"kind": "cloud", "box_mm": (x0, y0, x1 - x0, y1 - y0)},
                {"kind": "callout", "box_mm": box, "wrap": True, "points_mm": [near]}]  # fmt: skip
    if m.kind in _BOX:
        return [{"box_mm": (x0, y0, max(x1 - x0, 0.5), max(y1 - y0, 0.5))}]
    if m.kind in _THROUGH:
        return [{"points_mm": points}]
    if m.kind == "dot":
        return [{"box_mm": (x0, y0, 5.0, 5.0)}]
    if m.kind == "count":
        if m.labels:  # each lettered with its own
            wide = max(map(len, m.labels)) * HELV_EM * 9 * PT_MM * 1.12 + 4
            return [{"kind": "text", "box_mm": (x - wide / 2, y - 2.5, wide, 5.0)}
                    for x, y in points]  # fmt: skip
        return [{"box_mm": (x - 1.5, y - 1.5, 3.0, 3.0)} for x, y in points]
    # Words, centered on their point: the second one of a callout.
    x, y = points[-1]
    if m.kind == "stamp":
        w, h = len(m.comment) * 3.0 + 6, 9.0
        return [{"box_mm": (x - w / 2, y - h / 2, w, h)}]
    return [{"box_mm": _words_box(m.comment, x, y), "wrap": True,
             "points_mm": points[:1] if m.kind == "callout" else ()}]  # fmt: skip


def _words_box(text: str, x: float, y: float) -> tuple[float, float, float, float]:
    """The box some words take on a sheet, wrapped, centered on a point."""
    lines = _wrap(text, TEXT_MM / PT_MM - 6)
    w = min(max(map(len, lines)) * HELV_EM * 9 * PT_MM * 1.12 + 4, TEXT_MM)
    h = (len(lines) * 11 + 5) * PT_MM
    return x - w / 2, y - h / 2, w, h


def _views(parts: PartMap | None) -> dict[str, tuple[int, MapView]]:
    """Each view that names its drawing, with its page."""
    pages = parts.pages if parts else ()
    return {v.ref: (p.index, v) for p in pages for v in p.views if v.ref.startswith("{")}


def mark_up(pdf: bytes | str | Path, markups: Iterable[DesignMarkup]) -> bytes:
    """A PDF of a design's drawings with markups on it, each with its replies. One on a drawing
    that isn't in the PDF is left out.

    Parameters
    ----------
    pdf
        The PDF's bytes or path, with a part map whose views are named by ``view_ref``.
    markups
        The markups to put on it. Everything they say is in the file, so give it only those its
        reader should see.

    Returns
    -------
    bytes
        The marked-up PDF.

    Raises
    ------
    MarkupError
        If the PDF doesn't say where its drawings are.
    """
    data = Path(pdf).read_bytes() if isinstance(pdf, (str, Path)) else bytes(pdf)
    if not (views := _views(read_part_map(data))):
        raise MarkupError("This PDF doesn't say which drawings of the design it shows.")
    pypdf = _pypdf()
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(data)))
    put = []
    for m in markups:
        if _ref_of(m) not in views:
            continue
        put.append(m.number)
        page, view = views[_ref_of(m)]
        told = [Reply(r.by, r.text or f"Marked {r.status}", _when(r.date),
                      _STATE.get(r.status, ""), id=f"{ID}{m.number}-{n}")
                for n, r in enumerate(m.replies, 1)]  # fmt: skip
        for n, place in enumerate(_places(m, view)):
            text = _lettered(m, n)
            kind = place.pop("kind", _WRITE.get(m.kind, m.kind))
            add_to(writer, page, kind=kind, text=text, author=m.by,
                   subject=f"{m.number}. {m.kind.capitalize().replace('-', ' ')}",
                   color=m.color or "#d6231f", id=f"{ID}{m.number}" + (f".{n}" if n else ""),
                   created=_when(m.date), weight=m.weight, fill=m.fill, opacity=m.opacity,
                   replies=told if n == 0 else (), **place)  # fmt: skip
    writer.add_metadata({SENT: " ".join(map(str, put))})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _sent(data: bytes) -> list[int]:
    """The numbers of the markups that ``mark_up`` put on a PDF, if it still says."""
    told = _pypdf().PdfReader(io.BytesIO(data)).metadata
    return [int(n) for n in str((told or {}).get(SENT, "")).split() if n.isdigit()]


def _iso(when: datetime | None) -> str:
    return when.isoformat(timespec="seconds") if when else ""


def _same_time(a: str, b: str) -> bool:
    """Whether two dates are the same second, or either isn't known."""
    x, y = _when(a), _when(b)
    if x is None or y is None:
        return True
    if (x.tzinfo is None) != (y.tzinfo is None):
        return x.replace(tzinfo=None, microsecond=0) == y.replace(tzinfo=None, microsecond=0)
    return x.replace(microsecond=0) == y.replace(microsecond=0)


def _kind(m: Markup) -> Any:
    """What a markup of a PDF is on a design."""
    n = len(m.points_mm)
    kind = _READ.get(m.kind, m.kind)
    if kind == "dimension" and n != 2:  # a length along a path, or an area
        kind = "polygon" if m.subtype == "Polygon" else "polyline"
    if kind in ("line", "arrow", "dimension") and n != 2:
        return "rectangle"
    if kind in ("polyline", "pen", "polygon") and n < (3 if kind == "polygon" else 2):
        return "rectangle"
    if kind == "callout" and not n:
        return "text"
    known = (*_BOX, *_THROUGH, "callout", "text", "stamp", "dot")
    return kind if kind in known else "rectangle"


def _points(m: Markup, kind: str) -> list[tuple[float, float]]:
    """A markup's points on the sheet, as ``DesignMarkup`` lists them for its kind."""
    x, y, w, h = m.box_mm
    if kind in _BOX:
        return [(x, y), (x + w, y + h)]
    if kind == "dot":  # the corner a note is put by
        return [(x, y)]
    if kind == "callout":
        return [m.points_mm[0], m.center_mm]
    return list(m.points_mm) if kind in _THROUGH else [m.center_mm]


def answers(pdf: bytes | str | Path, sent: DesignMarkups,
            name: Callable[[str], str] = str) -> Answers:  # fmt: skip
    """What came back on a PDF that ``mark_up`` made: what isn't in ``sent`` yet. Read into the
    design and asked again, the same file has nothing new.

    A reply with a review status gets the status that it comes to for the markup's author:
    ``done`` for *Accepted* and *Completed*, ``waiting`` for *Rejected* and *Cancelled*, as those
    need them.

    Parameters
    ----------
    pdf
        The PDF's bytes or path. What is in it is what somebody else wrote: show it, and don't
        act on it unasked.
    sent
        All the design's markups, whether they were in the file or not.
    name
        What to call an author, from the name in the file: to tell somebody outside from a
        colleague of the same name, or a name typed to look like one.

    Returns
    -------
    Answers
        The replies and markups to add, and what became of those that were sent. The new markups
        have no ``parts`` or ``anchors``.

    Raises
    ------
    MarkupError
        If the file can't be read, or it doesn't say which drawings it shows: one made some other
        way, or printed to a new PDF.
    """
    data = Path(pdf).read_bytes() if isinstance(pdf, (str, Path)) else bytes(pdf)
    found = read_markups(data)
    parts = read_part_map(data)
    views = _views(parts)
    if not views or parts is None:
        raise MarkupError(
            "This PDF doesn't say which drawings of the design it shows. Ask for the file itself, "
            "saved with its markups, not a print of it."
        )
    known = {m.number: m for m in sent.markups}
    replies: list[tuple[int, MarkupReply]] = []
    new: list[DesignMarkup] = []
    reworded, moved, seen = [], [], set()
    for m in found:
        ours = _NAME.match(m.id)
        number = int(ours[1]) if ours else 0
        if ours and number not in known:  # deleted since from the design
            continue
        page = parts.page(m.page)
        up = _upright(m, page) if page else m  # a page turned in a viewer
        if ours:
            was, first = known[number], ours[2] is None
            seen.add(number)
            told = _new_replies(m, was.replies, name)
            replies += [(number, r) for r in told]
            if _same_time(_iso(m.created), _iso(m.modified)):  # nobody changed it there
                continue
            nth = int(ours[2] or 0)
            words = _lettered(was, nth).split() if first or was.kind == "cloud-callout" else None
            if words is not None and m.text.split() != words:
                reworded.append(number)
            if _ref_of(was) in views and _far(up, was, nth, views[_ref_of(was)][1]):
                moved.append(number)
            continue
        here = [v for v in page.views if v.ref in views] if page else []
        view = page.view_at(*up.center_mm) if page else None
        view = view if view in here else here[0] if here else None
        if view is None:  # on a page that shows no drawing of the design
            continue
        kind = _kind(up)
        spots = tuple(view.to_model(*p) for p in _points(up, kind))
        where = json.loads(view.ref)
        where.pop("design", None)
        by = name(m.author)
        date = _iso(m.created or m.modified)
        # An answer read before is in the design by now, perhaps moved, with a number of its own.
        old = next((o for o in sent.markups if (o.kind, o.by, o.comment) == (kind, by, m.text)
                    and _same_time(o.date, date)), None)  # fmt: skip
        if old:
            replies += [(old.number, r) for r in _new_replies(m, old.replies, name)]
            continue
        new.append(DesignMarkup(
            sent.last + len(new) + 1, kind, spots, m.text, by, date=date, color=m.color,
            replies=_new_replies(m, (), name), **where,
        ))  # fmt: skip
    missing = [n for n in _sent(data) if n in known and n not in seen]
    return Answers(tuple(replies), tuple(new), tuple(dict.fromkeys(reworded)),
                   tuple(dict.fromkeys(moved)), tuple(missing))  # fmt: skip


def _new_replies(
    m: Markup, had: Iterable[MarkupReply], name: Callable[[str], str]
) -> tuple[MarkupReply, ...]:
    """The replies on a markup that aren't among those it had."""
    out = []
    for r in m.replies:
        if _REPLY.match(r.id):
            continue
        told = MarkupReply(name(r.author), r.text or r.state, _STATUS.get(r.state, ""),
                           _iso(r.created))  # fmt: skip
        if r.state == "None" or not told.text:  # a status taken back
            continue
        if not any((h.by, h.text) == (told.by, told.text) and _same_time(h.date, told.date)
                   for h in had):  # fmt: skip
            out.append(told)
    return tuple(out)


def _far(m: Markup, was: DesignMarkup, nth: int, view: MapView) -> bool:
    """Whether a markup is on another place on the sheet than where it was put."""
    put = _places(was, view)
    if nth >= len(put):
        return False
    if was.kind in _THROUGH and len(m.points_mm) == len(was.points_mm):
        ends = zip(m.points_mm, put[nth]["points_mm"], strict=True)
        return any(hypot(a - c, b - d) > MOVED_MM for (a, b), (c, d) in ends)
    x, y, w, h = put[nth].get("box_mm") or (*put[nth]["points_mm"][0], 0.0, 0.0)
    (cx, cy), slack = m.center_mm, 2 * MOVED_MM
    return hypot(cx - x - w / 2, cy - y - h / 2) > slack

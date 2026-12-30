"""Synthetic marked-up sheets with an answer key, for testing readers and training models
(#444 phase 4, #717 phase 4).

``synth(seed)`` draws a made-up telecom room (rows of racks, a tray over each row, a
backboard, a ground bar and a door) on an ARCH D sheet with its title block, then marks it up
as reviewers do in Revu: clouds, rectangles, ellipses and highlights round parts, callouts,
text boxes and notes beside them, some with nothing written, some about no part, with review
statuses, and a share flattened (burned into the page, as Revu's *Flatten* leaves them). It
returns the marked PDF, the clean copy before markup and the labels: every part's box from
the part map, and each markup's kind, box, text, intent, the part it is about, a quantity it
names and whether it is flattened.

The same seed gives the same bytes; ``VERSION`` changes whenever it would not. Everything on
the sheet is made up, and the sheet says so. It credits ictdesign.dev and carries the notice
"© <year> ictdesign.dev · CC BY 4.0". Needs ``ictdesign[pdf,markups]``.

>>> from ictdesign.markups import read_markups, synth
>>> s = synth(7)
>>> len(s.labels), sum(m.flattened for m in s.labels)
(15, 4)
>>> live = [m for m in s.labels if not m.flattened]
>>> [m.text for m in read_markups(s.pdf)] == [m.text for m in live]
True
"""

import json
import random
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from math import cos, pi, sin

from ..draw.partmap import PartMap

__all__ = ["FORMAT", "INTENTS", "VERSION", "Label", "Synthetic", "synth"]

VERSION = 2  # bump whenever the same seed would give a different sheet or labels
FORMAT = "ictdesign-synthetic-markups"
INTENTS = ("move", "add", "remove", "relabel", "resize", "question", "approve", "info")

RACK_W_MM, RACK_D_MM = 600.0, 1070.0  # a 19 in cabinet's footprint, plan mm
_AISLE_MM = 1200.0
_TRAY_W_MM = 300.0

# kind -> weight, for markups about a part
_KINDS = {"cloud": 3, "rectangle": 2, "ellipse": 1, "highlight": 1, "callout": 2, "text": 1,
          "note": 1}  # fmt: skip
_AROUND = ("cloud", "rectangle", "ellipse", "highlight")  # drawn round the part
_AUTHORS = ("J. Reviewer", "A. Checker", "M. Engineer", "Owner's rep")
_STATUSES = ("", "", "", "Accepted", "Rejected", "Completed")
_SUBJECTS = {"cloud": "Cloud+", "rectangle": "Rectangle", "ellipse": "Ellipse",
             "highlight": "Highlight", "callout": "Callout", "text": "Text Box",
             "note": "Note", "arrow": "Arrow", "pen": "Pen"}  # fmt: skip
_GENERAL = (
    ("info", "Coordinate tray heights with mechanical."),
    ("question", "Is this room on the latest architectural backgrounds?"),
    ("info", "Verify all dimensions in field."),
    ("add", "Add the room's power plan reference."),
)


@dataclass(frozen=True, slots=True)
class Label:
    """One markup on a synthetic sheet, as placed: its ``number`` (from 1, in the order
    placed), ``page`` (from 0), ``kind`` (one of ``KINDS``), ``box_mm`` (x, y, width, height
    on the sheet, mm from the top left), what it says (``text``, empty for one that only
    marks the sheet), its ``intent`` (one of ``INTENTS``, empty with no text), the ``part``
    it is about (a part map id, or empty), the ``quantity_mm`` its text names (or None), who
    left it, its review ``status``, and whether it is ``flattened`` into the page."""

    number: int
    page: int
    kind: str
    box_mm: tuple[float, float, float, float]
    text: str
    intent: str
    part: str
    quantity_mm: float | None
    author: str
    status: str
    flattened: bool


@dataclass(frozen=True, slots=True)
class Synthetic:
    """A synthetic marked-up sheet: the ``seed`` and generator ``version`` it came from, the
    marked ``pdf``, the ``clean`` copy before markup, the ``labels`` of its markups and its
    ``part_map`` (every part's box on the sheet)."""

    seed: int
    version: int
    pdf: bytes
    clean: bytes
    labels: tuple[Label, ...]
    part_map: PartMap
    notice: str

    def to_json(self) -> str:
        """The labels as JSON: the format, seed, version, notice and producer, every part on
        each page (id, kind, box) and every markup's label.

        Returns
        -------
        str
            The JSON text, keys sorted, so the same seed gives the same text.
        """
        pages = [{"page": p.index, "sheet": p.sheet,
                  "parts": [{"id": q.id, "kind": q.kind, "box_mm": list(q.box_mm)}
                            for q in p.parts]}
                 for p in self.part_map.pages]  # fmt: skip
        return json.dumps(
            {"format": FORMAT, "version": self.version, "seed": self.seed,
             "producer": "ictdesign.dev", "notice": self.notice, "pages": pages,
             "markups": [asdict(m) for m in self.labels]},
            sort_keys=True, ensure_ascii=False,
        )  # fmt: skip


def _plan(rng: random.Random):
    """A made-up telecom room: the plan drawing, in plan mm."""
    from ..draw import Drawing, Meta, Rect, Text

    rows = rng.randint(1, 3)
    width = rng.choice(range(6000, 12001, 600))
    depth = _AISLE_MM + rows * (RACK_D_MM + _AISLE_MM) + rng.choice((0, 600, 1200))
    d = Drawing(stroke=10.0, font=200.0, title="Telecom room plan")
    d.add(Rect(0, 0, width, depth, stroke="#000000", width=150.0))
    most = int((width - 2 * _AISLE_MM) // RACK_W_MM)
    y = _AISLE_MM
    for r in range(rows):
        letter = "ABC"[r]
        n = rng.randint(min(3, most), min(10, most))
        x0 = _AISLE_MM + RACK_W_MM * rng.randint(0, most - n)
        for i in range(n):
            x = x0 + i * RACK_W_MM
            tag = f"{letter}{i + 1:02d}"
            d.add(Rect(x, y, RACK_W_MM, RACK_D_MM, stroke="#000000", width=20.0,
                       title=f"Rack {tag}", meta=Meta(id=f"rack-{tag}", kind="rack")),
                  Text(x + RACK_W_MM / 2, y + RACK_D_MM / 2, tag, 150.0))  # fmt: skip
        ty = y - 150.0 - _TRAY_W_MM
        d.add(Rect(x0 - 300, ty, n * RACK_W_MM + 600, _TRAY_W_MM, stroke="#000000",
                   width=15.0, dash=True, title=f"Tray T{r + 1}",
                   meta=Meta(id=f"tray-T{r + 1}", kind="tray")),
              Text(x0 - 300 + 200, ty - 120, f"T{r + 1}", 150.0))  # fmt: skip
        y += RACK_D_MM + _AISLE_MM
    bx = rng.choice(range(600, int(width) - 3000, 300))
    d.add(Rect(bx, 75, 2400, 20, stroke="#000000", width=15.0, title="Backboard BB1",
               meta=Meta(id="backboard-BB1", kind="backboard")),
          Text(bx + 1200, 300, "BB1", 150.0),
          Rect(bx + 2700, 75, 300, 50, stroke="#000000", width=15.0, title="Ground bar TGB1",
               meta=Meta(id="busbar-TGB1", kind="busbar")),
          Text(bx + 2850, 300, "TGB1", 120.0))  # fmt: skip
    dx = rng.choice(range(600, int(width) - 1500, 300))
    d.add(Rect(dx, depth - 75, 900, 150, stroke="#000000", width=15.0, title="Door D1",
               meta=Meta(id="door-D1", kind="door")),
          Text(dx + 450, depth - 300, "D1", 150.0))  # fmt: skip
    return d


def _name(part_id: str, kind: str) -> str:
    return f"{kind} {part_id.split('-')[-1]}"


def _comment(rng: random.Random, part_id: str, kind: str) -> tuple[str, str, float | None]:
    """A reviewer's comment about one part: its text, intent and the quantity it names."""
    name = _name(part_id, kind)
    intent = rng.choice(INTENTS)
    q = None
    if intent == "move":
        q = float(rng.choice((150, 300, 450, 600, 900)))
        text = f"Move {name} {q:.0f} mm {rng.choice(('east', 'west', 'north', 'south'))}."
    elif intent == "add":
        thing = {"rack": "vertical manager", "tray": "drop-out", "door": "card reader",
                 "backboard": "fire-rated label", "busbar": "bonding conductor"}[kind]  # fmt: skip
        text = f"Add a {thing} at {name}."
    elif intent == "remove":
        text = f"Remove {name}; not in this phase."
    elif intent == "relabel":
        text = f"Relabel {name} to match the owner's naming."
    elif intent == "resize":
        q = float(rng.choice((300, 450, 600, 750, 900)))
        text = f"Make {name} {q:.0f} mm wide."
    elif intent == "question":
        q = float(rng.choice((900, 1000, 1200)))
        text = f"Is there {q:.0f} mm clear in front of {name}?"
    elif intent == "approve":
        text = f"{name[0].upper()}{name[1:]} OK as drawn."
    else:
        text = f"{name[0].upper()}{name[1:]} furnished by owner."
    return text, intent, q


def _place(rng: random.Random, kind: str, box, sheet) -> tuple[float, float, float, float]:
    """The markup's box: round the part's ``box`` for the kinds drawn round it, else beside
    it, kept on the ``sheet`` (x, y, width, height)."""
    x, y, w, h = box
    if kind in _AROUND:
        pad = rng.uniform(1.5, 5.0)
        jx, jy = rng.uniform(-1, 1), rng.uniform(-1, 1)
        out = (x - pad + jx, y - pad + jy, w + 2 * pad, h + 2 * pad)
    else:
        bw, bh = (6.0, 6.0) if kind == "note" else (rng.uniform(45, 75), rng.uniform(9, 16))
        side = rng.choice((-1, 1))
        bx = x + w + rng.uniform(12, 35) if side > 0 else x - bw - rng.uniform(12, 35)
        by = y + rng.uniform(-20, 20)
        out = (bx, by, bw, bh)
    sx, sy, sw, sh = sheet
    bx = min(max(out[0], sx + 2), sx + sw - out[2] - 2)
    by = min(max(out[1], sy + 2), sy + sh - out[3] - 2)
    return (round(bx, 2), round(by, 2), round(out[2], 2), round(out[3], 2))


def _stroke(rng: random.Random, kind: str, box, sheet) -> list[tuple[float, float]]:
    """An arrow from beside a part to a point in it, or a loop drawn by hand round it, kept on the
    ``sheet``."""
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    if kind == "arrow":
        turn, far = rng.uniform(0, 2 * pi), rng.uniform(25, 60)
        tip = (cx + rng.uniform(-0.3, 0.3) * w, cy + rng.uniform(-0.3, 0.3) * h)
        points = [(tip[0] + far * cos(turn), tip[1] + far * sin(turn)), tip]
    else:
        start = rng.uniform(0, 2 * pi)
        points = []
        for i in range(26):  # a little past where it began
            turn, wide = start + 2 * pi * i / 24, 0.75 + rng.uniform(-0.04, 0.04)
            points.append((cx + (w * wide + 2) * cos(turn), cy + (h * wide + 2) * sin(turn)))
    sx, sy, sw, sh = sheet

    def keep(v: float, low: float, size: float) -> float:
        return round(min(max(v, low + 1), low + size - 1), 2)

    return [(keep(px, sx, sw), keep(py, sy, sh)) for px, py in points]


def synth(seed: int, *, markups: int | None = None, flattened: float = 0.25,
          blank: float = 0.15, general: float = 0.1, drawn: float = 0.0) -> Synthetic:  # fmt: skip
    """A synthetic marked-up telecom room sheet, the same for the same ``seed``.

    Parameters
    ----------
    seed
        The seed; the generator draws only from its own ``random.Random(seed)``.
    markups
        How many markups; 6 to 16 by the seed when None.
    flattened
        The share of markups burned into the page, from 0 to 1.
    blank
        The share of the markups drawn round a part that say nothing.
    general
        The share of markups about no part (notes and text boxes on the sheet).
    drawn
        The share of the others that are an arrow to a part or a pen stroke round it, with nothing
        written. None by default.

    Returns
    -------
    Synthetic
        The marked PDF, its clean copy, the labels and the part map.

    Raises
    ------
    MarkupError
        If a share is not between 0 and 1, or ``markups`` is negative.
    """
    from ..draw.pdf import pdf_pages
    from ..draw.sheets import Project, Sheet, SheetSet, View
    from ..refsheets.layout import notice
    from .flat import flatten
    from .read import MarkupError
    from .write import add_markup, label_pages

    for name, share in (("flattened", flattened), ("blank", blank), ("general", general),
                        ("drawn", drawn)):  # fmt: skip
        if not 0 <= share <= 1:
            raise MarkupError(f"{name} is a share from 0 to 1, not {share}.")
    if markups is not None and markups < 0:
        raise MarkupError(f"markups can't be negative ({markups}).")
    rng = random.Random(seed)
    text_notice = notice()
    plan = _plan(rng)
    project = Project(f"Synthetic telecom room {seed}", number=f"SYN-{seed}",
                      client="Made-up client", firm="ictdesign.dev", stamps=(),
                      notice=text_notice, drawn="Synthetic")  # fmt: skip
    ss = SheetSet(project, [], "ARCH D", cover=False, index_number="")
    ss.sheets.append(Sheet("T-101", "Telecom room plan",
                           [View(plan, ss.split()[0], "fit", "Plan", "1")],
                           notes=["Synthetic drawing made for testing and training; "
                                  "not for construction."]))  # fmt: skip
    sheets = ss.pages()
    pmap = ss.part_map(sheets)
    clean = pdf_pages(sheets, title=f"{project.name} · {project.division}", outline=True,
                      invariant=True, part_map=pmap, keywords=(text_notice,),
                      subject="Synthetic marked-up sheet")  # fmt: skip
    clean = label_pages(clean, ["T-101"])
    page = next(p for p in pmap.pages if p.sheet == "T-101")
    sheet_box = page.views[0].box_mm if page.views else (0, 0, *page.size_mm)
    parts = list(page.parts)
    count = rng.randint(6, 16) if markups is None else markups
    start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    labels = []
    strokes: dict[int, list[tuple[float, float]]] = {}
    kinds, weights = list(_KINDS), list(_KINDS.values())
    for n in range(1, count + 1):
        author = rng.choice(_AUTHORS)
        status = rng.choice(_STATUSES)
        if not parts or rng.random() < general:
            kind = rng.choice(("text", "note"))
            intent, text = rng.choice(_GENERAL)
            x, y, w, h = sheet_box
            box = _place(rng, kind, (x + rng.uniform(0, w - 80), y + rng.uniform(0, h - 20),
                                     0, 0), sheet_box)  # fmt: skip
            labels.append(Label(n, page.index, kind, box, text, intent, "", None, author,
                                status, False))  # fmt: skip
            continue
        part = rng.choice(parts)
        if drawn and rng.random() < drawn:
            kind = rng.choice(("arrow", "pen"))
            stroke = _stroke(rng, kind, part.box_mm, sheet_box)
            xs, ys = zip(*stroke, strict=True)
            box = (min(xs), min(ys), round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2))
            strokes[n] = stroke
            labels.append(Label(n, page.index, kind, box, "", "", part.id, None, author, status,
                                False))  # fmt: skip
            continue
        kind = rng.choices(kinds, weights)[0]
        box = _place(rng, kind, part.box_mm, sheet_box)
        if kind in _AROUND and rng.random() < blank:
            text, intent, q = "", "", None
        else:
            text, intent, q = _comment(rng, part.id, part.kind)
        labels.append(Label(n, page.index, kind, box, text, intent, part.id, q, author,
                            status, False))  # fmt: skip
    flat_n = round(len(labels) * flattened)
    flat = set(rng.sample(range(len(labels)), flat_n))
    labels = [replace(m, flattened=i in flat) for i, m in enumerate(labels)]

    def put(pdf: bytes, m: Label) -> bytes:
        when = start + timedelta(minutes=17 * m.number)
        return add_markup(pdf, m.page, kind=m.kind, box_mm=m.box_mm, text=m.text,
                          points_mm=strokes.get(m.number, ()),
                          author=m.author, subject=_SUBJECTS[m.kind], status=m.status,
                          status_by="E. Designer" if m.status else "",
                          color="blue" if m.author == "M. Engineer" else "red",
                          created=when)  # fmt: skip

    pdf = clean
    for m in labels:
        if m.flattened:
            pdf = put(pdf, m)
    if flat:
        pdf = flatten(pdf)
    for m in labels:
        if not m.flattened:
            pdf = put(pdf, m)
    return Synthetic(seed, VERSION, pdf, clean, tuple(labels), pmap, text_notice)

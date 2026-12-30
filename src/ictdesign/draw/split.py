"""Split a plan too large for one sheet over several, with match lines and a key plan.

``split_plan`` takes the plan, the scale to print it at and the paper, and makes the sheets. It cuts
the plan into as few parts as fit, all of nearly one size: a cut moves aside a little to where it
goes through the fewest labels and parts. Each sheet shows its part, with a match line on each side
the plan continues on that names the sheet with the rest and links to it, and a key plan in the
title block with its part shaded.

>>> from ictdesign.draw import Drawing, Rect
>>> from ictdesign.draw.sheets import Project, SheetSet
>>> hall = Drawing(units="mm").add(Rect(0, 0, 90000, 20000, stroke="#000", width=50.0))
>>> ss = SheetSet(Project("Hall 1"), [], "A1")
>>> for s in split_plan(ss, hall, "1:50", "Floor plan", "T-101"):
...     print(s.number, s.title, [m.target for m in s.views[0].match_lines])
T-101 Floor plan, area A ['T-102']
T-102 Floor plan, area B ['T-101', 'T-103']
T-103 Floor plan, area C ['T-102']
>>> ss.sheets[0].key_areas
('area-A',)
"""

import math

from ..precision import COINCIDENT_MM
from ..units import MM_PER_IN
from .drawing import INK, MUTED, Drawing, dim_texts, shape_bounds
from .marks import MatchLine
from .shapes import Dim, Meta, Polygon, Rect, Text
from .sheets import NOTES_MM, Paper, Sheet, SheetError, SheetSet, View, parse_number
from .sheets import scale as read_scale
from .transform import Transform

__all__ = ["split_plan"]

Box = tuple[float, float, float, float]

_SIDE_MM = 6.0  # round a part, for what its match lines read
_EDGE_MM = 3.0  # round the whole plan
_TRIES = 48  # places tried for a cut
_ASIDE = 0.15  # how far a cut moves from even, as a share of the longest part
_LABEL = 50  # what it costs to cut through a label; any other shape costs 1
_MOST = 26  # parts, as they are lettered A to Z


def split_plan(
    out: SheetSet,
    plan: Drawing,
    scale: str,
    title: str,
    number: str,
    *,
    paper: Paper | str = "",
    crop: Box | None = None,
    turn_deg: float = 0.0,
    notes: bool | None = None,
) -> list[Sheet]:
    """Sheets that show a whole plan at a scale, added to a set.

    Parameters
    ----------
    out
        The set. It gets the sheets.
    plan
        The plan.
    scale
        The scale, such as ``"1:50"``.
    title
        What the sheets are called. When there are several, each adds its area's letter.
    number
        The first sheet's number, such as ``"T-101"``. The others follow it.
    paper
        The size of the sheets; the set's when empty.
    crop
        The part of the plan to show (x, y, width, height in its units); all of it when None.
    turn_deg
        How far to turn the plan, in quarter turns counterclockwise.
    notes
        Whether to leave the notes column free. None leaves it free when the plan has a legend.

    Returns
    -------
    list[Sheet]
        The sheets, a row of the plan at a time. A part with nothing in it has none.

    Raises
    ------
    SheetError
        The plan is empty or needs more than 26 sheets, the scale has no ratio, the turn isn't a
        quarter turn, or a number is taken.
    """
    if turn_deg % 90:
        raise SheetError(f"A split plan is turned by quarter turns, not {turn_deg:g} degrees.")
    ratio = read_scale(scale)
    if ratio.nts:
        raise SheetError("A plan is split at a scale, such as 1:50.")
    whole = View(plan, (0, 0, 1, 1), scale, title, crop=crop, turn_deg=turn_deg)
    frame = whole.frame()
    shown = _shown(whole.content(), frame)
    if not shown:
        raise SheetError("The plan has nothing in it to split.")
    if notes is None:
        notes = bool(plan.page_parts.get("legend"))
    probe = Sheet(number, title, paper=paper)
    x, y, w, h = out.on(probe).area
    if notes:
        w -= NOTES_MM + 10.0
    room = (w - 2 * _SIDE_MM, h - 2 * _SIDE_MM - View.TITLE_MM)
    if turn_deg % 180:
        room = room[::-1]
    k = ratio.ratio / (MM_PER_IN if plan.units == "in" else 1.0)
    fx, fy, fw, fh = frame
    if fw <= (w if not turn_deg % 180 else h - View.TITLE_MM) * k and (
            fh <= (h - View.TITLE_MM if not turn_deg % 180 else w) * k):  # fmt: skip
        xs, ys = [fx, fx + fw], [fy, fy + fh]  # it fits on one sheet
    else:
        if min(room) <= 0:
            raise SheetError("The paper has no room for a plan beside its title block.")
        if crop is None:  # a crop at the very edge would cut what a dimension there reads
            edge = _EDGE_MM * k
            fx, fy, fw, fh = fx - edge, fy - edge, fw + 2 * edge, fh + 2 * edge
        xs = _cuts(fx, fw, room[0] * k, [(b[0], b[2], n) for b, n in shown])
        ys = _cuts(fy, fh, room[1] * k, [(b[1], b[3], n) for b, n in shown])
    parts = {}
    for r in range(len(ys) - 1):
        for c in range(len(xs) - 1):
            part = (xs[c], ys[r], xs[c + 1] - xs[c], ys[r + 1] - ys[r])
            if any(_meets(b, part) for b, _ in shown):
                parts[c, r] = part
    if len(parts) > _MOST:
        raise SheetError(f"The plan needs {len(parts)} sheets at {ratio.label}: use a smaller "
                         "scale or larger paper.")  # fmt: skip
    numbers = _numbers(number, len(parts))
    if taken := sorted({s.number for s in out.sheets} & set(numbers)):
        raise SheetError(f"The set already has {', '.join(taken)}.")
    on = dict(zip(parts, numbers, strict=True))
    letters = dict(zip(parts, "ABCDEFGHIJKLMNOPQRSTUVWXYZ", strict=False))
    several = len(parts) > 1
    keyplan = _key_plan(whole, frame, parts, letters) if several else None
    sheets = []
    for at, part in parts.items():
        name = f"{title}, area {letters[at]}" if several else title
        view = View(plan, (x, y, w, h), scale, name, "1", crop=part if several else crop,
                    ref=on[at], match_lines=_match_lines(at, part, on),
                    turn_deg=turn_deg)  # fmt: skip
        areas = (f"area-{letters[at]}",) if several else ()
        sheets.append(Sheet(on[at], name, [view], paper=paper, keyplan=keyplan, key_areas=areas))
    out.sheets += sheets
    return sheets


def _shown(plan: Drawing, frame: Box) -> list[tuple[Box, int]]:
    """The boxes of what shows in ``frame``, as corners, each with what it costs to cut through:
    a label a lot and any other shape a little."""
    out = []
    for it, t, _ in plan.walk():
        b = shape_bounds(it, t, plan.font)
        if b is None or not _meets(b, frame):
            continue
        out.append((b, _LABEL if isinstance(it, Text) else 1))
        if not isinstance(it, Dim):
            continue
        for words, x, y, turn in dim_texts(it, plan.font):
            text = Text(x, y, words, it.size or plan.font, anchor="middle", rotate=turn)
            if at := shape_bounds(text, t, plan.font):
                out.append((at, _LABEL))
    return out


def _meets(b: Box, part: Box) -> bool:
    x, y, w, h = part
    return b[0] < x + w and b[2] > x and b[1] < y + h and b[3] > y


def _cuts(start: float, length: float, most: float, spans: list[tuple[float, float, int]]
          ) -> list[float]:  # fmt: skip
    """Where to cut a length into the fewest parts no longer than ``most``: near even, and clear of
    ``spans`` (from, to, cost) where there is a choice."""
    n = max(1, math.ceil(length / most - 1e-9))
    out = [start]
    for i in range(1, n):
        low = max(start + length - (n - i) * most, out[-1] + most * 0.1)
        high = min(out[-1] + most, start + length)
        even = out[-1] + (start + length - out[-1]) / (n - i + 1)
        low, high = max(low, even - most * _ASIDE), min(high, even + most * _ASIDE)
        tries = [low + (high - low) * j / _TRIES for j in range(_TRIES + 1)]
        # the edges of parts are where a plan is cut cleanly
        tries += [e for a, b, _ in spans for e in (a, b) if low <= e <= high]
        out.append(min((even, *tries), key=lambda at: (_cost(at, spans, most),
                                                       abs(at - even))))  # fmt: skip
    return [*out, start + length]


def _cost(at: float, spans: list[tuple[float, float, int]], most: float) -> float:
    """What a cut goes through, and a quarter as much for what it all but touches. A room or an
    aisle is the other way about: a match line crosses one, and doesn't run along its wall."""
    out, near = 0.0, most / 50
    for a, b, cost in spans:
        clear = most / 200 if cost == _LABEL else -COINCIDENT_MM  # letters need a gap
        if cost < _LABEL and b - a > most / 4:
            out += 2 * (min(abs(at - a), abs(at - b)) < near)
        elif a - clear < at < b + clear:
            out += cost
        elif a - near < at < b + near:
            out += cost / 4
    return out


def _numbers(first: str, count: int) -> list[str]:
    """``count`` sheet numbers from ``first`` on."""
    parse_number(first)
    digits = len(first) - len(first.rstrip("0123456789"))
    head, n = first[: len(first) - digits], int(first[len(first) - digits :])
    if len(str(n + count - 1)) > digits or (n + count - 1) // 100 != n // 100:
        raise SheetError(f"{count} sheets from {first} on run past the numbers of its series.")
    return [f"{head}{n + i:0{digits}d}" for i in range(count)]


def _match_lines(at: tuple[int, int], part: Box, on: dict[tuple[int, int], str]
                 ) -> tuple[MatchLine, ...]:  # fmt: skip
    """A line on each side of a part that has a neighbor."""
    c, r = at
    x, y, w, h = part
    right, foot = x + w, y + h
    sides = (((c, r - 1), (x, y), (right, y), "left"), ((c - 1, r), (x, y), (x, foot), "right"),
             ((c + 1, r), (right, y), (right, foot), "left"),
             ((c, r + 1), (x, foot), (right, foot), "right"))  # fmt: skip
    return tuple(MatchLine(on[next_], a, b, side="left" if side == "left" else "right")
                 for next_, a, b, side in sides if next_ in on)  # fmt: skip


def _key_plan(whole: View, frame: Box, parts: dict[tuple[int, int], Box],
              letters: dict[tuple[int, int], str]) -> Drawing:  # fmt: skip
    """The outline of a plan with its parts lettered, turned as the plan is with its letters
    upright."""
    _, _, fw, fh = frame
    turn = Transform.rotate(whole.turn_deg)
    across, down = (fh, fw) if whole.turn_deg % 180 else (fw, fh)
    k = max(across / 85.0, down / 45.0)
    small = Drawing(units=whole.drawing.units)
    for at, (x, y, w, h) in parts.items():
        (x0, y0), (x1, y1) = turn.apply(x, y), turn.apply(x + w, y + h)
        w, h = abs(x1 - x0), abs(y1 - y0)
        x, y, name = min(x0, x1), min(y0, y1), letters[at]
        size = min(4.0 * k, h * 0.6, w * 0.6)
        small.add(Rect(x, y, w, h, stroke=MUTED, width=0.18 * k, meta=Meta(id=f"area-{name}")),
                  Text(x + w / 2, y + h / 2, name, size, color=INK))  # fmt: skip
    outline = _outline(whole.content(), fw * fh)
    if outline:
        small.add(Polygon(tuple(turn.apply(*p) for p in outline), stroke=INK, width=0.35 * k))
    return small


def _outline(plan: Drawing, area: float) -> list[tuple[float, float]]:
    """The largest closed shape of a plan, when it is most of it: a building or a room."""
    best: list[tuple[float, float]] = []
    most = area * 0.4
    for it, t, _ in plan.walk():
        if isinstance(it, Rect):
            right, foot = it.x + it.w, it.y + it.h
            pts = [(it.x, it.y), (right, it.y), (right, foot), (it.x, foot)]
        elif isinstance(it, Polygon):
            pts = [(p[0], p[1]) for p in it.points]
        else:
            continue
        pts = [t.apply(*p) for p in pts]
        size = abs(sum(a[0] * b[1] - b[0] * a[1]
                       for a, b in zip(pts, [*pts[1:], pts[0]], strict=True))) / 2  # fmt: skip
        if size > most:
            best, most = pts, size
    return best

"""Sightlines over a seating rake: eye heights per row, the C-value each row's sightline clears
the eyes in front by, the risers a rake needs for a C-value, and the rows whose view of the
lowest image line is blocked.

A row's sightline runs from its eye to the point of focus, the lowest line of the image a
viewer must see. Its C-value is how far that line passes above the eyes of the row in front,
where it crosses them: with eyes ``E`` at horizontal distances ``x`` from the image and the
focus at height ``F``, row ``n`` clears row ``n - 1`` by
``F + (E[n] - F) * x[n - 1] / x[n] - E[n - 1]``. On a flat floor the rows clear the eyes in
front by far less than a head:

>>> flat = [Row("A", 3000), Row("B", 4000), Row("C", 5000)]
>>> c_values(flat, focus_mm=1300)
[None, 25.0, 20.0]

``rake`` finds the floor of each row for a C-value, each row raised so its sightline clears
the eyes in front by ``c_mm``, in steps of ``step_mm``:

>>> floors = rake([3000, 4000, 5000, 6000], focus_mm=1300, c_mm=120, step_mm=10)
>>> floors
[0.0, 130.0, 290.0, 480.0]
>>> raked = [Row(r, x, f) for r, x, f in zip("ABCD", [3000, 4000, 5000, 6000], floors)]
>>> c_values(raked, focus_mm=1300)
[None, 122.5, 122.0, 126.7]

``check`` reads the rows from a seating plan and a display (the focus is the image's bottom
edge) and reports rows whose sightline is ``blocked`` by the head in front (an error) and rows
under the least C-value (a warning), for seats in line or staggered:

>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> hall = Room("Lecture 0.10", rect(0, 0, 14000, 16000), type="lecture-hall", seats=160)
>>> plan = arrange(hall)
>>> screen = Display("Screen", Image.from_diagonal(diagonal_in=150), bottom_mm=1220)
>>> sorted({p.kind for p in check(plan, screen)})
['blocked']
>>> floors = rake(distances(plan, screen), focus_mm=1220, c_mm=120, step_mm=10)
>>> check(plan, screen, floors=floors)
[]

``section`` draws the rows in section with ``draw.section``: the floor and its risers, the
image on its wall, each row's eye and the head above it, and each sightline to the image's
bottom edge, stopped (dashed, in red) where a head is in its way, with its C-value
dimensioned over the eyes in front:

>>> d = section(plan, screen, floors=floors)
>>> sorted({it.style for it in d.items if getattr(it, "style", "")})
['eye', 'floor', 'head', 'image', 'sight', 'wall']
>>> "blocked" in {getattr(it, "style", "") for it in section(plan, screen).items}
True

Every value from practice or a standard is pending validation (#411).
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache
from itertools import pairwise
from math import ceil
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from .display import Display, viewing
from .problems import Problem
from .seating import SeatingPlan, _Frame

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


__all__ = [
    "Row",
    "SightlineError",
    "c_values",
    "check",
    "distances",
    "rake",
    "rows",
    "section",
]


class SightlineError(ICTDesignError):
    """Rows or a rake the library cannot work a sightline through."""


@dataclass(frozen=True, slots=True)
class Row:
    """A row of seats in section: its ``label``, the horizontal ``distance_mm`` from the image
    to its viewers' eyes, its ``floor_mm`` above the front floor and its viewers' ``eye_mm``
    above their floor."""

    label: str
    distance_mm: float
    floor_mm: float = 0.0
    eye_mm: float = 1200.0

    @property
    def eye_elevation_mm(self) -> float:
        return self.floor_mm + self.eye_mm


@cache
def _rule(staggered: bool) -> dict:
    slug = "staggered" if staggered else "in-line"
    return next(r for r in data.rows("av_seating", "sightline") if r["slug"] == slug)


def _ordered(rows_in: Sequence[Row]) -> list[Row]:
    out = sorted(rows_in, key=lambda r: r.distance_mm)
    if any(r.distance_mm <= 0 for r in out):
        raise SightlineError("Every row must be in front of the image (distance above zero).")
    return out


def c_values(rows_in: Sequence[Row], focus_mm: float) -> list[float | None]:
    """The C-value of each row, nearest the image first, in mm (None for the first row)."""
    ordered = _ordered(rows_in)
    out: list[float | None] = [None] if ordered else []
    for front, back in pairwise(ordered):
        line = focus_mm + (back.eye_elevation_mm - focus_mm) * front.distance_mm / back.distance_mm
        out.append(round(line - front.eye_elevation_mm, 1))
    return out


def rake(
    distances_mm: Sequence[float],
    *,
    focus_mm: float,
    c_mm: float,
    eye_mm: float | None = None,
    step_mm: float = 0.0,
) -> list[float]:
    """The floor of each row above the first, nearest first, for sightlines that clear the
    eyes in front by ``c_mm``, rounded up to ``step_mm`` (riser heights from a buildable unit).
    A row is never lower than the one in front."""
    eye = viewing().seated_eye_mm if eye_mm is None else eye_mm
    xs = sorted(distances_mm)
    if any(x <= 0 for x in xs):
        raise SightlineError("Every row must be in front of the image (distance above zero).")
    floors: list[float] = []
    for i, x in enumerate(xs):
        if i == 0:
            floors.append(0.0)
            continue
        e_front = floors[-1] + eye
        need = focus_mm + (e_front + c_mm - focus_mm) * x / xs[i - 1] - eye
        if step_mm > 0:
            need = float(ceil(round(need / step_mm, 6)) * step_mm)
        floors.append(round(max(need, floors[-1]), 1))
    return floors


def distances(plan: SeatingPlan, display: Display) -> list[float]:
    """The distance from the display's wall to each row of a seating plan, nearest first: the
    mean over the row's seats."""
    return [r.distance_mm for r in rows(plan, display)]


def rows(
    plan: SeatingPlan,
    display: Display,
    *,
    floors: Sequence[float] | None = None,
    eye_mm: float | None = None,
) -> list[Row]:
    """The rows of a seating plan in section from the display's wall, nearest first, with
    ``floors`` (one per row, nearest first; flat when None) and seated eye heights."""
    f = _Frame(plan.room, display.wall)
    eye = viewing().seated_eye_mm if eye_mm is None else eye_mm
    depth: dict[str, list[float]] = {}
    for s in plan.seats:
        depth.setdefault(s.row, []).append(f.local(s.position)[1])
    found = sorted(((sum(v) / len(v), k) for k, v in depth.items()))
    if floors is not None and len(floors) != len(found):
        raise SightlineError(f"Give one floor per row: {len(found)} rows, {len(floors)} floors.")
    return [
        Row(label, round(x, 1), 0.0 if floors is None else floors[i], eye)
        for i, (x, label) in enumerate(found)
    ]


def check(
    plan: SeatingPlan,
    display: Display,
    *,
    floors: Sequence[float] | None = None,
    staggered: bool = False,
) -> list[Problem]:
    """Rows whose sightline to the display's lowest image line is blocked by the head in front
    (an error) or clears the eyes in front by less than the least C-value (a warning)."""
    rule = _rule(staggered)
    section = rows(plan, display, floors=floors)
    out: list[Problem] = []
    room = plan.room.name
    for row, c in zip(section, c_values(section, display.bottom_mm), strict=True):
        if c is None:
            continue
        if c < rule["blocked_c_mm"]:
            out.append(Problem(
                "blocked",
                f"{room}, row {row.label}: its sightline to the bottom of {display.name} passes "
                f"{c:g} mm above the eyes in front, through the heads there (needs "
                f"{rule['min_c_mm']:g} mm).",
                refs=(room, display.name, row.label),
                source=rule["source"],
            ))  # fmt: skip
        elif c < rule["min_c_mm"]:
            out.append(Problem(
                "c-value",
                f"{room}, row {row.label}: C-value {c:g} mm, under the {rule['min_c_mm']:g} mm "
                f"for {rule['slug']} seats.",
                refs=(room, display.name, row.label),
                severity="warning",
                source=rule["source"],
            ))  # fmt: skip
    return out


_HEAD_WIDTH_MM = 180.0  # drawing only: the width of the head box above each eye


def section(
    plan: SeatingPlan,
    display: Display,
    *,
    floors: Sequence[float] | None = None,
    staggered: bool = False,
    vertical_scale: float = 1.0,
) -> "Drawing":
    """The rows of a seating plan in section from the display's wall, as a ``draw.Drawing``
    in mm, fitted: the floor stepping up at each row's ``floors`` (flat when None), the wall and
    the image on it, each row's eye and the head above it (as tall as the C-value under which
    a head blocks the view, for seats in line or ``staggered``), each sightline to the image's
    bottom edge, dashed and stopped where a head is in its way, and each C-value as a
    dimension over the eyes in front. ``vertical_scale`` stretches heights so a shallow rake
    reads; dimensions keep the real heights."""
    from ..draw import Drawing, Style, Text
    from ..draw.section import Section

    section_rows = rows(plan, display, floors=floors)
    if not section_rows:
        raise SightlineError(f"{plan.room.name} has no rows to draw in section.")
    head_mm = _rule(staggered)["blocked_c_mm"]
    focus = display.bottom_mm
    s = Section(vertical_scale=vertical_scale)
    d = Drawing(
        title=f"{plan.room.name}: sightlines to {display.name}",
        stroke=12,
        font=110,
        styles={
            "floor": Style(stroke="#444444", width=24),
            "wall": Style(stroke="#8a8a8a", width=24),
            "image": Style(stroke="#1f5fa8", width=60),
            "eye": Style(fill="#ffffff", stroke="#333333"),
            "head": Style(stroke="#8a8a8a"),
            "sight": Style(stroke="#2e7d32"),
            "blocked": Style(stroke="#c62828", dash=True),
        },
    )
    xs = [r.distance_mm for r in section_rows]
    edges = [(a + b) / 2 for a, b in pairwise(xs)]
    back = xs[-1] + (xs[-1] - edges[-1] if edges else xs[-1] / 4)
    floor = [(0.0, section_rows[0].floor_mm)]
    for edge, row, nxt in zip(edges, section_rows, section_rows[1:], strict=False):
        floor += [(edge, row.floor_mm), (edge, nxt.floor_mm)]
    floor.append((back, section_rows[-1].floor_mm))
    top = display.bottom_mm + display.image.height_mm
    d.add(
        s.profile(floor, style="floor"),
        s.profile([(0, 0), (0, max(plan.room.ceiling_mm, top))], style="wall"),
        s.profile([(0, focus), (0, top)], style="image"),
    )
    half = _HEAD_WIDTH_MM / 2
    heads = [
        (
            r.distance_mm - half,
            r.eye_elevation_mm,
            r.distance_mm + half,
            r.eye_elevation_mm + head_mm,
        )
        for r in section_rows
    ]
    label_z = min(r.floor_mm for r in section_rows) - 250 / vertical_scale
    for i, (row, c) in enumerate(zip(section_rows, c_values(section_rows, focus), strict=True)):
        eye = (row.distance_mm, row.eye_elevation_mm)
        blockers = heads[:i] if head_mm > 0 else []
        ray, hit = s.ray(eye, (0.0, focus), obstacles=blockers, style="sight")
        if hit is not None:
            ray = replace(ray, style="blocked")
        d.add(ray, s.mark(*eye, 45, style="eye"))
        if head_mm > 0:
            a, b, x2, e = heads[i]
            d.add(s.profile([(a, b), (x2, b), (x2, e), (a, e), (a, b)], style="head"))
        d.add(Text(*s.page(row.distance_mm, label_z), f"Row {row.label}", 110))
        if c is not None:
            front = section_rows[i - 1]
            crossing = front.eye_elevation_mm + c
            d.add(s.level(front.distance_mm, front.eye_elevation_mm, crossing, offset=-200))
    return d.fit(300)

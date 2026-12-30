"""Loudspeakers for A/V rooms: ceiling loudspeaker coverage at ear height, spacing on a square
or hexagonal grid, the direct sound level each listener hears, how evenly a layout covers the
room, and a coverage plot.

A ceiling loudspeaker covers a cone. At ear height, ``coverage_deg`` (the included angle at
whose edge the level is 6 dB under the axis) gives a circle whose radius grows with the
distance down from the ceiling. A 6.5 in loudspeaker in a 2.7 m ceiling, over seated ears at
1.2 m:

>>> sp = speaker("ceiling-6in")
>>> coverage_radius_mm(2700, sp)
2142.2
>>> spacing_mm(2700, sp), spacing_mm(2700, sp, overlap="edge", grid="hexagonal")
(3029.5, 4284.4)

``layout`` spaces loudspeakers over a room on that grid, centered, and ``check`` works out the
direct level at every listening point (each seat of a seating plan, or a grid over the floor
clear of the walls), summed over every loudspeaker, and measures it against a target:

>>> from ictdesign.av.rooms import Room
>>> from ictdesign.spaces.floor import rect
>>> room = Room("Training 1.20", rect(0, 0, 9000, 12000), type="training")
>>> speakers = layout(room, sp, power_w=1)
>>> len(speakers), speakers[0].name, speakers[0].position
(12, 'SPK-1', (1470.5, 1455.8))
>>> cov = coverage(room, speakers)
>>> cov.min_spl_db, cov.max_spl_db, cov.variation_db
(81.3, 85.7, 4.4)
>>> check(room, speakers)
[]

Spaced edge to edge on a hexagonal grid the same room needs fewer loudspeakers, and the level
between them falls away too far for speech:

>>> sparse = layout(room, sp, overlap="edge", grid="hexagonal")
>>> len(sparse)
10
>>> [str(p) for p in check(room, sparse)]  # doctest: +NORMALIZE_WHITESPACE
['error (coverage-uniformity): Training 1.20: the direct level varies 7.4 dB over the
 listening area (78.2 to 85.6 dB), over the 6 dB speech reinforcement and program allows.
 Space the loudspeakers closer (minimum overlap).']

Levels are direct sound only, from the inverse square law and a planning model of the
loudspeaker's directivity (6 dB down at the edge of its coverage angle, falling with the
square of the angle off axis); room reflections raise them and even them out. A detailed
prediction with measured polar data belongs in a dedicated acoustic tool. Every value is
pending validation (#411).
"""

from dataclasses import dataclass
from functools import cache
from math import atan, ceil, degrees, hypot, log10, radians, sqrt, tan
from typing import TYPE_CHECKING, Literal

from .. import data
from ..errors import ICTDesignError
from ..geometry.plan import Point, bounding_box, inside
from ..precision import EPS
from .display import viewing
from .problems import Problem
from .rooms import Room
from .seating import SeatingPlan

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


__all__ = [
    "AudioError",
    "Coverage",
    "Listener",
    "Overlap",
    "PlacedSpeaker",
    "Speaker",
    "Target",
    "check",
    "coverage",
    "coverage_plot",
    "coverage_radius_mm",
    "layout",
    "off_axis_db",
    "overlap",
    "overlaps",
    "spacing_mm",
    "speaker",
    "speakers",
    "spl_db",
    "target",
    "targets",
]

_EDGE_DB = -6.0  # the level at the edge of the coverage angle, under the axis
_FLOOR_DB = -24.0  # the planning model's least level off axis
Grid = Literal["square", "hexagonal"]


class AudioError(ICTDesignError):
    """A loudspeaker, layout or target the library cannot make sense of."""


# --- data ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Speaker:
    """A loudspeaker class: its ``sensitivity_db`` (1 W at 1 m on axis), ``coverage_deg``
    (included angle, 6 dB down at its edge), ``max_power_w`` and constant-voltage
    ``taps_w``."""

    slug: str
    name: str
    sensitivity_db: float
    coverage_deg: float
    max_power_w: float
    taps_w: tuple[float, ...]
    source: str


@dataclass(frozen=True, slots=True)
class Overlap:
    """A spacing pattern: the spacing as a multiple of the coverage radius on a square grid
    (``square_multiple``) and a hexagonal one (``hexagonal_multiple``)."""

    slug: str
    name: str
    square_multiple: float
    hexagonal_multiple: float
    source: str


@dataclass(frozen=True, slots=True)
class Target:
    """What a layout is checked against for a use: the ``overlap`` it is spaced by, the most
    the direct level may vary (``max_variation_db``) and the least level at any listener
    (``min_spl_db``)."""

    slug: str
    name: str
    overlap: str
    max_variation_db: float
    min_spl_db: float
    source: str


@cache
def _speakers() -> dict[str, Speaker]:
    out = {}
    for r in data.rows("av_speakers", "speaker"):
        out[r["slug"]] = Speaker(r["slug"], r["name"], float(r["sensitivity_db"]),
                                 float(r["coverage_deg"]), float(r["max_power_w"]),
                                 tuple(float(t) for t in r["taps_w"]), r["source"])  # fmt: skip
    return out


@cache
def _overlaps() -> dict[str, Overlap]:
    rows = data.rows("av_speakers", "overlap")
    return {r["slug"]: Overlap(r["slug"], r["name"], float(r["square_multiple"]),
                               float(r["hexagonal_multiple"]), r["source"])
            for r in rows}  # fmt: skip


@cache
def _targets() -> dict[str, Target]:
    return {r["slug"]: Target(r["slug"], r["name"], r["overlap"], float(r["max_variation_db"]),
                              float(r["min_spl_db"]), r["source"])
            for r in data.rows("av_speakers", "target")}  # fmt: skip


def _find(found: dict, slug: str, what: str):
    try:
        return found[slug]
    except KeyError:
        raise AudioError(f"Unknown {what} “{slug}”; one of {', '.join(found)}.") from None


def speakers() -> list[Speaker]:
    """Every loudspeaker class in ``data/av_speakers.toml``."""
    return list(_speakers().values())


def speaker(slug: str) -> Speaker:
    """A loudspeaker class by its slug, such as ``"ceiling-6in"``."""
    return _find(_speakers(), slug, "loudspeaker")


def overlaps() -> list[Overlap]:
    """Every spacing pattern: ``edge``, ``minimum`` and ``center``."""
    return list(_overlaps().values())


def overlap(slug: str) -> Overlap:
    """A spacing pattern by its slug."""
    return _find(_overlaps(), slug, "overlap")


def targets() -> list[Target]:
    """Every coverage target: ``speech``, ``paging`` and ``critical``."""
    return list(_targets().values())


def target(slug: str) -> Target:
    """A coverage target by its slug."""
    return _find(_targets(), slug, "coverage target")


# --- coverage and spacing --------------------------------------------------------------------


def _ear_mm(ear_mm: float | None) -> float:
    return viewing().seated_eye_mm if ear_mm is None else ear_mm


def coverage_radius_mm(ceiling_mm: float, sp: Speaker, *, ear_mm: float | None = None) -> float:
    """The radius of a ceiling loudspeaker's coverage circle at ear height (seated, by
    default): the drop from the ceiling times the tangent of half its coverage angle."""
    drop = ceiling_mm - _ear_mm(ear_mm)
    if drop <= 0:
        raise AudioError(f"A ceiling at {ceiling_mm:g} mm is not above the ears.")
    return round(drop * tan(radians(sp.coverage_deg / 2)), 1)


def spacing_mm(
    ceiling_mm: float,
    sp: Speaker,
    *,
    overlap: str = "minimum",
    grid: Grid = "square",
    ear_mm: float | None = None,
) -> float:
    """The distance between neighboring loudspeakers for a spacing pattern on a ``square``
    or ``hexagonal`` grid."""
    pattern = _find(_overlaps(), overlap, "overlap")
    if grid not in ("square", "hexagonal"):
        raise AudioError(f"A grid is 'square' or 'hexagonal', not {grid!r}.")
    factor = pattern.square_multiple if grid == "square" else pattern.hexagonal_multiple
    return round(coverage_radius_mm(ceiling_mm, sp, ear_mm=ear_mm) * factor, 1)


@dataclass(frozen=True, slots=True)
class PlacedSpeaker:
    """A loudspeaker in a room: its ``name``, ``position`` in plan (mm), its class, the
    ``power_w`` it is driven at (its tap on a constant-voltage line) and its height (None: the
    room's ceiling)."""

    name: str
    position: Point
    speaker: Speaker
    power_w: float = 1.0
    height_mm: float | None = None

    def __post_init__(self):
        if self.power_w <= 0:
            raise AudioError(f"{self.name}: drive a loudspeaker at a power above zero.")


def layout(
    room: Room,
    sp: Speaker,
    *,
    overlap: str = "minimum",
    grid: Grid = "square",
    ear_mm: float | None = None,
    power_w: float = 1.0,
    prefix: str = "SPK",
) -> list[PlacedSpeaker]:
    """Loudspeakers spaced over a room's ceiling on a grid, centered in the room's extent and
    kept inside its outline, numbered row by row from the room's lowest corner."""
    s = spacing_mm(room.ceiling_mm, sp, overlap=overlap, grid=grid, ear_mm=ear_mm)
    x0, y0, x1, y1 = bounding_box(room.outline)
    dy = s if grid == "square" else s * sqrt(3) / 2
    ny = max(ceil((y1 - y0) / dy - EPS), 1)
    out: list[PlacedSpeaker] = []
    across = max(ceil((x1 - x0) / s - EPS), 1)
    for j in range(ny):
        y = y0 + (y1 - y0 - (ny - 1) * dy) / 2 + j * dy
        # A hexagonal grid's odd rows hold one loudspeaker fewer, centered, so they sit half a
        # spacing over from the rows either side.
        nx = across - 1 if grid == "hexagonal" and j % 2 and across > 1 else across
        for i in range(nx):
            x = x0 + (x1 - x0 - (nx - 1) * s) / 2 + i * s
            p = (round(x, 1), round(y, 1))
            if inside(p, room.outline):
                out.append(PlacedSpeaker(f"{prefix}-{len(out) + 1}", p, sp, power_w))
    return out


def off_axis_db(sp: Speaker, angle_deg: float) -> float:
    """The level off the loudspeaker's axis by ``angle_deg``, relative to the axis: 6 dB down
    at the edge of the coverage angle, falling with the square of the angle, never under the
    planning floor of 24 dB down."""
    half = sp.coverage_deg / 2
    return round(max(_EDGE_DB * (angle_deg / half) ** 2, _FLOOR_DB), 2)


def spl_db(s: PlacedSpeaker, point: Point, ceiling_mm: float, *, ear_mm: float | None = None,
           ) -> float:  # fmt: skip
    """The direct level one loudspeaker gives at a listener's ear at ``point``: sensitivity,
    plus its power in dB over 1 W, less the inverse square law over the distance, less the
    off-axis loss."""
    drop = (s.height_mm if s.height_mm is not None else ceiling_mm) - _ear_mm(ear_mm)
    across = hypot(point[0] - s.position[0], point[1] - s.position[1])
    d_m = max(hypot(across, drop), 1.0) / 1000
    angle = degrees(atan(across / drop)) if drop > 0 else 90.0
    level = s.speaker.sensitivity_db + 10 * log10(s.power_w) - 20 * log10(d_m)
    return level + off_axis_db(s.speaker, angle)


def _sum_db(levels: list[float]) -> float:
    return 10 * log10(sum(10 ** (lv / 10) for lv in levels))


@dataclass(frozen=True, slots=True)
class Listener:
    """A listening point: its ``label`` (a seat's, or its grid cell's), its ``position`` and
    the direct level summed over every loudspeaker (``spl_db``)."""

    label: str
    position: Point
    spl_db: float


@dataclass(frozen=True, slots=True)
class Coverage:
    """The direct level at every listening point of a room, on a grid ``cell_mm`` apart (or at
    its seats, when ``cell_mm`` is None)."""

    room: Room
    listeners: tuple[Listener, ...]
    cell_mm: float | None
    ear_mm: float

    @property
    def min_spl_db(self) -> float:
        return round(min(p.spl_db for p in self.listeners), 1)

    @property
    def max_spl_db(self) -> float:
        return round(max(p.spl_db for p in self.listeners), 1)

    @property
    def variation_db(self) -> float:
        """The highest level less the lowest, over the listening area."""
        return round(self.max_spl_db - self.min_spl_db, 1)


def _grid_points(room: Room, cell_mm: float, margin_mm: float) -> list[tuple[str, Point]]:
    x0, y0, x1, y1 = bounding_box(room.outline)
    out = []
    nx, ny = ceil((x1 - x0) / cell_mm), ceil((y1 - y0) / cell_mm)
    for j in range(ny):
        for i in range(nx):
            p = (x0 + (i + 0.5) * cell_mm, y0 + (j + 0.5) * cell_mm)
            near_wall = (p[0] - x0 < margin_mm or x1 - p[0] < margin_mm
                         or p[1] - y0 < margin_mm or y1 - p[1] < margin_mm)  # fmt: skip
            if not near_wall and inside(p, room.outline):
                out.append((f"{i},{j}", p))
    return out


def coverage(
    room: Room,
    placed: list[PlacedSpeaker],
    *,
    seats: SeatingPlan | None = None,
    cell_mm: float = 500.0,
    margin_mm: float = 1000.0,
    ear_mm: float | None = None,
) -> Coverage:
    """The direct level at each listener: at every seat of ``seats``, or at the center of each
    ``cell_mm`` cell of the floor at least ``margin_mm`` from the walls."""
    if not placed:
        raise AudioError(f"{room.name}: place at least one loudspeaker.")
    ear = _ear_mm(ear_mm)
    points = ([(s.label, s.position) for s in seats.seats] if seats is not None
              else _grid_points(room, cell_mm, margin_mm))  # fmt: skip
    if not points:
        raise AudioError(f"{room.name}: no listening points; use a smaller margin or cell.")
    listeners = tuple(
        Listener(label, p, round(_sum_db([spl_db(s, p, room.ceiling_mm, ear_mm=ear)
                                         for s in placed]), 2))
        for label, p in points
    )  # fmt: skip
    return Coverage(room, listeners, None if seats is not None else cell_mm, ear)


def check(
    room: Room,
    placed: list[PlacedSpeaker],
    *,
    use: str = "speech",
    seats: SeatingPlan | None = None,
    ear_mm: float | None = None,
) -> list[Problem]:
    """What is wrong with a loudspeaker layout for a ``use``: a loudspeaker outside the room,
    driven past its rating or on a tap it doesn't have, a level that varies more over the
    listening area than the use allows, and listeners under its least level."""
    goal = target(use)
    out: list[Problem] = []
    for s in placed:
        if not inside(s.position, room.outline):
            out.append(Problem("speaker-outside", f"{room.name}: {s.name} is outside the room.",
                               refs=(room.name, s.name)))  # fmt: skip
        if s.power_w > s.speaker.max_power_w + EPS:
            out.append(Problem(
                "speaker-power",
                f"{room.name}: {s.name} is driven at {s.power_w:g} W, over the "
                f"{s.speaker.max_power_w:g} W its class takes.",
                refs=(room.name, s.name),
                source=s.speaker.source,
            ))  # fmt: skip
        elif s.power_w not in s.speaker.taps_w and s.power_w != 1.0:
            taps = ", ".join(f"{t:g}" for t in s.speaker.taps_w)
            out.append(Problem(
                "speaker-tap",
                f"{room.name}: {s.name} at {s.power_w:g} W is not one of its taps ({taps} W).",
                refs=(room.name, s.name),
                severity="warning",
                source=s.speaker.source,
            ))  # fmt: skip
    if out or not placed:
        return out
    cov = coverage(room, placed, seats=seats, ear_mm=ear_mm)
    if cov.variation_db > goal.max_variation_db + EPS:
        closer = overlap(goal.overlap).name.lower()
        out.append(Problem(
            "coverage-uniformity",
            f"{room.name}: the direct level varies {cov.variation_db:g} dB over the listening "
            f"area ({cov.min_spl_db:g} to {cov.max_spl_db:g} dB), over the "
            f"{goal.max_variation_db:g} dB {goal.name.lower()} allows. Space the loudspeakers "
            f"closer ({closer}).",
            refs=(room.name,),
            source=goal.source,
        ))  # fmt: skip
    quiet = [p.label for p in cov.listeners if p.spl_db < goal.min_spl_db - EPS]
    if quiet:
        out.append(Problem(
            "coverage-level",
            f"{room.name}: {len(quiet)} listening points under {goal.min_spl_db:g} dB, the "
            f"least {goal.name.lower()} needs (lowest {cov.min_spl_db:g} dB). Raise the taps "
            "or add loudspeakers.",
            refs=(room.name, *quiet[:5]),
            source=goal.source,
        ))  # fmt: skip
    return out


# --- drawing ---------------------------------------------------------------------------------

#: Fills for the bands under the loudest point, nearest first: one blue ramp, darker louder.
BAND_COLORS = ("#0e3d7e", "#1b64be", "#338ced", "#84b9f3")
UNDER_COLOR = "#f18a59"  # under the use's least level, or past the last band


def coverage_plot(
    cov: Coverage, placed: list[PlacedSpeaker], *, use: str = "speech", step_db: float = 2.0
) -> "Drawing":
    """The coverage drawn in plan, as a fitted ``draw.Drawing`` in mm: each listening cell
    (or seat) filled by how far its level is under the loudest point, in ``step_db`` bands,
    cells under the use's least level marked, the room's walls with its doors swinging, each
    loudspeaker with its coverage circle at ear height and its name, and a legend."""
    from ..draw import Circle, Drawing, Rect, Text
    from ..spaces.walls import plan_shapes

    goal = target(use)
    room = cov.room
    d = Drawing(units="mm", stroke=20, font=250, title=f"{room.name}: loudspeaker coverage")
    top = cov.max_spl_db
    size = cov.cell_mm or 450.0
    for p in cov.listeners:
        k = max(int((top - p.spl_db) // step_db), 0)  # the loudest rounds to top
        fill = (UNDER_COLOR if p.spl_db < goal.min_spl_db or k >= len(BAND_COLORS)
                else BAND_COLORS[k])  # fmt: skip
        d.add(Rect(p.position[0] - size / 2, p.position[1] - size / 2, size, size, fill=fill,
                   stroke="none", width=0, layer="notes"))  # fmt: skip
    d.add(*plan_shapes(room.walls, room.openings))
    for s in placed:
        r = coverage_radius_mm(s.height_mm or room.ceiling_mm, s.speaker, ear_mm=cov.ear_mm)
        d.add(Circle(*s.position, r, stroke="#0b0b0b", width=12, fill="none", dash=True,
                     layer="notes"))  # fmt: skip
        d.add(Circle(*s.position, 120, stroke="#0b0b0b", width=20, fill="#ffffff",
                     layer="notes"))  # fmt: skip
        d.add(Text(s.position[0], s.position[1] - 220, s.name, 180, layer="notes"))
    x0 = bounding_box(room.outline)[0]
    # Below everything drawn, coverage circles reaching past the walls included.
    y = (d.bounds() or (0, 0, 0, 0))[3] + 600
    d.add(Text(x0, y, f"{room.name} · direct level at {cov.ear_mm:g} mm · {cov.min_spl_db:g} "
               f"to {cov.max_spl_db:g} dB ({cov.variation_db:g} dB spread; "
               f"{goal.name.lower()} allows {goal.max_variation_db:g})", 220,
               anchor="start"))  # fmt: skip
    labels = [f"{top - k * step_db:g} to {top - (k + 1) * step_db:g} dB"
              for k in range(len(BAND_COLORS))]  # fmt: skip
    labels.append(f"Under {max(top - len(BAND_COLORS) * step_db, goal.min_spl_db):g} dB")
    for k, (fill, text) in enumerate(zip((*BAND_COLORS, UNDER_COLOR), labels, strict=True)):
        lx = x0 + k * 2600
        d.add(Rect(lx, y + 350, 300, 300, fill=fill, stroke="#0b0b0b", width=10))
        d.add(Text(lx + 400, y + 600, text, 180, anchor="start"))
    note = (
        "Dashed circle: each loudspeaker's coverage (6 dB down) at ear height. Levels are "
        "direct sound at 1 W unless tapped higher."
    )
    if any(o.kind == "door" for o in room.openings):
        note += " Arc: door swing."
    d.add(Text(x0, y + 1150, note, 180, anchor="start"))
    return d.fit(400)

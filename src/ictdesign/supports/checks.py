"""The loads on a strut frame, what is over its rating, and what the structure must hold.

``analyze`` takes a ``Frame`` and the ``Load``s on its members, and follows them up through
joints and rods to the structure. Each member is worked out as one continuous beam on all its
supports, so a middle hanger gets its full share, and an end past a hanger is a cantilever. A
support that would have to push down goes slack, and the member is worked out on the others:

>>> from ictdesign.supports.frames import Tier, trapeze
>>> t = trapeze("T1", [Tier(3000, 600)], top_mm=4000)
>>> r = analyze(t, [Load("tier-1", 90, 127, 727)])
>>> [(a.name, a.load_kg, a.rated_kg) for a in r.anchors]
[('rod-1', 46.7, 149.7), ('rod-2', 46.7, 149.7)]
>>> r.problems
()

An overloaded part is a ``Problem`` that says by how much:

>>> r = analyze(t, [Load("tier-1", 320, 127, 727)])
>>> for p in r.problems:
...     print(p)
error (anchor-load): rod-1: the beam clamp holds 161.7 kg, over its 149.7 kg rating.
error (anchor-load): rod-2: the beam clamp holds 161.7 kg, over its 149.7 kg rating.

Checked: each member's bending (with its holes and its length between supports, unless it is
``braced``), sag, and the welds of a double channel; channel nuts in pull-out; rods and anchors
in tension; posts in compression, and the slip of a member's nuts down them. Not checked:
sideways and seismic loads, twisting, other slip along the channel, the channel crushing at a rod's
washer, prying in the anchor, and the building's own structure.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise

from ..parts.assembly import Placement
from ..precision import at_least, fmt, within
from ..problems import Problem
from .frames import Frame, Joint, Member, Post
from .strut import (
    G_N_PER_KG,
    SupportError,
    anchor,
    anchor_for,
    column_load_kg,
    hole_factor,
    lateral_factor,
    nut,
    rod,
    sag_ratio_default,
)

__all__ = ["NOT_CHECKED", "Load", "Check", "AnchorLoad", "FootLoad", "Rating", "FrameResult",
           "SCHEDULE_HEADER", "analyze", "check_anchors", "anchor_schedule", "continuous_mm",
           "most_mm"]  # fmt: skip

SCHEDULE_HEADER = ("Frame", "Anchor", "Type", "X (mm)", "Y (mm)", "Z (mm)", "Load (kg)",
                   "Rated (kg)")  # fmt: skip

NOT_CHECKED = (
    "earthquakes, and any other push from the side",
    "bracing",
    "channel nuts slipping along the strut, and the strut twisting",
    "the building the anchors hold to",
)
"""What no check of a frame covers, for the structural engineer."""
_FEET = "the floor or cabinet under the posts, and what fixes their bases to it"
_PIECES = 8  # beam elements between one support or load and the next


@dataclass(frozen=True, slots=True)
class Load:
    """``kg`` on a member: at the point ``start_mm`` along it, or spread evenly from
    ``start_mm`` to ``end_mm``. ``name`` says what it is."""

    member: str
    kg: float
    start_mm: float
    end_mm: float | None = None
    name: str = ""

    def __post_init__(self):
        if self.kg < 0:
            raise SupportError(f"{self.member}: a load must not be negative.")
        if self.end_mm is not None and self.end_mm <= self.start_mm:
            raise SupportError(f"{self.member}: a spread load must end after it starts.")


@dataclass(frozen=True, slots=True)
class Check:
    """One thing checked on a part: ``kind`` (``bending``, ``sag``, ``weld``, ``nut-pull-out``,
    ``nut-slip``, ``rod-load`` or ``post``), its ``value`` and ``limit`` in ``unit``."""

    part: str
    kind: str
    value: float
    limit: float
    unit: str

    @property
    def used_pct(self) -> float:
        """The value as a percentage of its limit."""
        return round(self.value / self.limit * 100, 1)


@dataclass(frozen=True, slots=True)
class AnchorLoad:
    """What one anchor holds, straight down, and what it is rated for: the hanger or seat it
    is for, its anchor type, and where it is in the frame's coordinates."""

    name: str
    anchor: str
    x_mm: float
    y_mm: float
    z_mm: float
    load_kg: float
    rated_kg: float


@dataclass(frozen=True, slots=True)
class FootLoad:
    """What one post puts on what it stands on, straight down, its own weight included."""

    name: str
    stands_on: str
    x_mm: float
    y_mm: float
    z_mm: float
    load_kg: float


@dataclass(frozen=True, slots=True)
class FrameResult:
    """A frame's loads worked out: every ``Check``, every ``AnchorLoad``, the problems, the
    ``FootLoad`` of each post, and what was left ``unchecked``. No problems doesn't mean that it is
    safe to build. ``ratings`` has the load that each pathway of a layout counted at
    (``pathways.trapezes``)."""

    frame: str
    checks: tuple[Check, ...]
    anchors: tuple[AnchorLoad, ...]
    problems: tuple[Problem, ...]
    unchecked: tuple[str, ...] = NOT_CHECKED
    ratings: tuple[Rating, ...] = ()
    feet: tuple[FootLoad, ...] = ()


@dataclass(frozen=True, slots=True)
class _Hold:
    """A point ``at_mm`` along a member where the rod, seat or member named ``to`` holds it: for
    a joint, ``on_at_mm`` along that member."""

    at_mm: float
    to: str
    joint: Joint | None = None
    on_at_mm: float = 0.0


@dataclass(frozen=True, slots=True)
class _Beam:
    """A solved beam: node positions, downward sag and moments there, and its reactions."""

    x_mm: list[float]
    sag_mm: list[float]
    moment_nmm: list[float]
    reactions_n: list[float]


@dataclass(frozen=True, slots=True)
class Rating:
    """The load in each meter of a pathway that its supports were checked for, without the
    pathway's own weight (``own_kg_per_m``). ``given`` says that it is the maker's or the planned
    cables', and not the typical rating of its kind at its usual support span, which closer supports
    and stronger trays raise."""

    pathway: str
    kg_per_m: float
    given: bool
    own_kg_per_m: float = 0.0


def continuous_mm(at_mm: Sequence[float], start_mm: float, end_mm: float) -> list[float]:
    """The length of an even load that each support holds under a rail that runs on over them all.

    It is by the three-moment equation, with the load from ``start_mm`` to ``end_mm``. The middle
    one of three takes 1.25 times the halfway share:

    >>> [round(v, 1) for v in continuous_mm([0, 1000, 2000], 0, 2000)]
    [375.0, 1250.0, 375.0]

    Parameters
    ----------
    at_mm
        Where the supports are, in order, each at a place of its own.
    start_mm, end_mm
        The load's ends, past the first and the last support or at them.

    Returns
    -------
    list[float]
        A length for each support. They add up to the whole.
    """
    if len(at_mm) < 2:
        return [end_mm - start_mm] * len(at_mm)
    gaps = [b - a for a, b in pairwise(at_mm)]
    first, last = at_mm[0] - start_mm, end_mm - at_mm[-1]
    n = len(at_mm)
    # The bending over each support, for a load of 1 a millimeter: known at the two ends.
    a = [[0.0] * n for _ in range(n)]
    b = [0.0] * n
    a[0][0] = a[-1][-1] = 1.0
    b[0], b[-1] = -(first**2) / 2, -(last**2) / 2
    for i in range(1, n - 1):
        p, q = gaps[i - 1], gaps[i]
        a[i][i - 1 : i + 2] = [p, 2 * (p + q), q]
        b[i] = -(p**3 + q**3) / 4
    m = _solve(a, b, 2)
    out = [first, *[0.0] * (n - 2), last]
    for i, gap in enumerate(gaps):
        out[i] += gap / 2 + (m[i + 1] - m[i]) / gap
        out[i + 1] += gap / 2 + (m[i] - m[i + 1]) / gap
    return out


def most_mm(at_mm: Sequence[float], start_mm: float, end_mm: float) -> list[float]:
    """The length of an even load to check each support for.

    It is from halfway to the support before it to halfway to the next, or its share of a rail that
    runs on (``continuous_mm``) if that is more. A splice near a support may let the rail bend there
    or hold it straight, so either can be the true one.

    >>> most_mm([0, 1000, 2000], 0, 2000)
    [500.0, 1250.0, 500.0]

    Parameters
    ----------
    at_mm, start_mm, end_mm
        As for ``continuous_mm``.

    Returns
    -------
    list[float]
        A length for each support. They add up to more than the whole.
    """
    mids = [start_mm, *((a + b) / 2 for a, b in pairwise(at_mm)), end_mm]
    halves = [float(b - a) for a, b in pairwise(mids)] if at_mm else []
    if any(b - a < 1 for a, b in pairwise(at_mm)):
        return halves
    return [max(a, b) for a, b in zip(halves, continuous_mm(at_mm, start_mm, end_mm), strict=True)]


def _solve(a: list[list[float]], b: list[float], band: int) -> list[float]:
    """The solution of a symmetric positive definite banded system, by elimination."""
    n = len(b)
    for i in range(n):
        for r in range(i + 1, min(n, i + band)):
            f = a[r][i] / a[i][i]
            if f:
                for c in range(i, min(n, i + band)):
                    a[r][c] -= f * a[i][c]
                b[r] -= f * b[i]
    out = [0.0] * n
    for i in reversed(range(n)):
        rest = sum(a[i][c] * out[c] for c in range(i + 1, min(n, i + band)))
        out[i] = (b[i] - rest) / a[i][i]
    return out


def _beam(length_mm: float, ei_nmm2: float, supports_mm: Sequence[float],
          points: Sequence[tuple[float, float]],
          spreads: Sequence[tuple[float, float, float]]) -> _Beam:  # fmt: skip
    """A continuous beam on rigid supports, by the stiffness method. ``points`` are (at, N) and
    ``spreads`` (start, end, N per mm), both downward."""
    marks = {0.0, length_mm, *supports_mm, *(at for at, _ in points)}
    marks |= {v for s, e, _ in spreads for v in (s, e)}
    stops: list[float] = []
    for v in sorted(marks):
        if not stops or v - stops[-1] > 0.01:
            stops.append(v)
    x = [stops[0]]
    for s, e in pairwise(stops):
        x += [s + (e - s) * k / _PIECES for k in range(1, _PIECES + 1)]

    def node(at: float) -> int:
        return min(range(len(x)), key=lambda i: abs(x[i] - at))

    n = 2 * len(x)
    stiff = [[0.0] * n for _ in range(n)]
    force = [0.0] * n
    elements = []
    for i, (s, e) in enumerate(pairwise(x)):
        h = e - s
        k = ei_nmm2 / h**3
        ke = [[12 * k, 6 * h * k, -12 * k, 6 * h * k],
              [6 * h * k, 4 * h * h * k, -6 * h * k, 2 * h * h * k],
              [-12 * k, -6 * h * k, 12 * k, -6 * h * k],
              [6 * h * k, 2 * h * h * k, -6 * h * k, 4 * h * h * k]]  # fmt: skip
        mid = (s + e) / 2
        w = sum(q for a, b, q in spreads if a <= mid <= b)
        fe = [w * h / 2, w * h * h / 12, w * h / 2, -w * h * h / 12]
        elements.append((ke, fe))
        for r in range(4):
            force[2 * i + r] += fe[r]
            for c in range(4):
                stiff[2 * i + r][2 * i + c] += ke[r][c]
    for at, p in points:
        force[2 * node(at)] += p
    held = [2 * node(at) for at in supports_mm]
    a, b = [row[:] for row in stiff], force[:]
    for d in held:
        for c in range(max(0, d - 3), min(n, d + 4)):
            a[d][c] = a[c][d] = 0.0
        a[d][d], b[d] = stiff[d][d], 0.0
    u = _solve(a, b, 4)
    reactions = [force[d] - sum(stiff[d][c] * u[c] for c in range(max(0, d - 3), min(n, d + 4)))
                 for d in held]  # fmt: skip
    moment = []
    for i, (ke, fe) in enumerate(elements):
        ends = [sum(ke[r][c] * u[2 * i + c] for c in range(4)) - fe[r] for r in range(4)]
        moment.append(abs(ends[1]))
        if i == len(elements) - 1:
            moment.append(abs(ends[3]))
    return _Beam(x, u[::2], moment, reactions)


_same_beam = lru_cache(maxsize=4096)(_beam)  # most of a row's trapezes are alike


def check_anchors(frame: Frame, structure: str) -> list[Problem]:
    """What of a frame's anchors can't hold to the structure over it, one problem for each kind.

    >>> from ictdesign.supports.frames import Tier, trapeze
    >>> for p in check_anchors(trapeze("T1", [Tier(3000, 600)], top_mm=4000), "concrete"):
    ...     print(p.message)
    T1: a beam clamp holds to steel, and what is over it is concrete: use a spot-insert.

    Parameters
    ----------
    frame
        The frame.
    structure
        What its rods and seats hold to: ``steel``, ``concrete`` or ``deck``.

    Returns
    -------
    list[Problem]
        The problems.
    """
    usual = anchor_for(structure)
    kinds = [h.anchor for h in frame.hangers if not h.hung_from] + [s.anchor for s in frame.seats]
    return [Problem("anchor-structure", f"{frame.name}: a {anchor(k).name.lower()} holds to "
                    f"{anchor(k).structure}, and what is over it is {structure}: use a {usual}.",
                    (frame.name,), "error", anchor(k).source)
            for k in dict.fromkeys(kinds) if anchor(k).structure != structure]  # fmt: skip


def analyze(frame: Frame, loads: Iterable[Load], *, sag_ratio: float | None = None,
            anchor_kg: Mapping[str, float] | None = None) -> FrameResult:  # fmt: skip
    """The loads on every part of a frame, its own weight included, and what is over.

    Parameters
    ----------
    frame
        The frame.
    loads
        What its members carry.
    sag_ratio
        The span over the most it may sag; 240 when left out. A cantilever counts as twice its
        length.
    anchor_kg
        The rating of an anchor type, by slug, in place of the library's: the product bought.

    Returns
    -------
    FrameResult
        The checks, the load on each anchor, and the problems.
    """
    ratio = sag_ratio_default() if sag_ratio is None else sag_ratio
    if ratio <= 0:
        raise SupportError("The sag ratio must be more than 0.")
    points: dict[str, list[tuple[float, float]]] = {m.name: [] for m in frame.members}
    spreads: dict[str, list[tuple[float, float, float]]] = {m.name: [] for m in frame.members}
    for ld in loads:
        m = frame.member(ld.member)
        end = ld.start_mm if ld.end_mm is None else ld.end_mm
        if ld.start_mm < 0 or not within(end, m.length_mm):
            raise SupportError(f"{ld.name or 'A load'} is off the end of {m.name}.")
        if ld.end_mm is None:
            points[m.name].append((ld.start_mm, ld.kg * G_N_PER_KG))
        else:
            spreads[m.name].append((ld.start_mm, end, ld.kg * G_N_PER_KG / (end - ld.start_mm)))
    checks: list[Check] = []
    problems: list[Problem] = []
    # A rod's load is known once every member it holds is solved; then it goes to its holder.
    tension = {h.name: rod(h.size).weight_kg_per_m * h.length_mm / 1000 * G_N_PER_KG
               for h in frame.hangers}  # fmt: skip
    posts = {p.name: 0.0 for p in frame.posts}
    seats: dict[str, float] = {}
    pulls: list[tuple[str, str, int, str, float]] = []
    for m in frame.order():
        for h in frame.hangers:
            if h.hung_from == m.name:
                along = m.along(h.x_mm, h.y_mm) or 0.0
                points[m.name].append((min(max(along, 0.0), m.length_mm), tension[h.name]))
                pulls.append((h.name, m.name, 1, h.size, tension[h.name]))
        holds = [_Hold(t, h.name) for t, h in frame.hung_on(m.name)]
        for j in frame.joints:
            if j.member == m.name:
                here, there = frame.crossing(j)
                holds.append(_Hold(here, j.on, j, there))
        holds += [_Hold(st.at_mm, st.name) for st in frame.seats if st.member == m.name]
        holds += [_Hold(t, p.name) for t, p in frame.posted_on(m.name)]
        at = [min(max(float(h.at_mm), 0.0), m.length_mm) for h in holds]
        if len(at) < 2 or max(at) - min(at) < 1:
            raise SupportError(f"{frame.name}: {m.name} is held at {len(at)} point"
                               f"{'' if len(at) == 1 else 's'}; it needs two apart.")  # fmt: skip
        if any(b - a < 1 for a, b in pairwise(sorted(at))):
            raise SupportError(f"{frame.name}: {m.name} is held twice at one point.")
        s = m.section
        own = (0.0, m.length_mm, s.weight_kg_per_m / 1000 * G_N_PER_KG)
        while True:
            beam = _same_beam(m.length_mm, s.modulus_mpa * s.inertia_mm4, tuple(at),
                              tuple(points[m.name]), (own, *spreads[m.name]))  # fmt: skip
            up = [(n, i) for i, n in enumerate(beam.reactions_n)
                  if not at_least(n / G_N_PER_KG, 0)]  # fmt: skip
            if not up or len(at) < 3:
                break
            # What hangs a member can't push it down: it goes slack, and the others do without it.
            slack = min(up)[1]
            if holds[slack].joint is None and holds[slack].to not in {**tension, **posts}:
                seats[holds[slack].to] = 0.0
            del holds[slack], at[slack]
        for hold, n in zip(holds, beam.reactions_n, strict=True):
            name = hold.to
            if not at_least(n / G_N_PER_KG, 0):
                problems.append(Problem(
                    "uplift", f"{m.name} lifts off {name} by {-n / G_N_PER_KG:.1f} kg: move the "
                    "load or the support.", (m.name, name)))  # fmt: skip
            if hold.joint is not None:
                points[name].append((hold.on_at_mm, n))
                pulls.append((m.name, name, hold.joint.nuts, hold.joint.size, n))
            elif name in tension:
                tension[name] += n
            elif name in posts:
                posts[name] += n
                _check_slip(next(p for p in frame.posts if p.name == name), m, n, checks, problems)
            else:
                seats[name] = n
        _check_member(m, beam, sorted(at), [own, *spreads[m.name]], points[m.name], ratio,
                      checks, problems)  # fmt: skip
    for name, on, nuts, size, n in pulls:
        rated = nut(size, frame.member(on).section.gauge)
        _over(checks, problems, Check(name, "nut-pull-out", round(n / G_N_PER_KG, 1),
                                      round(rated.pull_out_kg * nuts, 1), "kg"),
              f"{name}: its channel nuts in {on} hold", rated.source)  # fmt: skip
    held = []
    for h in frame.hangers:
        r, kg = rod(h.size), round(tension[h.name] / G_N_PER_KG, 1)
        _over(checks, problems, Check(h.name, "rod-load", kg, r.load_kg, "kg"),
              f"{h.name}: the {h.size} in rod holds", r.source)  # fmt: skip
        if not h.hung_from:
            held.append((h.name, h.anchor, h.size, (h.x_mm, h.y_mm), h.top_mm, kg))
    for seat in frame.seats:
        m = frame.member(seat.member)
        kg = round(seats[seat.name] / G_N_PER_KG, 1)
        held.append((seat.name, seat.anchor, seat.size, m.point(seat.at_mm), m.z_mm, kg))
    feet = tuple(_check_post(p, posts[p.name], checks, problems) for p in frame.posts)
    out = []
    for name, slug, size, (x, y), z, kg in held:
        kind = anchor(slug)
        limit = (anchor_kg or {}).get(slug, kind.load_kg(size))
        out.append(AnchorLoad(name, slug, round(x, 1), round(y, 1), round(z, 1), kg, limit))
        if not within(kg, limit):
            problems.append(Problem(
                "anchor-load", f"{name}: the {kind.name.lower()} holds {kg:.1f} kg, over its "
                f"{limit:.1f} kg rating.", (name,), "error", kind.source))  # fmt: skip
    loose = [anchor(k).name.lower() for k in dict.fromkeys(a.anchor for a in out)
             if anchor(k).safety_factor is None]  # fmt: skip
    left = tuple(f"what the {k}'s rating holds in reserve: its source gives no safety factor"
                 for k in loose)  # fmt: skip
    if feet:
        left += (_FEET,)
    return FrameResult(frame.name, tuple(checks), tuple(out), tuple(problems),
                       (*NOT_CHECKED, *left), feet=feet)  # fmt: skip


def _check_slip(p: Post, m: Member, n: float, checks: list[Check],
                problems: list[Problem]) -> None:  # fmt: skip
    """The channel nuts that hold a member to a post's side, which its load slides down the post.
    A member on the post's top needs none."""
    if p.top_mm <= m.underside_mm + 1:
        return
    rated = nut(p.size, p.section.gauge)
    _over(checks, problems, Check(f"{m.name} on {p.name}", "nut-slip", round(n / G_N_PER_KG, 1),
                                  round(rated.slip_kg * p.nuts, 1), "kg"),
          f"{m.name}: its channel nuts in {p.name} hold", rated.source)  # fmt: skip


def _check_post(p: Post, n: float, checks: list[Check], problems: list[Problem]) -> FootLoad:
    """A post under what it holds, by its channel's rating for its height, or twice its height if
    its top can sway."""
    kg = round(n / G_N_PER_KG + p.section.weight_kg_per_m * p.length_mm / 1000, 1)
    try:
        most = column_load_kg(p.section, p.length_mm * (1 if p.braced else 2))
        most = round(most * hole_factor(p.hole), 1)  # no maker's page read gives one for posts
    except SupportError as e:
        sway = "" if p.braced else (f" Its top can sway, so its "
                                    f"{fmt(p.length_mm, 'height_mm', places=0)} count twice: "
                                    "hold the top sideways.")  # fmt: skip
        problems.append(Problem("post-height", f"{p.name}: {e}{sway}", (p.name,), "error",
                                p.section.source))  # fmt: skip
    else:
        _over(checks, problems, Check(p.name, "post", kg, most, "kg"), f"{p.name}: the post holds",
              p.section.source)  # fmt: skip
    return FootLoad(p.name, p.stands_on, p.x_mm, p.y_mm, p.bottom_mm, kg)


def _over(checks: list[Check], problems: list[Problem], c: Check, what: str, source: str) -> None:
    checks.append(c)
    if not within(c.value, c.limit):
        text = f"{what} {c.value:.1f} {c.unit}, over the {c.limit:.1f} {c.unit} rating."
        problems.append(Problem(c.kind, text, (c.part,), "error", source))


def _check_member(m: Member, beam: _Beam, at: list[float],
                  spreads: list[tuple[float, float, float]], points: list[tuple[float, float]],
                  ratio: float, checks: list[Check],
                  problems: list[Problem]) -> None:  # fmt: skip
    """A member's bending, sag and welds. Each stretch between supports, and each end past
    one, has its own sag limit; bending uses the longest as the length not held sideways."""
    s = m.section
    stops = [(a, b, 1) for a, b in pairwise(at)]
    stops += [(a, b, 2) for a, b in ((0.0, at[0]), (at[-1], m.length_mm)) if b - a > 1]
    free = 0.0 if m.braced else max(b - a for a, b, _ in stops)
    try:
        share = hole_factor(m.hole) * (lateral_factor(s, free) if free else 1.0)
    except SupportError as e:
        problems.append(Problem("unbraced", str(e), (m.name,), "error", s.source))
        share = hole_factor(m.hole)
    _over(checks, problems, Check(m.name, "bending", round(max(beam.moment_nmm) / 1000, 1),
                                  round(s.moment_n_m * share, 1), "N·m"),
          f"{m.name}: bending reaches", s.source)  # fmt: skip
    sags = []
    for a, b, times in stops:
        sag = max(abs(d) for x, d in zip(beam.x_mm, beam.sag_mm, strict=True)
                  if a - 0.01 <= x <= b + 0.01)  # fmt: skip
        sags.append(Check(m.name, "sag", round(sag, 2), round((b - a) * times / ratio, 3), "mm"))
    worst = max(sags, key=lambda c: c.value / c.limit)
    checks.append(worst)
    if not within(worst.value, worst.limit):
        problems.append(Problem(
            "sag", f"{m.name}: sags {worst.value:.1f} mm, over the {worst.limit:.1f} mm limit "
            f"of span/{ratio:g}.", (m.name,), "warning", s.source))  # fmt: skip
    if s.weld_kg is not None:
        most = 0.0
        for a, b, _ in stops:
            total = sum(p for x, p in points if a <= x <= b)
            total += sum(q * max(0.0, min(b, e) - max(a, st)) for st, e, q in spreads)
            most = max(most, total / G_N_PER_KG)
        _over(checks, problems, Check(m.name, "weld", round(most, 1), s.weld_kg, "kg"),
              f"{m.name}: one span's load on its welds is", s.source)  # fmt: skip


def anchor_schedule(placed: Iterable[tuple[FrameResult, Placement]]) -> list[tuple]:
    """Every anchor's load for the structural engineer, under ``SCHEDULE_HEADER``, with each
    frame's anchors moved to where the frame is placed.

    >>> from ictdesign.supports.frames import Tier, trapeze
    >>> r = analyze(trapeze("T1", [Tier(3000, 600)], 4000), [Load("tier-1", 90, 127, 727)])
    >>> for row in anchor_schedule([(r, Placement(10000, 5000))]):
    ...     print(row)
    ('T1', 'rod-1', 'Beam clamp', 9603, 5000, 4000, 46.7, 149.7)
    ('T1', 'rod-2', 'Beam clamp', 10397, 5000, 4000, 46.7, 149.7)
    """
    out = []
    for r, at in placed:
        for a in r.anchors:
            x, y = at.point(a.x_mm, a.y_mm)
            out.append((r.frame, a.name, anchor(a.anchor).name, round(x), round(y),
                        round(at.z_mm + a.z_mm), a.load_kg, a.rated_kg))  # fmt: skip
    return out

"""Every piece of a strut frame or bracket as a solid: what its views and its IFC export draw.

``bars`` gives one ``Bar`` for each channel, rod, post, base plate and brace, with its true
section:

>>> from ictdesign.supports.frames import Tier, trapeze
>>> [(b.name, b.kind) for b in bars(trapeze("T1", [Tier(3000, 600)], top_mm=4000))]
[('tier-1', 'channel'), ('rod-1', 'rod'), ('rod-2', 'rod')]

Coordinates are the frame's own: x and y in plan, y running south as on a floor plan, z up. A
bracket's arm runs along x from the wall at 0. A post is drawn beside the members it is bolted to,
as it is built, though the frame has both on one line.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..units import in_to_mm
from .brackets import Bracket
from .frames import Frame
from .strut import Profile, rod

__all__ = ["Bar", "bars"]

Point3 = tuple[float, float, float]
Loop = tuple[tuple[float, float], ...]
_SLOT_MM = in_to_mm(0.875)  # the open side of 1-5/8 in strut
_BASE_MM, _BASE_THICK_MM = 150.0, 6.0  # a post's base plate, for drawing
_ARM_PLATE_MM = 40.0  # an arm's wall plate past its bolts, for drawing
_ROUND = 12


@dataclass(frozen=True, slots=True)
class Bar:
    """One straight piece: its ``name`` in the frame, its ``kind`` (``channel``, ``rod``, ``post``,
    ``plate`` or ``brace``), a ``label`` that says what it is, its two ends, and its section as
    closed ``loops`` of (across, up) measured from its line, where up is the direction ``up``."""

    name: str
    kind: str
    label: str
    start: Point3
    end: Point3
    up: Point3
    loops: tuple[Loop, ...]

    @property
    def length_mm(self) -> float:
        """Its length."""
        return math.dist(self.start, self.end)

    def solid(self, north_up: bool = False) -> list[tuple[Loop, tuple[Point3, Point3, Point3]]]:
        """Each loop with the three vectors that place it: across, up, and along to the far end.

        Parameters
        ----------
        north_up
            Turn y to run north, as in an IFC model, instead of south.
        """
        flip = -1.0 if north_up else 1.0
        up = (self.up[0], flip * self.up[1], self.up[2])
        d = tuple(b - a for a, b in zip(self.start, self.end, strict=True))
        along = (d[0], flip * d[1], d[2])
        n = self.length_mm
        across = ((up[1] * along[2] - up[2] * along[1]) / n,
                  (up[2] * along[0] - up[0] * along[2]) / n,
                  (up[0] * along[1] - up[1] * along[0]) / n)  # fmt: skip
        return [(loop, (across, up, along)) for loop in self.loops]

    def points(self) -> list[Point3]:
        """The corners of its two ends, in the frame's coordinates."""
        out = []
        for loop, (across, up, along) in self.solid():
            for t in (0.0, 1.0):
                out += [tuple(self.start[i] + a * across[i] + u * up[i] + t * along[i]
                              for i in range(3)) for a, u in loop]  # fmt: skip
        return out  # type: ignore[return-value]


def _open_channel(wide: float, high: float, thick: float, low: float, flip: bool) -> Loop:
    """A channel's section from ``low`` up, its open side up, or down with ``flip``."""
    w, s, t = wide / 2, _SLOT_MM / 2, thick
    pts = [(-w, 0.0), (w, 0.0), (w, high), (s, high), (s, high - t), (w - t, high - t), (w - t, t),
           (t - w, t), (t - w, high - t), (-s, high - t), (-s, high), (-w, high)]  # fmt: skip
    if flip:
        pts = [(x, high - y) for x, y in reversed(pts)]
    return tuple((x, low + y) for x, y in pts)


def _section(p: Profile, opens_up: bool) -> tuple[Loop, ...]:
    """A channel's section up from its underside; one welded back to back is open both ways."""
    if p.double:
        half = p.height_mm / 2
        return (_open_channel(p.width_mm, half, p.thickness_mm, 0.0, True),
                _open_channel(p.width_mm, half, p.thickness_mm, half, False))  # fmt: skip
    return (_open_channel(p.width_mm, p.height_mm, p.thickness_mm, 0.0, not opens_up),)


def _box(wide: float, deep: float) -> tuple[Loop, ...]:
    w, d = wide / 2, deep / 2
    return (((-w, -d), (w, -d), (w, d), (-w, d)),)


def bars(what: Frame | Bracket) -> tuple[Bar, ...]:
    """Every piece of a frame or a bracket.

    Parameters
    ----------
    what
        The frame or the bracket.

    Returns
    -------
    tuple[Bar, ...]
        Its members, rods and posts, or its arm, plate and brace.
    """
    return _of_bracket(what) if isinstance(what, Bracket) else _of_frame(what)


def _of_frame(f: Frame) -> tuple[Bar, ...]:
    out = []
    holds = {j.on for j in f.joints} | {h.hung_from for h in f.hangers}  # open down, to take a nut
    for m in f.members:
        out.append(Bar(m.name, "channel", m.section.name, (*m.start, m.underside_mm),
                       (*m.end, m.underside_mm), (0.0, 0.0, 1.0),
                       _section(m.section, m.name not in holds)))  # fmt: skip
    for h in f.hangers:
        r = rod(h.size)
        ring = tuple((r.diameter_mm / 2 * math.cos(a), r.diameter_mm / 2 * math.sin(a))
                     for a in (2 * math.pi * k / _ROUND for k in range(_ROUND)))  # fmt: skip
        out.append(Bar(h.name, "rod", r.name, (h.x_mm, h.y_mm, h.bottom_mm),
                       (h.x_mm, h.y_mm, h.top_mm), (0.0, 1.0, 0.0), (ring,)))  # fmt: skip
    for p in f.posts:
        m = next(m for m in f.members if any(p == q for _, q in f.posted_on(m.name)))
        ux, uy = ((b - a) / m.length_mm for a, b in zip(m.start, m.end, strict=True))
        face = (-uy, ux)  # the way from the post to the member, which its open side is turned to
        away = m.section.width_mm / 2 + p.section.height_mm if p.top_mm > m.underside_mm + 1 \
            else p.section.height_mm / 2  # fmt: skip
        x, y = p.x_mm - face[0] * away, p.y_mm - face[1] * away
        out.append(Bar(p.name, "post", p.section.name, (x, y, p.bottom_mm), (x, y, p.top_mm),
                       (*face, 0.0), _section(p.section, True)))  # fmt: skip
        mid = p.section.height_mm / 2
        at = (x + face[0] * mid, y + face[1] * mid)
        out.append(Bar(f"{p.name}-base", "plate", "Post base", (*at, p.bottom_mm),
                       (*at, p.bottom_mm + _BASE_THICK_MM), (*face, 0.0),
                       _box(_BASE_MM, _BASE_MM)))  # fmt: skip
    return tuple(out)


def _of_bracket(b: Bracket) -> tuple[Bar, ...]:
    s, low = b.section, b.underside_mm
    mid = low + s.height_mm / 2
    reach = b.plate_mm / 2 + _ARM_PLATE_MM / 2
    out = [Bar("arm", "channel", s.name, (_BASE_THICK_MM, 0.0, low), (b.arm_mm, 0.0, low),
               (0.0, 0.0, 1.0), _section(s, True)),
           Bar("plate", "plate", "Wall plate", (0.0, 0.0, mid - reach), (0.0, 0.0, mid + reach),
               (1.0, 0.0, 0.0), (((-s.width_mm / 2, 0.0), (s.width_mm / 2, 0.0),
                                  (s.width_mm / 2, _BASE_THICK_MM),
                                  (-s.width_mm / 2, _BASE_THICK_MM)),))]  # fmt: skip
    if b.brace_mm:
        run, rise, n = b.brace_mm, b.brace_drop_mm, b.brace_length_mm
        out.append(Bar("brace", "brace", s.name, (0.0, 0.0, low - rise), (run, 0.0, low),
                       (rise / n, 0.0, -run / n), _section(s, True)))  # fmt: skip
    return tuple(out)

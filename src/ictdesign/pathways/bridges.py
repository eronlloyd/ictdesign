"""Cable bridges: a plate over a cross fitting so that two flows of cable don't tangle (#994).

A cable bridge is an optional accessory of the trays' own tray tier: no layout, fill or search adds
one or counts on one unless it is asked for. The plate sits at the top of the tray's sides, so the
cables under it keep the tray's full depth. The others pass over it, and those that turn on top go
round routing spools and drop off the plate's curved edges. It is not a raised tray.

``Cross`` is the fitting, ``Flow`` the cables between two of its arms, and ``Bridge`` the plate
with its ``Spool`` posts. ``Bridge.fills`` measures each side on its own, and ``Bridge.check``
says what doesn't fit. ``propose`` suggests a bridge where two busy flows cross, and none
elsewhere. ``at_junctions`` asks it at every tee and cross of a layout whose cables are routed.

Cables that go straight on are the only ones that must cross: those that turn can keep to their
own corner. Two flows that cross on the same side lie one on the other, so their fills add up
in the middle of the fitting.

The cables on top have no tray sides to hold them. Until a maker's sheet says how high they may go,
they are given as much height as the tray is deep (``over_mm``), and the plate's thickness is a
placeholder too: set your product's, or put a kit from ``bridge_kits`` on it (``Bridge.with_kit``).

>>> from ictdesign.cabling.cables import CableLine
>>> cross = Cross("Row 3", 762, 762, 152.4, 304.8)
>>> cords = CableLine.custom(3.0, 1500, label="MPO cord", min_bend_radius_mm=30)
>>> flows = [Flow("Row", cords, "west", "east"), Flow("Backbone", cords, "north", "south")]
>>> [(f.place, f.fill_pct) for f in cross.fills(flows)][-1]
('middle', 18.26)
>>> bridge = Bridge(cross, [Flow("Row", cords, "west", "east", "over"), flows[1]])
>>> bridge.under_mm, [(f.side, f.place, f.fill_pct) for f in bridge.fills()][::2]
(152.4, [('over', 'west', 9.13), ('under', 'north', 9.13)])
>>> bridge.check()
[]
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from ..cabling.cables import CableLine
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem, errors
from .bridge_kits import BridgeKit, kits_for
from .grips import pulled_fill
from .tray import STANDARDS, calculate

if TYPE_CHECKING:
    from ..spaces.floor import Layout
    from .components import Component
    from .routing import CablePlan

__all__ = ["Bridge", "BridgeError", "Cross", "Flow", "JunctionBridge", "Proposal", "SideFill",
           "Spool", "at_junctions", "propose"]  # fmt: skip

ARMS = {"west": (-1, 0), "east": (1, 0), "north": (0, -1), "south": (0, 1)}  # y runs south
WAYS = ("west", "east"), ("north", "south")
SIDES = ("over", "under")
THICKNESS_MM = 3.0  # a placeholder, until a kit is chosen
BUSY_PCT = 25.0  # TIA-569 practice's target for a new tray, which leaves room to add cables


class BridgeError(ICTDesignError):
    """A bridge, a fitting or a flow that can't be built as given."""


@dataclass(frozen=True, slots=True)
class Flow:
    """Cables (``cable``, its count included) that enter a cross by arm ``a`` and leave by arm
    ``b``, on one ``side`` of the plate. ``head_od_mm`` is the pulling head round their
    connectors, when they are pulled in. The sides are ignored where there is no bridge."""

    name: str
    cable: CableLine
    a: str
    b: str
    side: str = "under"
    head_od_mm: float | None = None

    def __post_init__(self):
        if self.a not in ARMS or self.b not in ARMS or self.a == self.b:
            raise BridgeError(f"{self.name}: a flow joins two of the arms {', '.join(ARMS)}.")
        if self.side not in SIDES:
            raise BridgeError(f"{self.name}: a flow runs over or under the plate, "
                              f"not {self.side!r}.")  # fmt: skip

    @property
    def straight(self) -> bool:
        """Whether it goes straight on, rather than turning."""
        (ax, _), (bx, _) = ARMS[self.a], ARMS[self.b]
        return (ax == 0) == (bx == 0)

    @property
    def corner(self) -> tuple[int, int] | None:
        """The corner a turn goes round, as the signs of its x and y; None when straight."""
        if self.straight:
            return None
        (ax, ay), (bx, by) = ARMS[self.a], ARMS[self.b]
        return ax + bx, ay + by

    @property
    def tallest_mm(self) -> float:
        """The height it needs to pass: a cable, or its pulling head."""
        return max(self.cable.od_mm, self.head_od_mm or 0.0)

    @property
    def bend_radius_mm(self) -> float | None:
        """The cable's least bend radius once installed, or None when it isn't known."""
        from .routing import bend_radius

        return bend_radius(self.cable)[0]


@dataclass(frozen=True, slots=True)
class SideFill:
    """How full one ``side`` of the plate is (``""`` with no bridge) at one ``place``: an arm, or
    the ``middle`` where flows that cross lie one on the other."""

    side: str
    place: str
    cables: int
    fill_pct: float
    limit_pct: float

    @property
    def over(self) -> bool:
        """Whether it is over its limit."""
        return self.fill_pct > self.limit_pct + EPS

    @property
    def limit_share(self) -> float:
        """The fill as a share of its limit."""
        return self.fill_pct / self.limit_pct if self.limit_pct else math.inf


@dataclass(frozen=True, slots=True)
class Cross:
    """A cross fitting: the width of the tray that runs west to east (``row_width_mm``) and of the
    one that runs north to south (``backbone_width_mm``), their usable ``depth_mm``, and the
    ``radius_mm`` its inside corners sweep round. ``tray_type`` is one of ``tray.TRAY_TYPES``."""

    name: str
    row_width_mm: float
    backbone_width_mm: float
    depth_mm: float
    radius_mm: float
    tray_type: str = "basket"

    def __post_init__(self):
        if min(self.row_width_mm, self.backbone_width_mm, self.depth_mm) <= 0 or self.radius_mm < 0:
            raise BridgeError(f"{self.name}: a cross has widths, a depth and a corner radius.")

    def width_mm(self, arm: str) -> float:
        """The width of the tray an arm joins.

        Parameters
        ----------
        arm
            The arm.

        Returns
        -------
        float
            The width.
        """
        return self.row_width_mm if arm in ("west", "east") else self.backbone_width_mm

    @property
    def reach_mm(self) -> tuple[float, float]:
        """How far the fitting reaches from its center, west or east and north or south."""
        return self.backbone_width_mm / 2 + self.radius_mm, self.row_width_mm / 2 + self.radius_mm

    def holds(self, x_mm: float, y_mm: float, radius_mm: float) -> bool:
        """Whether a round post fits inside the fitting.

        Parameters
        ----------
        x_mm, y_mm
            Its center, from the fitting's, y to the south.
        radius_mm
            Its radius.

        Returns
        -------
        bool
            True when it is clear of the rails and of the fitting's ends.
        """
        far_x, far_y = self.reach_mm
        # outside a swept corner is everything within its radius of the quadrant past it
        past = math.hypot(max(0.0, far_x - abs(x_mm)), max(0.0, far_y - abs(y_mm)))
        return (abs(x_mm) + radius_mm <= far_x + EPS and abs(y_mm) + radius_mm <= far_y + EPS
                and past >= self.radius_mm + radius_mm - EPS)  # fmt: skip

    def fills(self, flows: Iterable[Flow], standard: str = "tia") -> list[SideFill]:
        """The fitting's fill with no bridge in it.

        Parameters
        ----------
        flows
            The cables through it.
        standard
            The tray fill standard.

        Returns
        -------
        list[SideFill]
            Each arm that carries cables, then the middle if flows cross there.
        """
        return _fills(self, list(flows), "", self.depth_mm, standard)


def _fills(cross: Cross, flows: Sequence[Flow], side: str, height_mm: float,
           standard: str) -> list[SideFill]:  # fmt: skip
    # the plate is a solid floor, and a code may allow less on one
    kind = "solid" if side == "over" else cross.tray_type

    def fill(arm: str, some: Sequence[Flow]) -> tuple[float, float]:
        r = calculate(standard, kind, cross.width_mm(arm), height_mm, [f.cable for f in some])
        head = max((f.head_od_mm or 0.0 for f in some), default=0.0)
        most = 100 * pulled_fill(height_mm, head) if head else math.inf
        return r.fill_pct, min(r.limit_pct, most)

    out = []
    for arm in ARMS:
        if here := [f for f in flows if arm in (f.a, f.b)]:
            pct, limit = fill(arm, here)
            n = sum(f.cable.count for f in here)
            out.append(SideFill(side, arm, n, round(pct, 2), round(limit, 2)))
    ways = [[f for f in flows if f.straight and arm in (f.a, f.b)] for arm in ("west", "north")]
    if all(ways):
        got = [fill(arm, way) for arm, way in zip(("west", "north"), ways, strict=True)]
        n = sum(f.cable.count for way in ways for f in way)
        out.append(SideFill(side, "middle", n, round(sum(p for p, _ in got), 2),
                            round(min(m for _, m in got), 2)))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class Spool:
    """A routing spool: a post on the plate that cables turn round, ``radius_mm`` in size, its
    center at ``x_mm``, ``y_mm`` from the fitting's (x to the east, y to the south)."""

    x_mm: float
    y_mm: float
    radius_mm: float

    @classmethod
    def at_corner(cls, cross: Cross, corner: tuple[int, int], radius_mm: float) -> Spool:
        """A spool as near a corner of the fitting as lets the cables round it run on inside both
        trays. A large one has to stand further in, clear of the rail.

        Parameters
        ----------
        cross
            The fitting.
        corner
            The corner, as the signs of its x and y: ``(-1, 1)`` is between west and south.
        radius_mm
            The spool's radius.

        Returns
        -------
        Spool
            The spool.
        """
        root = math.sqrt(2)
        # how far it stands in from the trays' edges, to clear the swept rail
        inset = max(0.0, ((root + 1) * radius_mm - (root - 1) * cross.radius_mm) / root)
        return cls(corner[0] * (cross.backbone_width_mm / 2 + radius_mm - inset),
                   corner[1] * (cross.row_width_mm / 2 + radius_mm - inset), radius_mm)  # fmt: skip

    @property
    def corner(self) -> tuple[int, int]:
        """The corner it stands in."""
        return (1 if self.x_mm > 0 else -1), (1 if self.y_mm > 0 else -1)


@dataclass(frozen=True, slots=True)
class Bridge:
    """A plate in a ``cross`` fitting with its ``flows`` over and under it.

    ``under_mm`` is the clear height under the plate; left out, the plate is at the top of the
    tray's sides and leaves the tray's full depth. ``over_mm`` is the height the cables on top may
    take; left out, as much as the tray is deep, or what a lower plate leaves inside the tray.
    ``edge_radius_mm`` is what the plate's edges curve round; left out, a quarter circle from its
    top to the tray's floor. ``spools`` guide the cables that turn on top. ``kit`` is the product
    it is made with, if one is chosen (``with_kit``): the spools are then the curves its cables are
    laid in, each round one of the kit's thin posts."""

    cross: Cross
    flows: Sequence[Flow]
    # None only until __post_init__ works them out
    under_mm: float = None  # type: ignore[assignment]
    thickness_mm: float = THICKNESS_MM
    over_mm: float = None  # type: ignore[assignment]
    edge_radius_mm: float = None  # type: ignore[assignment]
    spools: Sequence[Spool] = ()
    standard: str = "tia"
    kit: BridgeKit | None = None

    def __post_init__(self):
        deep = self.cross.depth_mm
        set_ = object.__setattr__
        set_(self, "flows", tuple(self.flows))
        set_(self, "spools", tuple(self.spools))
        if self.under_mm is None:
            set_(self, "under_mm", deep)
        if self.over_mm is None:
            left = deep - self.thickness_mm - self.under_mm
            set_(self, "over_mm", left if left > EPS else deep)
        if self.edge_radius_mm is None:
            set_(self, "edge_radius_mm", self.under_mm + self.thickness_mm)
        if self.thickness_mm <= 0 or self.under_mm <= 0 or self.over_mm <= 0:
            raise BridgeError(
                f"{self.cross.name}: a plate {self.thickness_mm:g} mm thick with "
                f"{self.under_mm:g} mm under it and {self.over_mm:g} mm over it: each has to be "
                "more than 0."
            )

    def height_mm(self, side: str) -> float:
        """The clear height on one side of the plate.

        Parameters
        ----------
        side
            ``over`` or ``under``.

        Returns
        -------
        float
            The height.
        """
        return self.over_mm if side == "over" else self.under_mm

    def area_mm2(self, side: str, arm: str) -> float:
        """The room for cables on one side of the plate, across one arm.

        Parameters
        ----------
        side
            ``over`` or ``under``.
        arm
            The arm.

        Returns
        -------
        float
            The area.
        """
        return self.cross.width_mm(arm) * self.height_mm(side)

    def on(self, side: str) -> list[Flow]:
        """The flows on one side of the plate.

        Parameters
        ----------
        side
            ``over`` or ``under``.

        Returns
        -------
        list[Flow]
            Them.
        """
        return [f for f in self.flows if f.side == side]

    def fills(self) -> list[SideFill]:
        """How full each side is, at each arm that carries cables and in the middle where flows
        cross on that side."""
        out = []
        for s in SIDES:
            out += _fills(self.cross, self.on(s), s, self.height_mm(s), self.standard)
        return out

    def spool_radius_mm(self, corner: tuple[int, int]) -> float | None:
        """The least spool for the cables that turn round a corner on top of the plate: the
        largest of their least bend radii.

        Parameters
        ----------
        corner
            The corner, as the signs of its x and y.

        Returns
        -------
        float or None
            The radius; None when nothing turns there or no bend radius is known.
        """
        return max((f.bend_radius_mm for f in self.on("over")
                    if f.corner == corner and f.bend_radius_mm), default=None)  # fmt: skip

    def with_spools(self) -> Bridge:
        """The same bridge with a spool of the least size at each corner where cables turn on top
        (``Spool.at_corner``)."""
        corners = dict.fromkeys(f.corner for f in self.on("over") if f.corner)
        return replace(self, spools=[Spool.at_corner(self.cross, c, r) for c in corners
                                     if (r := self.spool_radius_mm(c))])  # fmt: skip

    def with_kit(self, kit: BridgeKit) -> Bridge:
        """The same bridge made with a maker's kit.

        Its thickness and rolled edge become the kit's, and the cables on top may rise as high as
        its posts. One post stands at each corner where cables turn on top, in the outermost hole,
        and the cables are laid round it in a curve of the least radius they allow.

        Parameters
        ----------
        kit
            The kit, one of ``bridge_kits.kits_for`` the two trays' widths.

        Returns
        -------
        Bridge
            The bridge.
        """
        wide = self.cross.row_width_mm, self.cross.backbone_width_mm
        if not kit.fits(*wide):
            raise BridgeError(f"{self.cross.name}: {kit.part} is made for trays "
                              f"{kit.widths_mm[0]:g} and {kit.widths_mm[1]:g} mm wide, not "
                              f"{wide[0]:g} and {wide[1]:g} mm.")  # fmt: skip
        b = replace(self, thickness_mm=kit.thickness_mm, over_mm=kit.post_height_mm,
                    edge_radius_mm=kit.edge_radius_mm, kit=kit, spools=())  # fmt: skip
        spools = []
        for corner in dict.fromkeys(f.corner for f in b.on("over") if f.corner):
            if need := b.spool_radius_mm(corner):
                x, y = b._hole(corner)
                # the curve's inside touches the post where it turns halfway
                in_ = max(0.0, need - kit.post_width_mm / 2) / math.sqrt(2)
                spools.append(Spool(x + corner[0] * in_, y + corner[1] * in_, need))
        return replace(b, spools=spools)

    def _hole(self, corner: tuple[int, int]) -> tuple[float, float]:
        """The kit's outermost hole toward a corner."""
        if self.kit is None:
            raise BridgeError(f"{self.cross.name}: the bridge has no kit.")
        return (corner[0] * self.kit.last_hole_mm(self.cross.backbone_width_mm),
                corner[1] * self.kit.last_hole_mm(self.cross.row_width_mm))  # fmt: skip

    @property
    def posts(self) -> list[tuple[float, float]]:
        """Where the kit's posts stand, one for each of the ``spools``, from the fitting's center;
        empty with no kit."""
        return [self._hole(s.corner) for s in self.spools] if self.kit else []

    @property
    def past_tray_mm(self) -> float:
        """How far the plate reaches beyond the sides of the trays: a kit's own reach, or to the
        ends of the fitting."""
        return min(self.cross.radius_mm, self.kit.past_tray_mm) if self.kit else (
            self.cross.radius_mm)  # fmt: skip

    def clear_mm(self, way: str) -> tuple[float, float]:
        """What the spools leave of a tray's width on the plate, for the cables that go straight
        on and those that turn beside them.

        Parameters
        ----------
        way
            An arm of that tray: ``west`` or ``east`` for one, ``north`` or ``south`` for the
            other.

        Returns
        -------
        tuple[float, float]
            Its two edges, from the tray's centerline. The first is past the second when
            nothing is left.
        """
        half = self.cross.width_mm(way) / 2
        lo, hi = -half, half
        for s in self.spools:
            at = s.y_mm if way in ("west", "east") else s.x_mm
            if at > 0:
                hi = min(hi, at - s.radius_mm)
            else:
                lo = max(lo, at + s.radius_mm)
        return lo, hi

    def check(self) -> list[Problem]:
        """What doesn't fit: a side over its fill limit (``fill``), a cable or pulling head too
        tall for its side (``headroom``), a bend tighter than a cable allows (``bend``), a spool
        outside the fitting (``spool``) or one in the way of the cables that go straight on
        (``blocked``). A kit's edge and posts are often tighter than a cable allows, which is a
        warning (``guide``): it has to lie over them in a wider curve, not pulled tight."""
        out = [
            Problem("fill", f"{self.cross.name}: {f.side} the plate, {_place(f.place)}, "
                            f"{f.cables:,} cables fill {f.fill_pct:.1f}% against a limit of "
                            f"{f.limit_pct:.1f}%.", (f.side, f.place),
                    source=STANDARDS[self.standard].reference)
            for f in self.fills() if f.over
        ]  # fmt: skip
        unknown = {}
        for f in self.flows:
            if f.bend_radius_mm is None and (f.side == "over" or not f.straight):
                says = f"{f.name}: its least bend radius isn't known, so its bends aren't checked."
                unknown[f.name] = Problem("bend", says, (f.name,), "warning")
            room = self.height_mm(f.side)
            if f.tallest_mm > room + EPS:
                what = "cable" if f.cable.od_mm >= f.tallest_mm else "pulling head"
                out.append(Problem("headroom", f"{f.name}: its {what} is {f.tallest_mm:.1f} mm "
                                   f"tall and there are {room:.1f} mm {f.side} the plate.",
                                   (f.name, f.side)))  # fmt: skip
            out += self._bends(f)
        for i, s in enumerate(self.spools):
            if self.kit is None and not self.cross.holds(s.x_mm, s.y_mm, s.radius_mm):
                out.append(Problem("spool", f"Spool {i + 1}, {2 * s.radius_mm:.1f} mm across, "
                                   "doesn't fit inside the fitting: move it, or use a smaller "
                                   "one if the cables allow.", (i,)))  # fmt: skip
        # an assembly may be in several flows: say each thing once
        return list(dict.fromkeys([*out, *self._blocked(), *unknown.values()]))

    def _bends(self, f: Flow) -> list[Problem]:
        need = f.bend_radius_mm
        if need is None:
            return []
        out = []
        if f.side == "over" and self.kit:
            out += self._guides(f, need, self.kit)
        elif f.side == "over" and self.edge_radius_mm < need - EPS:
            out.append(Problem("bend", f"{f.name} drops off a plate edge of "
                               f"{self.edge_radius_mm:.1f} mm radius and needs {need:.1f} mm.",
                               (f.name, "edge")))  # fmt: skip
        if f.straight:
            return out
        a, b = f.a, f.b
        if f.side == "under":  # the fitting's own rail guides it
            if self.cross.radius_mm < need - EPS:
                out.append(Problem("bend", f"{f.name} turns from {a} to {b} round a corner of "
                                   f"{self.cross.radius_mm:.1f} mm radius and needs "
                                   f"{need:.1f} mm.", (f.name, "corner")))  # fmt: skip
            return out
        there = [s.radius_mm for s in self.spools if s.corner == f.corner]
        if not there:
            out.append(Problem("bend", f"{f.name} turns from {a} to {b} on the plate with no "
                               f"spool: it needs one of at least {need:.1f} mm radius.",
                               (f.name, "spool")))  # fmt: skip
        elif min(there) < need - EPS:
            out.append(Problem("bend", f"{f.name} turns from {a} to {b} round a spool of "
                               f"{min(there):.1f} mm radius: it needs at least {need:.1f} mm.",
                               (f.name, "spool")))  # fmt: skip
        return out

    def _guides(self, f: Flow, need: float, kit: BridgeKit) -> list[Problem]:
        tight = [(kit.edge_radius_mm, "the plate's edge", "edge")]
        if not f.straight:
            tight.append((kit.post_width_mm / 2, "a post", "post"))
        return [Problem("guide", f"{f.name} needs a bend of {need:.1f} mm radius and {what} has "
                        f"{r:.1f} mm: lay it in a wider curve and don't pull it tight.",
                        (f.name, where), "warning")
                for r, what, where in tight if r < need - EPS]  # fmt: skip

    def _blocked(self) -> list[Problem]:
        """Where the spools leave too little of the plate for the cables beside them."""
        out = []
        top = self.on("over")
        for pair in WAYS:
            if not self.spools or not any(f.straight and pair[0] in (f.a, f.b) for f in top):
                continue
            lo, hi = self.clear_mm(pair[0])
            whole = self.cross.width_mm(pair[0])
            fills = [f for f in self.fills() if f.side == "over" and f.place in pair]
            worst = max(fills, key=lambda f: f.limit_share)
            if hi <= lo or worst.fill_pct * whole / (hi - lo) > worst.limit_pct + EPS:
                need = whole * worst.limit_share
                out.append(Problem("blocked", f"The spools block the cables that go straight on "
                                   f"from {pair[0]} to {pair[1]}: they leave "
                                   f"{max(0.0, hi - lo):.0f} mm of the plate's width and the "
                                   f"cables need {need:.0f} mm.", pair))  # fmt: skip
        return out


def _place(place: str) -> str:
    return "where the flows cross" if place == "middle" else f"at the {place} arm"


@dataclass(frozen=True, slots=True)
class Proposal:
    """A bridge proposed for a cross: the ``bridge``, how full the fitting is ``before`` it, and
    why (``reason``)."""

    bridge: Bridge
    before: tuple[SideFill, ...]
    reason: str

    @property
    def after(self) -> list[SideFill]:
        """How full each side of the plate is."""
        return self.bridge.fills()

    @property
    def problems(self) -> list[Problem]:
        """What still doesn't fit."""
        return self.bridge.check()

    @property
    def works(self) -> bool:
        """Whether nothing is wrong with it."""
        return not errors(self.problems)


def propose(cross: Cross, flows: Iterable[Flow], *, busy_pct: float = BUSY_PCT,
            under_mm: float | None = None, thickness_mm: float = THICKNESS_MM,
            over_mm: float | None = None, standard: str = "tia") -> Proposal | None:  # fmt: skip
    """A bridge for a cross fitting, where two flows that cross are busy enough to be worth one.

    One of the two goes over the plate and the other under it, whichever way leaves the fuller
    side further from its limit. When both do, the lighter goes over. Cables that turn go on top,
    round spools of the least size they allow, and the plate's edges curve as wide as the stiffest
    cable on top needs.

    Parameters
    ----------
    cross
        The fitting.
    flows
        The cables through it. The side each names is ignored.
    busy_pct
        How full the middle of the fitting is, with the flows that cross there added up, from
        which a bridge is proposed. The default is TIA-569 practice's target for a new tray.
    under_mm, thickness_mm, over_mm
        The plate's height and thickness, and the height the cables on top may take, as for
        ``Bridge``.
    standard
        The tray fill standard.

    Returns
    -------
    Proposal or None
        The bridge; None when no flows cross or they are not busy. It may still not work: see
        ``Proposal.works``.
    """
    flows = list(flows)
    before = tuple(cross.fills(flows, standard))
    middle = next((f for f in before if f.place == "middle"), None)
    if middle is None or middle.fill_pct < busy_pct - EPS:
        return None
    sizes: dict[str, Any] = {
        k: v for k, v in (("under_mm", under_mm), ("over_mm", over_mm)) if v is not None
    }

    def with_over(way: tuple[str, str]) -> Bridge:
        sides = [replace(f, side="over" if not f.straight or f.a in way else "under")
                 for f in flows]  # fmt: skip
        b = Bridge(cross, sides, thickness_mm=thickness_mm, standard=standard, **sizes)
        # an edge can curve wider than the plate is high, for a stiff cable
        edge = max([b.edge_radius_mm, *(f.bend_radius_mm or 0.0 for f in b.on("over"))])
        return replace(b, edge_radius_mm=edge).with_spools()

    def rank(b: Bridge) -> tuple[int, float, float]:
        on_top = sum(f.cable.count * f.cable.od_mm**2 for f in b.on("over"))
        return len(errors(b.check())), max(f.limit_share for f in b.fills()), on_top

    return Proposal(min((with_over(way) for way in WAYS), key=rank), before,
                    f"Two flows cross in {cross.name} and fill its middle {middle.fill_pct:.1f}%: "
                    f"from {busy_pct:g}% a bridge is worth a look.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class JunctionBridge:
    """A bridge proposed at a tee or cross of a layout: the ``key`` of the fitting, its center
    ``at_mm`` (x, y and the height of the tray's underside) and the ``proposal``."""

    key: str
    at_mm: tuple[float, float, float]
    proposal: Proposal

    @property
    def kits(self) -> list[BridgeKit]:
        """The makers' kits for its two trays; empty when none in the data is that size."""
        cross = self.proposal.bridge.cross
        return kits_for(cross.row_width_mm, cross.backbone_width_mm)


def at_junctions(layout: Layout, plan: CablePlan, *, busy_pct: float = BUSY_PCT,
                 under_mm: float | None = None, thickness_mm: float = THICKNESS_MM,
                 over_mm: float | None = None) -> list[JunctionBridge]:  # fmt: skip
    """The tees and crosses where a bridge is worth a look, from the cables routed through them.

    It changes nothing in the layout. To put a bridge on the junctions of a pathway, name
    ``crossover-bridge`` in its ``fitted``. Cables never have to cross at a tee, so the bridges
    proposed are all at crosses.

    Parameters
    ----------
    layout
        The layout.
    plan
        Its cables, from ``routing.route_cables``.
    busy_pct, under_mm, thickness_mm, over_mm
        As for ``propose``.

    Returns
    -------
    list[JunctionBridge]
        The bridges, the fullest crossing first.
    """
    from .components import BRIDGE, accessories, components

    made_for = accessories()[BRIDGE]["carriers"]
    places = {
        c.key: c
        for c in components(layout)
        if c.kind in ("tee", "cross") and not c.vertical and c.carrier in made_for
    }
    held: dict[str, dict[tuple[str, str, str], list[CableLine]]] = {}
    for cable in plan.cables:
        for e in cable.path.edges if cable.path else ():
            if (c := places.get(e.key)) is None:
                continue
            a, b = (_arm(c, e.points[i]) for i in (0, -1))
            if a != b:
                a, b = sorted((a, b), key=list(ARMS).index)
                name = cable.cable.line.label or cable.name
                held.setdefault(c.key, {}).setdefault((name, a, b), []).append(cable.cable.line)
    out = []
    for key, flows in held.items():
        c = places[key]
        got = propose(_junction(c), [f for k, lines in flows.items() for f in _merged(k, lines)],
                      busy_pct=busy_pct, under_mm=under_mm, thickness_mm=thickness_mm,
                      over_mm=over_mm, standard=plan.standard)  # fmt: skip
        if got:
            out.append(JunctionBridge(key, c.points[0], got))
    return sorted(out, key=lambda b: -b.proposal.before[-1].fill_pct)


def _merged(key: tuple[str, str, str], lines: Sequence[CableLine]) -> Iterable[Flow]:
    """One flow for each kind of cable that takes the same way."""
    counts: dict[CableLine, int] = {}
    for line in lines:
        one = replace(line, count=1)
        counts[one] = counts.get(one, 0) + line.count
    return [Flow(key[0], replace(one, count=n), *key[1:]) for one, n in counts.items()]


def _axis(c: Component) -> tuple[float, float]:
    """The way that counts as east at a junction: the line of its first arm, as near to the
    plan's east as it or a line square to it runs."""
    x, y = c.arms[0]
    if abs(y) > abs(x) + EPS:
        x, y = -y, x
    return (x, y) if x >= 0 else (-x, -y)


def _arm(c: Component, point: Sequence[float]) -> str:
    """The arm of a junction a cable passes, from where its path enters or leaves."""
    ex, ey = _axis(c)
    dx, dy = point[0] - c.points[0][0], point[1] - c.points[0][1]
    along, across = dx * ex + dy * ey, dy * ex - dx * ey
    if abs(along) >= abs(across):
        return "east" if along >= 0 else "west"
    return "south" if across >= 0 else "north"


def _junction(c: Component) -> Cross:
    widths: dict[str, float] = {}
    x, y = c.points[0][:2]
    for i, (ux, uy) in enumerate(c.arms):
        arm = _arm(c, (x + ux, y + uy))
        way = WAYS[0] if arm in WAYS[0] else WAYS[1]
        wide = c.arm_widths_mm[i] if c.arm_widths_mm else c.width_mm
        widths[way[0]] = max(wide, widths.get(way[0], 0.0))
    row, backbone = (widths.get(way[0], c.width_mm) for way in WAYS)
    name = " at ".join(c.pathways or (c.pathway,))
    return Cross(name, row, backbone, c.depth_mm, c.radius_mm or 0.0, c.carrier)

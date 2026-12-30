"""Vault racking: the cable racks, rack arms, saddles and anchors that hold cables on the
walls of a maintenance hole or vault, and the brackets that hold its splice closures (#730).

The pieces come from ``data/vault_hardware.toml``: cable racks (stanchions) in their stock
lengths, each with a row of arm slots, rack arms (hooks) by how far they reach off the wall,
each rated for the load at its tip, the saddle a cable rests in, the wedge anchor that fixes a
rack or bracket to the concrete, and the wall bracket for a splice closure.

A ``Racking`` is one wall racked: the structure and its wall, how many racks of what length
stand on it, how far apart, and at each arm level (``Level``) the arm's length, the slot it
sits in and the cables it carries. Every rack carries an arm at every level, so a cable runs
along the wall from rack to rack. Splice closures hang on the same wall between two racks
(``ClosureMount``). ``rack_wall`` racks a wall of a site's structure from the cables placed
through it and the closures set in it; ``check`` says what is wrong:

>>> r = parse("MH-1 north wall, mh-4x6x7-h20: 3 × 36 in rack at 610 mm, top 305 mm; "
...           "8 in arm at slot 2: F-1 loose-tube-144, F-2 loose-tube-144")
>>> r.positions_mm
(304.4, 914.4, 1524.4)
>>> [(n, p.label) for n, p in r.items()]
[(3, 'cable rack, 36 in'), (9, 'wedge anchor, 1/2 in × 3-3/4 in, with nut and washer'), \
(3, 'rack arm, 8 in'), (6, 'cable saddle')]
>>> check(r)
[]

``check`` finds racks farther apart than the rule allows, racks that do not fit the wall or its
depth, arms too short for their cables, too close together or loaded past their rating, and
closures without their clearance:

>>> copper = ", ".join(f"C-{i} filled-copper-100-24awg" for i in (1, 2, 3))
>>> r = parse(f"MH-1 north wall, mh-4x6x7-h20: 2 × 36 in rack at 1219 mm; 4 in arm at slot 2: "
...           + copper)
>>> [p.kind for p in check(r)]
['spacing', 'reach']
>>> print(check(r)[1].message)
The 4 in arms at slot 2 reach 102 mm, and C-1, C-2, C-3 need 126 mm: use 6 in arms.

``racking_drawing`` draws the wall in elevation, seen from inside, beside a section through a
rack that shows each arm's reach and the cables on it, with every part numbered and dimensioned.
``rackings(site)`` racks every maintenance hole of a site that cables pass through, and its
parts are counted in the site's bill of materials (``spaces.site_bom``). Sizes and ratings are
generic, typical of makers' catalogs: check them against the products and the owner's standards
a project uses.
"""

from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING, Any

from .. import data
from ..draw import INK, MUTED, Circle, Dim, Drawing, Line, Rect, Text
from ..errors import ICTDesignError
from ..lines import LineError, suggest
from ..precision import EPS, at_least
from ..problems import Problem as BaseProblem
from .structures import WALLS, Window, structure_type

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..parts.assembly import AssemblyType
    from ..parts.assembly import Level as PartLevel
    from ..spaces.site import Site


__all__ = [
    "IN_MM",
    "WALLS",
    "VaultHardwareError",
    "VaultPart",
    "Rack",
    "Arm",
    "Rule",
    "racks",
    "rack",
    "arms",
    "arm",
    "vault_parts",
    "vault_part",
    "rule",
    "SEAL_KINDS",
    "Seal",
    "seals",
    "seal",
    "Cable",
    "Level",
    "ClosureMount",
    "Racking",
    "Problem",
    "check",
    "rack_wall",
    "rackings",
    "parse",
    "diagnose",
    "describe",
    "bom",
    "parts_drawing",
    "racking_drawing",
]

IN_MM = 25.4
RACKED_KINDS = ("maintenance-hole",)  # structures ``rackings`` racks; a hand hole has no racks
INSET_MM = 305.0  # from a corner of the wall to the first rack's centerline
_TOP_MM = 305.0  # from the ceiling to the top of a rack, under the neck and the cover's frame
FLOOR_MM = 305.0  # from the bottom of a rack to the floor, at least
_FIRST_SLOT = 2  # the first arm sits in the second slot from a rack's top
_ARM_ROOT_MM = 25.0  # from the rack's face to the edge of the first cable on its arm
_CABLE_GAP_MM = 13.0  # between cables side by side on an arm
_BRACKET_DEPTH_MM = 76.2  # a closure bracket holds the closure this far off the wall
G_N_PER_KG = 9.80665
_LBF_N = 4.448222


class VaultHardwareError(ICTDesignError):
    """A part, racking or line of vault racking the library can't use."""


def _inches(v_in: float) -> str:
    """``36``, ``3-3/4`` or ``1/2``: a length in inches as it is written on a part."""
    whole, frac = divmod(round(v_in * 8), 8)
    if not frac:
        return f"{whole}"
    num, den = frac, 8
    while num % 2 == 0:
        num, den = num // 2, den // 2
    return f"{whole}-{num}/{den}" if whole else f"{num}/{den}"


@dataclass(frozen=True, slots=True)
class VaultPart:
    """One piece of vault racking: its ``slug``, ``label``, ``kind`` (``rack``, ``arm``,
    ``saddle``, ``anchor``, ``closure-bracket``, ``closure``), its ``level`` in a bill of
    materials, its size in mm and the data row's ``source``."""

    slug: str
    label: str
    kind: str
    level: PartLevel
    length_mm: float
    width_mm: float
    thickness_mm: float
    source: str

    @property
    def described(self) -> str:
        """Its label, as a parts list writes it."""
        return self.label


@dataclass(frozen=True, slots=True)
class Rack:
    """A cable rack (stanchion) of ``length_in``, its arm slots every ``slot_pitch_in``, fixed
    with ``anchors`` wedge anchors, ``width_in`` wide."""

    length_in: float
    slot_pitch_in: float
    anchors: int
    width_in: float
    source: str

    @property
    def length_mm(self) -> float:
        """Its length in mm."""
        return self.length_in * IN_MM

    @property
    def pitch_mm(self) -> float:
        """The pitch of its arm slots in mm."""
        return self.slot_pitch_in * IN_MM

    @property
    def width_mm(self) -> float:
        """Its width in mm."""
        return self.width_in * IN_MM

    @property
    def slots(self) -> int:
        """How many arm slots it has."""
        return int(self.length_in / self.slot_pitch_in + EPS)

    @property
    def part(self) -> VaultPart:
        """It as a part, for a parts list."""
        return VaultPart(
            f"cable-rack-{self.length_in:g}in",
            f"cable rack, {_inches(self.length_in)} in",
            "rack",
            "hardware",
            self.length_mm,
            self.width_mm,
            self.width_mm,
            self.source,
        )


@dataclass(frozen=True, slots=True)
class Arm:
    """A rack arm (hook) that reaches ``length_in`` off its rack, rated for ``rated_lbf`` at
    its tip."""

    length_in: float
    rated_lbf: float
    source: str

    @property
    def length_mm(self) -> float:
        """Its reach in mm."""
        return self.length_in * IN_MM

    @property
    def rated_n(self) -> float:
        """Its rated load in N."""
        return self.rated_lbf * _LBF_N

    @property
    def part(self) -> VaultPart:
        """It as a part, for a parts list."""
        return VaultPart(
            f"rack-arm-{self.length_in:g}in",
            f"rack arm, {_inches(self.length_in)} in",
            "arm",
            "hardware",
            self.length_mm,
            25.4,
            25.4,
            self.source,
        )


@dataclass(frozen=True, slots=True)
class Rule:
    """The planning limits a racking is checked against: racks at most
    ``max_rack_spacing_in`` apart, arms at least ``min_arm_gap_in`` apart, and
    ``min_closure_clear_in`` clear round a closure; and those ``pathways.penetrations`` checks
    a structure's windows against: each at least ``min_window_edge_in`` from a corner, the
    ceiling, the floor and the next window, ``window_margin_in`` round the ducts it lets in,
    and the ``work_zone_in`` in front of a racked wall kept free of cables turning in; and a
    duct or innerduct end standing at most ``max_projection_in`` out from the wall."""

    slug: str
    max_rack_spacing_in: float
    min_arm_gap_in: float
    min_closure_clear_in: float
    source: str
    min_window_edge_in: float = 6.0
    window_margin_in: float = 3.0
    work_zone_in: float = 30.0
    max_projection_in: float = 2.0


@cache
def _racks() -> dict[float, Rack]:
    return {
        float(r["length_in"]): Rack(
            float(r["length_in"]),
            float(r["slot_pitch_in"]),
            int(r["anchors"]),
            float(r["width_in"]),
            r["source"],
        )
        for r in data.rows("vault_hardware", "rack")
    }


@cache
def _arms() -> dict[float, Arm]:
    return {
        float(r["length_in"]): Arm(float(r["length_in"]), float(r["rated_lbf"]), r["source"])
        for r in data.rows("vault_hardware", "arm")
    }


@cache
def _parts() -> dict[str, VaultPart]:
    return {
        r["slug"]: VaultPart(
            r["slug"],
            r["label"],
            r["kind"],
            r["level"],
            float(r["length_in"]) * IN_MM,
            float(r["width_in"]) * IN_MM,
            float(r["thickness_in"]) * IN_MM,
            r["source"],
        )
        for r in data.rows("vault_hardware", "part")
    }


@cache
def _rules() -> dict[str, Rule]:
    return {
        r["slug"]: Rule(
            r["slug"],
            float(r["max_rack_spacing_in"]),
            float(r["min_arm_gap_in"]),
            float(r["min_closure_clear_in"]),
            r["source"],
            float(r["min_window_edge_in"]),
            float(r["window_margin_in"]),
            float(r["work_zone_in"]),
            float(r["max_projection_in"]),
        )
        for r in data.rows("vault_hardware", "rule")
    }


def racks() -> tuple[Rack, ...]:
    """Every stock cable rack, shortest first.

    >>> [r.length_in for r in racks()]
    [18.0, 24.0, 36.0, 48.0, 60.0]
    """
    return tuple(sorted(_racks().values(), key=lambda r: r.length_in))


def rack(length_in: float) -> Rack:
    """The stock cable rack of a length.

    Raises
    ------
    VaultHardwareError
        No stock rack is that long.

    >>> rack(36).anchors
    3
    """
    try:
        return _racks()[float(length_in)]
    except KeyError:
        have = ", ".join(f"{r.length_in:g}" for r in racks())
        raise VaultHardwareError(
            f"No {length_in:g} in cable rack: stock racks are {have} in."
        ) from None


def arms() -> tuple[Arm, ...]:
    """Every stock rack arm, shortest first.

    >>> [a.length_in for a in arms()]
    [4.0, 6.0, 8.0, 10.0, 12.0, 14.0]
    """
    return tuple(sorted(_arms().values(), key=lambda a: a.length_in))


def arm(length_in: float) -> Arm:
    """The stock rack arm of a reach.

    Raises
    ------
    VaultHardwareError
        No stock arm reaches that far.

    >>> arm(8).rated_lbf
    250.0
    """
    try:
        return _arms()[float(length_in)]
    except KeyError:
        have = ", ".join(f"{a.length_in:g}" for a in arms())
        raise VaultHardwareError(
            f"No {length_in:g} in rack arm: stock arms are {have} in."
        ) from None


def vault_parts() -> dict[str, VaultPart]:
    """Every other piece (saddle, anchor, closure bracket), by slug.

    >>> list(vault_parts())
    ['cable-saddle', 'wedge-anchor-1-2in', 'closure-bracket']
    """
    return dict(_parts())


def vault_part(slug: str) -> VaultPart:
    """One piece by its slug.

    Raises
    ------
    VaultHardwareError
        No such piece.
    """
    try:
        return _parts()[slug]
    except KeyError:
        raise VaultHardwareError(
            f"No vault part {slug!r}. {suggest(slug, _parts())}".strip()
        ) from None


def rule(slug: str = "typical") -> Rule:
    """The planning limits of a rule row.

    >>> rule().max_rack_spacing_in
    36.0
    """
    try:
        return _rules()[slug]
    except KeyError:
        raise VaultHardwareError(f"No racking rule {slug!r}.") from None


SEAL_KINDS = ("plug", "cable", "multi-cable", "innerduct")


@dataclass(frozen=True, slots=True)
class Seal:
    """A seal that closes a duct end at the inside face of a wall: its ``kind`` (one of
    ``SEAL_KINDS``: a ``plug`` closes an empty duct or innerduct, a ``cable`` or
    ``multi-cable`` seal closes one round up to ``max_cables``, an ``innerduct`` seal closes a
    duct round its innerducts)."""

    slug: str
    label: str
    kind: str
    max_cables: int
    source: str


@cache
def _seals() -> dict[str, Seal]:
    return {
        r["slug"]: Seal(
            r["slug"], r["label"], r["kind"], int(r.get("max_cables", 0)), r["source"]
        )  # fmt: skip
        for r in data.rows("vault_hardware", "seal")
    }


def seals() -> tuple[Seal, ...]:
    """Every seal of ``data/vault_hardware.toml``.

    >>> [s.slug for s in seals()]
    ['duct-plug', 'cable-seal', 'multi-cable-seal', 'innerduct-seal']
    """
    return tuple(_seals().values())


def seal(slug: str) -> Seal:
    """A seal by its slug.

    >>> seal("multi-cable-seal").max_cables
    4
    """
    try:
        return _seals()[slug]
    except KeyError:
        raise VaultHardwareError(
            f"No seal {slug!r}. {suggest(slug, list(_seals()))}".strip()
        ) from None


# The racking ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Cable:
    """A cable on a rack arm: its ``name``, its ``type`` (a row of ``cabling.osp.osp_cables``;
    empty when only its diameter is known) and its outside diameter (``od_mm``; None: its
    type's)."""

    name: str
    type: str = ""
    od_mm: float | None = None

    def __post_init__(self):
        if not self.type and self.od_mm is None:
            raise VaultHardwareError(f"Cable {self.name} needs a type or an od_mm.")
        if self.type:
            from ..cabling.osp import osp_cable

            osp_cable(self.type)

    @property
    def diameter_mm(self) -> float:
        """Its outside diameter in mm."""
        if self.od_mm is not None:
            return self.od_mm
        from ..cabling.osp import osp_cable

        return osp_cable(self.type).od_mm

    @property
    def weight_kg_per_m(self) -> float | None:
        """Its weight per meter, from its type (None: no type)."""
        if not self.type:
            return None
        from ..cabling.osp import osp_cable

        return osp_cable(self.type).weight_kg_per_m


@dataclass(frozen=True, slots=True)
class Level:
    """One arm level: the arm's reach (``arm_in``, a stock arm), the ``slot`` of each rack it
    sits in (1 is the top slot) and the ``cables`` on it, side by side from the wall out."""

    arm_in: float
    slot: int
    cables: tuple[Cable, ...] = ()

    def __post_init__(self):
        arm(self.arm_in)
        if self.slot < 1:
            raise VaultHardwareError(f"Slot {self.slot}: slots count from 1 at a rack's top.")

    @property
    def arm(self) -> Arm:
        """Its arm."""
        return arm(self.arm_in)

    @property
    def reach_mm(self) -> float:
        """How far off the rack its cables reach, side by side."""
        if not self.cables:
            return 0.0
        ods = [c.diameter_mm for c in self.cables]
        return _ARM_ROOT_MM + sum(ods) + _CABLE_GAP_MM * (len(ods) - 1)

    @property
    def names(self) -> str:
        """Its cables' names, joined."""
        return ", ".join(c.name for c in self.cables)


@dataclass(frozen=True, slots=True)
class ClosureMount:
    """A splice closure on the wall: its ``tag``, its ``type`` (a ``splice-closure`` row of
    ``data/enclosures.toml``) and its center, ``u_mm`` along the wall from its left end (seen
    from inside) and ``z_mm`` down from the ceiling. An in-line closure lies along the wall,
    a dome closure stands up it."""

    tag: str
    type: str
    u_mm: float
    z_mm: float

    def __post_init__(self):
        from ..cabling.enclosures import enclosure_type

        if enclosure_type(self.type).kind != "splice-closure":
            raise VaultHardwareError(f"Closure {self.tag}: {self.type} is not a splice closure.")

    @property
    def horizontal(self) -> bool:
        """True for an in-line closure, which lies along the wall."""
        return "inline" in self.type or "in-line" in self.type

    @property
    def size_mm(self) -> tuple[float, float, float]:
        """Its width along the wall, its height up it and how far it stands off it."""
        from ..cabling.enclosures import enclosure_type

        t = enclosure_type(self.type)
        length, width = (t.length_mm or 400.0), (t.width_mm or 300.0)
        if self.horizontal:
            return (length, width, width)
        return (width, length, width)

    @property
    def label(self) -> str:
        """Its tag and type name."""
        from ..cabling.enclosures import enclosure_type

        return f"{self.tag}, {enclosure_type(self.type).name.lower()}"


@dataclass(frozen=True, slots=True)
class Racking:
    """One wall of a structure racked: the ``structure``'s tag, its ``wall`` (one of
    ``WALLS``, as the structure faces unturned), its type (``type``, a slug of
    ``pathways.structures.structure_types``), ``count`` racks of ``rack_in`` set
    ``spacing_mm`` apart and centered on the wall, each with its top ``top_mm`` below the
    ceiling, the arm ``levels`` every rack carries, the ``closures`` hung between them and
    the ``windows`` (``pathways.structures.Window``) cast in the wall, which racks and closure
    brackets must stay clear of."""

    structure: str
    wall: str
    type: str
    rack_in: float
    count: int
    spacing_mm: float
    top_mm: float = _TOP_MM
    levels: tuple[Level, ...] = ()
    closures: tuple[ClosureMount, ...] = ()
    windows: tuple[Window, ...] = ()
    name: str = field(default="", compare=False)

    def __post_init__(self):
        if any(w.wall != self.wall for w in self.windows):
            raise VaultHardwareError(f"{self.structure}: a racking's windows are in its wall.")
        if self.wall not in WALLS:
            raise VaultHardwareError(f"A wall is one of {', '.join(WALLS)}, not {self.wall!r}.")
        structure_type(self.type)
        rack(self.rack_in)
        if self.count < 1:
            raise VaultHardwareError(f"{self.structure}: a racked wall has at least one rack.")

    @property
    def rack(self) -> Rack:
        """Its racks' type."""
        return rack(self.rack_in)

    @property
    def span_mm(self) -> float:
        """The wall's inside length."""
        t = structure_type(self.type)
        return t.inside_length_mm if self.wall in ("north", "south") else t.inside_width_mm

    @property
    def depth_mm(self) -> float:
        """The wall's inside height, ceiling to floor."""
        return structure_type(self.type).inside_depth_mm

    @property
    def positions_mm(self) -> tuple[float, ...]:
        """Each rack's centerline along the wall, from its left end seen from inside."""
        u0 = (self.span_mm - (self.count - 1) * self.spacing_mm) / 2
        return tuple(round(u0 + i * self.spacing_mm, 3) for i in range(self.count))

    def level_z_mm(self, level: Level) -> float:
        """How far below the ceiling a level's arms sit."""
        return self.top_mm + level.slot * self.rack.pitch_mm

    @property
    def cables(self) -> tuple[Cable, ...]:
        """Every cable on its arms, top level first."""
        return tuple(c for lv in self.levels for c in lv.cables)

    def items(self, *, closures: bool = True) -> list[tuple[int, VaultPart]]:
        """Its parts list: racks, their anchors, arms by reach, saddles (one for each cable on
        each arm), closure brackets (two each, with two anchors each) and, unless
        ``closures`` is False, the closures themselves."""
        n = self.count
        out: dict[str, list] = {}

        def add(k: int, p: VaultPart) -> None:
            if k:
                out.setdefault(p.slug, [0, p])[0] += k

        anchor = vault_part("wedge-anchor-1-2in")
        add(n, self.rack.part)
        add(n * self.rack.anchors + 4 * len(self.closures), anchor)
        for lv in self.levels:
            add(n, lv.arm.part)
        add(n * len(self.cables), vault_part("cable-saddle"))
        add(2 * len(self.closures), vault_part("closure-bracket"))
        from ..cabling.enclosures import enclosure_type

        for c in self.closures if closures else ():
            t = enclosure_type(c.type)
            add(1, VaultPart(t.slug, t.name.lower(), "closure", "accessory", 0.0, 0.0, 0.0,
                             t.source))  # fmt: skip
        return [(k, p) for k, p in out.values()]

    def assembly_type(self) -> AssemblyType:
        """The racking as a ``parts.assembly.AssemblyType``, for a bill of materials: its
        hardware, without the closures, which a site counts on their own."""
        from ..parts.assembly import AssemblyType, PartType
        from ..parts.assembly import Line as PartLine

        lines = tuple(
            PartLine(PartType(f"generic:{p.slug}", p.label, p.kind, p.level, source=p.source), n)
            for n, p in self.items(closures=False)
        )
        slug = re.sub(r"[^a-z0-9]+", "-", f"{self.structure}-{self.wall}".lower()).strip("-")
        return AssemblyType(
            f"generic:vault-racking-{slug}",
            self.name or f"{self.structure} {self.wall} wall racking",
            "vault-racking",
            lines,
            level="accessory",
        )


class Problem(BaseProblem):
    """Something wrong with a racking: its ``kind`` (``spacing``, ``fit``, ``depth``,
    ``slot``, ``gap``, ``reach``, ``load``, ``closure``, ``window``), a ``message`` and what it
    concerns."""


def _arm_for(reach_mm: float) -> Arm | None:
    return next((a for a in arms() if at_least(a.length_mm, reach_mm)), None)


def check(r: Racking, *, rule_slug: str = "typical") -> list[Problem]:
    """What is wrong with a racking: racks farther apart than the rule's spacing, or off the
    ends of the wall; a rack too long for the wall's depth under ``top_mm``; an arm level
    outside the rack's slots, or too close to the next one for the rule's gap and its
    cables; arms too short for their cables or loaded past their rating (each arm carries
    its cables' weight over one spacing); a closure too close to a rack, an arm level or
    the floor, or off the wall; a rack or a closure and its brackets over one of the wall's
    windows, or less than the closure clearance from it.

    Parameters
    ----------
    r
        The racking.
    rule_slug
        The rule row of ``data/vault_hardware.toml``.

    Returns
    -------
    list[Problem]
        What is wrong; empty when nothing is.
    """
    lim = rule(rule_slug)
    rk, out = r.rack, []
    max_mm = lim.max_rack_spacing_in * IN_MM
    if r.count > 1 and not at_least(max_mm, r.spacing_mm):
        need = math.ceil((r.count - 1) * r.spacing_mm / max_mm - EPS) + 1
        out.append(Problem(
            "spacing",
            f"Racks {r.spacing_mm:.0f} mm apart on {r.structure}'s {r.wall} wall; the rule "
            f"allows {max_mm:.0f} mm. Use {need} racks.",
            (r.structure,), source=lim.source,
        ))  # fmt: skip
    pos = r.positions_mm
    if pos[0] - rk.width_mm / 2 < -EPS or pos[-1] + rk.width_mm / 2 > r.span_mm + EPS:
        out.append(Problem(
            "fit",
            f"{r.count} racks {r.spacing_mm:.0f} mm apart run past the ends of "
            f"{r.structure}'s {r.span_mm:.0f} mm {r.wall} wall.",
            (r.structure,),
        ))  # fmt: skip
    if r.top_mm + rk.length_mm + FLOOR_MM > r.depth_mm + EPS:
        fits = [x for x in racks() if r.top_mm + x.length_mm + FLOOR_MM <= r.depth_mm + EPS]
        use = f"use a {fits[-1].length_in:g} in rack" if fits else "no stock rack fits"
        out.append(Problem(
            "depth",
            f"A {rk.length_in:g} in rack {r.top_mm:.0f} mm below the ceiling leaves less than "
            f"{FLOOR_MM:.0f} mm to {r.structure}'s floor: {use}.",
            (r.structure,), source=rk.source,
        ))  # fmt: skip
    gap_mm = lim.min_arm_gap_in * IN_MM
    prev = None
    for lv in sorted(r.levels, key=lambda lv: lv.slot):
        if lv.slot > rk.slots:
            out.append(Problem(
                "slot",
                f"Slot {lv.slot} is past the {rk.slots} slots of a {rk.length_in:g} in rack.",
                (lv.slot,),
            ))  # fmt: skip
        if prev is not None:
            apart = (lv.slot - prev.slot) * rk.pitch_mm
            need_mm = max(gap_mm, max((c.diameter_mm for c in lv.cables), default=0.0))
            if not at_least(apart, need_mm):
                out.append(Problem(
                    "gap",
                    f"Arms at slots {prev.slot} and {lv.slot} are {apart:.0f} mm apart; "
                    f"they need {need_mm:.0f} mm.",
                    (prev.slot, lv.slot), source=lim.source,
                ))  # fmt: skip
        prev = lv
        if lv.cables and not at_least(lv.arm.length_mm, lv.reach_mm):
            better = _arm_for(lv.reach_mm)
            use = f"use {better.length_in:g} in arms" if better else "split them over two arms"
            out.append(Problem(
                "reach",
                f"The {lv.arm_in:g} in arms at slot {lv.slot} reach {lv.arm.length_mm:.0f} mm, "
                f"and {lv.names} need {lv.reach_mm:.0f} mm: {use}.",
                (lv.slot,), source=lv.arm.source,
            ))  # fmt: skip
        weights = [c.weight_kg_per_m for c in lv.cables]
        if weights and all(w is not None for w in weights):
            load_n = sum(w or 0.0 for w in weights) * r.spacing_mm / 1000 * G_N_PER_KG
            if not at_least(lv.arm.rated_n, load_n):
                out.append(Problem(
                    "load",
                    f"Each {lv.arm_in:g} in arm at slot {lv.slot} carries {load_n:.0f} N; it is "
                    f"rated {lv.arm.rated_n:.0f} N.",
                    (lv.slot,), source=lv.arm.source,
                ))  # fmt: skip
    clear = lim.min_closure_clear_in * IN_MM
    for c in r.closures:
        w, h, _ = c.size_mm
        x0, x1, z0, z1 = c.u_mm - w / 2, c.u_mm + w / 2, c.z_mm - h / 2, c.z_mm + h / 2
        why = ""
        if x0 < -EPS or x1 > r.span_mm + EPS or z0 < -EPS:
            why = "runs off the wall"
        elif z1 + clear > r.depth_mm + EPS:
            why = f"is less than {clear:.0f} mm off the floor"
        elif z0 < r.top_mm + rk.length_mm + clear - EPS and any(
            abs(u - c.u_mm) < w / 2 + rk.width_mm / 2 + clear - EPS for u in pos
        ):
            why = f"is less than {clear:.0f} mm from a rack"
        else:
            for lv in r.levels:
                z = r.level_z_mm(lv)
                top = z - max((cb.diameter_mm for cb in lv.cables), default=0.0)
                if z1 + clear > top + EPS and z0 - clear < z - EPS:
                    why = f"is less than {clear:.0f} mm from the arms at slot {lv.slot}"
                    break
        if why:
            out.append(Problem(
                "closure", f"Closure {c.tag} {why}.", (c.tag,), source=lim.source,
            ))  # fmt: skip
    for wn in r.windows:
        u0, u1, z0, z1 = wn.box_mm
        bottom = r.top_mm + rk.length_mm
        for i, u in enumerate(pos):
            if (u + rk.width_mm / 2 > u0 - clear + EPS and u - rk.width_mm / 2 < u1 + clear - EPS
                    and bottom > z0 - clear + EPS and r.top_mm < z1 + clear - EPS):  # fmt: skip
                out.append(Problem(
                    "window",
                    f"Rack {i + 1} at {u:.0f} mm on {r.structure}'s {r.wall} wall is less than "
                    f"{clear:.0f} mm from {wn.label}: move the racks or rack another wall.",
                    (wn.tag, i + 1), source=lim.source,
                ))  # fmt: skip
        for c in r.closures:
            w, h, _ = c.size_mm
            if (abs(c.u_mm - wn.u_mm) < (w + wn.width_mm) / 2 + clear - EPS
                    and abs(c.z_mm - wn.z_mm) < (h + wn.height_mm) / 2 + clear - EPS):  # fmt: skip
                out.append(Problem(
                    "window",
                    f"Closure {c.tag} and its brackets are less than {clear:.0f} mm from "
                    f"{wn.label}.",
                    (wn.tag, c.tag), source=lim.source,
                ))  # fmt: skip
    return out


# The site ------------------------------------------------------------------------------
def _structure(site, tag: str):
    for s in site.structures:
        if s.tag == tag:
            return s
    raise VaultHardwareError(f"{site.name} has no structure {tag!r}.")


def _through(site, tag: str) -> list[Cable]:
    from ..cabling.osp import marks

    out = []
    for p in site.cables:
        if any(m.at == tag for m in marks(site, p)):
            out.append(Cable(p.name, p.cable))
    return out


def _free_wall(site, s) -> str:
    from .underground import DuctRoute

    used = {s.wall_of(w) for w in site.pathways if isinstance(w, DuctRoute) and s.tag in (w.a, w.b)}
    free = [w for w in WALLS if w not in used] or list(WALLS)
    # a wall with no windows first, then the longest
    return max(free, key=lambda w: (not s.windows_in(w), s.wall_span_mm(w), -WALLS.index(w)))


def rack_wall(
    site: Site,
    structure: str,
    wall: str | None = None,
    *,
    per_arm: int = 2,
    top_mm: float = _TOP_MM,
    rule_slug: str = "typical",
) -> Racking:
    """Rack a wall of a site's structure for the cables placed through it and its closures.

    The wall is the longest one that no duct route comes in through and has no window
    (``Structure.windows``), unless given; the racking carries that wall's windows, which
    ``check`` keeps the racks and closures clear of. The racks are the longest stock ones that
    leave ``FLOOR_MM`` under them, as few as the rule's spacing allows, ``INSET_MM`` in from
    each corner. The cables go ``per_arm`` to an arm, in the order the site places them, each
    level on the shortest arm that reaches them and far enough below the one above for the
    rule's gap. Each closure set at the structure hangs centered between two racks, below the
    lowest arms with the rule's clearance, or, where it is too wide for the space between
    them, under the racks along the wall.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    structure
        The tag of one of its below-grade structures.
    wall
        The wall to rack (None: chosen as above).
    per_arm
        The most cables on one arm.
    top_mm
        From the ceiling to the top of each rack.
    rule_slug
        The rule row of ``data/vault_hardware.toml``.

    Returns
    -------
    Racking
        The racked wall.

    Raises
    ------
    VaultHardwareError
        No such structure, or it is not below grade.
    """
    s = _structure(site, structure)
    if not s.below_grade:
        raise VaultHardwareError(f"{s.tag} is a {s.kind}, not below grade: it has no walls.")
    lim, t = rule(rule_slug), s.structure_type
    wall = wall or _free_wall(site, s)
    span = t.inside_length_mm if wall in ("north", "south") else t.inside_width_mm
    fits = [x for x in racks() if top_mm + x.length_mm + FLOOR_MM <= t.inside_depth_mm + EPS]
    rk = fits[-1] if fits else racks()[0]
    run = max(span - 2 * INSET_MM, 0.0)
    max_mm = lim.max_rack_spacing_in * IN_MM
    count = max(2, math.ceil(run / max_mm - EPS) + 1) if run > 0 else 1
    spacing = round(run / (count - 1), 1) if count > 1 else 0.0
    cables = _through(site, s.tag)
    levels: list[Level] = []
    slot = _FIRST_SLOT
    gap_slots = math.ceil(lim.min_arm_gap_in / rk.slot_pitch_in - EPS)
    for i in range(0, len(cables), max(per_arm, 1)):
        group = tuple(cables[i : i + max(per_arm, 1)])
        probe = Level(arms()[-1].length_in, slot, group)
        a = _arm_for(probe.reach_mm) or arms()[-1]
        if levels:
            od = max(c.diameter_mm for c in group)
            slot += max(gap_slots, math.ceil((od + lim.min_arm_gap_in * IN_MM) / rk.pitch_mm))
        levels.append(Level(a.length_in, slot, group))
    r = Racking(s.tag, wall, s.type, rk.length_in, count, spacing, top_mm, tuple(levels),
                windows=s.windows_in(wall), name=f"{s.tag} {wall} wall racking")  # fmt: skip
    closures = [c for c in getattr(site, "closures", ()) if c.at == s.tag]
    if closures:
        pos = r.positions_mm
        bays = [(pos[i] + pos[i + 1]) / 2 for i in range(len(pos) - 1)] or [span / 2]
        mid = len(bays) // 2
        order = sorted(range(len(bays)), key=lambda i: (abs(i - mid), i))
        low = max((r.level_z_mm(lv) for lv in levels), default=top_mm)
        clear = lim.min_closure_clear_in * IN_MM
        under = r.top_mm + rk.length_mm  # the racks' bottom
        mounts, below = [], 0
        for k, c in enumerate(closures):
            w, h, _ = ClosureMount(c.tag, c.type, 0.0, 0.0).size_mm
            bay = rk.width_mm + w + 2 * clear <= spacing + EPS
            if bay or under + 2 * clear + h > t.inside_depth_mm + EPS:
                u = bays[order[k % len(bays)]]
                z = low + clear + h / 2 + (k // len(bays)) * (h + clear)
            else:  # too wide for a bay between racks: under the racks, along the wall
                u = span / 2 + (below - (len(closures) - 1) / 2) * (w + clear)
                z, below = under + clear + h / 2, below + 1
            mounts.append(ClosureMount(c.tag, c.type, round(u, 1), round(z, 1)))
        r = Racking(r.structure, r.wall, r.type, r.rack_in, r.count, r.spacing_mm, r.top_mm,
                    r.levels, tuple(mounts), r.windows, name=r.name)  # fmt: skip
    return r


def rackings(site: Site) -> list[Racking]:
    """A racked wall for every maintenance hole of a site that a placed cable passes
    through, by ``rack_wall``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[Racking]
        One for each such structure, in the site's order.
    """
    out = []
    for s in site.structures:
        if s.kind in RACKED_KINDS and _through(site, s.tag):
            out.append(rack_wall(site, s.tag))
    return out


# Text ----------------------------------------------------------------------------------
_HEAD = re.compile(
    r"^\s*(?P<tag>\S+)\s+(?P<wall>\w+)\s+wall\s*,\s*(?P<type>[\w.-]+)\s*:\s*(?P<count>\d+)\s*[×x]"
    r"\s*(?P<len>[\d.]+)\s*in\s+racks?\s*(?:at\s+(?P<sp>[\d.]+)\s*mm)?"
    r"(?:\s*,\s*top\s+(?P<top>[\d.]+)\s*mm)?\s*$",
    re.IGNORECASE,
)
_LEVEL = re.compile(
    r"^\s*(?P<arm>[\d.]+)\s*in\s+arms?\s+at\s+slot\s+(?P<slot>\d+)\s*(?::\s*(?P<cables>.*))?$",
    re.IGNORECASE,
)
_CLOSURE = re.compile(
    r"^\s*closure\s+(?P<tag>\S+)\s+(?P<type>[\w.-]+)\s+at\s+(?P<u>[\d.]+)\s*mm\s*,\s*"
    r"(?P<z>[\d.]+)\s*mm\s+down\s*$",
    re.IGNORECASE,
)
_WINDOW = re.compile(
    r"^\s*(?:window|knockout)\s+(?P<tag>\S+)\s+(?:(?P<kind>knockout|window)\s+)?"
    r"(?P<w>[\d.]+)\s*[×x]\s*(?P<h>[\d.]+)\s*mm\s+at\s+(?P<u>[\d.]+)\s*mm\s*,\s*"
    r"(?P<z>[\d.]+)\s*mm\s+down(?:\s*,\s*for\s+(?P<route>\S+))?\s*$",
    re.IGNORECASE,
)


def _clauses(text: str) -> list[tuple[int, str]]:
    out, start = [], 0
    for part in text.split(";"):
        out.append((start, part))
        start += len(part) + 1
    return out


def _cable(word: str) -> Cable:
    bits = word.split()
    if len(bits) == 1:
        raise VaultHardwareError(f"Cable {bits[0]} needs its type or its diameter (18 mm).")
    if len(bits) == 3 and bits[2].lower() == "mm":
        return Cable(bits[0], od_mm=float(bits[1]))
    m = re.fullmatch(r"([\d.]+)mm", bits[1].lower()) if len(bits) == 2 else None
    if m:
        return Cable(bits[0], od_mm=float(m.group(1)))
    if len(bits) != 2:
        raise VaultHardwareError(f"Write a cable as its name and type, not {word!r}.")
    return Cable(bits[0], bits[1])


def _read(text: str) -> tuple[Racking | None, list[LineError]]:
    errors: list[LineError] = []
    clauses = _clauses(text)
    at, first = clauses[0]
    m = _HEAD.match(first)
    if not m:
        return None, [
            LineError(
                "A racking line starts with the structure, its wall and type, and its racks.",
                text,
                (at, at + len(first)),
                hint="Write it as: MH-1 north wall, mh-4x6x7-h20: 3 × 36 in rack at 610 mm.",
            )
        ]
    head: dict[str, Any] = {
        "structure": m["tag"],
        "wall": m["wall"].lower(),
        "type": m["type"],
        "rack_in": float(m["len"]),
        "count": int(m["count"]),
        "spacing_mm": float(m["sp"] or 0.0),
        "top_mm": float(m["top"]) if m["top"] else _TOP_MM,
    }
    for key, span in (("wall", m.span("wall")), ("type", m.span("type")), ("len", m.span("len"))):
        try:
            if key == "wall" and head["wall"] not in WALLS:
                raise VaultHardwareError(
                    f"A wall is one of {', '.join(WALLS)}. {suggest(head['wall'], WALLS)}".strip()
                )
            if key == "type":
                structure_type(head["type"])
            if key == "len":
                rack(head["rack_in"])
        except ICTDesignError as e:
            errors.append(LineError(str(e).split("\n")[0], text, (at + span[0], at + span[1])))
    levels: list[Level] = []
    closures: list[ClosureMount] = []
    windows: list[Window] = []
    for at, clause in clauses[1:]:
        lead = len(clause) - len(clause.lstrip())
        where = (at + lead, at + len(clause.rstrip()))
        if not clause.strip():
            continue
        lm, cm, wm = _LEVEL.match(clause), _CLOSURE.match(clause), _WINDOW.match(clause)
        try:
            if lm:
                words = [w.strip() for w in (lm["cables"] or "").split(",") if w.strip()]
                levels.append(Level(float(lm["arm"]), int(lm["slot"]),
                                    tuple(_cable(w) for w in words)))  # fmt: skip
            elif cm:
                closures.append(ClosureMount(cm["tag"], cm["type"], float(cm["u"]),
                                             float(cm["z"])))  # fmt: skip
            elif wm:
                windows.append(Window(wm["tag"], head["wall"], float(wm["u"]), float(wm["z"]),
                                      float(wm["w"]), float(wm["h"]),
                                      (wm["kind"] or "knockout").lower(),
                                      wm["route"] or ""))  # fmt: skip
            else:
                errors.append(LineError(
                    "After the racks come arm levels, closures and windows, split by "
                    "semicolons.",
                    text, where,
                    hint="Write 8 in arm at slot 2: F-1 loose-tube-144, closure SC-1 "
                    "inline-closure-96 at 914 mm, 1500 mm down, or window KO-1 knockout "
                    "460 × 360 mm at 914 mm, 760 mm down.",
                ))  # fmt: skip
        except ICTDesignError as e:
            errors.append(LineError(str(e).split("\n")[0], text, where))
    if errors:
        return None, errors
    try:
        r = Racking(levels=tuple(levels), closures=tuple(closures), windows=tuple(windows), **head)
    except ICTDesignError as e:
        return None, [LineError(str(e).split("\n")[0], text)]
    return r, []


def parse(text: str) -> Racking:
    """A racking from its line of text: the structure's tag, the wall and the structure's
    type, the racks (``3 × 36 in rack at 762 mm``, optionally ``top 305 mm``), then, split by
    semicolons, each arm level (``8 in arm at slot 2: F-1 loose-tube-144, F-2 18 mm``), each
    closure (``closure SC-1 inline-closure-96 at 914 mm, 1500 mm down``) and each window in
    the wall (``window KO-1 knockout 460 × 360 mm at 914 mm, 760 mm down``, optionally
    ``, for D-1``, the duct route through it).

    Raises
    ------
    LineError
        The line can't be read; ``diagnose`` lists every reason.

    >>> parse("MH-1 north wall, mh-4x6x7-h20: 3 × 36 in rack at 762 mm").rack.slots
    24
    """
    r, errors = _read(text)
    if errors:
        raise errors[0]
    assert r is not None
    return r


def diagnose(text: str) -> list[LineError]:
    """Every reason a racking line can't be read, each with the words it is about.

    >>> [e.message for e in diagnose("MH-1 north wall, mh-4x6x7-h20: 3 × 30 in rack at 762 mm")]
    ['No 30 in cable rack: stock racks are 18, 24, 36, 48, 60 in.']
    """
    return _read(text)[1]


def describe(r: Racking) -> str:
    """A racking as its line of text, which ``parse`` reads back.

    >>> r = parse("MH-1 north wall, mh-4x6x7-h20: 3 × 36 in rack at 762 mm; 8 in arm at slot 2:"
    ...           " F-1 loose-tube-144")
    >>> parse(describe(r)) == r
    True
    """
    out = [
        f"{r.structure} {r.wall} wall, {r.type}: {r.count} × {r.rack_in:g} in rack at "
        f"{r.spacing_mm:g} mm" + (f", top {r.top_mm:g} mm" if r.top_mm != _TOP_MM else "")
    ]
    for lv in r.levels:
        cables = ", ".join(
            f"{c.name} {c.type}" if c.type else f"{c.name} {c.diameter_mm:g} mm" for c in lv.cables
        )
        out.append(f"{lv.arm_in:g} in arm at slot {lv.slot}" + (f": {cables}" if cables else ""))
    for c in r.closures:
        out.append(f"closure {c.tag} {c.type} at {c.u_mm:g} mm, {c.z_mm:g} mm down")
    for w in r.windows:
        out.append(f"window {w.tag} {w.kind} {w.width_mm:g} × {w.height_mm:g} mm at "
                   f"{w.u_mm:g} mm, {w.z_mm:g} mm down"
                   + (f", for {w.route}" if w.route else ""))  # fmt: skip
    return "; ".join(out)


def bom(rs: list[Racking]) -> list[tuple[int, str, str]]:
    """The parts of rackings, totaled: (count, slug, label), racks first, then arms, saddles,
    anchors, brackets and closures.

    >>> bom([parse("MH-1 north wall, mh-4x6x7-h20: 3 × 36 in rack at 762 mm")])
    [(3, 'cable-rack-36in', 'cable rack, 36 in'), \
(9, 'wedge-anchor-1-2in', 'wedge anchor, 1/2 in × 3-3/4 in, with nut and washer')]
    """
    order = ("rack", "arm", "saddle", "anchor", "closure-bracket", "closure")
    tot: dict[str, list] = {}
    for r in rs:
        for n, p in r.items():
            tot.setdefault(p.slug, [0, p])[0] += n
    rows = sorted(tot.values(), key=lambda v: (order.index(v[1].kind), v[1].length_mm, v[1].slug))
    return [(n, p.slug, p.label) for n, p in rows]


# Drawings ------------------------------------------------------------------------------
STEEL = "#c9ccd1"
_DARK_STEEL = "#8f959d"
CONCRETE = "#ecebe6"
CABLE = "#1f6fb2"
CLOSURE = "#3b4450"
WINDOW = "#ffffff"  # a window or knockout in the wall
FONT_MM = 28.0


def _rack_side(d: Drawing, x: float, y: float, rk: Rack, *, slots: bool = True) -> None:
    d.add(Rect(x - rk.width_mm / 2, y, rk.width_mm, rk.length_mm, fill=STEEL, stroke=INK,
               width=0.8))  # fmt: skip
    if slots:
        for k in range(1, rk.slots + 1):
            yy = y + k * rk.pitch_mm
            d.add(Line(x - rk.width_mm / 4, yy, x + rk.width_mm / 4, yy, stroke=_DARK_STEEL,
                       width=1.2))  # fmt: skip
    for k in range(rk.anchors):
        yy = y + rk.length_mm * (k + 0.5) / rk.anchors
        d.add(Circle(x, yy, 7, fill="#ffffff", stroke=INK, width=0.8))


def _arm_side(d: Drawing, x: float, y: float, a: Arm) -> None:
    """An arm from the side: it leaves the rack at x and reaches right, its tip turned up."""
    d.add(Rect(x, y - 10, a.length_mm, 10, fill=STEEL, stroke=INK, width=0.8))
    d.add(Rect(x + a.length_mm - 10, y - 30, 10, 30, fill=STEEL, stroke=INK, width=0.8))


def parts_drawing(*, title: str = "Vault racking hardware") -> Drawing:
    """Each stock rack and arm, the saddle, the anchor and the closure bracket, drawn from the
    side to scale and labeled: a catalog page.

    >>> parts_drawing().title
    'Vault racking hardware'
    """
    d = Drawing(view=(0, 0, 1, 1), units="mm", stroke=0.8, font=FONT_MM, title=title)
    x = 0.0
    tallest = max(r.length_mm for r in racks())
    for rk in racks():
        _rack_side(d, x, 0, rk)
        d.add(Text(x, tallest + FONT_MM * 1.6, rk.part.label, FONT_MM * 0.8, color=INK))
        x += 260
    x += 60
    y = 40.0
    for a in arms():
        _arm_side(d, x, y, a)
        d.add(Text(x, y + FONT_MM * 1.2, f"{a.part.label} · {a.rated_lbf:g} lbf", FONT_MM * 0.8,
                   anchor="start", color=INK))  # fmt: skip
        y += 150
    xr = x + arms()[-1].length_mm + 160
    sad = vault_part("cable-saddle")
    d.add(Rect(xr, 40, sad.length_mm, sad.thickness_mm, fill="#2b2b2b", stroke=INK, width=0.8))
    d.add(Text(xr, 40 + FONT_MM * 1.8, sad.label, FONT_MM * 0.8, anchor="start", color=INK))
    an = vault_part("wedge-anchor-1-2in")
    ya = 240.0
    d.add(Rect(xr, ya - an.width_mm / 2, an.length_mm, an.width_mm, fill=STEEL, stroke=INK,
               width=0.8))  # fmt: skip
    d.add(Rect(xr - 8, ya - 16, 8, 32, fill=STEEL, stroke=INK, width=0.8))
    d.add(Rect(xr - 22, ya - 12, 14, 24, fill=STEEL, stroke=INK, width=0.8))
    d.add(Text(xr, ya + FONT_MM * 1.6, "wedge anchor, 1/2 in", FONT_MM * 0.8, anchor="start",
               color=INK))  # fmt: skip
    br = vault_part("closure-bracket")
    yb = 420.0
    d.add(Rect(xr, yb, br.width_mm, br.length_mm, fill=STEEL, stroke=INK, width=0.8))
    d.add(Rect(xr, yb + br.length_mm / 2 - 10, br.thickness_mm, 20, fill=STEEL, stroke=INK,
               width=0.8))  # fmt: skip
    for k in (0.2, 0.8):
        d.add(Circle(xr + br.width_mm / 2, yb + br.length_mm * k, 7, fill="#ffffff", stroke=INK,
                     width=0.8))  # fmt: skip
    d.add(Text(xr + br.thickness_mm + 30, yb + br.length_mm / 2, br.label, FONT_MM * 0.8,
               anchor="start", color=INK))  # fmt: skip
    right = xr + 620
    bottom = max(tallest + FONT_MM * 2.5, y, yb + br.length_mm + 40)
    d.add(Text(-30, -FONT_MM * 1.5, title, FONT_MM * 1.2, anchor="start", color=INK))
    d.view = (-160, -FONT_MM * 3, right + 160, bottom + FONT_MM * 3)
    return d


def racking_drawing(r: Racking, *, title: str | None = None) -> Drawing:
    """A racked wall: in elevation, seen from inside, with its racks, the arms at each level
    and the cables they carry, its closures and their brackets and its windows (knockouts
    dashed); beside it a section through a rack that shows each arm's reach and the cables on
    it. Each part is numbered, with the parts list beside it, and the drawing dimensions the
    racks' spacing, the rack, the arm levels and each arm's reach. To scale, in mm.

    Parameters
    ----------
    r
        The racking.
    title
        A title over it (None: its name, or the structure and wall).

    Returns
    -------
    Drawing
        The drawing.

    >>> d = racking_drawing(parse("MH-1 north wall, mh-4x6x7-h20: 3 × 36 in rack at 762 mm"))
    >>> d.title
    'MH-1 north wall racking'
    """
    from ..draw import text_width

    title = title or r.name or f"{r.structure} {r.wall} wall racking"
    d = Drawing(view=(0, 0, 1, 1), units="mm", stroke=0.8, font=FONT_MM, title=title)
    span, depth, rk = r.span_mm, r.depth_mm, r.rack
    small = FONT_MM * 0.8
    numbers: dict[str, int] = {}
    for _, p in r.items():
        numbers.setdefault(p.slug, len(numbers) + 1)
    callouts: list[tuple[float, float, str]] = []
    # elevation
    d.add(Rect(0, 0, span, depth, fill=CONCRETE, stroke=INK, width=1.6))
    d.add(Text(span / 2, depth + FONT_MM * 1.4, f"{r.wall.capitalize()} wall, seen from inside",
               small, color=MUTED))  # fmt: skip
    for wn in r.windows:
        u0, _, z0, _ = wn.box_mm
        d.add(Rect(u0, z0, wn.width_mm, wn.height_mm, fill=WINDOW, stroke=INK, width=0.8,
                   dash=wn.kind == "knockout", title=wn.label))  # fmt: skip
        d.add(Text(wn.u_mm, wn.z_mm + small * 0.35, wn.tag, small, color=INK))
    pos = r.positions_mm
    for u in pos:
        _rack_side(d, u, r.top_mm, rk, slots=False)
    callouts.append((pos[0], r.top_mm + rk.length_mm * 0.25, rk.part.slug))
    callouts.append((pos[0], r.top_mm + rk.length_mm * 0.5 / rk.anchors, "wedge-anchor-1-2in"))
    for lv in r.levels:
        z = r.level_z_mm(lv)
        band = max((c.diameter_mm for c in lv.cables), default=0.0)
        if band:
            d.add(Rect(0, z - band - 4, span, band, fill=CABLE, stroke="none"))
            d.add(Text(12, z - band - 12, lv.names, small, anchor="start", color=CABLE))
        for u in pos:
            d.add(Rect(u - rk.width_mm / 2 - 6, z - 4, rk.width_mm + 12, 14, fill=_DARK_STEEL,
                       stroke=INK, width=0.8))  # fmt: skip
        callouts.append((pos[-1] + rk.width_mm / 2 + 6, z + 3, lv.arm.part.slug))
    for c in r.closures:
        w, h, _ = c.size_mm
        for k in (-0.35, 0.35):
            bx = c.u_mm + k * w if c.horizontal else c.u_mm
            by = c.z_mm if c.horizontal else c.z_mm + k * h
            d.add(Rect(bx - 25, by - h / 2 - 30 if c.horizontal else by - 25, 50,
                       h + 60 if c.horizontal else 50, fill=STEEL, stroke=INK,
                       width=0.8))  # fmt: skip
        d.add(Rect(c.u_mm - w / 2, c.z_mm - h / 2, w, h, fill=CLOSURE, stroke=INK, width=0.8,
                   rx=min(w, h) / 2))  # fmt: skip
        d.add(Text(c.u_mm, c.z_mm + small * 0.35, c.tag, small, color="#ffffff"))
        below = h / 2 + (30 if c.horizontal else 0)
        d.add(Text(c.u_mm, c.z_mm + below + FONT_MM * 1.2, c.label, small, color=INK))
        callouts.append((c.u_mm - w / 2, c.z_mm - h / 4, c.type))
        callouts.append(
            (c.u_mm - 0.35 * w if c.horizontal else c.u_mm, c.z_mm - h / 2 - 30, "closure-bracket")
        )
    # dimensions: along the top, the inset and spacing; down the left, the levels
    dim_top = -FONT_MM * 1.5
    marks = [0.0, *pos, span]
    for a, b in itertools.pairwise(marks):
        d.add(Dim(a, 0, b, 0, f"{b - a:.0f}", offset=-dim_top, size=small))
    d.add(Dim(0, 0, span, 0, f"wall {span:.0f}", offset=-dim_top + FONT_MM * 2.2, size=small))
    zs = [0.0, r.top_mm, *[r.level_z_mm(lv) for lv in r.levels], r.top_mm + rk.length_mm]
    zs = sorted({round(z, 3) for z in zs})
    x_dim = -FONT_MM * 1.2
    for a, b in itertools.pairwise(zs):
        d.add(Dim(0, a, 0, b, f"{b - a:.0f}", offset=x_dim, vertical=True, size=small))
    d.add(Dim(0, 0, 0, depth, f"depth {depth:.0f}", offset=x_dim - FONT_MM * 2.4, vertical=True,
              size=small))  # fmt: skip
    d.add(Dim(pos[0], r.top_mm, pos[0], r.top_mm + rk.length_mm,
              f"{rk.length_in:g} in rack", offset=-rk.width_mm - FONT_MM * 0.8, vertical=True,
              size=small))  # fmt: skip
    # section through a rack, to the right
    face = span + 700.0
    d.add(Rect(face - 150, 0, 150, depth, fill=CONCRETE, stroke=INK, width=1.6))
    d.add(Line(face, 0, face + 600, 0, stroke=INK, width=1.6))
    d.add(Line(face, depth, face + 600, depth, stroke=INK, width=1.6))
    d.add(Text(face + 250, depth + FONT_MM * 1.4, "Section at a rack", small, color=MUTED))
    d.add(Rect(face, r.top_mm, rk.width_mm, rk.length_mm, fill=STEEL, stroke=INK, width=0.8))
    root = face + rk.width_mm
    for lv in r.levels:
        z = r.level_z_mm(lv)
        _arm_side(d, root, z, lv.arm)
        x = root + _ARM_ROOT_MM
        for cb in lv.cables:
            od = cb.diameter_mm
            sad = vault_part("cable-saddle")
            d.add(Rect(x - 4, z - 10 - sad.thickness_mm, od + 8, sad.thickness_mm,
                       fill="#2b2b2b", stroke="none"))  # fmt: skip
            d.add(Circle(x + od / 2, z - 10 - sad.thickness_mm - od / 2, od / 2, fill=CABLE,
                         stroke=INK, width=0.6))  # fmt: skip
            x += od + _CABLE_GAP_MM
        d.add(Text(root + lv.arm.length_mm + 24, z - 6, lv.names, small, anchor="start",
                   color=CABLE))  # fmt: skip
        d.add(Dim(root, z, root + lv.arm.length_mm, z, f"{lv.arm_in:g} in",
                  offset=-FONT_MM * 0.9, size=small * 0.85))  # fmt: skip
    if r.cables:
        lv0 = r.levels[0]
        z0 = r.level_z_mm(lv0)
        callouts.append((root + _ARM_ROOT_MM, z0 - 12, "cable-saddle"))
    for c in r.closures:
        w, h, off = c.size_mm
        d.add(Rect(face, c.z_mm - 25, _BRACKET_DEPTH_MM, 50, fill=STEEL, stroke=INK, width=0.8))
        d.add(Rect(face + _BRACKET_DEPTH_MM, c.z_mm - h / 2, off, h, fill=CLOSURE, stroke=INK,
                   width=0.8, rx=off / 2))  # fmt: skip
    # balloons and parts list
    top = dim_top - FONT_MM * 5
    seen: set[str] = set()
    balloons = []
    for cx, cy, slug in sorted(callouts, key=lambda c: c[0]):
        if slug in seen or slug not in numbers:
            continue
        seen.add(slug)
        balloons.append((cx, cy, slug))
    placed: list[float] = []
    for cx, cy, slug in balloons:
        bx = cx if not placed else max(cx, placed[-1] + FONT_MM * 2.6)
        placed.append(bx)
        d.add(Line(bx, top + FONT_MM, cx, cy, stroke=INK, width=0.6))
        d.add(Circle(bx, top, FONT_MM, fill="#ffffff", stroke=INK, width=0.8))
        d.add(Text(bx, top + FONT_MM * 0.35, str(numbers[slug]), FONT_MM, color=INK))
    lx = max(face + 700, (placed[-1] if placed else 0) + FONT_MM * 3)
    d.add(Text(lx, top, title, FONT_MM * 1.2, anchor="start", color=INK))
    yy = top + FONT_MM * 2.2
    for n, p in r.items():
        d.add(Text(lx, yy, f"{numbers[p.slug]}", FONT_MM, anchor="start", color=INK))
        d.add(Text(lx + FONT_MM * 2, yy, f"{n} ×", FONT_MM, anchor="start", color=MUTED))
        d.add(Text(lx + FONT_MM * 5, yy, p.label, FONT_MM, anchor="start", color=INK))
        yy += FONT_MM * 1.6
    list_w = max([text_width(p.label, FONT_MM) + FONT_MM * 5 for _, p in r.items()]
                 + [text_width(title, FONT_MM * 1.2)])  # fmt: skip
    left = x_dim - FONT_MM * 5
    bottom = max(depth + FONT_MM * 3, yy)
    d.view = (left, top - FONT_MM * 2, lx + list_w + FONT_MM * 2 - left,
              bottom - top + FONT_MM * 3)  # fmt: skip
    return d

"""A building's telecommunications bonding, after ANSI/TIA-607: its rooms and their busbars,
the bonding backbones between them, and the bonds in each room, checked and sized.

TIA-607 bonds every telecommunications space to one point: the primary bonding busbar (PBB,
once the TMGB), joined to the electrical service's ground by the telecommunications bonding
conductor (TBC). Each other room has a secondary bonding busbar (SBB, once a TGB), on a
telecommunications bonding backbone (TBB) that runs from the PBB through the rooms above it.
Where a building has two or more TBBs, backbone bonding conductors (BBCs) join them on the top
floor and at least every third floor. In each room the busbar takes the bonds of what is
there: the panelboard's equipment ground (ACEG), accessible building steel, racks and
cabinets (each by a rack bonding conductor, RBC), cable trays and conduits, and the mesh or
supplementary bonding grid under a data hall.

``check`` sizes each TBB from its length, the TBC and BBCs from the largest TBB (a conductor
never gets smaller on its way to earth), and reports what is missing.

The sizes come from ``data/bonding.toml``: TIA-607's TBB table as specifications reproduce
it, flagged to be checked against the standard (#178).

On a floor plan (#571, step 8) the same bonding is drawn and checked where it is: a
``Busbar`` in each room and the ``Bond`` conductors from it to racks, pathways, the panelboard,
steel and the riser, kept in ``spaces.floor.Layout.bonding``. ``plan_check`` finds racks with
no rack bonding conductor (RBC) and trays or conduits in the room with no bond, ``rooms``
turns the plan into the ``BondedRoom`` rows ``check`` takes, ``schedule`` lists the busbars
and bonds, and ``spaces.floor.floor_plan`` draws them.

>>> b = Building("HQ")
>>> b.rooms += [BondedRoom("ER-1", 1, kind="entrance-room", busbar="PBB", panel=True),
...             BondedRoom("TR-2", 2), BondedRoom("TR-3", 3)]
>>> b.backbones.append(Backbone("TBB-1", ("ER-1", "TR-2", "TR-3"), length_m=11))
>>> report = bonding_report(b)
>>> report.tbb_sizes, report.tbc_size
({'TBB-1': '1 AWG'}, '1 AWG')
>>> [p.kind for p in report.problems]
[]
"""

import itertools
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .._compat import renamed_function
from ..errors import ICTDesignError, UnknownNameError
from ..problems import Problem as BaseProblem
from ..units import m_to_ft

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from .floor import Layout, Pathway, Space


__all__ = [
    "BondedRoom", "Backbone", "Building", "Problem", "BondingReport",
    "conductor_size", "area_kcmil", "tbb_size", "minimum_size", "bonding_report", "check",
    "BOND_KINDS", "BONDED_SPACES", "Busbar", "Bond", "busbars", "bonds", "busbar_space",
    "needs_bond", "bond_path", "bond_length_m", "rooms", "plan_check", "SCHEDULE_HEADER",
    "schedule", "schedule_csv", "schedule_table",
]  # fmt: skip

_BUSBAR_ROLES = ("PBB", "SBB", "")


@dataclass
class BondedRoom:
    """A telecommunications space and what its busbar bonds.

    Parameters
    ----------
    name : str
        Its name ("ER-1", "TR-2").
    floor : int
        The floor it is on, 1 for the ground floor.
    kind : str
        A kind from ``spaces.floor.SPACE_KINDS``.
    busbar : str
        ``"PBB"``, ``"SBB"`` or ``""`` for none.
    panel, steel : bool
        Whether a panelboard serving the room, or accessible building steel, is in it;
        ``panel_bonded`` and ``steel_bonded`` say whether each is bonded to the busbar.
    racks : int
        Racks and cabinets in the room, of which ``racks_bonded`` (all, if None) have an RBC.
    pathways_bonded : bool
        Whether its cable trays, runways and conduits are bonded to the busbar.
    grid : bool
        Whether a mesh bonding network or supplementary bonding grid (SBG) is under it,
        bonded to its busbar.
    """

    name: str
    floor: int
    kind: str = "telecommunications-room"
    busbar: str = "SBB"
    panel: bool = False
    panel_bonded: bool = True
    steel: bool = False
    steel_bonded: bool = True
    racks: int = 0
    racks_bonded: int | None = None
    pathways_bonded: bool = True
    grid: bool = False

    def __post_init__(self):
        if self.busbar not in _BUSBAR_ROLES:
            raise ICTDesignError(f"busbar is PBB, SBB or empty, not {self.busbar!r}.")


@dataclass
class Backbone:
    """A telecommunications bonding backbone (TBB): the rooms it joins, from the PBB's on,
    its whole length and, if chosen, its size (``"3/0 AWG"``); left empty, ``check`` sizes
    it."""

    name: str
    rooms: tuple[str, ...]
    length_m: float
    size: str = ""


@dataclass
class Building:
    """A building's bonding: its rooms, its TBBs, the TBC from the PBB to the electrical
    ``service`` (its size, if chosen, in ``tbc_size``), and the floors with a BBC between
    TBBs (``bbc_floors``, of size ``bbc_size``)."""

    name: str
    rooms: list[BondedRoom] = field(default_factory=list)
    backbones: list[Backbone] = field(default_factory=list)
    service: str = "Electrical service"
    tbc_size: str = ""
    bbc_floors: tuple[int, ...] = ()
    bbc_size: str = ""

    def room(self, name: str) -> BondedRoom:
        """The room called ``name``."""
        for r in self.rooms:
            if r.name == name:
                return r
        raise UnknownNameError(f"No room {name!r} in {self.name}.")

    @property
    def pbb_room(self) -> BondedRoom | None:
        """The room with the PBB, if exactly one has it."""
        found = [r for r in self.rooms if r.busbar == "PBB"]
        return found[0] if len(found) == 1 else None


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something missing or undersized: its ``kind`` ("busbar", "tbb", "tbc", "bbc",
    "bond" or "rack"), a ``message``, and the room or conductor it concerns (``refs``, its name)."""


def _problem(kind: str, message: str, concerns: str = "") -> Problem:
    return Problem(kind, message, (concerns,) if concerns else ())


@dataclass(frozen=True, slots=True)
class BondingReport:
    """What ``check`` finds: the size each TBB needs, the TBC's and the BBCs', the floors
    that need a BBC, and the problems."""

    tbb_sizes: dict[str, str]
    tbc_size: str
    bbc_size: str
    bbc_floors: tuple[int, ...]
    problems: tuple[Problem, ...]

    def about(self, name: str) -> list[Problem]:
        """The problems that concern a room or conductor."""
        return [p for p in self.problems if name in p.refs]


# --- sizes ------------------------------------------------------------------------------------


def _table(name: str) -> list[dict]:
    from ..data import rows

    return rows("bonding", name)


BONDING_SIZES = ("6", "4", "3", "2", "1", "1/0", "2/0", "3/0", "4/0")  # AWG, as TIA-607 uses


def conductor_size(size: str) -> str:
    """A conductor size in the form the tables use: ``"#3/0 AWG"``, ``"3/0"`` and
    ``"3/0 awg"`` are all ``"3/0 AWG"``. Bonding conductors are 6 AWG to 4/0 AWG, from
    ``power.conductors``.

    Parameters
    ----------
    size
        A conductor size, in any of the forms.

    Returns
    -------
    str
        The size as the tables write it.

    Raises
    ------
    ICTDesignError
        The size is not one the tables have.

    Examples
    --------
    >>> conductor_size("#6")
    '6 AWG'
    """
    from ..power.conductors import ConductorError
    from ..power.conductors import size as conductor_size_of

    known = [f"{g} AWG" for g in BONDING_SIZES]
    try:
        found = conductor_size_of(size).text
    except ConductorError:
        found = None
    if found not in known:
        raise ICTDesignError(f"No conductor size {size!r}; use one of {', '.join(known)}.")
    return found


def area_kcmil(size: str) -> float:
    """A conductor's area in kcmil, to compare sizes.

    Parameters
    ----------
    size
        A conductor size.

    Returns
    -------
    float
        The area, in kcmil.

    Examples
    --------
    >>> area_kcmil("1/0 AWG") > area_kcmil("1 AWG")
    True
    """
    from ..power.conductors import size as conductor_size_of

    return conductor_size_of(conductor_size(size)).area_kcmil


def tbb_size(length_m: float) -> str:
    """The size a TBB of ``length_m`` takes, from TIA-607's table (``data/bonding.toml``).

    Parameters
    ----------
    length_m
        The TBB's length.

    Returns
    -------
    str
        The conductor size.

    Examples
    --------
    >>> tbb_size(3.5), tbb_size(30)
    ('6 AWG', '3/0 AWG')
    """
    length_ft = m_to_ft(length_m)
    for row in _table("tbb_size"):
        if "max_length_ft" not in row or length_ft <= row["max_length_ft"]:
            return row["size"]
    raise AssertionError("the TBB table's last row has no limit")


def minimum_size(bond: str) -> str:
    """The smallest conductor for a bond: ``"tbb"``, ``"panel"``, ``"steel"``, ``"rbc"`` or
    ``"pathway"``.

    Parameters
    ----------
    bond
        ``tbb``, ``panel``, ``steel``, ``rbc`` or ``pathway``.

    Returns
    -------
    str
        The conductor size.

    Raises
    ------
    ICTDesignError
        The bond is not one of those.
    """
    for row in _table("minimum"):
        if row["slug"] == bond:
            return row["size"]
    raise ICTDesignError(f"No minimum for {bond!r}.")


def _largest(*sizes: str) -> str:
    sizes = tuple(s for s in sizes if s)
    return max(sizes, key=area_kcmil) if sizes else ""


def _bbc_floors(lowest: int, top: int, every: int) -> tuple[int, ...]:
    """The floors a BBC goes on: the top, then every ``every`` floors down, above ``lowest``."""
    return tuple(range(top, lowest, -every))[::-1]


# --- the check --------------------------------------------------------------------------------


def bonding_report(building: Building) -> BondingReport:
    """Size the building's bonding conductors and find what is missing or too small.

    Each TBB is sized by its length; the TBC and BBCs are at least as large as the largest
    TBB. Problems: a room with no busbar, or not on a TBB; no PBB, or more than one; a TBB,
    TBC or BBC smaller than it needs; BBCs missing where two or more TBBs reach the same
    floors; and a panelboard, building steel, rack or pathway in a room left unbonded.

    Parameters
    ----------
    building
        The building's bonding.

    Returns
    -------
    BondingReport
        The sizes and the problems found.

    Raises
    ------
    UnknownNameError
        A TBB joins rooms that are not in the building.
    """
    problems: list[Problem] = []
    names = {r.name for r in building.rooms}
    pbbs = [r for r in building.rooms if r.busbar == "PBB"]
    if not pbbs:
        problems.append(_problem("busbar", f"{building.name} has no PBB.", building.name))
    elif len(pbbs) > 1:
        problems.append(_problem("busbar", f"{building.name} has {len(pbbs)} PBBs ("
                                f"{', '.join(r.name for r in pbbs)}); TIA-607 has one.",
                                building.name))  # fmt: skip
    pbb = building.pbb_room

    sizes: dict[str, str] = {}
    on_tbb: set[str] = set()
    for tbb in building.backbones:
        unknown = [n for n in tbb.rooms if n not in names]
        if unknown:
            raise UnknownNameError(f"{tbb.name} joins rooms that are not in the building: "
                           f"{', '.join(unknown)}.")  # fmt: skip
        on_tbb.update(tbb.rooms)
        need = _largest(tbb_size(tbb.length_m), minimum_size("tbb"))
        sizes[tbb.name] = need
        if pbb and tbb.rooms[0] != pbb.name:
            problems.append(_problem("tbb", f"{tbb.name} starts at {tbb.rooms[0]}, not at the "
                                    f"PBB in {pbb.name}.", tbb.name))  # fmt: skip
        if tbb.size and area_kcmil(tbb.size) < area_kcmil(need):
            problems.append(_problem("tbb", f"{tbb.name} is {conductor_size(tbb.size)}; "
                                    f"{tbb.length_m:g} m needs {need}.", tbb.name))  # fmt: skip

    for r in building.rooms:
        if not r.busbar:
            problems.append(_problem("busbar", f"{r.name} has no busbar.", r.name))
        elif r.busbar == "SBB" and r.name not in on_tbb:
            problems.append(_problem("tbb", f"{r.name}'s SBB is on no TBB.", r.name))
        if r.panel and not r.panel_bonded:
            problems.append(_problem("bond", f"{r.name}: bond the panelboard's ACEG bus to the "
                                    f"busbar ({minimum_size('panel')} min).", r.name))  # fmt: skip
        if r.steel and not r.steel_bonded:
            problems.append(_problem("bond", f"{r.name}: bond the building steel to the busbar "
                                    f"({minimum_size('steel')} min).", r.name))  # fmt: skip
        if not r.pathways_bonded:
            problems.append(_problem("bond", f"{r.name}: bond the cable trays and conduits to "
                                    f"the busbar ({minimum_size('pathway')} min).",
                                    r.name))  # fmt: skip
        bonded = r.racks if r.racks_bonded is None else r.racks_bonded
        if bonded < r.racks:
            problems.append(_problem("rack", f"{r.name}: {r.racks - bonded} of {r.racks} racks "
                                    f"have no RBC ({minimum_size('rbc')} min).",
                                    r.name))  # fmt: skip

    largest = _largest(*sizes.values(), *(t.size and conductor_size(t.size)
                                          for t in building.backbones))  # fmt: skip
    tbc = largest or minimum_size("tbb")
    if building.tbc_size and area_kcmil(building.tbc_size) < area_kcmil(tbc):
        problems.append(_problem("tbc", f"The TBC is {conductor_size(building.tbc_size)}; it must "
                                f"be no smaller than the largest TBB, {tbc}.", "TBC"))  # fmt: skip

    floors: tuple[int, ...] = ()
    if len(building.backbones) > 1 and pbb:
        reach = [{building.room(n).floor for n in t.rooms} for t in building.backbones]
        shared = sorted(f for f in set().union(*reach) if sum(f in s for s in reach) > 1)
        shared = [f for f in shared if f > pbb.floor]
        if shared:
            every = next(row["floors"] for row in _table("rule") if row["slug"] == "bbc-floors")
            top = shared[-1]
            floors = _bbc_floors(pbb.floor, top, every)
            have = sorted(f for f in building.bbc_floors if pbb.floor < f <= top)
            stops = [pbb.floor, *have]
            if top not in have or any(b - a > every for a, b in itertools.pairwise(stops)):
                problems.append(_problem("bbc", f"{len(building.backbones)} TBBs need a BBC on "
                                        f"the top floor and at least every {every} floors: "
                                        f"floors {', '.join(map(str, floors))}.",
                                        "BBC"))  # fmt: skip
            if building.bbc_size and area_kcmil(building.bbc_size) < area_kcmil(tbc):
                problems.append(_problem("bbc", f"The BBC is {conductor_size(building.bbc_size)}"
                                        f"; it must be the size of the largest TBB, {tbc}.",
                                        "BBC"))  # fmt: skip
    return BondingReport(sizes, tbc, tbc if floors else "", floors, tuple(problems))


check = renamed_function("check", bonding_report)  # the old name, until 0.8


# --- bonding on the floor plan (#571, step 8) -------------------------------------------------

BOND_KINDS = ("tbb", "tbc", "bbc", "rbc", "panel", "steel", "pathway", "grid", "equipment")
BONDED_SPACES = ("entrance-room", "equipment-room", "telecommunications-room",
                 "telecommunications-enclosure", "computer-room", "mda", "ida", "hda")  # fmt: skip
BUSBAR_MM = 600.0  # a busbar's length on the plan, by default


@dataclass
class Busbar:
    """A bonding busbar on the floor plan: its ``tag`` (``SBB-2``), where it is, its ``role``
    (``"PBB"`` or ``"SBB"``), the ``space`` it serves (by name; empty: the bonded space that
    holds its point) and whether a panelboard (``panel``) or accessible building steel
    (``steel``) in that space is there to bond."""

    tag: str
    x_mm: float
    y_mm: float
    role: str = "SBB"
    space: str = ""
    panel: bool = False
    steel: bool = False
    length_mm: float = BUSBAR_MM

    def __post_init__(self):
        if self.role not in ("PBB", "SBB"):
            raise ICTDesignError(f"{self.tag}: a busbar is a PBB or an SBB, not {self.role!r}.")


@dataclass
class Bond:
    """A bonding conductor on the floor plan, from ``busbar`` (a busbar's tag) to ``to``: a
    rack (its name or label) for an ``rbc``, a pathway's name for a ``pathway`` bond, another
    busbar's tag for a ``bbc``, and any name (``TBB-1``, ``Electrical service``, ``Panel L2A``)
    for the rest. A rack or pathway bonded to the grid under a raised floor names a ``grid`` bond's
    tag as its ``busbar`` and starts at its first point. ``kind`` is one of
    ``BOND_KINDS``. ``size`` is the conductor chosen (empty: ``check`` reports the smallest it may
    be); ``points`` route it on the plan after the busbar, ending at its target when the layout has
    it; ``rise_m`` adds its vertical run."""

    tag: str
    kind: str
    busbar: str
    to: str = ""
    size: str = ""
    points: tuple[tuple[float, float], ...] = ()
    rise_m: float = 0.0

    def __post_init__(self):
        if self.kind not in BOND_KINDS:
            raise ICTDesignError(f"{self.tag}: a bond is one of {', '.join(BOND_KINDS)}, not "
                                 f"{self.kind!r}.")  # fmt: skip
        if self.size:
            self.size = conductor_size(self.size)


def busbars(layout: "Layout") -> list[Busbar]:
    """The layout's busbars (``layout.bonding``).

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    list[Busbar]
        The busbars, in order.
    """
    return [b for b in layout.bonding if isinstance(b, Busbar)]


def bonds(layout: "Layout") -> list[Bond]:
    """The layout's bonding conductors (``layout.bonding``).

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    list[Bond]
        The bonds, in order.
    """
    return [b for b in layout.bonding if isinstance(b, Bond)]


def busbar_space(layout: "Layout", bar: Busbar) -> "Space | None":
    """The space a busbar serves: the one named by its ``space``, else the bonded space (one of
    ``BONDED_SPACES``) that holds its point; None when there is none.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    bar
        The busbar.

    Returns
    -------
    spaces.floor.Space or None
        The space.
    """
    p = (bar.x_mm, bar.y_mm, bar.x_mm, bar.y_mm)
    for s in layout.spaces:
        if (s.name == bar.space) if bar.space else (s.kind in BONDED_SPACES and s.holds(p)):
            return s
    return None


def _rack_in(layout, rack, space) -> bool:
    return rack.space is space if rack.space is not None else space.holds(rack.box_mm)


def _pathway_in(w, space) -> bool:
    """Whether a pathway runs in or through the space, sampled every 100 mm."""
    for (ax, ay), (bx, by) in itertools.pairwise(w.points):
        n = max(1, int(max(abs(bx - ax), abs(by - ay)) // 100))
        for i in range(n + 1):
            x, y = ax + (bx - ax) * i / n, ay + (by - ay) * i / n
            if space.holds((x, y, x, y)):
                return True
    return False


def needs_bond(w: "Pathway") -> bool:
    """Whether TIA-607 has a pathway bonded to the busbar of a room it is in: a metallic cable
    tray, runway, wireway or conduit for telecom; not J-hooks, nonmetallic conduit or a power
    pathway.

    Parameters
    ----------
    w
        A ``spaces.floor.Pathway``.

    Returns
    -------
    bool
        Whether it needs a bond.
    """
    from ..pathways.components import carrier_of

    if w.service == "power":
        return False
    carrier, prod = carrier_of(w)
    if carrier == "jhook":
        return False
    return not (carrier == "conduit" and prod.conduit.startswith("pvc"))


def _bar_of(layout, bond: Bond) -> str:
    """The tag of the busbar a bond reaches: its own, or where it starts at a bonding grid's bond
    (``raised_floor_bonding``), that one's."""
    for b in bonds(layout):
        if b.kind == "grid" and b.tag == bond.busbar and b is not bond:
            return b.busbar
    return bond.busbar


def _target(layout, bond: Bond) -> tuple[float, float] | None:
    """Where a bond ends on the plan: its rack's center, the pathway point nearest its last
    point, or the busbar it names."""
    last = bond.points[-1] if bond.points else None
    if bond.kind == "rbc":
        for r in layout.racks:
            if bond.to in (r.rack.name, layout.label(r)):
                x0, y0, x1, y1 = r.box_mm
                return (x0 + x1) / 2, (y0 + y1) / 2
    elif bond.kind == "pathway":
        for w in layout.pathways:
            if w.name == bond.to:
                ref = last or _bar_point(layout, bond)
                if ref is None:
                    return w.points[0]
                return min(_samples(w), key=lambda p: (p[0] - ref[0]) ** 2 + (p[1] - ref[1]) ** 2)
    else:  # another busbar, or a primary protector or demarc (spaces.entrance)
        for b in [*busbars(layout), *layout.entrance]:
            if getattr(b, "tag", None) == bond.to and hasattr(b, "x_mm"):
                return b.x_mm, b.y_mm
    return None


def _samples(w) -> list[tuple[float, float]]:
    out = []
    for (ax, ay), (bx, by) in itertools.pairwise(w.points):
        n = max(1, int(max(abs(bx - ax), abs(by - ay)) // 50))
        out += [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n + 1)]
    return out


def _bar_point(layout, bond: Bond) -> tuple[float, float] | None:
    for b in busbars(layout):
        if b.tag == bond.busbar:
            return b.x_mm, b.y_mm
    return None


def bond_path(layout: "Layout", bond: Bond) -> tuple[tuple[float, float], ...]:
    """A bond's path on the plan: from its busbar, through its ``points``, to its target where
    the layout has one.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    bond
        The bond.

    Returns
    -------
    tuple[tuple[float, float], ...]
        The points, in mm.
    """
    start = _bar_point(layout, bond)
    pts = ([start] if start else []) + list(bond.points)
    end = _target(layout, bond)
    if end is not None and (not pts or pts[-1] != end):
        pts.append(end)
    return tuple(pts)


def bond_length_m(layout: "Layout", bond: Bond) -> float:
    """A bond's length: its path on the plan plus its ``rise_m``, to 0.1 m.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    bond
        The bond.

    Returns
    -------
    float
        The length, in m.
    """
    from math import hypot

    plan = sum(hypot(b[0] - a[0], b[1] - a[1])
               for a, b in itertools.pairwise(bond_path(layout, bond)))  # fmt: skip
    return round(plan / 1000 + bond.rise_m, 1)


def rooms(layout: "Layout") -> list[BondedRoom]:
    """The layout's bonded rooms, for ``check`` on a ``Building``: one for each busbar, named
    for its space, on the floor's ``level`` (1 if it has none), with the racks in the space and
    those with an RBC, its panelboard and steel and whether a bond reaches each, and whether
    every pathway in it that needs a bond (``needs_bond``) has one.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    list[BondedRoom]
        The rooms.
    """
    out = []
    level = layout.floor.level or 1
    for bar in busbars(layout):
        s = busbar_space(layout, bar)
        mine = [b for b in bonds(layout) if _bar_of(layout, b) == bar.tag]
        racks = [r for r in layout.racks if s is not None and _rack_in(layout, r, s)]
        rbc = {b.to for b in mine if b.kind == "rbc"}
        bonded = [r for r in racks if {r.rack.name, layout.label(r)} & rbc]
        ways = [w for w in layout.pathways if s is not None and needs_bond(w) and _pathway_in(w, s)]
        kinds = {b.kind for b in mine}
        out.append(BondedRoom(
            s.name if s is not None else bar.tag, level, s.kind if s is not None else "other",
            bar.role, bar.panel, "panel" in kinds or not bar.panel, bar.steel,
            "steel" in kinds or not bar.steel, len(racks),
            len(bonded), all(w.name in {b.to for b in mine if b.kind == "pathway"} for w in ways),
        ))  # fmt: skip
    return out


def plan_check(layout: "Layout") -> list[Problem]:
    """What is wrong with the bonding on a floor plan: a busbar in no bonded space (``busbar``),
    a bonded space with racks but no busbar (``busbar``), a bond from no busbar of the layout or
    to a rack or pathway it doesn't have (``target``), a rack with no RBC (``rack``), a pathway
    in a room with a busbar but no bond to it (``bond``), a panelboard or steel left unbonded
    (``bond``). Conductor sizes are checked where they are chosen: ``Bond`` takes only sizes
    of 6 AWG and up, and ``check`` sizes the TBBs, TBC and BBCs. Each problem's
    ``refs`` names the busbar, bond, rack or pathway.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    out: list[Problem] = []
    bars = {b.tag: b for b in busbars(layout)}
    served: dict[str, list[Busbar]] = {}
    for bar in bars.values():
        s = busbar_space(layout, bar)
        if s is None:
            out.append(_problem("busbar", f"{bar.tag} is in no telecommunications space.",
                                bar.tag))  # fmt: skip
        else:
            served.setdefault(s.name, []).append(bar)
    for s in layout.spaces:
        if s.kind in BONDED_SPACES and s.name not in served and any(
                _rack_in(layout, r, s) for r in layout.racks):  # fmt: skip
            out.append(_problem("busbar", f"{s.name} has racks but no busbar.", s.name))
    racks = {n for r in layout.racks for n in (r.rack.name, layout.label(r)) if n}
    ways = {w.name for w in layout.pathways}
    for b in bonds(layout):
        if _bar_of(layout, b) not in bars:
            out.append(Problem("target", f"{b.tag} starts at {b.busbar}, no busbar on this plan.",
                               (b.tag,)))  # fmt: skip
        elif (b.kind == "rbc" and b.to not in racks) or (b.kind == "pathway" and b.to not in ways):
            what = "rack" if b.kind == "rbc" else "pathway"
            out.append(Problem("target", f"{b.tag} bonds {what} {b.to or '(none)'}, which isn't "
                               "on this plan.", (b.tag,)))  # fmt: skip
    for name, bars_ in served.items():
        space = next(s for s in layout.spaces if s.name == name)
        mine = [b for b in bonds(layout) if _bar_of(layout, b) in {x.tag for x in bars_}]
        rbc = {b.to for b in mine if b.kind == "rbc"}
        for r in layout.racks:
            if _rack_in(layout, r, space) and not {r.rack.name, layout.label(r)} & rbc:
                label = layout.label(r)
                out.append(Problem("rack", f"{name}: rack {label} has no RBC to "
                                   f"{bars_[0].tag} ({minimum_size('rbc')} min).",
                                   (label, bars_[0].tag)))  # fmt: skip
        bonded_ways = {b.to for b in mine if b.kind == "pathway"}
        for w in layout.pathways:
            if needs_bond(w) and _pathway_in(w, space) and w.name not in bonded_ways:
                out.append(Problem("bond", f"{name}: bond {w.name} to {bars_[0].tag} "
                                   f"({minimum_size('pathway')} min).",
                                   (w.name, bars_[0].tag)))  # fmt: skip
        kinds = {b.kind for b in mine}
        for flag, kind, what in (("panel", "panel", "the panelboard's ACEG bus"),
                                 ("steel", "steel", "the building steel")):  # fmt: skip
            if any(getattr(x, flag) for x in bars_) and kind not in kinds:
                out.append(Problem("bond", f"{name}: bond {what} to {bars_[0].tag} "
                                   f"({minimum_size(kind)} min).", (bars_[0].tag,)))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Tag", "Kind", "From", "To", "Size", "Length (m)")
_KIND_NAMES = {"tbb": "TBB", "tbc": "TBC", "bbc": "BBC", "rbc": "Rack bonding conductor",
              "panel": "Panelboard ACEG", "steel": "Building steel", "pathway": "Pathway bond",
              "grid": "Bonding grid", "equipment": "Equipment bond"}  # fmt: skip


def schedule(layout: "Layout") -> list[tuple]:
    """The bonding schedule: a row for each busbar, then each bond, with the columns of
    ``SCHEDULE_HEADER``. A bond with no ``size`` shows the least it may be.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out: list[tuple] = []
    for bar in busbars(layout):
        s = busbar_space(layout, bar)
        out.append((bar.tag, f"{bar.role} busbar", s.name if s is not None else "", "", "", ""))
    for b in bonds(layout):
        if b.size:
            size = b.size
        elif b.kind in ("tbb", "panel", "steel", "rbc", "pathway"):
            size = f"{minimum_size(b.kind)} min"
        else:
            size = ""
        out.append((b.tag, _KIND_NAMES[b.kind], b.busbar, b.to, size,
                    f"{bond_length_m(layout, b):g}"))  # fmt: skip
    return out


def schedule_csv(layout: "Layout") -> str:
    """The bonding schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SCHEDULE_HEADER)
    writer.writerows(schedule(layout))
    return buffer.getvalue()


def schedule_table(
    layout: "Layout", *, text_mm: float = 2.0, title: str = "Bonding schedule"
) -> "Table":
    """The bonding schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    draw.sheets.Table
        The schedule.
    """
    from ..draw.sheets import Column, Table

    cols = [Column("Tag", 16), Column("Kind", 44), Column("From", 16), Column("To", 36),
            Column("Size", 22), Column("Length", 18, "end")]  # fmt: skip
    rows_ = [(*r[:5], f"{r[5]} m" if r[5] else "") for r in schedule(layout)]
    note = ("Bonding after ANSI/TIA-607: sizes are the least each bond may be; size the TBBs, "
            "TBC and BBCs with spaces.bonding.bonding_report (needs "
            "validation, #178).")  # fmt: skip
    return Table(title, cols, rows_, text_mm, notes=[note])

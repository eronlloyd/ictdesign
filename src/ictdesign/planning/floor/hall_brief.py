"""A short brief of a hall, and the two files it makes: the rest is inferred or recommended (#1185).

A hall's file (``planning.floor.hall_file``) asks for every cabinet, cable and rule. At the start of
a job an ICT engineer knows less: the room, its columns and doors, the GPU system, how many scalable
units make a pod, and whether the cooling units stand in the rows. ``HallBrief`` holds that much:

* what the reference architecture settles is **inferred** from its data (``network.rail``,
  ``planning.trays`` and ``data/planning.toml``): the cabinets of a scalable unit, the cabinets a
  pod shares, every cord of the compute fabric and the power of a cabinet;
* what it leaves open is **recommended**: the sizes of the example's rules, the distribution areas,
  and the positions each pod keeps for its cooling units (``planning.power_cooling``).

For cabinets of your own, such as another maker's or a mix of servers, ``cabinets`` takes a
description of them (``planning.floor.hall_cabinets``) in place of a GPU system. A hall that mixes
several kinds of pod gives each of them as one of its ``blocks`` (``planning.floor.brief_blocks``).

It is for the first look at a hall. ``GIVES`` says what comes out of it and ``LEAVES_OUT`` what
doesn't, so that a page or a command can say both up front.

``HallBrief.assumptions`` lists each of them, with its reason and who confirms it, and
``HallBrief.write`` writes ``hall.toml`` and ``rules.toml`` for ``ictutils hall-plan``. ``ictutils
hall-brief`` does both from a command line. The how-to guide
[Start a hall from a short brief](https://www.ictdesign.dev/howto/hall-brief/) uses it.

>>> brief = HallBrief(50000, 26000, doors=(BriefDoor("west", 800), BriefDoor("east", 23400)))
>>> hall = brief.hall()
>>> hall.pods.su[:3], hall.pods.sus, hall.pods.network
(('LEAF', 'SPINE', 'GPU1'), 4, {'CORE': 2, 'SERVICE': 16})
>>> [a.name for a in brief.assumptions() if a.how == "inferred"][:3]
['Cabinets of a scalable unit', 'Cabinets a pod shares', 'GPUs in a pod']
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, fields, replace
from fnmatch import fnmatchcase
from functools import lru_cache
from itertools import product
from pathlib import Path
from typing import Any, Literal

from ...errors import ICTDesignError
from ...network.rail import superpod, superpods
from ...network.topology import optic as optic_row
from ...precision import fmt
from ...units import length_mm
from .. import power_cooling as cooling_units
from ..reference import default
from ..reference import systems as planned
from ..trays import cord, switch_racks
from .brief_blocks import BriefBlock, BriefKind, own_names
from .hall_cabinets import PLACE_MM, HallCabinets
from .hall_file import EXAMPLES, HallFile, example_texts, loads
from .hall_services import KEPT, SPARE_POSITIONS
from .rules import Limit, RuleError, RuleSet, Setting, Value, measures
from .rules import loads as rules_from
from .search import Design, Found, Progress, search

__all__ = ["GIVES", "LEAVES_OUT", "Assumption", "BriefBlock", "BriefDoor", "HallBrief",
           "systems"]  # fmt: skip
# what a brief gives and what it doesn't, for whoever shows it to say up front
GIVES = (
    "Early layouts of one hall, ranked: rows, pods, distribution areas and overhead trays",
    "The GPUs, the power and the heat of each layout",
    "The cords and trunks of the compute fabric, with their lengths and how full the trays are",
    "Room in the rows for the cooling units, when they stand there",
    "Every value nobody gave, with its reason and who should confirm it",
    "Two files to change by hand and plan again",
)
FLOOR_LOADS = "Floor loads, raised floors and the way in for equipment"
LEAVES_OUT = (
    "Construction documents, or a check against a building code",
    "The storage, management and out-of-band networks",
    FLOOR_LOADS,
    "Power feeds and the cooling plant",
    "A room read from a building model",
    "Prices",
)
SYSTEM = "dgx-gb200"
WALLS = ("north", "south", "west", "east")
DOOR_MM = 1800  # a pair of doors, wide enough for a cabinet on its cart
WALL_MM = 200  # how deep a door is drawn into its wall
TRUNKS = 24  # from each top-of-pod cabinet to each distribution area, until the owner says
GPU, SERVICE = "GPU", KEPT
CORD = "MPO-{fibers}/APC/unpinned -> MPO-{fibers}/APC/unpinned, {glass}, {{length_m}} m"
TOP = 3  # the tier of the cabinets a pod shares
_Thing = tuple[str, float, float, float, float]  # a column or a door: its name and its box
TRUNK = """
[[assembly]]
name = "MPO trunk"
build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 60 m"
od_mm = 10.7
"""
ROWS = "The same length of row as with cabinets 600 mm wide"
GIVEN = "The description of your cabinets"
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"


def systems() -> dict[str, str]:
    """The GPU systems a brief can name, by slug: those sold as whole cabinets, whose power and
    coolant share ``data/planning.toml`` has.

    Returns
    -------
    dict[str, str]
        Each one's name, by its slug.

    Examples
    --------
    >>> list(systems())
    ['dgx-gb200', 'dgx-gb300', 'dgx-vera-rubin-nvl72', 'amd-helios']
    """
    whole = {s for s, x in planned().items() if x.rack_kw and x.liquid_fraction}
    return {s: r["name"] for s, r in superpods().items() if s in whole}


@dataclass(frozen=True, slots=True)
class BriefDoor:
    """A door: the ``wall`` it is in (north, south, west or east), and how far its near side is
    ``at_mm`` along that wall, from the west end or from the north end."""

    wall: str
    at_mm: float
    width_mm: float = DOOR_MM

    def __post_init__(self) -> None:
        if self.wall not in WALLS:
            raise RuleError(f"A door is in the {', '.join(WALLS)} wall, not “{self.wall}”.")
        if not self.at_mm >= 0 or not self.width_mm > 0:
            raise RuleError(f"The {self.wall} door needs a width, and a place from 0.")

    @classmethod
    def read(cls, text: str) -> BriefDoor:
        """A door from text: its wall, then how far along it.

        Parameters
        ----------
        text
            Such as ``"west 0.8 m"`` or ``"north 12 ft"``.

        Returns
        -------
        BriefDoor
            The door.

        Raises
        ------
        RuleError
            There is no such wall, or the length can't be read.

        Examples
        --------
        >>> BriefDoor.read("west 0.8 m")
        BriefDoor(wall='west', at_mm=800.0, width_mm=1800)
        """
        wall, _, at = text.strip().partition(" ")
        try:
            return cls(wall.lower(), length_mm(at))
        except RuleError:
            raise
        except ValueError as e:
            raise RuleError(f"Door “{text}”: give its wall and how far along it is, such as "
                            f"west 0.8 m. {e}") from None  # fmt: skip


@dataclass(frozen=True, slots=True)
class Assumption:
    """A value nobody gave: ``how`` it was reached, its ``name`` and ``value`` as text, ``why`` it
    is that, and who should confirm it (``ask``).

    ``how`` is ``"inferred"`` from the reference architecture, ``"recommended"``, or ``"given"`` for
    a rule the brief changed. A rule also has its id, ``rule``, with its ``setting`` in ``unit``.
    ``block`` is the kind of pod it is for, in a hall with several."""

    how: Literal["inferred", "recommended", "given"]
    name: str
    value: str
    why: str
    ask: str
    rule: str = ""
    setting: Value | None = None
    unit: str = ""
    block: str = ""


@dataclass(frozen=True, slots=True)
class _Fabric:
    """What the reference architecture, or the description of your own cabinets, gives a pod of some
    SUs: ``su``, the cabinets of an SU from the corridor out; ``shared``, the pod's own; and the
    ``cords`` from each cabinet to each. ``compute`` is what the cabinets of an SU that aren't
    network cabinets are called, ``gpus`` how many each one holds, and ``top`` those that the trunks
    to the distribution areas start from."""

    su: tuple[str, ...]
    shared: dict[str, int]
    cords: tuple[tuple[str, str, int, str], ...]
    gpus: int
    build: str
    optic: str
    reach_m: float
    source: str
    compute: str
    top: tuple[str, ...]

    @property
    def compute_racks(self) -> int:
        """The compute cabinets of an SU."""
        return sum(x.startswith(self.compute) for x in self.su)

    def renamed(self, names: Mapping[str, str]) -> _Fabric:
        """The same with other names for its cabinets."""

        def of(kind: str) -> str:
            name = _base(kind)
            return names.get(name, name) + kind[len(name) :]

        return replace(self, su=tuple(map(of, self.su)), top=tuple(map(of, self.top)),
                       shared={of(k): n for k, n in self.shared.items()}, compute=of(self.compute),
                       cords=tuple((of(a), of(b), n, w) for a, b, n, w in self.cords))  # fmt: skip


def _base(kind: str) -> str:
    """A cabinet's name without its number."""
    return re.sub(r"[0-9*]+$", "", kind)


def _kind(location: str) -> str:
    """A cabinet's name in the hall's file, from where the reference architecture puts a switch."""
    name = location.partition("-")[2] if location.startswith("SU") else location
    name = name.replace("NET", "LEAF")
    return name.replace("-P", "")  # a plane's number


def _tier(location: str) -> int:
    """How far up the fabric a cabinet is: 0 a GPU cabinet, then leaves, an SU's own spines, and
    ``TOP`` for what a pod shares."""
    if not location.startswith("SU"):
        return TOP
    return 1 if "NET" in location else 2 if "SPINE" in location else 0


@lru_cache(maxsize=16)
def _fabric(slug: str, sus: int) -> _Fabric:
    try:
        topology, racks, row = superpod(slug, sus), switch_racks(slug, sus), superpods()[slug]
    except ICTDesignError as e:
        raise RuleError(f"A pod of {sus} scalable units: {e}") from None
    where = {d.name: d.location for d in topology.devices}
    top = Counter(x for x in where.values() if not x.startswith("SU"))
    # as planning.floor.deal spreads them
    shared = {_kind(x): math.ceil(n / racks.spines_per_rack) for x, n in sorted(top.items())}
    links: Counter[tuple[str, str]] = Counter()  # from each cabinet up to the next tier's
    for link in topology.links:
        low, high = sorted((where[link.a], where[link.b]), key=_tier)
        links[low, high] += link.count
    cords = []
    for (low, high), n in links.items():
        if low == "SU1-R01":
            cords.append((f"{GPU}*", _kind(high), n, "su"))
        elif _tier(low) and low.startswith("SU1-"):
            every = shared.get(_kind(high), 1) if _tier(high) == TOP else 1
            cords.append((_kind(low), _kind(high), math.ceil(n / every),
                          "pod" if _tier(high) == TOP else "su"))  # fmt: skip
    own = sorted({x for x in where.values() if x.startswith("SU1-") and _tier(x)})
    gpus = row["nodes_per_su"] // row["nodes_per_rack"]
    optic = optic_row(row["optic"])
    glass = "OM4" if optic["fiber"] == "mmf" else "OS2"
    return _Fabric(
        (*map(_kind, own), *(f"{GPU}{i}" for i in range(1, gpus + 1))), shared, tuple(cords),
        row["nodes_per_rack"] * row["gpus_per_node"],
        CORD.format(glass=glass, fibers=optic["fibers_per_connector"]), optic["name"],
        optic["reach_m"], row["source"], GPU,
        tuple(shared),
    )  # fmt: skip


def _own_fabric(own: HallCabinets, sus: int) -> _Fabric:
    """The same for cabinets of your own."""
    shared = own.shared(sus)
    inside = tuple(own.pattern(n.name) for n in own.network if n.name not in shared)
    return _Fabric(own.kinds(), shared, tuple(own.cables(sus)), own.compute.gpu_count,
                   own.cord or CORD.format(glass="OS2", fibers=12).format(length_m=30), "", 0,
                   GIVEN, own.compute.name, tuple(shared) or inside)  # fmt: skip


@dataclass(frozen=True, slots=True)
class HallBrief:
    """What is known of a hall at the start: its size, its columns and ``doors``, the GPU
    ``system`` (one of ``systems()``) or your own ``cabinets``, which then count in its place, and
    what a pod is made of.

    Columns stand in ``column_rows`` rows along the hall's length, evenly across its width, one
    every ``column_bay_mm`` and ``column_mm`` square. A pod has ``pod_sus`` scalable units.
    ``mda_cabinets`` is the size of each of the two distribution areas. ``cooling`` is ``"rows"``
    when the cooling units stand among the cabinets, and ``"outside"`` when they don't. ``rules``
    has a value for any rule to change, by its id.

    With ``blocks``, the hall has several kinds of pod, and ``system``, ``pod_sus`` and ``cabinets``
    don't count."""

    length_mm: float
    width_mm: float
    ceiling_mm: float = 4000
    column_rows: int = 0
    column_bay_mm: float = 12500
    column_mm: float = 400
    doors: tuple[BriefDoor, ...] = ()
    system: str = SYSTEM
    pod_sus: int = 4
    mda_cabinets: int = 8
    cooling: Literal["rows", "outside"] = "rows"
    rules: Mapping[str, float] = field(default_factory=dict)
    name: str = "Hall 1"
    cabinets: HallCabinets | None = None
    blocks: tuple[BriefBlock, ...] = ()

    def __post_init__(self) -> None:
        if self.blocks and self.cabinets:
            raise RuleError("cabinets: with several kinds of pod, give each its own cabinets.")
        if self.system not in systems():
            raise RuleError(f"A brief knows {', '.join(systems())}, not “{self.system}”. Describe "
                            "your own cabinets for another system.")  # fmt: skip
        if self.cooling not in ("rows", "outside"):
            raise RuleError(f"cooling is rows or outside, not “{self.cooling}”.")
        sizes = {k: getattr(self, k) for k in ("length_mm", "width_mm", "ceiling_mm")}
        if self.column_rows:
            sizes |= {"column_bay_mm": self.column_bay_mm, "column_mm": self.column_mm}
        for what, value in sizes.items():
            if not 0 < value < math.inf:
                raise RuleError(f"{what} is {value:g}: give a size over 0.")
        if not 0 <= self.column_rows <= len(LETTERS):
            raise RuleError(f"column_rows is from 0 to {len(LETTERS)}, not {self.column_rows}.")
        if self.column_rows and self.column_bay_mm <= self.column_mm:
            raise RuleError("The columns touch: column_bay_mm is from one center to the next.")
        if min(self.pod_sus, self.mda_cabinets) < 1:
            raise RuleError("A pod has at least 1 scalable unit, and an MDA at least 1 cabinet.")
        for d in self.doors:
            along = self.length_mm if d.wall in ("north", "south") else self.width_mm
            if d.at_mm + d.width_mm > along:
                raise RuleError(f"The {d.wall} door ends {(d.at_mm + d.width_mm) / 1000:g} m along "
                                f"a wall of {along / 1000:g} m.")  # fmt: skip
        self._kinds()
        self.ruleset()

    # --- what is inferred and recommended -------------------------------------------------------

    @property
    def _pod(self) -> _Fabric:
        """What a pod is made of."""
        if self.cabinets:
            return _own_fabric(self.cabinets, self.pod_sus)
        return _fabric(self.system, self.pod_sus)

    @property
    def _place_mm(self) -> tuple[float, float, float]:
        """The size of a cabinet: a system's own when no common cabinet has its width. With several
        kinds of pod, the one they all have, or the usual one for the distribution areas when they
        differ."""
        if self.blocks:
            every = {k._place_mm for _, k in self._kinds()}
            return every.pop() if len(every) == 1 else PLACE_MM
        if self.cabinets:
            return self.cabinets.compute.size_mm or PLACE_MM
        s = planned()[self.system]
        if math.isclose(s.width_mm, PLACE_MM[0]):
            return PLACE_MM
        return s.width_mm, s.depth_mm, s.height_mm or PLACE_MM[2]

    @property
    def leaves_out(self) -> tuple[str, ...]:
        """What the brief's files leave out: ``LEAVES_OUT``, without the floor loads when your own
        cabinets have a weight.

        Returns
        -------
        tuple[str, ...]
            For whoever shows them to say up front.
        """
        if not self._weights:
            return LEAVES_OUT
        return tuple(x.replace("Floor loads, raised", "Raised") if x == FLOOR_LOADS else x
                     for x in LEAVES_OUT)  # fmt: skip

    @property
    def _weights(self) -> dict[str, float]:
        """What the cabinets weigh, by what the hall's file calls them, where it is known."""
        if self.blocks:
            return {name: kg for _, k in self._kinds() for name, kg in k._weights.items()}
        own = self.cabinets
        if not own:
            kg = planned()[self.system].rack_weight_kg
            return {f"{self._pod.compute}*": kg} if kg else {}
        return {own.pattern(c.name): c.full_kg for c in own.every
                if c.full_kg is not None}  # fmt: skip

    @property
    def pod_gpus(self) -> int:
        """The GPUs in one pod.

        Returns
        -------
        int
            The GPUs of a cabinet times the cabinets; 0 when your own have none. With several
            kinds of pod, those of the kind with the most: ``kinds`` has each.
        """
        if self.blocks:
            return max(k.pod_gpus for _, k in self._kinds())
        f = self._pod
        return f.gpus * self.pod_sus * f.compute_racks

    @property
    def loads(self) -> list[cooling_units.RackLoad]:
        """What each cabinet draws, for ``planning.power_cooling``.

        Returns
        -------
        list[RackLoad]
            The compute cabinets, then all the others as network cabinets.
        """
        load, own = cooling_units.RackLoad, self.cabinets
        if self.blocks:
            return [*(x for _, k in self._kinds() for x in k.loads[:-1]), load.network("*")]
        if not own:
            return [load.of_system(f"*-{self._pod.compute}*", self.system), load.network("*")]
        given = [load(f"*-{c.name}*", c.power_kw, c.liquid_pct / 100, source=GIVEN, assumed=False)
                 for c in own.every if c.power_kw is not None]  # fmt: skip
        return [*given, load.network("*")]

    @property
    def cooling_positions(self) -> int:
        """The cabinet positions that one pod's cooling units take, with their spare.

        Returns
        -------
        int
            0 when the cooling units stand outside the rows. With several kinds of pod, the most
            that one of them takes.
        """
        if self.cooling == "outside":
            return 0
        if self.blocks:
            return max(k.cooling_positions for _, k in self._kinds())
        return cooling_units.places_needed(self._cabinets, self.loads, place_mm=self._place_mm[0])

    @property
    def _cabinets(self) -> list[str]:
        """Every cabinet of one pod."""
        f = self._pod
        names = [f"P1-SU{s}-{x}" for s in range(1, self.pod_sus + 1) for x in f.su]
        return names + [f"P1-{x}-{i}" for x, n in f.shared.items() for i in range(1, n + 1)]

    @property
    def service(self) -> int:
        """The positions each pod keeps open for its cooling units.

        Returns
        -------
        int
            ``cooling_positions`` and a few more, or 0.
        """
        n = self.cooling_positions
        return n + SPARE_POSITIONS if n else 0

    def assumptions(self) -> list[Assumption]:
        """Every value the brief didn't give, and the rules it changed.

        Returns
        -------
        list[Assumption]
            The inferred ones first, then the recommended ones and the rules. With several kinds
            of pod, those of each kind in turn, and then the hall's.
        """
        areas = Assumption("recommended", "Distribution areas",
                           f"2 of {_count(self.mda_cabinets, 'cabinet')}",
                           "Two, so that one can fail", "owner")  # fmt: skip
        if self.blocks:
            out = [replace(a, block=b.name) for b, k in self._kinds() for a in k._of_kind(b)]
            out.append(areas)
            if any(k._place_mm != self._place_mm for _, k in self._kinds()):
                wide, deep, high = self._place_mm
                out.append(Assumption("recommended", "Size of the distribution areas' cabinets",
                                      f"{wide:g} by {deep:g} mm, {high:,g} mm high",
                                      "A common server cabinet, as the kinds of pod differ",
                                      "owner"))  # fmt: skip
        else:
            out = [*self._of_pod(), self._trunks_kept(), areas, *self._places_kept()]
        rules, rows = self.ruleset(), self._row_rules()
        every: list[Setting | Limit] = [*rules.settings, *rules.limits]
        for r in every:
            number, unit = _value(r)
            how: Literal["given", "recommended"] = "given" if r.id in self.rules else "recommended"
            why = "The brief gives it" if how == "given" else ROWS if r.id in rows else r.why
            out.append(Assumption(how, r.name, f"{number:,g} {unit}".strip(), why,
                                  r.ask, r.id, number, unit))  # fmt: skip
        return out

    @property
    def _shared(self) -> str:
        """The cabinets a pod's scalable units share, in words."""
        return " and ".join(f"{q} {k}" for k, q in self._pod.shared.items())

    def _of_pod(self) -> list[Assumption]:
        """What follows from what a pod is made of."""
        return (self._from_yours if self.cabinets else self._from_reference)(self._shared)

    def _trunks_kept(self) -> Assumption:
        """The trunks that nobody has counted."""
        top = " and ".join(x.rstrip("*") for x in self._pod.top)
        return Assumption("recommended", "Trunks to the distribution areas",
                          f"{TRUNKS} to each, from each of {self._shared or top}",
                          "A placeholder until the owner says what leaves a pod",
                          "network")  # fmt: skip

    def _places_kept(self) -> list[Assumption]:
        """The positions a pod keeps for cooling units, if it does."""
        if not (need := self.cooling_positions):
            return []
        return [Assumption("recommended", "Positions kept for cooling units",
                           f"{self.service} in each pod",
                           f"{need} for the units and their spare at a 10 °C rise, and "
                           f"{SPARE_POSITIONS} more, since other cabinets break up the open runs",
                           "mechanical")]  # fmt: skip

    # --- several kinds of pod -------------------------------------------------------------------

    def _kinds(self) -> list[tuple[BriefBlock, _Kind]]:
        """Each kind of pod with the brief of a hall that has only that one, no two of them with a
        cabinet of the same name."""
        alone = []
        known = {f.name: getattr(self, f.name) for f in fields(self)}
        for b in self.blocks:
            what: dict[str, Any] = {"blocks": (), "cabinets": b.cabinets, "pod_sus": b.sus}
            if b.system:
                what["system"] = b.system
            try:
                kind = _Kind(**{**known, **what})
                names = dict.fromkeys(map(_base, (kind._pod.compute, *kind._pod.su,
                                                  *kind._pod.shared)))  # fmt: skip
            except RuleError as e:
                raise RuleError(f"{b.name}: {e}") from None
            alone.append((b, kind, names))
        if twice := [n for n, k in Counter(b.name for b in self.blocks).items() if k > 1]:
            raise RuleError(f"Two kinds of pod are called {twice[0]}.")
        own = own_names([(b.name, names) for b, _, names in alone])
        return [(b, replace(k, names=n, cabinets=k.cabinets and k.cabinets.renamed(n)))
                for (b, k, _), n in zip(alone, own, strict=True)]  # fmt: skip

    @property
    def kinds(self) -> tuple[BriefKind, ...]:
        """What one pod of each kind comes to, and how many of them the hall gets.

        Returns
        -------
        tuple[BriefKind, ...]
            One for each of ``blocks``; none in a hall with one kind of pod.
        """
        out = []
        for b, k in self._kinds():
            every = k._cabinets
            kw = sum(next(x.it_kw for x in k.loads if fnmatchcase(c, x.racks)) for c in every)
            out.append(BriefKind(b.name, _asked(b), b.count, len(every), k.service, k.pod_gpus,
                                 round(kw, 3)))  # fmt: skip
        return tuple(out)

    def _from_reference(self, shared: str) -> list[Assumption]:
        """What a GPU system's reference architecture settles."""
        f, plan = self._pod, planned()[self.system]
        row, title, maker = superpods()[self.system], plan.name, plan.source.partition(";")[0]
        guess = row["source"].startswith("Provisional")
        how: Literal["inferred", "recommended"] = "recommended" if guess else "inferred"
        ra = f"{row['name']} reference architecture"
        if guess:
            ra = "The library's own assumption: no reference architecture is published"
        cords = sum(q for a, _, q, _ in f.cords if a == f"{f.compute}*")
        out = [
            Assumption(how, "Cabinets of a scalable unit",
                       f"{f.compute_racks} GPU and {len(f.su) - f.compute_racks} network", ra,
                       "network"),
            Assumption(how, "Cabinets a pod shares", shared,
                       f"What the switches of {self.pod_sus} scalable units fill, with room for "
                       "patch panels", "network"),
            Assumption("inferred", "GPUs in a pod", f"{self.pod_gpus:,}",
                       f"{f.gpus} in each {title}", "network"),
            Assumption("inferred", "Power of a GPU cabinet", f"{plan.rack_kw:g} kW",
                       maker, "electrical"),
            Assumption("inferred", "Heat the coolant takes", f"{plan.liquid_fraction:.0%}",
                       "No maker states it: the library's own assumption"
                       if "no maker states it" in plan.source else maker, "mechanical"),
            Assumption(how, "Cords from a GPU cabinet", f"{cords} {f.build.partition('/')[0]}",
                       f"Its ports on the compute fabric, each {f.optic}", "network"),
            Assumption("inferred", "Longest cord allowed", f"{f.reach_m:g} m",
                       "The reach of that optic", "network"),
        ]  # fmt: skip
        if self._place_mm != PLACE_MM:
            wide, deep, high = self._place_mm
            out.append(Assumption("inferred", "Size of every cabinet",
                                  f"{wide:g} by {deep:g} mm, {high:,g} mm high",
                                  f"{maker}. The network cabinets take a place of this size too",
                                  "owner"))  # fmt: skip
        if plan.rack_weight_kg:
            out.append(Assumption("inferred", "Weight of a GPU cabinet",
                                  fmt(plan.rack_weight_kg, "kg", places=0, commas=True),
                                  maker, "owner"))  # fmt: skip
        return out

    def _from_yours(self, shared: str) -> list[Assumption]:
        """What follows from the description of your own cabinets, and what it leaves open."""
        own, f = self.cabinets, self._pod
        assert own is not None
        c = own.compute
        per = " and ".join(f"{n.count} {n.name}" for n in own.network if n.name not in f.shared)
        few = ", ".join(f"{n.count} {n.name} for every {n.serves}" for n in own.network)
        out = [Assumption("inferred", "Cabinets of a scalable unit",
                          f"{f.compute_racks} {c.name} and {per}", f"You gave {few}",
                          "network")]  # fmt: skip
        if shared:
            out.append(Assumption("inferred", "Cabinets a pod shares", shared,
                                  f"For its {self.pod_sus * f.compute_racks} {c.name}",
                                  "network"))  # fmt: skip
        if c.gpu_count:
            out.append(Assumption("inferred", "GPUs in a pod", f"{self.pod_gpus:,}",
                                  f"{c.gpu_count} in each {c.name}", "network"))  # fmt: skip
        if not c.size_mm:
            wide, deep, high = PLACE_MM
            out.append(Assumption("recommended", "Size of every cabinet",
                                  f"{wide:g} by {deep:g} mm, {high:,g} mm high",
                                  "A common server cabinet", "owner"))  # fmt: skip
        if not own.cord:
            out.append(Assumption("recommended", "Cables between the cabinets",
                                  "MPO-12 cords of OS2 fiber", "Common for a new fabric",
                                  "network"))  # fmt: skip
        if unsaid := [n.name for n in own.network if n.power_kw is None]:
            load = cooling_units.RackLoad.network("*")
            out.append(Assumption("recommended", f"Power of a {' or '.join(unsaid)} cabinet",
                                  f"{load.it_kw:g} kW", load.source, "electrical"))  # fmt: skip
        return [*out, *self._from_devices(own)]

    def _from_devices(self, own: HallCabinets) -> list[Assumption]:
        """What was added up from the devices in your own cabinets."""
        out, ends = [], own.ends(self.pod_sus)
        for c in own.every:
            if not (inside := c.contents):
                continue
            each = " and ".join(f"{n} {slug}" for slug, n in c.devices.items())
            if c.it_kw is None and c.power_kw is not None:
                kw = default("switch-kw").value
                why = f"The most that {each} draw" + (
                    f"; {kw:g} kW is assumed for each {' or '.join(inside.taken_kw)}"
                    if inside.taken_kw else "")  # fmt: skip
                out.append(Assumption("recommended" if inside.taken_kw else "inferred",
                                      f"Power of a {c.name} cabinet", fmt(c.power_kw, "kw"), why,
                                      "electrical"))  # fmt: skip
            if c.weight_kg is None:
                kg, empty = c.full_kg, default("empty-cabinet-kg").value
                out.append(Assumption(
                    "inferred", f"Weight of a {c.name} cabinet",
                    "Not known" if kg is None else fmt(kg, "kg", places=0, commas=True),
                    f"The library has none for {' or '.join(inside.no_weight)}: give weight_kg"
                    if kg is None else f"{each}, and {empty:g} kg for the empty cabinet",
                    "owner"))  # fmt: skip
            if inside.ports:
                many = ends[c.name]
                few = "Too few, unless one port takes several cables" if many > inside.ports else (
                    f"Those of {each}")  # fmt: skip
                out.append(Assumption("inferred", f"Ports of a {c.name} cabinet",
                                      f"{inside.ports:,} for {many:,} cables", few,
                                      "network"))  # fmt: skip
        return out

    def _row_rules(self) -> dict[str, int]:
        """The shortest and longest row for places that aren't 600 mm wide, by their rules: as long
        as the example's, unless the brief gives them. With places of several widths, no kind of
        pod gets a shorter or a longer one."""
        widths = {self._place_mm[0], *(k._place_mm[0] for _, k in self._kinds())}
        if all(math.isclose(wide, PLACE_MM[0]) for wide in widths):
            return {}
        most = {"row-min": max(widths), "row-max": min(widths)}
        usual = {r.id: _value(r)[0] * PLACE_MM[0] / most[r.id]
                 for r in rules_from(_example_rules()).settings
                 if r.id in ("row-min", "row-max") and r.id not in self.rules}  # fmt: skip
        out = {k: math.ceil(v) if k == "row-min" else max(1, math.floor(v))
               for k, v in usual.items()}  # fmt: skip
        if out.get("row-min", 0) > out.get("row-max", math.inf):
            out["row-min"] = out["row-max"]
        return out

    # --- the files ------------------------------------------------------------------------------

    def texts(self) -> dict[str, str]:
        """The two files the brief makes.

        Returns
        -------
        dict[str, str]
            The text of ``hall.toml`` and of ``rules.toml``, by file name.
        """
        return dict(zip(EXAMPLES, (self._hall_text(), self._rules_text()), strict=True))

    def write(self, folder: str | Path) -> list[Path]:
        """Write the two files, for ``ictutils hall-plan`` or ``hall_file.load``.

        Parameters
        ----------
        folder
            Where to; it is made if need be.

        Returns
        -------
        list[Path]
            The files.

        Raises
        ------
        RuleError
            One of them is there already: nothing is written over.
        """
        out = {Path(folder) / name: text for name, text in self.texts().items()}
        for path in out:
            if path.exists():
                raise RuleError(f"{path} is there already: nothing was written.")
        Path(folder).mkdir(parents=True, exist_ok=True)
        for path, text in out.items():
            path.write_text(text, encoding="utf-8")
        return list(out)

    def hall(self) -> HallFile:
        """The hall's file, read.

        Returns
        -------
        HallFile
            Without a folder: use ``ruleset`` for its rules.
        """
        return loads(self._hall_text())

    def ruleset(self) -> RuleSet:
        """The rules, read.

        Returns
        -------
        RuleSet
            The example's rules, with the brief's own values.

        Raises
        ------
        RuleError
            A value names no rule, or one that is fixed.
        """
        rules = rules_from(_example_rules())
        for rule, value in (self._row_rules() | dict(self.rules)).items():
            rules = rules.changed(rule, value)
        return rules

    def _rules_text(self) -> str:
        self.ruleset()  # say what is wrong with a value first
        out, now, rows = [], "", self._row_rules()
        values = rows | dict(self.rules)
        for line in _example_rules().splitlines():
            key, _, value = line.partition(" = ")
            if key == "id":
                now = json.loads(value)
            if now in values and key in ("value", "at_most", "at_least"):
                line = f"{key} = {values[now]:.10g}"
            elif now in self.rules and key == "why":
                line = 'why = "The brief gives it"'
            elif now in rows and key == "why":
                line = f'why = "{ROWS}"'
            elif key == "name" and not now:
                line = f"name = {_quoted(self.name)}"
            out.append(line)
        return "\n".join(out) + "\n"

    def _hall_text(self) -> str:
        def things(kind: str, every: list[_Thing]) -> str:
            return "".join(
                f"\n[[room.{kind}]]\nname = {_quoted(n)}\nx_mm = {x:.10g}\ny_mm = {y:.10g}\n"
                f"width_mm = {w:.10g}\ndepth_mm = {d:.10g}\n" for n, x, y, w, d in every
            )  # fmt: skip

        return f"""# {self.name}, from a short brief: check what was assumed before relying on it.
# Plan it with: ictutils hall-plan hall.toml -o layouts
# © 2026 ictdesign.dev · CC BY 4.0

format = "ictdesign.hall-layout"
schema = 1
name = {_quoted(self.name)}
rules = "rules.toml"
cabinet = {self._place()}

[room]
length_mm = {self.length_mm:.10g}
width_mm = {self.width_mm:.10g}
ceiling_mm = {self.ceiling_mm:.10g}
{things("column", self._columns())}{things("door", self._doors())}
{self._mix_text() if self.blocks else self._pods_text()}{self._loads_text()}
[search]
rows_along = "xy"
"""

    def _place(self) -> str:
        """The size of a cabinet, as the file has it."""
        if self._place_mm == PLACE_MM:
            return '"generic-cabinet-42u-600x1070"'
        size = "{{ width_mm = {:.10g}, depth_mm = {:.10g}, height_mm = {:.10g} }}"
        return size.format(*self._place_mm)

    @property
    def _title(self) -> str:
        """What a pod is, for the reader."""
        own = self.cabinets
        return f"Your own cabinets: {own.compute.name}" if own else superpods()[self.system]["name"]

    def _made_text(self) -> str:
        """What a pod is made of."""
        f, kept = self._pod, self.service
        shared = f.shared | ({SERVICE: kept} if kept else {})
        network = ", ".join(f"{k} = {n}" for k, n in shared.items())
        return (f"su = [{', '.join(map(_quoted, f.su))}]\nsus = {self.pod_sus}\n"
                f"network = {{{network}}}"
                + ("       # SERVICE keeps positions open for cooling units" if kept else "")
                + "\n")  # fmt: skip

    def _cord_text(self, name: str) -> str:
        """The cable between a pod's cabinets."""
        own = self.cabinets
        od_mm = (own and own.cord_od_mm) or (0 if own and own.cord else cord("mpo12-cord").od_mm)
        return (f"\n[[assembly]]\nname = {_quoted(name)}\n"
                f"build = {_quoted(self._pod.build.format(length_m=30))}\n"
                + (f"od_mm = {od_mm:g}\n" if od_mm else ""))  # fmt: skip

    def _cables_text(self, name: str, trunks: int = TRUNKS) -> str:
        """The cables of a pod."""
        f = self._pod

        def cable(assembly: str, a: str, b: str, quantity: int, more: str) -> str:
            return (f'\n[[cable]]\nassembly = {_quoted(assembly)}\na = "{a}"\nb = "{b}"\n'
                    f"quantity = {quantity}\n{more}")  # fmt: skip

        return "".join(cable(name, a, b, n, f'within = "{w}"\n') for a, b, n, w in f.cords) + (
            "".join(cable("MPO trunk", top, f"MDA-{m}-*", trunks,
                          'within = "hall"\nin_turn = true\ntray_tier = 2\n')
                    for top, m in product(f.top, "AB") if trunks))  # fmt: skip

    def _pods_text(self) -> str:
        """The pods of a hall with one kind of them, and their cables."""
        return (f"# {self._title}\n[pods]\n{self._made_text()}mda = {self.mda_cabinets}\nmdas = 2\n"
                f"{self._cord_text('MPO cord')}{TRUNK}{self._cables_text('MPO cord')}")  # fmt: skip

    def _mix_text(self) -> str:
        """The pods of a hall with several kinds of them, and their cables."""
        out = [f"[pods]\nmda = {self.mda_cabinets}\nmdas = 2\n"]
        cords, cables = [], []
        for b, k in self._kinds():
            text = f"\n# {k._title}\n[[block]]\nname = {_quoted(b.name)}\n{k._made_text()}"
            if k._place_mm != self._place_mm:
                text += f"cabinet = {k._place()}\n"
            text += f"count = {b.count}\n" if b.count else ""
            text += f"at_least = {b.at_least}\n" if b.at_least else ""
            text += f"aisle_mm = {round(b.aisle_mm)}\n" if b.aisle_mm else ""
            text += f"su_gpus = {k.pod_gpus // k.pod_sus}\n"
            out.append(text)
            cords.append(k._cord_text(f"{b.name} cord"))
            cables.append(k._cables_text(f"{b.name} cord", k._trunks_of(b)))
        return "".join((*out, *cords, TRUNK, *cables))

    def _loads_text(self) -> str:
        """What the cabinets draw and weigh, for the hall's file: your own, and every one in a hall
        with several kinds of pod."""

        def table(values: Mapping[str, float]) -> str:
            return "{ " + ", ".join(f'"{k}" = {v:.10g}' for k, v in values.items()) + " }"

        kg = f"\n[structure]\nweight_kg = {table(self._weights)}\n" if self._weights else ""
        if not self.blocks and not self.cabinets:
            return kg
        alone: list[HallBrief] = [k for _, k in self._kinds()] or [self]
        every = [(own.pattern(c.name), c) for k in alone if (own := k.cabinets) for c in own.every]
        known = {f"{k._pod.compute}*": k.system for k in alone if not k.cabinets}
        rest = cooling_units.RackLoad.network("*").it_kw
        kw = {k: c.power_kw for k, c in every if c.power_kw is not None} | {"*": rest}
        wet = {k: c.liquid_pct for k, c in every if c.liquid_pct}
        out = "\n[power]\n"
        if known:
            said = ", ".join(f'"{k}" = "{v}"' for k, v in known.items())
            out += f"rack_systems = {{ {said} }}\n"
        out += f"it_kw = {table(kw)}\n"
        if wet:
            out += f"liquid_pct = {table(wet)}\n"
        if not self.service:
            out += "positions = 0  # no cooling units in the rows\n"
        return out + kg

    def _columns(self) -> list[_Thing]:
        side, out, i = self.column_mm, [], 1
        while self.column_rows and i * self.column_bay_mm + side / 2 < self.length_mm:
            for r in range(self.column_rows):
                y = self.width_mm * (r + 1) / (self.column_rows + 1)
                out.append((f"{LETTERS[r]}{i}", i * self.column_bay_mm - side / 2, y - side / 2,
                            side, side))  # fmt: skip
            i += 1
        return out

    def _doors(self) -> list[_Thing]:
        out: list[_Thing] = []
        for i, d in enumerate(self.doors, 1):
            if d.wall in ("north", "south"):
                y = -WALL_MM if d.wall == "north" else self.width_mm
                out.append((f"Door {i}", d.at_mm, y, d.width_mm, WALL_MM))
            else:
                x = -WALL_MM if d.wall == "west" else self.length_mm
                out.append((f"Door {i}", x, d.at_mm, WALL_MM, d.width_mm))
        return out

    # --- the search -----------------------------------------------------------------------------

    def search(self, *, seconds: float | None = None,
               progress: Callable[[Progress], object] | None = None) -> Found:  # fmt: skip
        """Find the hall's best layouts (``planning.floor.search``).

        Parameters
        ----------
        seconds
            The longest to look; the best so far is then returned. No limit by default.
        progress
            Called as each part of the search ends.

        Returns
        -------
        Found
            The layouts, best first; none when no layout meets every limit.

        Raises
        ------
        RuleError
            The room can't hold a pod, or it has no door.
        """
        end = math.inf if seconds is None else time.monotonic() + seconds
        return search(**self.hall().request(self.ruleset()), progress=progress,
                      stop=lambda: time.monotonic() > end)  # fmt: skip

    def cool(self, design: Design) -> cooling_units.PowerCooling:
        """The power and cooling of a layout, with the cooling units in the positions it keeps.

        Parameters
        ----------
        design
            A layout the ``search`` found.

        Returns
        -------
        PowerCooling
            Its ``pods`` say how many cooling units each one needs, and how many found a place.
        """
        places = cooling_units.open_places(design.cabling.plan, kept=SERVICE)
        return cooling_units.power_and_cooling(design.layout, self.loads, places)

    def another_door(self, more_than: int = 0, *,
                     seconds: float | None = None) -> tuple[BriefDoor, int] | None:  # fmt: skip
        """Try one more door in the middle of each wall in turn: it shortens the way out, and moves
        the corridors.

        Parameters
        ----------
        more_than
            The pods the hall holds now. With 0, the first wall that gives a layout is enough.
        seconds
            The longest to look with each door.

        Returns
        -------
        tuple[BriefDoor, int] | None
            The door and how many pods the hall holds with it, or None when no wall helps.
        """
        best = None
        for wall in WALLS:
            along = self.length_mm if wall in ("north", "south") else self.width_mm
            if along < DOOR_MM:
                continue
            door = BriefDoor(wall, (along - DOOR_MM) / 2)
            try:
                found = replace(self, doors=(*self.doors, door)).search(seconds=seconds)
            except RuleError:
                continue
            pods = len(found.designs[0].plan.pods) if found.designs else 0
            if pods > (best[1] if best else more_than):
                best = door, pods
                if not more_than:
                    break
        return best


@dataclass(frozen=True, slots=True)
class _Kind(HallBrief):
    """One kind of pod of a brief with several, as the brief of a hall that has only that one.
    ``names`` has what its cabinets are called in the hall, by what they were."""

    names: Mapping[str, str] = field(default_factory=dict)

    @property
    def _pod(self) -> _Fabric:
        if self.cabinets:  # these have their names already
            return _own_fabric(self.cabinets, self.pod_sus)
        return _fabric(self.system, self.pod_sus).renamed(self.names)

    @staticmethod
    def _trunks_of(b: BriefBlock) -> int:
        return TRUNKS if b.trunks is None else b.trunks

    def _of_kind(self, b: BriefBlock) -> list[Assumption]:
        """What the brief leaves open about this kind of pod."""
        out = [*self._of_pod()]
        if new := [(old, name) for old, name in self.names.items() if old != name]:
            out.append(Assumption("recommended", "Cabinets with another name",
                                  ", ".join(f"{name} for {old}" for old, name in new),
                                  "Another kind of pod has a cabinet of that name",
                                  "network"))  # fmt: skip
        if b.pod_sus is None:
            out.append(Assumption("recommended", "Scalable units in a pod", str(self.pod_sus),
                                  "A starting value: the brief doesn't say", "owner"))  # fmt: skip
        if b.count is None:
            out.append(Assumption("recommended", "How many pods", _asked(b),
                                  "The brief gives no count", "owner"))  # fmt: skip
        if b.trunks is None:
            out.append(self._trunks_kept())
        return [*out, *self._places_kept()]


def _asked(b: BriefBlock) -> str:
    """How many of a kind of pod the hall gets."""
    if b.count is not None:
        return f"{b.count}"
    return f"{b.at_least} or more, as many as fit" if b.at_least else "As many as fit"


def _value(rule: Setting | Limit) -> tuple[Any, str]:
    """A rule's number and its unit."""
    if isinstance(rule, Setting):
        return rule.value, rule.unit
    return (rule.at_most if rule.at_least is None else rule.at_least), measures()[rule.measure].unit


def _quoted(text: str) -> str:
    """Text as TOML writes it."""
    return json.dumps(text, ensure_ascii=False)


def _count(n: int, one: str) -> str:
    return f"{n} {one}" + ("" if n == 1 else "s")


@lru_cache(maxsize=1)
def _example_rules() -> str:
    """The example's rules, without what only the example can say."""
    return (
        example_texts()[1]
        .replace("# A made-up example: every value here is one to replace with your project's.",
                 "# Starting values: have each one confirmed by whom it says to ask.")
        .replace("The architect's figure for this hall",
                 "A starting value: the code sets the most")
    )  # fmt: skip

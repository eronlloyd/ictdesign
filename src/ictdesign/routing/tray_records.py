"""A tray study as one file: the hall, its racks, trays and equipment, the cable assemblies, and
every cable with the ports it joins, as JSON a spreadsheet, a script or a NetBox export can write.

``TrayRecords`` is a serialized model (``ictdesign.serialize``, format
``ictdesign.tray-study``, schema 1), so a file is checked field by field as it is read and its
JSON Schema is ``serialize.schema_file("tray-study")``. ``run`` turns one into a ``TrayCase``:
the ``TrayStudy``, the coils, how far each cable has to reach from port to port, and what is
wrong. ``routing.tray_report`` draws the report, and ``ictutils tray-study`` does it all from
the command line.

**Needed**: the floor's size, each rack's type, place and facing, each tray's centerline and
product, each assembly, and for each cable its assembly and the rack at both ends. The floor,
racks and trays can come from a model of the hall instead: a ``Layout``, such as
``ifc.site.site_from_ifc`` reads from an IFC file.

**Optional, and what each adds**: ``devices`` and a cable's ``ports`` add the length down to the
rack unit and find a port used twice; ``routes`` say which way cables go (the shortest way when
left out) and how many tray tiers are stacked; ``phase`` shows the buildout; ``coils`` count
slack left in a tray; ``pods`` group the racks, for the report's page of pod doors.

Cables with the same assembly, route, tray tier and phase are counted together, so a file may
list each cable, or one row with a ``quantity`` where the ports are not known yet.

>>> rows = [{"name": "MDA", "type": "generic-cabinet-42u-600x1070", "x_mm": 1000, "y_mm": 1000},
...         {"name": "A1", "type": "generic-cabinet-42u-600x1070", "x_mm": 5000, "y_mm": 1000}]
>>> records = TrayRecords.from_dict({
...     "name": "Hall 1", "width_mm": 8000, "depth_mm": 4000, "racks": rows,
...     "trays": [{"name": "Row A", "points_mm": [[800, 1700], [6000, 1700]],
...                "product": "generic:ladder-24x4"}],
...     "devices": [{"name": "SW1", "rack": "MDA", "u": 40},
...                 {"name": "SRV1", "rack": "A1", "u": 2}],
...     "assemblies": [{"name": "Cat 6A cord", "build": "8P8C → 8P8C, Cat6A, 7 m"}],
...     "cables": [{"id": "C-1", "assembly": "Cat 6A cord",
...                 "a": {"device": "SW1", "ports": ["1"]},
...                 "b": {"device": "SRV1", "ports": ["eth0"]}}]})
>>> case = run(records)
>>> [(r.cable, r.route_m, r.drops_m, r.spare_m) for r in case.reaches]
[('C-1', 5.87, 2.02, -0.89)]
>>> case.problems[0]
'C-1 (Cat 6A cord, 7 m) is too short: MDA to A1 needs 7.89 m from port to port.'
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, Literal

from ..errors import ICTDesignError
from ..spaces.keys import rack_name
from .graph import RoutingError
from .tray_coils import CoilPile, CoilSpot, coil_piles
from .tray_study import Load, TrayAssembly, TrayRoute, TrayStudy, tray_study
from .tray_widths import check_narrowed

if TYPE_CHECKING:
    from ..spaces.floor import Layout

__all__ = ["StudyAssembly", "StudyCable", "StudyCoil", "StudyDevice", "StudyEnd", "StudyPod",
           "StudyRack", "StudyRoute", "StudyTray", "TrayRecords", "Reach", "TrayCase", "example",
           "example_text", "layout_of", "run"]  # fmt: skip


@dataclass(frozen=True)
class StudyRack:
    """A rack or cabinet: its ``name``, its ``type`` (a rack type's slug, ``spaces.racks``), the
    north-west corner of its footprint (``x_mm`` east and ``y_mm`` south of the floor's
    north-west corner) and the way its front faces (``facing``)."""

    name: str
    type: str
    x_mm: float
    y_mm: float
    facing: Literal["north", "south", "east", "west"] = "south"


@dataclass(frozen=True)
class StudyTray:
    """A tray: its ``name``, its centerline (``points_mm``, square turns), and its ``product``
    (``generic:ladder-24x4``, ``pathways.components``), which gives its width unless
    ``width_mm`` does. ``elevation_mm`` is its underside above the floor and ``depth_mm`` its
    loading depth. ``tray_tiers_mm`` gives the width and depth of the trays stacked over it, from
    tray tier 2 up, where they aren't its own. ``carrier`` says what it is where no product does
    (``basket``; a ladder when left out), ``bend_radius_mm`` how its fittings turn on the inside,
    and ``underfloor`` that it lies under a raised floor, with an elevation below 0. Trays that
    touch or cross at one height are joined by a fitting."""

    name: str
    points_mm: tuple[tuple[float, float], ...]
    product: str = ""
    width_mm: float | None = None
    elevation_mm: float = 2700.0
    depth_mm: float = 100.0
    tray_tiers_mm: tuple[tuple[float, float], ...] = ()
    carrier: str = ""
    bend_radius_mm: float | None = None
    underfloor: bool = False


@dataclass(frozen=True)
class StudyDevice:
    """A piece of equipment or a panel: its ``name``, the ``rack`` it is in and the lowest rack
    unit it takes (``u``, from 1 at the bottom) of its ``u_height``."""

    name: str
    rack: str
    u: int
    u_height: int = 1


@dataclass(frozen=True)
class StudyAssembly:
    """A cable assembly: the ``name`` its cables call it by and the line that describes it
    (``build``, ``cabling.build``: ``8P8C → 8P8C, Cat6A, 20 m``), which gives its connectors,
    cable and length. ``od_mm`` (its cable's diameter), ``grip_od_mm`` (its pulling grip's) and
    ``min_bend_radius_mm`` win over what the line says."""

    name: str
    build: str
    od_mm: float | None = None
    grip_od_mm: float | None = None
    min_bend_radius_mm: float | None = None


@dataclass(frozen=True)
class StudyRoute:
    """A route between two racks (``a`` and ``b``): the tray nodes it passes in order (``via``,
    their numbers on the node plan or their ids; none for the shortest way), and how many
    ``tray_tiers`` run along it (as many as its cables use when left out)."""

    name: str
    a: str
    b: str
    via: tuple[int | str, ...] = ()
    tray_tiers: int | None = None


@dataclass(frozen=True)
class StudyEnd:
    """One end of a cable: the ``device`` and the ``ports`` it plugs into (several for a trunk
    or a breakout), or only the ``rack`` where the equipment is not known yet."""

    device: str = ""
    ports: tuple[str, ...] = ()
    rack: str = ""


@dataclass(frozen=True)
class StudyCable:
    """A cable, or ``quantity`` alike: its ``assembly``, its two ends (``a`` and ``b``), its
    label (``id``), the ``route`` it takes (left out: the one route between its racks, or the
    shortest way), its ``tray_tier`` from 1 at the bottom, and the ``phase`` it goes in with.

    ``status`` is where it is in its life. One ``planned`` is still to go in; one
    ``decommissioning`` is unplugged and fills the tray until it is pulled out; one ``removed`` is
    out, kept as a record and counted in nothing. ``routing.tray_changes`` keeps them up to
    date."""

    assembly: str
    a: StudyEnd
    b: StudyEnd
    id: str = ""
    quantity: int = 1
    route: str = ""
    tray_tier: int = 1
    phase: int = 1
    status: Literal["planned", "active", "decommissioning", "removed"] = "active"


@dataclass(frozen=True)
class StudyCoil:
    """Slack coiled in a tray: ``quantity`` coils of an ``assembly``, ``at_m`` along its
    ``route`` from the route's first rack. ``length_m`` is the slack in each (all the assembly
    has to spare when left out), ``outside_mm`` its width (the tray's when left out), and
    ``under`` says the other cables lie over it."""

    assembly: str
    route: str
    at_m: float
    quantity: int = 1
    length_m: float | None = None
    outside_mm: float | None = None
    under: bool = False
    tray_tier: int = 1
    phase: int = 1


@dataclass(frozen=True)
class StudyPod:
    """Racks that are built and looked after together: a pod, a row or a tenant's cage. ``racks``
    are their names, with ``*`` for any letters (``P01-*``). The density report shows the tray at
    each one's door."""

    name: str
    racks: tuple[str, ...]


@dataclass(frozen=True)
class TrayRecords:
    """All a tray study reads: its ``name``, the ``assemblies`` and ``cables``, the floor
    (``width_mm`` east by ``depth_mm`` south, ``ceiling_mm``) with its ``racks`` and ``trays``,
    which may come from a model of the hall instead (``run``'s ``hall``), and optionally the
    ``devices``, ``routes``, ``coils`` and ``pods``. ``starts`` names the racks to follow cables
    from (the one with the most cables when left out), ``slack_mm`` is left at each end of every
    cable, and ``standard`` or ``fill_limit_pct`` sets the fill limit. ``notes`` are what a
    reader of the study should know, such as the cables that were left out; the results repeat
    them. ``as_of`` is the last day, as ``2027-01-31``, whose closed tickets the cables already show
    (``routing.tray_changes``)."""

    name: str
    assemblies: tuple[StudyAssembly, ...]
    cables: tuple[StudyCable, ...]
    width_mm: float = 0.0
    depth_mm: float = 0.0
    racks: tuple[StudyRack, ...] = ()
    trays: tuple[StudyTray, ...] = ()
    devices: tuple[StudyDevice, ...] = ()
    routes: tuple[StudyRoute, ...] = ()
    coils: tuple[StudyCoil, ...] = ()
    starts: tuple[str, ...] = ()
    ceiling_mm: float = 3000.0
    slack_mm: int = 0
    standard: str = "tia"
    fill_limit_pct: float | None = None
    notes: tuple[str, ...] = ()
    as_of: str = ""
    pods: tuple[StudyPod, ...] = ()

    def to_dict(self) -> dict:
        """The records as plain data, ready for ``json.dumps``."""
        from ..serialize import to_dict

        return to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> TrayRecords:
        """The records from plain data, each value checked against its field."""
        from ..serialize import from_dict

        return from_dict(data, cls)


@dataclass(frozen=True, slots=True)
class Reach:
    """What a row of ``cables`` has to span: along its ``route`` with the slack at both ends
    (``route_m``), and inside its racks from their tops down to its ports (``drops_m``, 0 at an
    end whose rack unit is not known), against its ``length_m`` (None for bulk cable). A cable
    on its way out (``status``) has nothing left to reach."""

    cable: str
    assembly: str
    route: str
    quantity: int
    route_m: float
    drops_m: float
    length_m: float | None
    status: str = "active"

    @property
    def needs_m(self) -> float:
        """The least length that reaches."""
        return round(self.route_m + self.drops_m, 2)

    @property
    def spare_m(self) -> float | None:
        """The length over, below zero where it is too short."""
        return None if self.length_m is None else round(self.length_m - self.needs_m, 2)

    @property
    def short(self) -> bool:
        """Whether it has to reach and does not."""
        return self.status != "decommissioning" and (self.spare_m or 0) < 0


@dataclass(frozen=True)
class TrayCase:
    """A file's study, run: the ``study``, the racks to follow cables from (``starts``), its
    ``piles`` of coils, each cable's reach (``reaches``), what is wrong (``problems``), what
    was taken for granted (``notes``) and the racks of each pod by name (``pods``)."""

    records: TrayRecords
    study: TrayStudy
    starts: tuple[str, ...]
    piles: tuple[CoilPile, ...]
    reaches: tuple[Reach, ...]
    problems: tuple[str, ...]
    notes: tuple[str, ...]
    pods: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def to_data(self) -> dict:
        """The results as plain data: ``trays``, a row for each tray tier as each phase leaves
        it; ``branches``, each start rack's; ``cables``, how far each must reach; ``coils``;
        and the ``problems`` and ``notes``."""
        return {
            "name": self.records.name,
            "starts": list(self.starts),
            "trays": self.study.by_phase(),
            "branches": {s: self.study.branches(s).rows() for s in self.starts},
            "cables": [{"cable": r.cable, "assembly": r.assembly, "route": r.route,
                        "quantity": r.quantity, "route_m": r.route_m, "drops_m": r.drops_m,
                        "needs_m": r.needs_m, "length_m": r.length_m, "spare_m": r.spare_m}
                       for r in self.reaches],
            "coils": [{"pathway": p.pathway, "tray_tier": p.tier, "coils": p.count,
                       "fill_pct": round(p.fill_pct, 2), "height_mm": round(p.height_mm, 1),
                       "problems": p.problems} for p in self.piles],
            "problems": list(self.problems),
            "notes": list(self.notes),
        }  # fmt: skip


def example() -> TrayRecords:
    """A small hall to try and to copy: three rows of six cabinets fed from an MDA, with cords
    and trunks in three phases and two slack coils (``data/tray-study-example.json``).

    Returns
    -------
    TrayRecords
        The records.

    Examples
    --------
    >>> r = example()
    >>> len(r.racks), len(r.trays), sum(c.quantity for c in r.cables)
    (20, 6, 872)
    """
    from ..serialize import loads

    return loads(example_text(), TrayRecords)


def example_text() -> str:
    """The example as the JSON text it is kept in, laid out for reading: a line a record."""
    from importlib import resources

    file = resources.files("ictdesign.data").joinpath("tray-study-example.json")
    return file.read_text(encoding="utf-8")


def layout_of(records: TrayRecords, hall: Layout | None = None) -> Layout:
    """The floor layout the records describe, for the node plan or any other drawing.

    Parameters
    ----------
    records
        The records.
    hall
        A layout of the hall that has racks and trays already, from an IFC model
        (``ifc.site.site_from_ifc`` with ``racks=True``) or drawn with the library. The records'
        own racks and trays are added to a copy of it, and its floor is the one used.

    Returns
    -------
    Layout
        The floor with its racks and trays.

    Raises
    ------
    RoutingError
        There are no racks, no trays or no floor; a rack type, a tray product or a tray's width
        is not known; or two share a name.
    """
    from ..pathways.components import product
    from ..spaces.floor import Floor, Layout, Pathway, rect
    from ..spaces.racks import Rack, rack_type

    wrong: list[str] = []
    if hall is None:
        size = (records.width_mm, records.depth_mm)
        if min(size) <= 0:
            wrong.append("width_mm and depth_mm: give the floor's size, or a model of the hall.")
        lay = Layout(Floor(records.name, rect(0, 0, *size), ceiling_mm=records.ceiling_mm))
    else:
        lay = replace(hall, racks=list(hall.racks), pathways=list(hall.pathways))
    trays = [w.name for w in lay.pathways if w.kind == "overhead" and w.service != "power"]
    for what, there, rows in (
        ("racks", [rack_name(lay, p) for p in lay.racks], records.racks),
        ("trays", trays, records.trays),
    ):
        names = [*there, *(r.name for r in rows)]
        wrong += _twice(what, names)
        if not names:
            wrong.append(f"{what}: there are none, here or in a model of the hall.")
    for i, r in enumerate(records.racks):
        try:
            rack = Rack(rack_type(r.type), name=r.name)
        except (ICTDesignError, KeyError) as e:
            wrong.append(f"racks[{i}].type: {_said(e)}")
            continue
        lay.place(rack, r.x_mm, r.y_mm, facing=r.facing).facility_id = r.name
    for i, t in enumerate(records.trays):
        width = t.width_mm
        if t.product:
            try:
                width = width or product(t.product).width_mm
            except (ICTDesignError, KeyError) as e:
                wrong.append(f"trays[{i}].product: {_said(e)}")
                continue
        if not width:
            wrong.append(f"trays[{i}]: give {t.name} a product or a width_mm.")
        elif len(t.points_mm) < 2:
            wrong.append(f"trays[{i}].points_mm: {t.name} needs two points or more.")
        else:
            lay.pathways.append(Pathway(t.name, t.points_mm, width, t.elevation_mm,
                                        "underfloor" if t.underfloor else "overhead",
                                        depth_mm=t.depth_mm, product=t.product, carrier=t.carrier,
                                        bend_radius_mm=t.bend_radius_mm,
                                        upper=t.tray_tiers_mm))  # fmt: skip
    _stop(wrong)
    return lay


def run(records: TrayRecords, hall: Layout | None = None) -> TrayCase:
    """Study the records: place every cable on its route and find what is wrong.

    Parameters
    ----------
    records
        The records.
    hall
        A layout that has the racks and trays already, as for ``layout_of``.

    Returns
    -------
    TrayCase
        The study with its problems, in words. A cable between two units of one rack is left
        out, since it uses no tray, and ``notes`` counts them.

    Raises
    ------
    RoutingError
        The records do not hold together: a name nothing has, a cable whose racks no tray
        joins, or several routes to choose from. The message lists every such mistake by its
        path in the file (``cables[3].assembly``).
    """
    lay = layout_of(records, hall)
    known = _Known(records, lay)
    cables, inside = known.cables()
    assemblies = known.assemblies()
    routes, named = _routes(records, cables, known.wrong)
    pods = known.pods()
    _stop(known.wrong)
    if not cables:
        raise RoutingError("cables: none runs between two racks, so there is nothing to study.")
    loads = [Load(c.assembly, r, c.quantity, c.tray_tier, c.phase)
             for (_, c, _, _), r in zip(cables, named, strict=True)]  # fmt: skip
    study = tray_study(lay, assemblies, routes, loads, tiers=_tiers(records, loads),
                       slack_mm=records.slack_mm, standard=records.standard,
                       fill_limit_pct=records.fill_limit_pct)  # fmt: skip
    piles = coil_piles(study, [
        CoilSpot(c.assembly, c.route, c.at_m, c.quantity, c.length_m, c.tray_tier, c.phase,
                 outside_mm=c.outside_mm, under=c.under) for c in records.coils
    ])  # fmt: skip
    reaches = tuple(
        Reach(c.id or f"cables[{i}]", c.assembly, r, c.quantity,
              round(study.routes[r].length_mm / 1000, 2), known.drops_m(c),
              study.assemblies[c.assembly].length_m, c.status)
        for (i, c, _, _), r in zip(cables, named, strict=True)
    )  # fmt: skip
    starts = records.starts or (_busiest(cables),)
    made = len(routes) - len(records.routes)
    return TrayCase(records, study, starts, piles, reaches,
                    tuple(_problems(study, piles, reaches, known)),
                    (*records.notes, *_notes(records, cables, inside, made, starts)),
                    pods)  # fmt: skip


def _said(e: Exception) -> str:
    return str(e.args[0]) if e.args else str(e)


def _stop(wrong: list[str], most: int = 20) -> None:
    if wrong:
        more = [f"and {len(wrong) - most:,} more"] if len(wrong) > most else []
        raise RoutingError("\n".join([*wrong[:most], *more]))


def _twice(what: str, names: list[str]) -> list[str]:
    return [f"{what}: two are named {n}." for n, k in Counter(names).items() if k > 1]


def _near(name: str, names) -> str:
    """The end of a message about a name nothing has: the closest there is, or them all."""
    from difflib import get_close_matches

    names = list(names)
    if close := get_close_matches(name, names, 1):
        return f"did you mean {close[0]}?"
    return f"there are {', '.join(names[:8])}{' and others' if len(names) > 8 else ''}."


class _Known:
    """The names in the records, looked up with every mistake collected in ``wrong``."""

    def __init__(self, records: TrayRecords, layout: Layout):
        self.records = records
        self.racks = {rack_name(layout, p): p.rack.rack_type for p in layout.racks}
        self.devices = {d.name: d for d in records.devices}
        self.names = {a.name for a in records.assemblies}
        self.wrong = _twice("devices", [d.name for d in records.devices])
        self.wrong += _twice("assemblies", [a.name for a in records.assemblies])
        self.wrong += _twice("routes", [r.name for r in records.routes])
        self.wrong += _twice("pods", [q.name for q in records.pods])
        self.wrong += _twice("cables", [c.id for c in records.cables if c.id])
        for i, d in enumerate(records.devices):
            self.look(f"devices[{i}].rack", d.rack, self.racks)
        for i, r in enumerate(records.routes):
            self.look(f"routes[{i}].a", r.a, self.racks)
            self.look(f"routes[{i}].b", r.b, self.racks)
        for i, s in enumerate(records.starts):
            self.look(f"starts[{i}]", s, self.racks)
        ways = [r.name for r in records.routes]
        for i, c in enumerate(records.coils):
            self.look(f"coils[{i}].assembly", c.assembly, self.names)
            self.look(f"coils[{i}].route", c.route, ways)

    def look(self, path: str, name: str, names) -> bool:
        if name in names:
            return True
        self.wrong.append(f"{path}: there is no {name}; {_near(name, sorted(names))}" if names
                          else f"{path}: there is no {name}.")  # fmt: skip
        return False

    def _end(self, path: str, e: StudyEnd) -> str:
        """The rack an end is in, or nothing."""
        if e.device:
            if not self.look(f"{path}.device", e.device, self.devices):
                return ""
            rack = self.devices[e.device].rack
            if e.rack and e.rack != rack:
                self.wrong.append(f"{path}: {e.device} is in {rack}, not {e.rack}.")
            return rack if rack in self.racks else ""
        if not e.rack:
            self.wrong.append(f"{path}: give the device or the rack this end is in.")
            return ""
        return e.rack if self.look(f"{path}.rack", e.rack, self.racks) else ""

    def cables(self) -> tuple[list[tuple[int, StudyCable, str, str]], int]:
        """The cables in or to go in that leave their rack, as (index, cable, rack a, rack b), and
        how many stay inside one."""
        out, inside = [], 0
        for i, c in enumerate(self.records.cables):
            a, b = self._end(f"cables[{i}].a", c.a), self._end(f"cables[{i}].b", c.b)
            self.look(f"cables[{i}].assembly", c.assembly, self.names)
            if c.quantity < 1:
                self.wrong.append(f"cables[{i}].quantity: 1 or more, not {c.quantity}.")
            if c.quantity > 1 and (c.a.ports or c.b.ports):
                self.wrong.append(f"cables[{i}]: a row with ports is one cable, not {c.quantity}.")
            if c.status == "removed":
                continue
            if a and a == b:
                inside += c.quantity
            elif a and b:
                out.append((i, c, a, b))
        return out, inside

    def pods(self) -> dict[str, tuple[str, ...]]:
        """The racks of each pod."""
        out: dict[str, tuple[str, ...]] = {}
        of: dict[str, str] = {}
        for i, q in enumerate(self.records.pods):
            got: dict[str, None] = {}
            for j, asked in enumerate(q.racks):
                hits = [n for n in self.racks if fnmatchcase(n, asked)]
                if not hits:
                    self.look(f"pods[{i}].racks[{j}]", asked, self.racks)
                got.update(dict.fromkeys(hits))
            for n in got:
                if of.setdefault(n, q.name) != q.name:
                    self.wrong.append(f"pods[{i}]: {n} is in {of[n]} already.")
            out[q.name] = tuple(got)
        return out

    def assemblies(self) -> list[TrayAssembly]:
        from ..cabling.build import parse

        out = []
        for i, a in enumerate(self.records.assemblies):
            try:
                out.append(TrayAssembly.of(parse(a.build), a.od_mm, name=a.name,
                                           grip_od_mm=a.grip_od_mm,
                                           min_bend_radius_mm=a.min_bend_radius_mm))  # fmt: skip
            except ICTDesignError as e:
                self.wrong.append(f"assemblies[{i}]: {_said(e)}")
        return out

    def drop_mm(self, e: StudyEnd) -> float | None:
        """From the top of its rack down to the middle of the device an end plugs into, or None
        where only the rack is known."""
        from ..spaces.rack_views import frame

        if not e.device:
            return None
        d = self.devices[e.device]
        rt = self.racks[d.rack]
        f = frame(rt)
        return f.height_mm - f.base_mm - (d.u - 1 + d.u_height / 2) * rt.unit_mm

    def drops_m(self, c: StudyCable) -> float:
        return round(sum(self.drop_mm(e) or 0.0 for e in (c.a, c.b)) / 1000, 2)

    def taken(self) -> list[str]:
        """Ports with more than one cable, and devices that do not fit their rack."""
        out = []
        for d in self.records.devices:
            units = self.racks[d.rack].u_height
            if d.u < 1 or d.u + d.u_height - 1 > units:
                out.append(f"{d.name} at U{d.u} does not fit {d.rack}, which has {units}U.")
        on: dict[tuple[str, str], list[str]] = {}
        for i, c in enumerate(self.records.cables):
            if c.status in ("decommissioning", "removed"):  # unplugged, so its ports are free
                continue
            for e in (c.a, c.b):
                for p in e.ports if e.device else ():
                    on.setdefault((e.device, p), []).append(c.id or f"cables[{i}]")
        out += [f"{d} port {p} is used {len(who)} times: {', '.join(who)}."
                for (d, p), who in on.items() if len(who) > 1]  # fmt: skip
        return out


def _busiest(cables) -> str:
    """The rack most cables start or end in; the first in the file of those that tie."""
    n: Counter[str] = Counter()
    for _, c, a, b in cables:
        n[a] += c.quantity
        n[b] += c.quantity
    return n.most_common(1)[0][0]


def _routes(records: TrayRecords, cables, wrong: list[str]):
    """Every route, those given and a shortest way for each pair of racks with none, and the
    name of each cable's."""
    given = {r.name: r for r in records.routes}
    joins: dict[frozenset[str], list[str]] = {}
    for r in records.routes:
        joins.setdefault(frozenset((r.a, r.b)), []).append(r.name)
    made: dict[str, TrayRoute] = {}
    named = []
    for i, c, a, b in cables:
        pair = frozenset((a, b))
        ways = joins.get(pair, [])
        name = c.route
        if name and name not in given:
            wrong.append(f"cables[{i}].route: there is no route {name}; "
                         + (_near(name, given) if given else "the file has none."))  # fmt: skip
        elif name and name not in ways:
            r = given[name]
            wrong.append(f"cables[{i}].route: {name} joins {r.a} and {r.b}, not {a} and {b}.")
        elif not name and len(ways) > 1:
            wrong.append(f"cables[{i}]: {', '.join(ways)} all join {a} and {b}: name its route.")
        elif not name and ways:
            name = ways[0]
        elif not name:
            name = f"{a} to {b}"
            made[name] = TrayRoute(name, a, b)
            joins[pair] = [name]
        named.append(name)
    return [TrayRoute(r.name, r.a, r.b, r.via) for r in records.routes] + list(made.values()), named


def _tiers(records: TrayRecords, loads: list[Load]) -> dict[str, int]:
    """How many tray tiers each route has: those given, or as many as its cables use."""
    out: dict[str, int] = {}
    for x in loads:
        out[x.route] = max(out.get(x.route, 1), x.tier)
    for c in records.coils:
        out[c.route] = max(out.get(c.route, 1), c.tray_tier)
    return out | {r.name: r.tray_tiers for r in records.routes if r.tray_tiers is not None}


def _problems(study: TrayStudy, piles, reaches, known: _Known) -> list[str]:
    """The cables too short from port to port, then the study's own problems, the coils' and
    the ports'. A route too long for its assembly is said once for each cable, not twice."""
    short = [r for r in reaches if r.short]
    out = []
    for r in short:
        way = study.routes[r.route]
        a, b = (k.removeprefix("rack:") for k in (way.a, way.b))
        many = f"{r.quantity} of " if r.quantity > 1 else ""
        out.append(f"{r.cable} ({many}{r.assembly}, {r.length_m:g} m) is too short: {a} to {b} "
                   f"needs {r.needs_m:.2f} m from port to port.")  # fmt: skip
    out += [p for p in study.problems() if "too short for route" not in p]
    out += [p.message for p in check_narrowed(study)]
    out += [f"Coils in {p.pathway}, tray tier {p.tier}. {x}" for p in piles for x in p.problems]
    return out + known.taken()


def _notes(records: TrayRecords, cables, inside: int, made: int, starts) -> list[str]:
    def count(n: int, one: str) -> str:
        return f"{n:,} {one}{'' if n == 1 else 's'}"

    out = []
    if inside:
        out.append(f"{count(inside, 'cable')} inside one rack left out: no tray is used.")
    if made:
        out.append(f"{count(made, 'route')} not given: the shortest way through the trays was "
                   "taken.")  # fmt: skip
    bare = sum(c.quantity for _, c, _, _ in cables if not (c.a.device and c.b.device))
    if bare:
        out.append(f"{count(bare, 'cable')} with a rack but no device at an end: the length from "
                   "the top of that rack down to the port is not counted.")  # fmt: skip
    if not records.starts:
        out.append(f"No start rack given: {starts[0]}, where the most cables end, was taken.")
    if not records.slack_mm:
        out.append("No slack is allowed at the ends (slack_mm is 0).")
    return out

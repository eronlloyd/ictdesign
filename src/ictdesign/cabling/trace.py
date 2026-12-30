"""TRACE records: rack connections in a file that people and programs can both read.

A ``Trace`` is the record a `TRACE <https://www.ictdesign.dev/standards/trace/>`_ drawing
set is made from: its planes, its device types, its racks with the devices in them, and every
connection between their ports. It is written as JSON (``dumps()``, ``save()``), one
canonical form that people review in diffs and programs read, and ``schema()`` gives the JSON
Schema it follows.

From the record come the library's other models and the TRACE views that are text:

* ``rack_list()`` and ``plant()``: the ``spaces.racks.Rack`` list and the
  ``cabling.connections.Plant`` for the elevations, cross-connect drawings and traces;
* ``identifier()``: each port's TIA-606 identifier (``identifiers``), or for equipment its
  name and port (rule ID-5);
* ``schedule()`` and ``schedule_csv()``: the patching schedule (rule S-4);
* ``path()``: one channel's hops, with the connection count so far (rules V-4 and P-5), and
  ``path_drawing()`` the path trace sheet of it, not to scale;
* ``problems()``: what the record breaks, each problem naming its TRACE rule;
* ``power_plan()``: the power plane (Annex C) as a ``power.netbox.PowerPlan``: the feeds, and
  the power cables from a feed to a PDU's inlet and from its outlets to each device's power
  supplies, which ``problems()`` checks too (rules PW-1 to PW-5).

A port is written as its device, side and port, as ``Termination`` prints it:
``"PP-A front 1"``, ``"PP-A rear MPO 1"``. On the power plane an end is a feed, a power port
or a power outlet: ``"feed PP-1A-12"``, ``"SRV-1 power PSU1"``, ``"PDU-A outlet 3"``.

>>> doc = loads('''{
...   "trace": "0.1", "title": "Row A", "admin_class": 1,
...   "planes": [{"name": "storage"}],
...   "racks": [
...     {"id": "AD02", "rack_type": "generic-cabinet-42u-600x1070",
...      "devices": [{"name": "PP-A", "device_type": "fiber-enclosure-1u", "position": 42}]},
...     {"id": "AD03", "rack_type": "generic-cabinet-42u-600x1070",
...      "devices": [{"name": "PP-B", "device_type": "fiber-enclosure-1u", "position": 42}]}
...   ],
...   "connections": [
...     {"a": ["PP-A rear MPO 1"], "b": ["PP-B rear MPO 1"],
...      "assembly": "mpo12-trunk-om4-15m", "plane": "storage"}
...   ]
... }''')
>>> doc.problems()
[]
>>> doc.schedule()[0]["id"]
'AD02-42:MPO1 / AD03-42:MPO1'
>>> [str(h) for h in doc.path("PP-A front 1")]
['AD02-42:01', 'AD02-42:MPO1.1', 'AD03-42:MPO1.12 (1C)', 'AD03-42:12']
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

from .. import identifiers as ids
from .._compat import alias, keywords
from .._reading import json_data
from ..draw import INK, MUTED, Drawing, Line, Meta, Rect, Text, standard_layers
from ..errors import ICTDesignError, UnknownNameError
from ..optical.components import TIA_568_3_MAX_CONNECTION_DB, TIA_568_3_MAX_SPLICE_DB
from ..optical.media import cabling_attenuation_db_per_km
from ..power.circuits import Feed
from ..power.netbox import PowerConnection, PowerPlan
from ..power.netbox import end as power_end
from ..precision import fmt
from ..problems import Problem as BaseProblem
from ..spaces.racks import (
    FACES,
    Device,
    DeviceType,
    Face,
    PortTemplate,
    PowerOutletTemplate,
    PowerPortTemplate,
    Rack,
    check,
    device_types,
    rack_types,
    roles,
)
from .assemblies import NETBOX_CABLE_TYPES, Assembly
from .build import BuildError, resolve
from .connections import CABLE_STATUSES, Cable, CableStatus, Plant, Side, Termination

VERSION = "0.1"
GUTTER_RULES = ("destination", "plane")
METHODS = ("A", "B", "C", "U1", "U2")
MEDIA = {"smf": "single-mode", "mmf": "multimode", "cat": "copper", "dac": "twinax",
         "aoc": "active optical"}  # fmt: skip
SCHEDULE_COLUMNS = ("id", "kind", "a", "b", "assembly", "media", "plane", "polarity",
                    "length_m", "status")  # fmt: skip
# Okabe and Ito's color-blind-safe palette, without its yellow, which doesn't show on paper.
PLANE_COLORS = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9")
_PORT = re.compile(r"^(.+?) (front|rear) (.+)$")
_POWER = re.compile(r"^(?:feed .+|.+? (?:power|outlet) .+)$")
POWER_PLANE = "power"


@dataclass(frozen=True, slots=True)
class Plane:
    """A network plane connections belong to (rule R-4), with the color it is drawn in."""

    name: str
    color: str = ""  # hex, such as "#0072B2"; empty: assigned when drawn
    description: str = ""


@dataclass(frozen=True, slots=True)
class TraceFeed:
    """A power feed on the power plane (Annex C): its panel, voltage, rating and the rest of
    NetBox's power feed fields, as ``power.circuits.Feed`` has them."""

    name: str
    power_panel: str
    voltage_v: float
    amperage_a: float
    phase: str = "single-phase"
    supply: str = "ac"
    max_utilization_pct: float = 80
    kind: str = "primary"

    def feed(self) -> Feed:
        return Feed(self.name, self.voltage_v, self.amperage_a, self.phase, self.supply,
                    self.max_utilization_pct, self.power_panel, self.kind)  # fmt: skip


def is_power(c: Connection) -> bool:
    """Whether a connection is a power cable: every end a feed, power port or outlet."""
    ends = (*c.a, *c.b)
    return bool(ends) and all(_POWER.match(t) and not _PORT.match(t) for t in ends)


@dataclass(frozen=True, slots=True)
class Placement:
    """A device in a rack: its name, its type's slug (the library's or the record's own), its
    position (the lowest unit, None for unracked) and face."""

    name: str
    device_type: str
    position: float | None = None
    face: Face = "front"


def _assembly(ref: str) -> Assembly | None:
    """The assembly a connection names, or None when it names none or one that is unknown
    (``problems`` reports those)."""
    try:
        return resolve(ref) if ref else None
    except BuildError:
        return None


@dataclass(frozen=True, slots=True)
class RackEntry:
    """A rack by its TIA-606 identifier (``1DC.AD02`` or ``AD02``) and its rack type's slug."""

    id: str
    rack_type: str
    devices: tuple[Placement, ...] = ()


@dataclass(frozen=True, slots=True)
class Connection:
    """A cord, cable or trunk: the ports on each end, and what it is. ``assembly`` names it as
    a generic assembly's slug, a part number or a line (``build.resolve``), the same string
    NetBox keeps in the cable's ``ictdesign_assembly`` custom field. ``polarity`` is a
    TIA-568.3 method (A, B, C, U1, U2) for an array channel; ``length_m`` overrides the
    assembly's length."""

    a: tuple[str, ...]
    b: tuple[str, ...]
    assembly: str = ""
    type: str = ""  # a NetBox cable type, for a connection without an assembly
    plane: str = ""
    polarity: str = ""
    status: CableStatus = "connected"
    length_m: float | None = None
    label: str = ""


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something the record breaks: the TRACE rule (its ``kind``, such as ``"R-2"``) and what
    is wrong. ``rule`` is the deprecated name of ``kind``."""

    rule = alias("Problem", "rule", "kind")

    def __str__(self) -> str:
        return f"{self.kind}: {self.message}"


@dataclass(frozen=True, slots=True)
class Hop:
    """One point of a path trace: the port's identifier, the position on it when it has
    several, the connection count (mated pairs) and splices so far, and the channel's loss so
    far in dB (None on copper), from the ANSI/TIA-568.3 maxima: cabled fiber attenuation,
    0.75 dB a mated pair and 0.3 dB a splice."""

    identifier: str
    position: int
    positions: int
    connection: int | None  # the index of the connection that reached it
    mated: int
    splices: int = 0
    loss_db: float | None = None

    def __str__(self) -> str:
        where = f"{self.identifier}.{self.position}" if self.positions > 1 else self.identifier
        if self.connection is None or not self.mated:
            return where
        return f"{where} ({self.mated}C {self.splices}S)" if self.splices else (
            f"{where} ({self.mated}C)")  # fmt: skip


@dataclass
class Trace:
    """A TRACE record."""

    title: str = ""
    admin_class: int = 1
    gutters: str = "destination"
    planes: list[Plane] = field(default_factory=list)
    device_types: dict[str, DeviceType] = field(default_factory=dict)
    racks: list[RackEntry] = field(default_factory=list)
    connections: list[Connection] = field(default_factory=list)
    feeds: list[TraceFeed] = field(default_factory=list)
    version: str = VERSION

    # --- building -----------------------------------------------------------------------------

    def device_type(self, slug: str) -> DeviceType:
        """A device type by slug: the record's own, else the library's."""
        if slug in self.device_types:
            return self.device_types[slug]
        library = device_types()
        if slug not in library:
            raise UnknownNameError(f"No device type “{slug}” in the record or the library.")
        return library[slug]

    def rack_list(self) -> list[Rack]:
        """The racks as ``spaces.racks.Rack``, named by their identifiers."""
        types = rack_types()
        return [Rack(types[r.rack_type],
                     [Device(self.device_type(p.device_type), p.position, p.face, p.name)
                      for p in r.devices], name=r.id)
                for r in self.racks]  # fmt: skip

    def plant(self) -> Plant:
        """The devices and connections as a ``Plant``, for checks, traces and drawings."""
        devices = {p.name: self.device_type(p.device_type) for r in self.racks for p in r.devices}
        cables = []
        for c in self._data():
            asm = resolve(c.assembly) if c.assembly else None
            length: dict[str, Any] = (
                {"length": c.length_m, "length_unit": "m"} if c.length_m else {}
            )
            cables.append(Cable(tuple(port(t) for t in c.a), tuple(port(t) for t in c.b), asm,
                                type=c.type, status=c.status, label=c.label, **length))  # fmt: skip
        return Plant(devices, cables)

    def _data(self) -> list[Connection]:
        """The connections that carry data: all but the power plane's."""
        return [c for c in self.connections if not is_power(c)]

    def _data_index(self) -> list[int]:
        """Each data connection's index among all the connections, in ``plant()`` order."""
        return [i for i, c in enumerate(self.connections) if not is_power(c)]

    def power_plan(self) -> PowerPlan:
        """The power plane as a ``power.netbox.PowerPlan``: the record's feeds and their
        panels, its devices, and its power connections."""
        feeds = [f.feed() for f in self.feeds]
        panels = sorted({f.power_panel for f in self.feeds})
        from ..power.netbox import PowerPanel

        devices = {}
        for _, p in self._where().values():
            try:
                devices[p.name] = self.device_type(p.device_type)
            except KeyError:
                continue
        conns = [PowerConnection(c.a[0], c.b[0], c.label, c.type or "power", c.length_m,
                                 c.status) for c in self.connections if is_power(c)]  # fmt: skip
        racks = {p.name: r.id for r, p in self._where().values()}
        return PowerPlan([PowerPanel(n) for n in panels], feeds, devices, conns, racks)

    # --- identifiers --------------------------------------------------------------------------

    def _where(self) -> dict[str, tuple[RackEntry, Placement]]:
        return {p.name: (r, p) for r in self.racks for p in r.devices}

    def identifier(self, t: Termination | str) -> str:
        if isinstance(t, str) and _POWER.match(t) and not _PORT.match(t):
            return t  # a power end is its own identifier
        """A port's identifier: TIA-606 ``fs.xy-r:p`` for a port on a racked panel, else the
        device's name and the port's (rule ID-5). Port names are written without spaces, in
        capitals (``MPO 1`` is ``MPO1``), as TIA-606 identifiers allow."""
        t = port(t) if isinstance(t, str) else t
        found = self._where().get(t.device)
        if found:
            entry, placed = found
            dt = self.device_type(placed.device_type)
            if _is_panel(dt) and placed.position is not None:
                try:
                    rack = ids.Rack.parse(entry.id)
                except ids.IdentifierError:  # a rack not named by TIA-606 (ID-3 reports it)
                    return f"{t.device} {t.port}"
                rt = rack_types()[entry.rack_type]
                panel = ids.panel_of(rack, Device(dt, placed.position, placed.face), rt)
                return str(ids.Port(panel, _code(t.port)))
        return f"{t.device} {t.port}"

    def label(self, i: int) -> str:
        """Connection ``i``'s identifier: near ``/`` far for a cable, near ``\\`` far for a
        cord, from the first port on each end."""
        c = self.connections[i]
        if is_power(c):
            return f"{c.a[0]} / {c.b[0]}"
        sep = ids.CORD_SEPARATOR if self.kind(i) == "cord" else ids.CABLE_SEPARATOR
        return f"{_short(self.identifier(c.a[0]))}{sep}{_short(self.identifier(c.b[0]))}"

    def kind(self, i: int) -> str:
        """``cable`` when every end is on a panel's rear, ``power`` on the power plane, else
        ``cord``."""
        c = self.connections[i]
        if is_power(c):
            return "power"
        rear = all(port(t).side == "rear" for t in (*c.a, *c.b))
        return "cable" if rear else "cord"

    # --- checks -------------------------------------------------------------------------------

    def problems(self) -> list[Problem]:
        """Everything the record breaks, by TRACE rule, in order."""
        out: list[Problem] = []
        if self.version != VERSION:
            out.append(Problem("R-7", f"TRACE {self.version} is not {VERSION}."))
        if self.admin_class not in ids.ADMINISTRATION_CLASSES:
            out.append(Problem("ID-2", f"Administration class {self.admin_class} is not 1 to 4."))
        if self.gutters not in GUTTER_RULES:
            out.append(Problem("C-5", f"Gutters are “destination” or “plane”, not "
                                      f"“{self.gutters}”."))  # fmt: skip
        out += self._rack_problems()
        out += self._connection_problems()
        if out:
            return out
        out += self._power_problems()
        plant = self.plant()
        for p in plant.problems():
            rule = "P-4" if p.kind in ("connector", "positions", "count") else "R-2"
            out.append(Problem(rule, p.message))
        return out or self._duplex_problems(plant)

    def _power_problems(self) -> list[Problem]:
        """Annex C: the power plane's connections, feeds and redundancy (PW-2 to PW-5)."""
        if not any(is_power(c) for c in self.connections) and not self.feeds:
            return []
        out = []
        for p in self.power_plan().problems():
            rule = ("PW-4" if " W allocated" in p else "PW-5" if "all take power" in p
                    else "PW-2")  # fmt: skip
            out.append(Problem(rule, p))
        return out

    def _duplex_problems(self, plant: Plant) -> list[Problem]:
        """Rule P-2: a duplex pair leaving equipment must land crossed on equipment."""
        out, seen = [], set()
        for c in self._data():
            for end in (c.a, c.b):
                pair = _duplex_pair(plant, end)
                if pair is None or _is_panel(plant.devices[pair[0][0].device]):
                    continue
                (tx, tp), (rx, rp) = pair
                a, b, crossed = plant.duplex(tx, rx, tx_position=tp, rx_position=rp)
                if _is_panel(plant.devices[a.port.device]) or a.port.device == tx.device:
                    continue  # the channel ends on a panel: not yet a whole channel
                channel = frozenset(((tx, tp), (rx, rp), (a.port, a.position),
                                     (b.port, b.position)))  # fmt: skip
                if not crossed and channel not in seen:
                    seen.add(channel)
                    lanes = [self._lane(plant, *x) for x in ((tx, tp), (rx, rp),
                                                             (a.port, a.position),
                                                             (b.port, b.position))]  # fmt: skip
                    out.append(Problem("P-2", f"{lanes[0]} and {lanes[1]} land on "
                                       f"{lanes[2]} and {lanes[3]}: transmit does not meet "
                                       "receive."))  # fmt: skip
        return out

    def _lane(self, plant: Plant, t: Termination, position: int) -> str:
        """A port's identifier, with the position when the port has two or more (rule E-7)."""
        tpl = plant.template(t)
        multi = tpl is not None and tpl.positions > 1
        return f"{self.identifier(t)}.{position}" if multi else self.identifier(t)

    def _rack_problems(self) -> list[Problem]:
        out, seen = [], set()
        types = rack_types()
        for r in self.racks:
            try:
                rack = ids.Rack.parse(r.id)
            except ValueError as exc:
                out.append(Problem("ID-3", str(exc)))
                continue
            if rack.space and self.admin_class in ids.ADMINISTRATION_CLASSES:
                out += [Problem("ID-2", m) for m in ids.check_class(self.admin_class, rack.space)]
            if r.rack_type not in types:
                out.append(Problem("R-3", f"Rack {r.id}: no rack type “{r.rack_type}”."))
            for p in r.devices:
                if p.name in seen:
                    out.append(Problem("ID-5", f"Two devices are named “{p.name}”."))
                seen.add(p.name)
                try:
                    self.device_type(p.device_type)
                except KeyError as exc:
                    out.append(Problem("R-3", f"{p.name}: {exc.args[0]}"))
                if p.face not in FACES:
                    out.append(Problem("R-3", f"{p.name}: face is front or rear."))
        if out:
            return out
        for built in self.rack_list():
            out += [Problem("R-3", f"Rack {built.name}: {p.message}") for p in check(built).problems
                    if p.kind in ("range", "overlap", "depth")]  # fmt: skip
        return out

    def _connection_problems(self) -> list[Problem]:
        out = []
        planes = {p.name for p in self.planes}
        for i, c in enumerate(self.connections):
            who = f"Connection {i + 1}"
            if is_power(c) or c.plane == POWER_PLANE:
                out += self._power_connection_problems(who, c, planes)
                continue
            for t in (*c.a, *c.b):
                if not _PORT.match(t):
                    out.append(Problem("R-2", f"{who}: “{t}” is not “device front|rear port”."))
            if not c.a or not c.b:
                out.append(Problem("R-2", f"{who} needs a port on each end."))
            if c.assembly:
                try:
                    resolve(c.assembly)
                except BuildError as exc:
                    out.append(Problem("R-2", f"{who}: {exc.message} {exc.hint}".strip()))
            if c.type and c.type not in NETBOX_CABLE_TYPES:
                out.append(Problem("R-2", f"{who}: “{c.type}” is not a NetBox cable type."))
            if c.plane and c.plane not in planes:
                out.append(Problem("R-4", f"{who}: plane “{c.plane}” is not declared."))
            if c.status not in CABLE_STATUSES:
                out.append(Problem("R-5", f"{who}: status is one of "
                                          f"{', '.join(CABLE_STATUSES)}."))  # fmt: skip
            if c.polarity and c.polarity not in METHODS:
                out.append(Problem("P-1", f"{who}: polarity method is one of "
                                          f"{', '.join(METHODS)}."))  # fmt: skip
            if c.length_m is not None and c.length_m <= 0:
                out.append(Problem("R-6", f"{who}: length must be positive."))
        return out

    def _power_connection_problems(self, who: str, c: Connection,
                                   planes: set[str]) -> list[Problem]:  # fmt: skip
        """Rule PW-1: a power cable has one feed or outlet and one power port, is on the
        power plane, and names no assembly or polarity."""
        out = []
        if not is_power(c):
            out.append(Problem("PW-1", f"{who} is on the power plane but joins "
                                       f"{', '.join((*c.a, *c.b))}: give a feed, an outlet or "
                                       "a power port at each end."))  # fmt: skip
            return out
        if len(c.a) != 1 or len(c.b) != 1:
            out.append(Problem("PW-1", f"{who}: a power cable has one end each side."))
        if c.plane != POWER_PLANE:
            out.append(Problem("PW-1", f"{who}: a power cable is on the “{POWER_PLANE}” plane."))
        elif POWER_PLANE not in planes:
            out.append(Problem("R-4", f"{who}: plane “{POWER_PLANE}” is not declared."))
        if c.assembly or c.polarity:
            out.append(Problem("PW-1", f"{who}: a power cable names no assembly or polarity."))
        if c.type and c.type not in NETBOX_CABLE_TYPES:
            out.append(Problem("R-2", f"{who}: “{c.type}” is not a NetBox cable type."))
        if c.status not in CABLE_STATUSES:
            out.append(Problem("R-5", f"{who}: status is one of {', '.join(CABLE_STATUSES)}."))
        if c.length_m is not None and c.length_m <= 0:
            out.append(Problem("R-6", f"{who}: length must be positive."))
        if not out:
            ends = [power_end(t) for t in (*c.a, *c.b)]
            if sorted(e.kind == "power" for e in ends) != [False, True]:
                why = "a power cable joins a feed or an outlet to a power port."
                out.append(Problem("PW-1", f"{who} joins {c.a[0]} and {c.b[0]}: {why}"))
        return out

    # --- views --------------------------------------------------------------------------------

    def schedule(self) -> list[dict]:
        """The patching schedule (rule S-4): one row per connection, in ``SCHEDULE_COLUMNS``."""
        rows = []
        for i, c in enumerate(self.connections):
            asm: Assembly | None = None if is_power(c) else _assembly(c.assembly)
            kind = c.type or (asm.type if asm else "power" if is_power(c) else "")
            length = c.length_m or (asm.length if asm and asm.length_unit == "m" else None)
            rows.append({
                "id": c.label or self.label(i),
                "kind": self.kind(i),
                "a": ", ".join(self.identifier(t) for t in c.a),
                "b": ", ".join(self.identifier(t) for t in c.b),
                "assembly": c.assembly,
                "media": _media(kind),
                "plane": c.plane,
                "polarity": f"Method {c.polarity}" if c.polarity else (
                    f"Type-{asm.polarity}" if asm else ""),
                "length_m": length,
                "status": c.status,
            })  # fmt: skip
        return rows

    def schedule_csv(self) -> str:
        """The patching schedule as CSV, with a header row."""
        out = io.StringIO()
        w = csv.DictWriter(out, SCHEDULE_COLUMNS, lineterminator="\n")
        w.writeheader()
        for row in self.schedule():
            w.writerow({k: "" if v is None else v for k, v in row.items()})
        return out.getvalue()

    @keywords("wavelength_nm")
    def path(self, start: Termination | str, position: int = 1,
             *, wavelength_nm: float | None = None) -> list[Hop]:  # fmt: skip
        """One channel from a port (rules V-4 and P-5): each hop's identifier and position, the
        connection that reached it, the mated pairs and splices so far, and the loss so far. A
        mated pair is counted where a connection lands on a panel, which passes it on through
        an adapter, and a splice as well where the panel is a splice-to-patch cassette (its
        rear port a ``splice``), whose pigtails are spliced inside. Fiber loss is at
        ``wavelength_nm``: by default 1310 nm on single-mode and 850 nm on multimode, as the
        first fiber connection on the path is."""
        start = port(start) if isinstance(start, str) else start
        plant = self.plant()
        rows = self.schedule()
        index = self._data_index()
        steps = [replace(s, cable=index[s.cable]) if s.cable is not None else s
                 for s in plant.trace(start, position)]  # fmt: skip
        families = [_family(rows[s.cable]["media"]) for s in steps if s.cable is not None]
        family = next((f for f in families if f), "")
        nm = wavelength_nm or {"smf": 1310, "mmf": 850}.get(family, 0)
        mated, splices, loss, hops = 0, 0, 0.0, []
        for s in steps:
            if s.cable is not None:
                dt = plant.devices.get(s.port.device)
                if dt is not None and _is_panel(dt):
                    mated += 1
                    loss += TIA_568_3_MAX_CONNECTION_DB
                    if any(t.type == "splice" for t in dt.rear_ports):
                        splices += 1
                        loss += TIA_568_3_MAX_SPLICE_DB
                f, length = _family(rows[s.cable]["media"]), rows[s.cable]["length_m"]
                if f and length:
                    loss += cabling_attenuation_db_per_km(f, nm) * length / 1000
            hops.append(Hop(self.identifier(s.port), s.position, plant.positions(s.port), s.cable,
                            mated, splices, round(loss, 3) if family else None))  # fmt: skip
        return hops

    def plane_colors(self) -> dict[str, str]:
        """Each plane's color (rule K-1): its own, else the next of ``PLANE_COLORS`` not
        already taken, in the order the planes are declared."""
        out = {p.name: p.color for p in self.planes if p.color}
        free = [c for c in PLANE_COLORS if c.lower() not in {v.lower() for v in out.values()}]
        for p in self.planes:
            if p.name not in out:
                out[p.name] = free.pop(0) if free else INK
        return out

    def path_drawing(self, start: Termination | str, position: int = 1) -> Drawing:
        """The path trace of one channel (rule V-4), not to scale: its hops top to bottom in
        port boxes, grouped by device; each connection between them colored by plane
        (K-1), dashed unless single-mode (K-3), with a badge giving its identifier, assembly,
        media, polarity and length (K-5); and the connection count where it grows (P-5)."""
        hops = self.path(start, position)
        plant = self.plant()
        steps = plant.trace(port(start) if isinstance(start, str) else start, position)
        rows = dict(enumerate(self.schedule()))
        colors = self.plane_colors()
        pitch, box_w, box_h = 16.0, 48.0, 7.0
        items: list = []
        # Devices: a gray outline around each run of hops on one device.
        i = 0
        while i < len(steps):
            j = i
            while j + 1 < len(steps) and steps[j + 1].port.device == steps[i].port.device:
                j += 1
            y0, y1 = i * pitch - box_h / 2 - 3, j * pitch + box_h / 2 + 3
            items.append(Rect(-4, y0, box_w + 8, y1 - y0, fill="#f2f4f7", stroke=MUTED,
                              width=0.25, layer="equipment"))  # fmt: skip
            items.append(Text(-7, (y0 + y1) / 2 + 1.2, steps[i].port.device, 3.2, MUTED,
                              anchor="end", layer="equipment/labels"))  # fmt: skip
            for k in range(i, j):
                items.append(Line(box_w / 2, k * pitch + box_h / 2, box_w / 2,
                                  (k + 1) * pitch - box_h / 2, MUTED, 0.25,
                                  layer="equipment"))  # fmt: skip
            i = j + 1
        for k, hop in enumerate(hops):
            y = k * pitch
            label = f"{hop.identifier}.{hop.position}" if hop.positions > 1 else hop.identifier
            items.append(Rect(0, y - box_h / 2, box_w, box_h, fill="#ffffff", stroke=INK,
                              width=0.35, layer="equipment",
                              meta=Meta.of(id=f"hop-{k}", kind="port",
                                           identifier=hop.identifier)))  # fmt: skip
            items.append(Text(box_w / 2, y + 1.1, label, 3.0, INK, layer="equipment/labels"))
            if hop.connection is None:
                continue
            row, c = rows[hop.connection], self.connections[hop.connection]
            color = colors.get(c.plane, INK)
            y_from = (k - 1) * pitch + box_h / 2
            items.append(Line(box_w / 2, y_from, box_w / 2, y - box_h / 2, color, 0.7,
                              dash=row["media"] != "single-mode", layer="cabling",
                              meta=Meta.of(id=f"connection-{hop.connection}",
                                           kind="cable")))  # fmt: skip
            length = f"{row['length_m']:g} m" if row["length_m"] else ""
            spec = " · ".join(b for b in (row["assembly"] or c.type, row["media"],
                                          row["polarity"], length) if b)  # fmt: skip
            mid = (y_from + y - box_h / 2) / 2
            items.append(Text(box_w + 8, mid, row["id"], 2.8, INK, anchor="start",
                              layer="cabling/labels"))  # fmt: skip
            items.append(Text(box_w + 8, mid + 3.6, spec, 2.5, MUTED, anchor="start",
                              layer="cabling/labels"))  # fmt: skip
            before = hops[k - 1] if k else None
            grew = before is None or (hop.mated, hop.splices) != (before.mated, before.splices)
            if (hop.mated or hop.splices) and grew:
                bits = [
                    f"{n} {what}" + ("s" if n > 1 else "")
                    for n, what in ((hop.mated, "mated pair"), (hop.splices, "splice"))
                    if n
                ]
                if hop.loss_db is not None:
                    bits.append(fmt(hop.loss_db, "loss_db"))
                items.append(Text(box_w + 8, y + 1.1, ", ".join(bits), 2.6, color,
                                  anchor="start", layer="cabling/labels"))  # fmt: skip
        first, last = hops[0], hops[-1]
        title = f"Path trace: {first.identifier} to {last.identifier} (NTS)"
        items.insert(0, Text(-44, -14, title, 4.0, INK, anchor="start", layer="annotation"))
        height = (len(hops) - 1) * pitch
        d = Drawing(view=(-48, -22, 196, height + 34), units="mm", title=title,
                    desc=f"{len(hops)} hops, {last.mated} mated pairs, {last.splices} splices"
                    + (f", {fmt(last.loss_db, 'loss_db')} at most." if last.loss_db is not None
                       else "."),
                    layers=standard_layers())  # fmt: skip
        d.add(*items)
        return d

    # --- files --------------------------------------------------------------------------------

    def to_dict(self) -> dict:
        """The record as plain data, as the JSON form and ``schema()`` lay it out; defaults
        are left out."""
        d: dict = {"trace": self.version}
        if self.title:
            d["title"] = self.title
        d["admin_class"] = self.admin_class
        if self.gutters != "destination":
            d["gutters"] = self.gutters
        if self.planes:
            d["planes"] = [_drop(p, Plane) for p in self.planes]
        if self.device_types:
            d["device_types"] = {k: _device_type_dict(v) for k, v in self.device_types.items()}
        d["racks"] = [{"id": r.id, "rack_type": r.rack_type,
                       "devices": [_drop(p, Placement) for p in r.devices]}
                      for r in self.racks]  # fmt: skip
        d["connections"] = [{**_drop(c, Connection), "a": list(c.a), "b": list(c.b)}
                            for c in self.connections]  # fmt: skip
        if self.feeds:
            d["feeds"] = [_drop(f, TraceFeed) for f in self.feeds]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Trace:
        """A record from plain data, as ``loads`` reads it."""
        if not isinstance(d, dict) or "trace" not in d:
            raise ICTDesignError('A TRACE record starts with its version: trace = "0.1".')
        unknown = set(d) - {"trace", "title", "admin_class", "gutters", "planes", "device_types",
                            "racks", "connections", "feeds"}  # fmt: skip
        if unknown:
            raise ICTDesignError(f"Unknown keys in a TRACE record: {', '.join(sorted(unknown))}.")
        return cls(
            title=d.get("title", ""),
            admin_class=d.get("admin_class", 1),
            gutters=d.get("gutters", "destination"),
            planes=[Plane(**p) for p in d.get("planes", [])],
            device_types={k: _device_type(k, v) for k, v in d.get("device_types", {}).items()},
            racks=[RackEntry(r["id"], r["rack_type"],
                             tuple(Placement(**p) for p in r.get("devices", [])))
                   for r in d.get("racks", [])],
            connections=[Connection(**{**c, "a": tuple(c["a"]), "b": tuple(c["b"])})
                         for c in d.get("connections", [])],
            feeds=[TraceFeed(**f) for f in d.get("feeds", [])],
            version=str(d["trace"]),
        )  # fmt: skip


# --- reading and writing --------------------------------------------------------------------------


def port(text: str) -> Termination:
    """A port written as ``"device front|rear port"``: ``port("PP-A rear MPO 1")``.

    Parameters
    ----------
    text
        The port, ``device front|rear port``.

    Returns
    -------
    Termination
        The port.

    Raises
    ------
    ICTDesignError
        The text is not a port.
    """
    m = _PORT.match(text)
    if not m:
        raise ICTDesignError(f"“{text}” is not a port: write “device front|rear port”.")
    return Termination(m[1], cast(Side, m[2]), m[3])  # the pattern takes front or rear only


def loads(text: str) -> Trace:
    """A record from its JSON text.

    Parameters
    ----------
    text
        The JSON text.

    Returns
    -------
    Trace
        The record.
    """
    return Trace.from_dict(json_data(text, "Not a TRACE record", ICTDesignError))


def dumps(doc: Trace) -> str:
    """The record as JSON: keys in order, two-space indent, a newline at the end.

    Parameters
    ----------
    doc
        The record.

    Returns
    -------
    str
        The JSON text.
    """
    return json.dumps(doc.to_dict(), indent=2, ensure_ascii=False) + "\n"


def load(path: str | Path) -> Trace:
    """A record from a ``.trace.json`` file.

    Parameters
    ----------
    path
        The file.

    Returns
    -------
    Trace
        The record.
    """
    return loads(Path(path).read_text(encoding="utf-8"))


def save(doc: Trace, path: str | Path) -> None:
    """Write the record to a file, as ``dumps`` gives it (name it ``*.trace.json``).

    Parameters
    ----------
    doc
        The record.
    path
        The file.
    """
    Path(path).write_text(dumps(doc), encoding="utf-8")


def schema() -> dict:
    """The JSON Schema (draft 2020-12) of a TRACE 0.1 record in its JSON form."""
    text = {"type": "string"}
    ports = {"type": "array", "items": {"type": "string", "anyOf": [
        {"pattern": _PORT.pattern}, {"pattern": _POWER.pattern}]}, "minItems": 1}  # fmt: skip
    power_port = {
        "type": "object",
        "required": ["type"],
        "additionalProperties": False,
        "properties": {
            "type": text,
            "count": {"type": "integer", "minimum": 1},
            "name": text,
            "maximum_draw": {"type": "number", "minimum": 0},
            "allocated_draw": {"type": "number", "minimum": 0},
        },
    }
    outlet = {"type": "object", "required": ["type"], "additionalProperties": False,
              "properties": {"type": text, "count": {"type": "integer", "minimum": 1},
                             "name": text, "power_port": text,
                             "feed_leg": {"enum": ["A", "B", "C"]}}}  # fmt: skip
    template = {"type": "object", "required": ["type"], "additionalProperties": False,
                "properties": {"type": text, "count": {"type": "integer", "minimum": 1},
                               "name": text, "positions": {"type": "integer", "minimum": 1},
                               "connector": text}}  # fmt: skip
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://ictdesign.dev/standards/trace-0.1.schema.json",
        "title": "TRACE 0.1 record",
        "type": "object",
        "required": ["trace", "racks", "connections"],
        "additionalProperties": False,
        "properties": {
            "trace": {"const": VERSION},
            "title": text,
            "admin_class": {"type": "integer", "minimum": 1, "maximum": 4},
            "gutters": {"enum": list(GUTTER_RULES)},
            "planes": {"type": "array", "items": {
                "type": "object", "required": ["name"], "additionalProperties": False,
                "properties": {"name": text, "color": {"type": "string",
                                                        "pattern": "^#[0-9A-Fa-f]{6}$"},
                               "description": text}}},
            "device_types": {"type": "object", "additionalProperties": {
                "type": "object", "required": ["model"], "additionalProperties": False,
                "properties": {"model": text, "u_height": {"type": "number", "minimum": 0},
                               "is_full_depth": {"type": "boolean"}, "role": text,
                               "manufacturer": text, "part_number": text,
                               "front_ports": {"type": "array", "items": template},
                               "rear_ports": {"type": "array", "items": template},
                               "power_ports": {"type": "array", "items": power_port},
                               "power_outlets": {"type": "array", "items": outlet}}}},
            "racks": {"type": "array", "items": {
                "type": "object", "required": ["id", "rack_type"], "additionalProperties": False,
                "properties": {"id": text, "rack_type": text, "devices": {
                    "type": "array", "items": {
                        "type": "object", "required": ["name", "device_type"],
                        "additionalProperties": False,
                        "properties": {"name": text, "device_type": text,
                                       "position": {"type": "number"},
                                       "face": {"enum": list(FACES)}}}}}}},
            "connections": {"type": "array", "items": {
                "type": "object", "required": ["a", "b"], "additionalProperties": False,
                "properties": {"a": ports, "b": ports, "assembly": text,
                               "type": {"enum": list(NETBOX_CABLE_TYPES)}, "plane": text,
                               "polarity": {"enum": list(METHODS)},
                               "status": {"enum": list(CABLE_STATUSES)},
                               "length_m": {"type": "number", "exclusiveMinimum": 0},
                               "label": text}}},
            "feeds": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["name", "power_panel", "voltage_v", "amperage_a"],
                "properties": {"name": text, "power_panel": text, "voltage_v": {"type": "number"},
                               "amperage_a": {"type": "number", "exclusiveMinimum": 0},
                               "phase": {"enum": ["single-phase", "three-phase"]},
                               "supply": {"enum": ["ac", "dc"]},
                               "max_utilization_pct": {"type": "number", "exclusiveMinimum": 0,
                                                       "maximum": 100},
                               "kind": {"enum": ["primary", "redundant"]}}}},
        },
    }  # fmt: skip


# --- helpers ------------------------------------------------------------------------------------


def _duplex_pair(plant: Plant, end: tuple[str, ...]):
    """The transmit and receive lanes of a duplex end, as ((port, position), (port,
    position)): two single-position ports, or one port with two positions (rule E-7)."""
    if len(end) == 2:
        tx, rx = (port(t) for t in end)
        return (tx, 1), (rx, 1)
    if len(end) == 1:
        t = port(end[0])
        if plant.positions(t) == 2:
            return (t, 1), (t, 2)
    return None


def _is_panel(dt: DeviceType) -> bool:
    return bool(dt.front_ports and dt.rear_ports)


def _code(name: str) -> str:
    """A port name as an identifier: capitals and digits, a bare number padded to two."""
    code = re.sub(r"[^A-Z0-9]", "", name.upper()) or name
    return code.zfill(2) if code.isdigit() else code


def _short(identifier: str) -> str:
    """An identifier without its space, for a label read in that space."""
    return identifier.rpartition(".")[2] if ":" in identifier and "." in identifier else identifier


def _family(media: str) -> str:
    """The ANSI/TIA-568.3 cable family of a schedule row's media, or "" for copper."""
    return {"single-mode": "smf", "multimode": "mmf", "active optical": "mmf"}.get(media, "")


def _media(cable_type: str) -> str:
    return next((m for p, m in MEDIA.items() if cable_type.startswith(p)), "")


def _drop(obj, cls) -> dict:
    """A dataclass's fields that differ from their defaults."""
    defaults = cls.__dataclass_fields__
    out = {}
    for name, f in defaults.items():
        v = getattr(obj, name)
        if isinstance(f.default, (str, int, float, type(None))) and v == f.default:
            continue
        out[name] = list(v) if isinstance(v, tuple) else v
    return out


def _templates(rows) -> tuple[PortTemplate, ...]:
    return tuple(PortTemplate(**r) for r in rows)


def _device_type(slug: str, d: dict) -> DeviceType:
    d = dict(d)
    role = d.pop("role", None)
    return DeviceType(slug=slug, role=roles()[role] if role else None,
                      front_ports=_templates(d.pop("front_ports", [])),
                      rear_ports=_templates(d.pop("rear_ports", [])),
                      power_ports=tuple(PowerPortTemplate(**r) for r in d.pop("power_ports", [])),
                      power_outlets=tuple(PowerOutletTemplate(**r)
                                          for r in d.pop("power_outlets", [])), **d)  # fmt: skip


def _device_type_dict(dt: DeviceType) -> dict:
    d: dict = {"model": dt.model}
    if dt.u_height != 1.0:
        d["u_height"] = dt.u_height
    if not dt.is_full_depth:
        d["is_full_depth"] = False
    if dt.role:
        d["role"] = dt.role.slug
    if dt.manufacturer != "Generic":
        d["manufacturer"] = dt.manufacturer
    if dt.part_number:
        d["part_number"] = dt.part_number
    for side in ("front_ports", "rear_ports"):
        if getattr(dt, side):
            d[side] = [_drop(t, PortTemplate) for t in getattr(dt, side)]
    if dt.power_ports:
        d["power_ports"] = [_drop(t, PowerPortTemplate) for t in dt.power_ports]
    if dt.power_outlets:
        d["power_outlets"] = [_drop(t, PowerOutletTemplate) for t in dt.power_outlets]
    return d


__all__ = [
    "GUTTER_RULES", "MEDIA", "METHODS", "PLANE_COLORS", "SCHEDULE_COLUMNS", "VERSION",
    "Connection", "Hop", "Placement", "Plane", "Problem", "RackEntry", "Trace", "dumps", "load",
    "loads", "port", "save", "schema", "POWER_PLANE", "TraceFeed", "is_power",
]  # fmt: skip

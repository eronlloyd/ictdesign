"""Racks and cabinets: what is mounted where, whether it fits, and the elevation drawing.

The model follows NetBox DCIM, so a design moves into NetBox and back without translation:
``RackType`` is a NetBox rack type, ``DeviceType`` a device type, ``Role`` a device role, and
``Device`` a device placed at a ``position`` (its lowest unit, counted on the rails from the
rack's ``starting_unit``) on a ``face``. Units are whole or half (``u_height`` 0.5, 1, 1.5 …).

``check`` finds what does not fit: positions off the rails, overlaps on a face (a full-depth
device takes both faces), weight over the rack's rating, power over a budget, and airflow that
runs against the rest of the rack. ``elevation`` draws the front and rear with the library's
drawing engine (``ictdesign.draw``), so it can be written out as SVG, PDF or DXF.

Generic racks and equipment come from ``data/racks.toml`` (``rack_types()``, ``device_types()``,
``roles()``); custom ones are made directly.

>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), [
...     Device(device_type("patch-panel-24-1u"), 42, name="PP-A"),
...     Device(device_type("server-2u"), 20),
... ])
>>> report = rack_report(rack)
>>> report.passes, report.u_used
(True, 3.0)
"""

from __future__ import annotations

import contextlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import cache, lru_cache
from typing import Any, Literal, get_args

from .._compat import renamed_function
from .._frozen import read_only
from ..data import LENGTH_MM, by_slug, rows, value
from ..draw import (
    INK,
    MUTED,
    RACK_UNIT_MM,
    RACK_WIDTH_MM,
    Component,
    Drawing,
    Group,
    Line,
    Meta,
    Rect,
    Style,
    Text,
    Use,
    fit_size,
    standard_layers,
    translate,
    truncate,
)
from ..errors import ICTDesignError
from ..precision import fmt, snap
from ..problems import Problem as BaseProblem
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict


class RackError(ICTDesignError):
    """A rack, device type or placement the library can't use."""


# The closed sets of values a field takes, as types (for type checkers, editors, agents and the
# JSON Schemas) and as tuples of their values (for checks at run time).
FormFactor = Literal["2-post-frame", "4-post-frame", "4-post-cabinet", "wall-frame",
                     "wall-cabinet"]  # fmt: skip
RailWidthIn = Literal[10, 19, 21, 23]
# One unit of rack height: an EIA/ECA-310 rack unit, or an Open Rack OpenU. An Open Rack V3 frame
# may carry either (OCP Open Rack V3 Base Specification, Revision 1.0, 6.1.2 and 6.1.3).
OPEN_U_MM = 48.0
UNIT_PITCHES_MM = (RACK_UNIT_MM, OPEN_U_MM)
Face = Literal["front", "rear"]
Airflow = Literal[
    "front-to-rear", "rear-to-front", "left-to-right", "right-to-left", "side-to-rear",
    "rear-to-side", "bottom-to-top", "top-to-bottom", "passive", "mixed",
]  # fmt: skip
RackProblemKind = Literal["range", "overlap", "depth", "weight", "power", "airflow"]
FORM_FACTORS: tuple[FormFactor, ...] = get_args(FormFactor)
WIDTHS_IN: tuple[RailWidthIn, ...] = get_args(RailWidthIn)
FACES: tuple[Face, ...] = get_args(Face)
AIRFLOWS: tuple[Airflow, ...] = get_args(Airflow)
WEIGHT_KG = {"kg": 1.0, "lb": 0.45359237}
_OPPOSITE: dict[Airflow | None, Airflow] = {"front-to-rear": "rear-to-front",
                                            "rear-to-front": "front-to-rear"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Role:
    """A device role, as NetBox names one: its slug, name and color."""

    slug: str
    name: str
    color: str = "#898781"


OPENING_FACES = ("roof", "floor")
OPENING_SERVICES = ("telecom", "power", "coolant")


@dataclass(frozen=True, slots=True)
class Opening:
    """An opening in a cabinet's roof or floor where cables and hoses pass: the middle of it from
    the cabinet's left side (``left_mm``, as seen from the front) and from its front
    (``back_mm``), its size across the cabinet and from front to rear, and what it ``takes``:
    telecom, power, coolant."""

    name: str
    left_mm: float
    back_mm: float
    width_mm: float
    depth_mm: float
    takes: tuple[str, ...] = OPENING_SERVICES
    face: str = "roof"

    def __post_init__(self):
        if self.width_mm <= 0 or self.depth_mm <= 0:
            raise RackError(f"Opening {self.name}: give it a size.")
        if self.face not in OPENING_FACES:
            raise RackError(f"Opening {self.name}: it is in the {' or '.join(OPENING_FACES)}.")
        if not self.takes or set(self.takes) - set(OPENING_SERVICES):
            raise RackError(f"Opening {self.name}: it takes {', '.join(OPENING_SERVICES)}.")


@dataclass(frozen=True, slots=True)
class VerticalManager:
    """A vertical cable manager (VCM) as tall as its rack: the middle of it from the rack's left
    side (``left_mm``, as seen from the front) and from its front (``back_mm``), and its size
    across the rack and from front to rear. One inside the rack is reached through an opening in
    the roof over it, or straight from above in an open frame. One bolted to the outside has its
    middle past the rack's side, so its ``left_mm`` is below 0 or over the rack's width. One that
    is a product (``spaces.cable_managers``) has its slug, and the ``usable_mm2`` its maker counts
    as room for cable."""

    name: str
    left_mm: float
    back_mm: float
    width_mm: float
    depth_mm: float
    takes: tuple[str, ...] = ("telecom",)
    product: str = ""
    usable_mm2: float | None = None

    def __post_init__(self):
        if self.width_mm <= 0 or self.depth_mm <= 0:
            raise RackError(f"Vertical manager {self.name}: give it a size.")
        if self.usable_mm2 is not None and not 0 < self.usable_mm2 <= self.width_mm * self.depth_mm:
            raise RackError(f"Vertical manager {self.name}: its usable area is above 0 and no more "
                            "than its width times its depth.")  # fmt: skip
        if not self.takes or set(self.takes) - set(OPENING_SERVICES):
            raise RackError(f"Vertical manager {self.name}: it takes "
                            f"{', '.join(OPENING_SERVICES)}.")  # fmt: skip

    @property
    def inside_mm2(self) -> float:
        """The area cable may fill: ``usable_mm2``, or the whole of its width times its depth."""
        return self.usable_mm2 or self.width_mm * self.depth_mm


def with_managers(rack_type: RackType, width_mm: float, depth_mm: float, *,
                  outside: bool = False, face: str = "front", inset_mm: float = 0.0
                  ) -> RackType:  # fmt: skip
    """A rack type with a vertical manager on its left and its right.

    Parameters
    ----------
    rack_type
        The rack type, which needs its outer width and depth.
    width_mm, depth_mm
        One manager's size across the rack and from front to rear.
    outside
        Whether they are bolted to the rack's sides instead of standing inside them.
    face
        ``front`` or ``rear``: which end of the rack they are at.
    inset_mm
        How far they stand back from that face.

    Returns
    -------
    RackType
        The rack type with the two added to its ``managers``.

    >>> wide = with_managers(rack_type("generic-cabinet-45u-800x1200"), 150, 200, inset_mm=50)
    >>> [(m.name, m.left_mm, m.back_mm) for m in wide.managers]
    [('front left manager', 75.0, 150.0), ('front right manager', 725.0, 150.0)]
    """
    wide, deep = rack_type.outer_width_mm, rack_type.outer_depth_mm
    if wide is None or deep is None:
        raise RackError(f"{rack_type.model}: its outer width and depth are not known.")
    if face not in ("front", "rear"):
        raise RackError("face is front or rear.")
    left = -width_mm / 2 if outside else width_mm / 2
    back = inset_mm + depth_mm / 2
    back = back if face == "front" else deep - back
    return replace(rack_type, managers=(*rack_type.managers, *(
        VerticalManager(f"{face} {side} manager", x, back, width_mm, depth_mm)
        for side, x in (("left", left), ("right", wide - left)))))  # fmt: skip


@dataclass(frozen=True, slots=True)
class RackType:
    """A rack or cabinet model with NetBox DCIM field names: height in units, form factor,
    rail width, unit numbering, outer size, mounting depth and weights."""

    model: str
    u_height: int
    form_factor: FormFactor = "4-post-cabinet"
    width: RailWidthIn = 19  # inches, rail-to-rail standard
    starting_unit: int = 1
    desc_units: bool = False  # units numbered from the top down
    outer_width_mm: float | None = None
    outer_height_mm: float | None = None
    outer_depth_mm: float | None = None
    mounting_depth_mm: float | None = None
    weight_kg: float | None = None  # the rack itself
    max_weight_kg: float | None = None  # what it may carry
    slug: str = ""
    source: str = ""
    unit_mm: float = RACK_UNIT_MM  # its unit pitch: 44.45 (EIA/ECA-310) or 48 (OpenU)
    openings: tuple[Opening, ...] = ()  # where cables and hoses go in
    managers: tuple[VerticalManager, ...] = ()  # its vertical cable managers

    def __post_init__(self):
        if self.u_height < 1:
            raise RackError(f"{self.model}: a rack is at least 1U high.")
        if self.unit_mm not in UNIT_PITCHES_MM:
            raise RackError(f"{self.model}: a unit is {RACK_UNIT_MM} mm (EIA/ECA-310) or "
                            f"{OPEN_U_MM:g} mm (OpenU).")  # fmt: skip
        if self.form_factor not in FORM_FACTORS:
            raise RackError(f"{self.model}: unknown form factor “{self.form_factor}”.")
        if self.width not in WIDTHS_IN:
            raise RackError(f"{self.model}: rail width must be one of {WIDTHS_IN} in.")

    @property
    def top_unit(self) -> int:
        return self.starting_unit + self.u_height - 1

    def to_dict(self) -> dict:
        """The rack type as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> RackType:
        """The rack type from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


@lru_cache(maxsize=1024)
def _port_names(name: str, count: int) -> tuple[str, ...]:
    """A template's port names. Kept, because reading and drawing a cable ask for all of them."""
    return tuple(name.format(n=n, module="{module}") for n in range(1, count + 1))


@dataclass(frozen=True, slots=True)
class PortTemplate:
    """A NetBox front or rear port template: ``count`` ports of a NetBox port ``type`` (such as
    ``8p8c``, ``lc``, ``sn``, ``mpo`` or ``f``), named by ``name`` with ``{n}`` for the number,
    each with ``positions`` fibers or circuits behind it (12 for an MPO-12 rear port). A port
    is one connector, as in NetBox: a duplex LC pair is two ports. ``connector`` names the
    footprint in ``data/connectors.toml`` for a type NetBox has no slug for, such as MMC
    (``type="other", connector="mmc"``)."""

    type: str
    count: int = 1
    name: str = "{n}"
    positions: int = 1
    connector: str = ""

    def __post_init__(self):
        if self.count < 1 or self.positions < 1:
            raise RackError(
                f"A {self.type} port template needs a count and positions of 1 or more."
            )

    def names(self) -> list[str]:
        """The ports' names, from ``name`` with ``{n}`` counted from 1."""
        return list(_port_names(self.name, self.count))

    def to_netbox(self, device_type: str) -> list[dict]:
        """The request bodies for NetBox's front or rear port templates
        (``dcim/front-port-templates``, ``dcim/rear-port-templates``), one per port, for the
        device type with slug ``device_type``. A front port's ``rear_ports`` mappings come
        from ``DeviceType.to_netbox``, which knows the rear ports.

        >>> PortTemplate("mpo", 2, "MPO {n}", positions=12).to_netbox("panel")[1]
        {'device_type': 'panel', 'name': 'MPO 2', 'type': 'mpo', 'positions': 12}
        """
        out = []
        for name in self.names():
            row = {"device_type": device_type, "name": name, "type": self.type,
                   "positions": self.positions}  # fmt: skip
            if self.connector:
                row["description"] = f"connector: {self.connector}"
            out.append(row)
        return out

    def to_dict(self) -> dict:
        """The port template as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> PortTemplate:
        """The port template from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


@dataclass(frozen=True, slots=True)
class InterfaceTemplate:
    """A NetBox interface template: ``count`` network interfaces of a NetBox interface
    ``type`` (such as ``400gbase-x-osfp``, ``800gbase-x-osfp`` or ``1000base-t``), named by
    ``name`` with ``{n}`` for the number. ``cage`` gathers them into transceiver cages,
    ``per_cage`` to each (two for a twin-port OSFP), each a NetBox module bay named by
    ``cage`` with ``{n}``; none for a fixed port such as RJ45. ``mgmt_only`` marks a
    management port, a BMC's or a switch's own.

    A cable lands on an interface as on a port (``cabling.connections``): ``connector`` is the
    NetBox port type of the plug the interface takes, through its transceiver where it has
    one (``lc`` for a duplex SFP+ optic, ``mpo`` for an SR4), and ``positions`` the lanes
    behind it (2 for a duplex optic, transmit then receive). A twisted-pair interface
    (``1000base-t``, ``10gbase-t``, ``100base-tx``) takes an ``8p8c`` plug unless told
    otherwise (``plug``).

    >>> InterfaceTemplate("1000base-t", 48).plug
    '8p8c'
    >>> InterfaceTemplate("10gbase-x-sfpp", 4, cage="sfp{n}", connector="lc", positions=2).plug
    'lc'
    """

    type: str
    count: int = 1
    name: str = "{n}"
    cage: str = ""
    per_cage: int = 1
    mgmt_only: bool = False
    connector: str = ""  # the NetBox port type of the plug it takes; "" for 8p8c on base-t
    positions: int = 1

    def __post_init__(self):
        if self.count < 1 or self.per_cage < 1 or self.count % self.per_cage:
            raise RackError(f"A {self.type} interface template needs a count of 1 or more "
                             "that fills its cages.")  # fmt: skip
        if self.positions < 1:
            raise RackError(f"A {self.type} interface template needs positions of 1 or more.")

    @property
    def plug(self) -> str:
        """The NetBox port type of the plug a cable lands with: ``connector``, else ``8p8c``
        for a twisted-pair type, else "" (not known: no fit is checked)."""
        if self.connector:
            return self.connector
        return "8p8c" if _TWISTED_PAIR.search(self.type) else ""

    def names(self) -> list[str]:
        return list(_port_names(self.name, self.count))

    def cages(self) -> list[str]:
        """The module bays, one per cage, in order (none for fixed ports)."""
        if not self.cage:
            return []
        return [self.cage.format(n=n) for n in range(1, self.count // self.per_cage + 1)]

    def cage_of(self, name: str) -> str:
        """The module bay the interface ``name`` sits in ("" for a fixed port)."""
        if not self.cage:
            return ""
        return self.cage.format(n=self.names().index(name) // self.per_cage + 1)


FEED_LEGS = ("", "A", "B", "C")
_TWISTED_PAIR = re.compile(r"base-tx?$")


@dataclass(frozen=True, slots=True)
class PowerPortTemplate:
    """A NetBox power port template: ``count`` power inlets of a NetBox power port ``type``
    (such as ``iec-60320-c14``, ``iec-60320-c20`` or ``nema-l6-30p``), named by ``name`` with
    ``{n}`` for the number, each with its ``maximum_draw`` and ``allocated_draw`` in watts.

    >>> PowerPortTemplate("iec-60320-c14", 2, maximum_draw=400).to_netbox("server-1u")[1]
    {'device_type': 'server-1u', 'name': 'PSU2', 'type': 'iec-60320-c14', 'maximum_draw': 400}
    """

    type: str
    count: int = 1
    name: str = "PSU{n}"
    maximum_draw: float | None = None
    allocated_draw: float | None = None

    def __post_init__(self):
        if self.count < 1 or not self.type:
            raise RackError("A power port template needs a type and a count of 1 or more.")
        for w in (self.maximum_draw, self.allocated_draw):
            if w is not None and w < 0:
                raise RackError(f"A {self.type} power port's draw cannot be negative.")

    def names(self) -> list[str]:
        return [self.name.format(n=n) for n in range(1, self.count + 1)]

    def to_netbox(self, device_type: str) -> list[dict]:
        """The request bodies for NetBox's power port templates
        (``dcim/power-port-templates``), one per port."""
        out = []
        for name in self.names():
            row: dict[str, Any] = {"device_type": device_type, "name": name, "type": self.type}
            if self.maximum_draw is not None:
                row["maximum_draw"] = round(self.maximum_draw)
            if self.allocated_draw is not None:
                row["allocated_draw"] = round(self.allocated_draw)
            out.append(row)
        return out


@dataclass(frozen=True, slots=True)
class PowerOutletTemplate:
    """A NetBox power outlet template: ``count`` outlets of a NetBox power outlet ``type``
    (such as ``iec-60320-c13`` or ``iec-60320-c19``), named by ``name`` with ``{n}``, fed
    from the device's power port ``power_port`` and, on a three-phase PDU, its ``feed_leg``
    (A, B or C).

    >>> PowerOutletTemplate("iec-60320-c13", 8, power_port="Input").to_netbox("pdu")[0]
    {'device_type': 'pdu', 'name': '1', 'type': 'iec-60320-c13', 'power_port': 'Input'}
    """

    type: str
    count: int = 1
    name: str = "{n}"
    power_port: str = ""
    feed_leg: str = ""

    def __post_init__(self):
        if self.count < 1 or not self.type:
            raise RackError("A power outlet template needs a type and a count of 1 or more.")
        if self.feed_leg not in FEED_LEGS:
            raise RackError(f"A feed leg is A, B or C, not “{self.feed_leg}”.")

    def names(self) -> list[str]:
        return [self.name.format(n=n) for n in range(1, self.count + 1)]

    def to_netbox(self, device_type: str) -> list[dict]:
        """The request bodies for NetBox's power outlet templates
        (``dcim/power-outlet-templates``), one per outlet, the power port by name."""
        out = []
        for name in self.names():
            row = {"device_type": device_type, "name": name, "type": self.type}
            if self.power_port:
                row["power_port"] = self.power_port
            if self.feed_leg:
                row["feed_leg"] = self.feed_leg
            out.append(row)
        return out


@dataclass(frozen=True, slots=True)
class PortMapping:
    """One front port position passing through to one rear port position (NetBox 4.5's port
    mapping; before it, a front port's ``rear_port`` and ``rear_port_position``)."""

    front_port: str
    front_position: int
    rear_port: str
    rear_position: int


def port_map(front: tuple[PortTemplate, ...], rear: tuple[PortTemplate, ...]) -> list[PortMapping]:
    """Front port positions mapped onto rear port positions in order, as NetBox assigns them
    when ports are made from a pattern: 48 LC front ports fill four MPO-12 rear ports, front
    port 13 landing on MPO 2 position 1.

    Parameters
    ----------
    front
        The front port templates.
    rear
        The rear port templates.

    Returns
    -------
    list[PortMapping]
        The mappings, in order.

    Raises
    ------
    RackError
        The front and rear positions differ in number.
    """
    fronts = [(n, k) for t in front for n in t.names() for k in range(1, t.positions + 1)]
    rears = [(n, k) for t in rear for n in t.names() for k in range(1, t.positions + 1)]
    if len(fronts) != len(rears):
        raise RackError(f"{len(fronts)} front port positions do not match {len(rears)} rear ones.")
    return [PortMapping(f, fk, r, rk) for (f, fk), (r, rk) in zip(fronts, rears, strict=True)]


@dataclass(frozen=True, slots=True)
class ModuleBayTemplate:
    """A NetBox module bay template: ``count`` bays a module (a cassette, a line card, a power
    supply) is installed in, named by ``name`` with ``{n}`` for the number, each with its
    ``position``, the text a module's port names take for ``{module}`` (NetBox's own rule).

    >>> bays = ModuleBayTemplate(4, "Slot {n}")
    >>> bays.names(), bays.position_of("Slot 3")
    (['Slot 1', 'Slot 2', 'Slot 3', 'Slot 4'], '3')
    """

    count: int = 1
    name: str = "{n}"
    position: str = "{n}"

    def __post_init__(self):
        if self.count < 1:
            raise RackError("A module bay template needs a count of 1 or more.")

    def names(self) -> list[str]:
        return [self.name.format(n=n) for n in range(1, self.count + 1)]

    def position_of(self, bay: str) -> str:
        """The position of the bay named ``bay``: what ``{module}`` becomes in its ports."""
        return self.position.format(n=self.names().index(bay) + 1)


@dataclass(frozen=True, slots=True)
class ModuleType:
    """A NetBox module type: a part installed in a device's module bay, with its own port
    templates, such as an MPO-to-LC cassette in a fiber enclosure. Port names may hold
    ``{module}``, which becomes the bay's position, as NetBox does, so the same cassette in slot
    3 has ports ``3/1`` to ``3/12``. Its front ports pass through to its rear ports in order
    (``port_map``), position by position: the order NetBox assigns, which says nothing about
    polarity (a cassette's polarity is the cords' and trunks' to give).

    >>> m = module_type("cassette-mpo12-lc12")
    >>> [t.name for t in m.ports_at("3")[0]]
    ['3/{n}']
    >>> last = m.port_mappings[11]
    >>> last.front_port, last.rear_port, last.rear_position
    ('{module}/12', '{module}/MPO', 12)
    """

    model: str
    front_ports: tuple[PortTemplate, ...] = ()
    rear_ports: tuple[PortTemplate, ...] = ()
    interfaces: tuple[InterfaceTemplate, ...] = ()
    weight_kg: float | None = None
    manufacturer: str = "Generic"
    part_number: str = ""
    slug: str = ""
    source: str = ""

    def __post_init__(self):
        if self.front_ports and self.rear_ports:
            try:
                port_map(self.front_ports, self.rear_ports)
            except ValueError as exc:
                raise RackError(f"{self.model}: {exc}") from None

    @property
    def port_mappings(self) -> list[PortMapping]:
        """How the front ports pass through to the rear ports (none without both)."""
        if not (self.front_ports and self.rear_ports):
            return []
        return port_map(self.front_ports, self.rear_ports)

    def ports_at(self, position: str) -> tuple[tuple[PortTemplate, ...], tuple[PortTemplate, ...],
                                               tuple[InterfaceTemplate, ...]]:  # fmt: skip
        """The front ports, rear ports and interfaces installed at a bay's ``position``, with
        ``{module}`` in their names made the position."""

        def at(ts):
            return tuple(replace(t, name=t.name.replace("{module}", position)) for t in ts)

        return at(self.front_ports), at(self.rear_ports), at(self.interfaces)

    def to_netbox(self) -> dict[str, Any]:
        """The module type as request bodies for NetBox's REST API: ``manufacturers``,
        ``module_types`` and its ``rear_port_templates``, ``front_port_templates`` (with their
        ``rear_ports`` mappings) and ``interface_templates``, each naming the module type by
        model, as a bulk import does. Port names keep ``{module}``, which NetBox fills in when
        the module is installed.

        >>> data = module_type("cassette-mpo12-lc12").to_netbox()
        >>> data["module_types"][0]["model"], len(data["front_port_templates"])
        ('MPO-12 to 12 LC cassette', 12)
        >>> data["front_port_templates"][0]["rear_ports"]
        [{'position': 1, 'rear_port': '{module}/MPO', 'rear_port_position': 1}]
        """
        from .netbox import slugify

        maker = {"name": self.manufacturer, "slug": slugify(self.manufacturer)}
        mt: dict[str, Any] = {"manufacturer": maker["slug"], "model": self.model}
        if self.part_number:
            mt["part_number"] = self.part_number
        if self.weight_kg is not None:
            mt.update(weight=self.weight_kg, weight_unit="kg")

        def rows(ts) -> list[dict]:
            out = []
            for t in ts:
                for row in t.to_netbox(""):
                    row.pop("device_type")
                    out.append({"module_type": self.model, **row})
            return out

        fronts = rows(self.front_ports)
        mapped: dict[str, list] = {}
        for m in self.port_mappings:
            mapped.setdefault(m.front_port, []).append(
                {"position": m.front_position, "rear_port": m.rear_port,
                 "rear_port_position": m.rear_position})  # fmt: skip
        for f in fronts:
            if f["name"] in mapped:
                f["rear_ports"] = mapped[f["name"]]
        out: dict[str, Any] = {"manufacturers": [maker], "module_types": [mt],
                               "rear_port_templates": rows(self.rear_ports),
                               "front_port_templates": fronts}  # fmt: skip
        if self.interfaces:
            out["interface_templates"] = [
                {"module_type": self.model, "name": n, "type": t.type, "mgmt_only": t.mgmt_only}
                for t in self.interfaces for n in t.names()]  # fmt: skip
        return out

    def to_dict(self) -> dict:
        """The module type as plain data for JSON, under a ``format`` and ``schema`` header
        (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> ModuleType:
        """The module type from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


@dataclass(frozen=True, slots=True)
class InstalledModule:
    """A module installed in a device: the bay's name and the module's type."""

    bay: str
    module_type: ModuleType


@dataclass(frozen=True, slots=True)
class DeviceType:
    """A rack-mounted device model with NetBox DCIM field names: height in units, depth,
    airflow, weight, power draw, role and port templates."""

    model: str
    u_height: float = 1.0
    is_full_depth: bool = True
    airflow: Airflow | None = None
    depth_mm: float | None = None  # body depth behind the mounting rail; None: a typical one
    weight_kg: float | None = None
    maximum_draw: float | None = None  # watts
    allocated_draw: float | None = None  # watts
    exclude_from_utilization: bool = False
    role: Role | None = None
    manufacturer: str = "Generic"
    part_number: str = ""
    slug: str = ""
    source: str = ""
    front_ports: tuple[PortTemplate, ...] = ()
    rear_ports: tuple[PortTemplate, ...] = ()
    interfaces: tuple[InterfaceTemplate, ...] = ()
    power_ports: tuple[PowerPortTemplate, ...] = ()
    power_outlets: tuple[PowerOutletTemplate, ...] = ()
    module_bays: tuple[ModuleBayTemplate, ...] = ()

    def __post_init__(self):
        inlets = {n for t in self.power_ports for n in t.names()}
        for t in self.power_outlets:
            if t.power_port and t.power_port not in inlets:
                raise RackError(f"{self.model}: outlets fed from “{t.power_port}”, which is not "
                                 "one of its power ports.")  # fmt: skip
        if self.u_height < 0 or (self.u_height * 2) % 1:
            raise RackError(f"{self.model}: height must be a whole or half number of units.")
        if self.airflow is not None and self.airflow not in AIRFLOWS:
            raise RackError(f"{self.model}: unknown airflow “{self.airflow}”.")
        if self.front_ports and self.rear_ports:
            try:
                port_map(self.front_ports, self.rear_ports)
            except ValueError as exc:
                raise RackError(f"{self.model}: {exc}") from None

    @property
    def port_mappings(self) -> list[PortMapping]:
        """How the front ports pass through to the rear ports (none without both)."""
        if not (self.front_ports and self.rear_ports):
            return []
        return port_map(self.front_ports, self.rear_ports)

    @property
    def netbox_model(self) -> str:
        """The model as NetBox shows it beside the manufacturer: without a leading
        manufacturer name, so a page or a cable trace reads "NVIDIA DGX B200" rather than
        "NVIDIA NVIDIA DGX B200". ``model`` keeps the full name, for drawings.

        >>> device_type("nvidia-dgx-b200").netbox_model
        'DGX B200'
        """
        maker = self.manufacturer.strip()
        if maker and self.model.lower().startswith(maker.lower() + " "):
            return self.model[len(maker) + 1 :].strip() or self.model
        return self.model

    def to_netbox(self) -> dict[str, Any]:
        """The device type as request bodies for NetBox's REST API, in the order they are
        created: ``manufacturers``, ``device_types``, ``rear_port_templates`` and
        ``front_port_templates``, and for a device with network interfaces
        ``interface_templates`` and ``module_bay_templates`` (one per transceiver cage), and
        for a device with power ports ``power_port_templates`` and ``power_outlet_templates``
        (an outlet's ``power_port`` by name).
        Each front port template carries its ``rear_ports``
        mappings (NetBox 4.5's ``position``, ``rear_port`` and ``rear_port_position``).

        Objects refer to each other by slug or name, as a bulk import does: the manufacturer
        and device type by slug, a mapping's ``rear_port`` by the rear port's name, which a
        loader swaps for its id once the rear ports exist. Weights are in kg; the device's own
        draw is not sent, as NetBox keeps it on power port templates: give ``power_ports``
        with their draws to send it.

        >>> data = device_type("fiber-enclosure-1u").to_netbox()
        >>> data["device_types"][0]["slug"], len(data["front_port_templates"])
        ('fiber-enclosure-1u', 48)
        >>> data["front_port_templates"][12]["rear_ports"]
        [{'position': 1, 'rear_port': 'MPO 2', 'rear_port_position': 1}]
        """
        from .netbox import slugify

        slug = self.slug or slugify(self.model)
        maker = {"name": self.manufacturer, "slug": slugify(self.manufacturer)}
        dt: dict[str, Any] = {
            "manufacturer": maker["slug"], "model": self.netbox_model, "slug": slug,
            "u_height": self.u_height, "is_full_depth": self.is_full_depth,
            "exclude_from_utilization": self.exclude_from_utilization,
        }  # fmt: skip
        if self.part_number:
            dt["part_number"] = self.part_number
        if self.airflow:
            dt["airflow"] = self.airflow
        if self.weight_kg is not None:
            dt.update(weight=self.weight_kg, weight_unit="kg")
        rears = [r for t in self.rear_ports for r in t.to_netbox(slug)]
        fronts = [r for t in self.front_ports for r in t.to_netbox(slug)]
        mapped: dict[str, list[dict]] = {}
        for m in self.port_mappings:
            mapped.setdefault(m.front_port, []).append(
                {"position": m.front_position, "rear_port": m.rear_port,
                 "rear_port_position": m.rear_position})  # fmt: skip
        for f in fronts:
            if f["name"] in mapped:
                f["rear_ports"] = mapped[f["name"]]
        out = {"manufacturers": [maker], "device_types": [dt], "rear_port_templates": rears,
               "front_port_templates": fronts}  # fmt: skip
        if self.interfaces:
            out["interface_templates"] = [
                {"device_type": slug, "name": n, "type": t.type, "mgmt_only": t.mgmt_only}
                for t in self.interfaces for n in t.names()]  # fmt: skip
            out["module_bay_templates"] = [{"device_type": slug, "name": c}
                                           for t in self.interfaces for c in t.cages()]  # fmt: skip
        if self.module_bays:
            out.setdefault("module_bay_templates", [])
            out["module_bay_templates"] += [
                {"device_type": slug, "name": n, "position": t.position_of(n)}
                for t in self.module_bays for n in t.names()]  # fmt: skip
        if self.power_ports:
            out["power_port_templates"] = [r for t in self.power_ports for r in t.to_netbox(slug)]
        if self.power_outlets:
            out["power_outlet_templates"] = [r for t in self.power_outlets
                                             for r in t.to_netbox(slug)]  # fmt: skip
        return out

    @property
    def draw_w(self) -> float:
        """Planned power: the allocated draw, else the maximum, else none."""
        return self.allocated_draw or self.maximum_draw or 0.0

    def to_dict(self) -> dict:
        """The device type as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> DeviceType:
        """The device type from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


@dataclass(frozen=True, slots=True)
class Device:
    """A device in a rack. ``position`` None leaves it unracked (a 0U PDU, a device on a shelf):
    it still counts towards weight and power."""

    device_type: DeviceType
    position: float | None
    face: Face = "front"
    name: str = ""
    modules: tuple[InstalledModule, ...] = ()

    def __post_init__(self):
        if self.face not in FACES:
            raise RackError(f"Face must be front or rear, not “{self.face}”.")
        if self.position is not None and (self.position * 2) % 1:
            raise RackError(f"{self.label}: position must be a whole or half unit.")
        bays = {n for t in self.device_type.module_bays for n in t.names()}
        seen = set()
        for m in self.modules:
            if m.bay not in bays:
                raise RackError(f"{self.label} has no module bay “{m.bay}”"
                                + (f"; its bays are {', '.join(sorted(bays))}." if bays
                                   else "."))  # fmt: skip
            if m.bay in seen:
                raise RackError(f"{self.label}: two modules in bay “{m.bay}”.")
            seen.add(m.bay)

    @property
    def ports_type(self) -> DeviceType:
        """The device type with the ports of its installed modules added, in bay order, each
        named for its bay's position: what is cabled, traced and drawn. The device type itself
        when no module is installed.

        >>> fe = Device(device_type("fiber-enclosure-1u-4-slot"), 40, name="FE-1",
        ...             modules=(InstalledModule("Slot 2", module_type("cassette-mpo12-lc12")),))
        >>> pt = fe.ports_type
        >>> [n for t in pt.front_ports for n in t.names()][:2], pt.rear_ports[0].name
        (['2/1', '2/2'], '2/MPO')
        """
        if not self.modules:
            return self.device_type
        dt = self.device_type
        order = [n for t in dt.module_bays for n in t.names()]
        where = {n: t.position_of(n) for t in dt.module_bays for n in t.names()}
        fronts, rears, ifaces = list(dt.front_ports), list(dt.rear_ports), list(dt.interfaces)
        for m in sorted(self.modules, key=lambda m: order.index(m.bay)):
            f, r, i = m.module_type.ports_at(where[m.bay])
            fronts += f
            rears += r
            ifaces += i
        return replace(dt, front_ports=tuple(fronts), rear_ports=tuple(rears),
                       interfaces=tuple(ifaces))  # fmt: skip

    @property
    def label(self) -> str:
        return self.name or self.device_type.model

    @property
    def top(self) -> float:
        """The top of the device, in units (position 10 and 2U high: 12)."""
        return (self.position or 0) + self.device_type.u_height

    @property
    def faces(self) -> tuple[Face, ...]:
        return FACES if self.device_type.is_full_depth else (self.face,)

    @property
    def rack_airflow(self) -> Airflow | None:
        """The device's airflow as seen from the rack's front."""
        flow = self.device_type.airflow
        return _OPPOSITE.get(flow, flow) if self.face == "rear" else flow


@dataclass
class Rack:
    """A rack of a ``RackType`` with its devices, a name and an optional power budget."""

    rack_type: RackType
    devices: list[Device] = field(default_factory=list)
    name: str = ""
    power_budget_w: float | None = None  # what the circuits feeding the rack may supply

    @property
    def label(self) -> str:
        return self.name or self.rack_type.model

    def to_dict(self) -> dict:
        """The rack and its devices as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Rack:
        """The rack and its devices from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


# --- checks ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong in a rack: its ``kind``, a ``message`` and the indexes into
    ``rack.devices`` of the devices concerned (``refs``). Airflow problems are warnings."""

    kind: RackProblemKind
    refs: tuple[int, ...] = ()

    def __post_init__(self):
        if self.kind == "airflow" and self.severity == "error":
            object.__setattr__(self, "severity", "warning")


@dataclass(frozen=True, slots=True)
class RackReport:
    """What ``check`` finds in a rack: space used and free, weight and power, and problems."""

    u_total: int
    u_used: float  # units taken on either face, by devices that count towards utilization
    largest_free: dict[str, float]  # longest run of free units on each face
    weight_kg: float  # equipment
    max_weight_kg: float | None
    allocated_w: float
    maximum_w: float
    power_budget_w: float | None
    problems: tuple[Problem, ...]

    @property
    def passes(self) -> bool:
        return not any(p.kind != "airflow" for p in self.problems)

    @property
    def u_free(self) -> float:
        """Units no device counts against: those a blanking panel covers are among them."""
        return self.u_total - self.u_used

    @property
    def utilization_pct(self) -> float:
        return 100 * self.u_used / self.u_total

    def __str__(self) -> str:
        found = len(self.problems)
        return (f"{self.u_used:g} of {self.u_total} units used, "
                f"{fmt(self.weight_kg, 'weight_kg')}, {self.allocated_w:g} W; "
                f"{found} problem{'' if found == 1 else 's'}")  # fmt: skip


def _slots(device: Device, start: int) -> range:
    """The half-unit slots a racked device covers, counted from the rack's first unit."""
    if device.position is None:
        raise RackError(f"{device.label} has no position in the rack.")
    lo = round((device.position - start) * 2)
    return range(lo, lo + round(device.device_type.u_height * 2))


def _taken(rack: Rack) -> set[tuple[str, int]]:
    """Each face and slot of the rack that a device is in."""
    start = rack.rack_type.starting_unit
    return {(face, s) for d in rack.devices if d.position is not None
            for face in d.faces for s in _slots(d, start)}  # fmt: skip


def _is_free(rack: Rack, new: Device, taken: set[tuple[str, int]]) -> bool:
    """Whether every face and slot the device would be in is free."""
    slots = _slots(new, rack.rack_type.starting_unit)
    return not any((face, s) in taken for face in new.faces for s in slots)


def free_positions(rack: Rack, device_type: DeviceType, *, face: Face = "front",
                   ) -> list[int]:  # fmt: skip
    """Where a device would fit in a rack as it stands: the units its bottom could sit in, from
    the lowest up. A full-depth device needs both faces free. ``nearest_free`` gives the one
    nearest to a device.

    >>> rack = Rack(rack_type("generic-4-post-42u"), [Device(device_type("server-2u"), 20)])
    >>> free = free_positions(rack, device_type("server-2u"))
    >>> max(u for u in free if u < 20)  # the nearest one below U20
    18

    Parameters
    ----------
    rack
        The rack.
    device_type
        The type of the device to place.
    face
        The face it is mounted on.

    Returns
    -------
    list[int]
        The positions; none for a device that takes no units.
    """
    rt = rack.rack_type
    if not device_type.u_height:
        return []
    taken = _taken(rack)
    last = rt.top_unit + 1 - device_type.u_height
    return [u for u in range(rt.starting_unit, math.floor(last) + 1)
            if _is_free(rack, Device(device_type, u, face), taken)]  # fmt: skip


def highest_free(rack: Rack, device_type: DeviceType, face: Face = "front") -> int | None:
    """The highest position in a rack where a device would fit.

    Parameters
    ----------
    rack
        The rack.
    device_type
        What is to go in.
    face
        The face it goes on.

    Returns
    -------
    int | None
        The position, or None when it fits nowhere.

    Examples
    --------
    >>> rack = Rack(rack_type("generic-4-post-42u"), [Device(device_type("switch-48-1u"), 42)])
    >>> highest_free(rack, device_type("ups-2u"))
    40
    """
    return max(free_positions(rack, device_type, face=face), default=None)


def rack_report(rack: Rack) -> RackReport:
    """Space, weight, power and airflow of a rack and its devices.

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    RackReport
        The report.
    """
    rt = rack.rack_type
    n_slots = rt.u_height * 2
    owner: dict[str, list[int | None]] = {face: [None] * n_slots for face in FACES}
    used = [False] * n_slots
    problems: list[Problem] = []
    flows: dict[str, list[int]] = {}

    for i, d in enumerate(rack.devices):
        dt = d.device_type
        if d.position is None or dt.u_height == 0:
            continue
        if d.position < rt.starting_unit or d.top > rt.top_unit + 1:
            where = f"U{rt.starting_unit}–U{rt.top_unit}"
            problems.append(Problem("range", f"{d.label} at U{d.position:g} does not fit on the "
                                    f"rails ({where}).", (i,)))  # fmt: skip
            continue
        for s in _slots(d, rt.starting_unit):
            for face in d.faces:
                j = owner[face][s]
                if j is None:
                    owner[face][s] = i
                elif not any(p.kind in ("overlap", "depth") and p.refs == (j, i)
                             for p in problems):  # fmt: skip
                    other = rack.devices[j]
                    kind: RackProblemKind = "overlap" if d.face == other.face else "depth"
                    why = (f"{d.label} overlaps {other.label} on the {face}." if kind == "overlap"
                           else f"{d.label} and {other.label} both need the {face} at "
                           f"U{rt.starting_unit + s / 2:g}; a full-depth device takes both "
                           "faces.")  # fmt: skip
                    problems.append(Problem(kind, why, (j, i)))
            if not dt.exclude_from_utilization:
                used[s] = True
        flow = d.rack_airflow
        if flow is not None and flow in _OPPOSITE:
            flows.setdefault(flow, []).append(i)

    if len(flows) > 1:
        minority = min(flows, key=lambda f: len(flows[f]))
        majority = next(f for f in flows if f != minority)
        names = ", ".join(rack.devices[i].label for i in flows[minority])
        problems.append(Problem("airflow", f"{names}: airflow runs {minority}, against the rest "
                                f"of the rack ({majority}); check its face or fan option.",
                                tuple(flows[minority])))  # fmt: skip

    weight = sum(d.device_type.weight_kg or 0.0 for d in rack.devices)
    if rt.max_weight_kg is not None and weight > rt.max_weight_kg:
        problems.append(Problem("weight", f"Equipment weighs {fmt(weight, 'kg')}, over the rack's "
                                f"rating of {rt.max_weight_kg:g} kg."))  # fmt: skip
    allocated = sum(d.device_type.draw_w for d in rack.devices)
    maximum = sum(d.device_type.maximum_draw or d.device_type.draw_w for d in rack.devices)
    if rack.power_budget_w is not None and allocated > rack.power_budget_w:
        problems.append(Problem("power", f"Planned draw {fmt(allocated, 'w')} is over the power "
                                f"budget of {rack.power_budget_w:g} W."))  # fmt: skip

    def longest_free(face: str) -> float:
        best = run = 0
        for slot in owner[face]:
            run = run + 1 if slot is None else 0
            best = max(best, run)
        return best / 2

    return RackReport(
        u_total=rt.u_height,
        u_used=sum(used) / 2,
        largest_free={face: longest_free(face) for face in FACES},
        weight_kg=weight,
        max_weight_kg=rt.max_weight_kg,
        allocated_w=allocated,
        maximum_w=maximum,
        power_budget_w=rack.power_budget_w,
        problems=tuple(problems),
    )


def nearest_free(rack: Rack, device_type: DeviceType, device: Device, way: str = "above", *,
                 face: Face = "front") -> float | None:  # fmt: skip
    """The position nearest to a device, above or below it, where another would fit.
    ``free_positions`` gives all of them.

    Parameters
    ----------
    rack
        The rack.
    device_type
        What is to go in.
    device
        The one to be near, which is on the rails.
    way
        ``above`` or ``below``.
    face
        The face it goes on.

    Returns
    -------
    float | None
        The position, in whole units from the device, or None when nothing that way is free.

    Examples
    --------
    >>> switch = Device(device_type("switch-48-1u"), 40)
    >>> panel = Device(device_type("patch-panel-24-1u"), 41)
    >>> rack = Rack(rack_type("generic-4-post-42u"), [switch, panel])
    >>> nearest_free(rack, device_type("patch-panel-24-1u"), switch)
    42
    >>> nearest_free(rack, device_type("ups-2u"), switch, "below")
    38
    """
    if way not in ("above", "below"):
        raise RackError(f"way is {way!r}; it is above or below.")
    if device.position is None:
        raise RackError(f"{device.label} has no position in the rack.")
    rt, up = rack.rack_type, way == "above"
    taken = _taken(rack)
    at = device.top if up else device.position - device_type.u_height
    while rt.starting_unit <= at and at + device_type.u_height <= rt.top_unit + 1:
        if _is_free(rack, Device(device_type, at, face), taken):
            return at
        at += 1 if up else -1
    return None


check = renamed_function("check", rack_report)  # the old name, until 0.8


# --- catalog ---------------------------------------------------------------------------------


@cache
@read_only
def roles() -> dict[str, Role]:
    """The device roles in ``data/racks.toml``, by slug.

    Returns
    -------
    dict[str, Role]
        The roles.
    """
    return {r["slug"]: Role(r["slug"], r["name"], r["color"]) for r in rows("racks", "role")}


def _length(row, key):
    return value(row, key, LENGTH_MM)


def roof_openings(patterns: Sequence[str], width_mm: float, depth_mm: float
                  ) -> tuple[Opening, ...]:  # fmt: skip
    """The openings that patterns of ``data/racks.toml`` put in a cabinet's roof: one at each side,
    at each of a pattern's ends.

    >>> [o.name for o in roof_openings(["corners"], 800, 1200)]
    ['front left', 'front right', 'rear left', 'rear right']

    Parameters
    ----------
    patterns
        The patterns' slugs, such as ``corners``.
    width_mm, depth_mm
        The cabinet's outer size.

    Returns
    -------
    tuple[Opening, ...]
        The openings.
    """
    out = []
    for slug in patterns:
        p = by_slug("racks", "openings")[slug]
        w, d, side, end = (_length(p, k) for k in ("width", "depth", "side_edge", "end_edge"))
        ys = {"front": end + d / 2, "rear": depth_mm - end - d / 2}
        xs = {"left": side + w / 2, "right": width_mm - side - w / 2}
        out += [Opening(f"{at} {name}", x, ys[at], w, d, tuple(p["takes"]))
                for at in p["ends"] for name, x in xs.items()]  # fmt: skip
    return tuple(out)


def _managed(rack_type: RackType, row) -> RackType:
    """The rack type with the vertical managers of the pattern its row names."""
    if "managers" not in row:
        return rack_type
    p = by_slug("racks", "managers")[row["managers"]]
    return with_managers(rack_type, _length(p, "width"), _length(p, "depth"), face=p["face"],
                         outside=p["outside"], inset_mm=_length(p, "inset"))  # fmt: skip


@cache
@read_only
def rack_types() -> dict[str, RackType]:
    """The rack types in ``data/racks.toml``, by slug.

    Returns
    -------
    dict[str, RackType]
        The rack types.
    """
    out = {}
    for r in rows("racks", "rack_type"):
        out[r["slug"]] = _managed(RackType(
            model=r["model"], u_height=r["u_height"], form_factor=r["form_factor"],
            width=r.get("width", 19), starting_unit=r.get("starting_unit", 1),
            desc_units=r.get("desc_units", False),
            outer_width_mm=_length(r, "outer_width"), outer_height_mm=_length(r, "outer_height"),
            outer_depth_mm=_length(r, "outer_depth"),
            mounting_depth_mm=_length(r, "mounting_depth"),
            weight_kg=value(r, "weight", WEIGHT_KG),
            max_weight_kg=value(r, "max_weight", WEIGHT_KG),
            slug=r["slug"], source=r["source"], unit_mm=r.get("unit_mm", RACK_UNIT_MM),
            openings=roof_openings(r.get("openings", ()), _length(r, "outer_width"),
                                   _length(r, "outer_depth")),
        ), r)  # fmt: skip
    return out


FRAME_ALLOWANCE_MM = 100.0  # base (plinth) and top of a rack over its units, when not published


@dataclass(frozen=True, slots=True)
class RackHeight:
    """A rack's outer height in mm and where it comes from: ``published`` (the rack type's
    ``outer_height_mm``, from its ``source``) or ``derived`` (its units and an allowance)."""

    mm: float
    basis: str  # published or derived
    source: str


def rack_height(rt: RackType) -> RackHeight:
    """The outer height of a rack type: its published ``outer_height_mm``, else its units of
    44.45 mm (EIA/ECA-310) plus ``FRAME_ALLOWANCE_MM`` for its base and top. Every view, check
    and 3D export takes a rack's height from here.

    >>> rack_height(rack_type("generic-cabinet-42u-600x1070")).mm
    2000.0
    >>> h = rack_height(rack_type("generic-2-post-45u"))
    >>> h.mm, h.basis
    (2100.25, 'derived')
    """
    if rt.outer_height_mm:
        return RackHeight(float(rt.outer_height_mm), "published", rt.source)
    units = rt.u_height * rt.unit_mm
    pitch = "OpenU" if rt.unit_mm == OPEN_U_MM else "EIA/ECA-310"
    return RackHeight(snap(units + FRAME_ALLOWANCE_MM), "derived",
                      f"{rt.u_height} U of {rt.unit_mm:g} mm ({pitch}) and "
                      f"{FRAME_ALLOWANCE_MM:g} mm for the base and top (ictdesign's "
                      "allowance)")  # fmt: skip


@cache
@read_only
def device_types() -> dict[str, DeviceType]:
    """The device types in ``data/racks.toml``, by slug.

    Returns
    -------
    dict[str, DeviceType]
        The device types.
    """
    known = roles()
    out = {}
    for r in rows("racks", "device_type"):
        out[r["slug"]] = DeviceType(
            model=r["model"], u_height=r["u_height"], is_full_depth=r.get("is_full_depth", True),
            airflow=r.get("airflow"), depth_mm=_length(r, "depth"),
            weight_kg=value(r, "weight", WEIGHT_KG),
            maximum_draw=r.get("maximum_draw"), allocated_draw=r.get("allocated_draw"),
            exclude_from_utilization=r.get("exclude_from_utilization", False),
            role=known[r["role"]] if r.get("role") else None,
            manufacturer=r.get("manufacturer", "Generic"), part_number=r.get("part_number", ""),
            slug=r["slug"], source=r["source"],
            front_ports=tuple(PortTemplate(**p) for p in r.get("front_ports", ())),
            rear_ports=tuple(PortTemplate(**p) for p in r.get("rear_ports", ())),
            interfaces=tuple(InterfaceTemplate(**p) for p in r.get("interfaces", ())),
            power_ports=tuple(PowerPortTemplate(**p) for p in r.get("power_ports", ())),
            power_outlets=tuple(PowerOutletTemplate(**p) for p in r.get("power_outlets", ())),
            module_bays=tuple(ModuleBayTemplate(**p) for p in r.get("module_bays", ())),
        )  # fmt: skip
    return out


@cache
def _module_types() -> dict[str, ModuleType]:
    return {r["slug"]: ModuleType(
        model=r["model"], weight_kg=value(r, "weight", WEIGHT_KG),
        manufacturer=r.get("manufacturer", "Generic"), part_number=r.get("part_number", ""),
        slug=r["slug"], source=r["source"],
        front_ports=tuple(PortTemplate(**p) for p in r.get("front_ports", ())),
        rear_ports=tuple(PortTemplate(**p) for p in r.get("rear_ports", ())),
        interfaces=tuple(InterfaceTemplate(**p) for p in r.get("interfaces", ())),
    ) for r in rows("racks", "module_type")}  # fmt: skip


def module_types() -> dict[str, ModuleType]:
    """The module types in ``data/racks.toml`` (cassettes and the like), by slug.

    Returns
    -------
    dict[str, ModuleType]
        The module types.
    """
    return dict(_module_types())


def module_type(slug: str) -> ModuleType:
    """A module type from ``data/racks.toml`` by slug.

    Parameters
    ----------
    slug
        The module type's slug, such as ``cassette-mpo12-lc12``.

    Returns
    -------
    ModuleType
        The module type.

    Raises
    ------
    RackError
        For a slug the table doesn't have.
    """
    types = _module_types()
    if slug not in types:
        raise RackError(f"Unknown module type “{slug}”.")
    return types[slug]


def rack_type(slug: str) -> RackType:
    """The rack type ``slug`` from ``data/racks.toml``.

    Parameters
    ----------
    slug
        The rack type's slug.

    Returns
    -------
    RackType
        The rack type.

    Raises
    ------
    RackError
        No rack type has that slug.
    """
    try:
        return rack_types()[slug]
    except KeyError:
        raise RackError(f"Unknown rack type “{slug}”.") from None


def device_type(slug: str) -> DeviceType:
    """The device type ``slug`` from ``data/racks.toml``.

    Parameters
    ----------
    slug
        The device type's slug.

    Returns
    -------
    DeviceType
        The device type.

    Raises
    ------
    RackError
        No device type has that slug.
    """
    try:
        return device_types()[slug]
    except KeyError:
        raise RackError(f"Unknown device type “{slug}”.") from None


# --- elevation ---------------------------------------------------------------------------------

RAIL_MM = 15.875  # 5/8 in rail flange each side of the 450 mm opening, EIA/ECA-310
GAP_MM = 120.0  # between the front and rear views
LABEL_MM = 12.0  # largest device label
_UNIT_LABEL_MM = 9.0
_PORT_LABEL_MM = 44.0  # kept for the label, left of a device's ports


def _on(color: str) -> str:
    """Ink or white, whichever reads on ``color``."""
    c = color.lstrip("#")
    c = "".join(ch * 2 for ch in c) if len(c) == 3 else c
    r, g, b = (int(c[i : i + 2], 16) / 255 for i in (0, 2, 4))
    lum = sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
              for w, v in zip((0.2126, 0.7152, 0.0722), (r, g, b), strict=True))  # fmt: skip
    return INK if lum > 0.4 else "#ffffff"


def _key(text: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in text.lower()).strip("-") or "x"


@cache
def _cage(interface_type: str):
    """The cage a transceiver of this NetBox interface type plugs into, as a footprint: its
    opening drawn 0.45 mm larger than the module body (an SFP's 14.00 mm, SFF-8432's widest
    outside the cage); None for a type no form factor takes."""
    from ..cabling.connectors import Connector
    from ..parts.formfactors import by_netbox

    try:
        ff = by_netbox(interface_type)
    except ICTDesignError:
        return None
    return Connector(f"cage-{ff.slug}", f"{ff.name} cage", "other", "rect",
                     ff.width_mm + 0.45, ff.height_mm + 0.45)  # fmt: skip


@cache
def _cage_component(interface_type: str) -> Component:
    c = _cage(interface_type)
    w, h = c.width_mm, c.height_mm
    return Component(c.slug, (Rect(-w / 2, -h / 2, w, h, rx=0.4, style="port"),
                              Rect(-w * 0.36, -h * 0.28, w * 0.72, h * 0.56, rx=0.3,
                                   style="port-core")), title=c.name)  # fmt: skip


def _column_major(places: list) -> list:
    """The places in the order a switch numbers its ports: down each column, then across, so
    port 1 is on top and port 2 below it."""
    return sorted(places, key=lambda p: (round(p.ax, 3), p.y))


@dataclass(frozen=True, slots=True)
class _PortRow:
    """One template's ports as drawn: its footprint, side, component and port names."""

    template: PortTemplate
    footprint: Any  # cabling.connectors.Connector
    kind: str
    component: Any  # slug -> Component
    names: list[str]


def _port_shapes(key: str, dev: Device, face: str, x0: float, y: float, side: str) -> list:
    """The ports of a device on one face, as placements of each connector's component with a
    ``Meta`` per port. ``side`` is which templates show: the device's ``front`` (with its
    interfaces, whose ``Meta`` side is ``interface``: fixed ones such as RJ45 as jacks, those in
    transceiver cages as cages) or ``rear``. Interfaces are numbered down each column as
    switches number them (1 on top, 2 below); panel ports along each row. Templates whose type
    has no footprint are left out; several templates share the row."""
    from ..cabling.connectors import adapters, connector_component, connector_for, panel_layout

    dt, mine = dev.ports_type, Meta(part_of=key)
    rows_of: list[_PortRow] = []
    taken: set[str] = set()  # a front port and an interface can have one name

    def add(t: PortTemplate, c, kind: str, component, names: list[str] | None = None) -> None:
        if c is not None:
            rows_of.append(_PortRow(t, c, kind, component, names or t.names()))

    for t in dt.front_ports if side == "front" else dt.rear_ports:
        add(t, connector_for(t.type, t.connector), side, connector_component)
    if side == "front":  # interfaces are on the face the device is mounted on
        for f in dt.interfaces:
            if f.cage and _cage(f.type):
                # One cage per module bay, named for its first interface (a twin port's two
                # interfaces share it).
                names = [f.names()[k * f.per_cage] for k in range(len(f.cages()))]
                add(PortTemplate(f.plug or "other", len(names), "{n}", f.positions),
                    _cage(f.type), "interface", lambda _slug, t=f.type: _cage_component(t),
                    names)  # fmt: skip
            elif f.plug and not f.cage:
                add(PortTemplate(f.plug, f.count, f.name, f.positions),
                    connector_for(f.plug, "8p8c-jack" if f.plug == "8p8c" else ""),
                    "interface", connector_component)  # fmt: skip
    out: list = []
    # Each template's share of the row, by the width its adapters take: 48 jacks and a
    # management port share it 48 to 1.
    room = RACK_WIDTH_MM - 2 * RAIL_MM - _PORT_LABEL_MM
    need = [math.ceil(r.template.count / r.footprint.per_adapter) * r.footprint.width_mm
            for r in rows_of]  # fmt: skip
    least = [r.footprint.width_mm + 6.0 for r in rows_of]  # an adapter and panel_layout's margin
    spare = max(room - sum(least), 0.0)
    shares = [m + spare * n / (sum(need) or 1) for m, n in zip(least, need, strict=True)]
    for k, row in enumerate(rows_of):
        t, c, kind, names = row.template, row.footprint, row.kind, row.names
        share = shares[k]
        label_mm = _PORT_LABEL_MM + sum(shares[:k])
        right = RACK_WIDTH_MM - 2 * RAIL_MM - label_mm - share
        footprint: Any = c if c.slug.startswith("cage-") else c.slug
        height_mm = dt.u_height * RACK_UNIT_MM
        known = list(_known_places(dev.device_type, side, tuple(names), height_mm, c))
        if known:
            if kind != "interface":
                out += [replace(u, layer=_PORTS, meta=mine)
                        for u in adapters(known, c.slug, dx=x0, dy=y)]  # fmt: skip
            out += _port_uses(key, dev, y, x0, row, known, taken)
            continue
        places = None
        if kind == "interface" and t.count >= 4:  # switches stack ports in pairs: 2 rows
            with contextlib.suppress(ICTDesignError):
                places = panel_layout(t.count, footprint, u_height=dt.u_height, rows_=2,
                                      label_mm=label_mm, right_mm=right)  # fmt: skip
        if places is None:
            places = panel_layout(t.count, footprint, u_height=dt.u_height, label_mm=label_mm,
                                  right_mm=right)  # fmt: skip
        if kind == "interface":
            places = _column_major(places)
        else:
            out += [replace(u, layer=_PORTS, meta=mine)
                    for u in adapters(places, c.slug, dx=x0, dy=y)]  # fmt: skip
        out += _port_uses(key, dev, y, x0, row, places, taken)
    return out


@lru_cache(maxsize=1024)
def _known_places(
    dt: DeviceType, side: str, names: tuple[str, ...], height_mm: float, c
) -> tuple[Any, ...]:  # of cabling.connectors.PortPlace
    """Where ``spaces.device_faces`` has these ports of a device, for a type with a layout that
    has them all; else none. Kept, because a design has many devices of one type."""
    from ..cabling.connectors import PortPlace
    from .device_faces import face_layout

    layout = face_layout(dt, "rear" if side == "rear" else "front")
    if layout.schematic:
        return ()
    by_cage = {f.names()[k * f.per_cage]: cage for f in dt.interfaces if f.cage
               for k, cage in enumerate(f.cages())}  # fmt: skip
    spots = layout.places("port")
    found = [spots.get(by_cage.get(n, n)) for n in names]
    if None in found:
        return ()
    at = [(p.x_mm, height_mm - p.z_mm) for p in found if p]
    out = []
    for n, (x, y) in enumerate(at):
        k = n // c.per_adapter * c.per_adapter
        group = at[k : k + c.per_adapter]  # ports that share an adapter: its middle is theirs
        out.append(PortPlace(n + 1, x, y, k // c.per_adapter + 1,
                             sum(g[0] for g in group) / len(group),
                             sum(g[1] for g in group) / len(group)))  # fmt: skip
    return tuple(out)


def _port_uses(key: str, dev: Device, y: float, x0: float, row: _PortRow, places: list,
               taken: set[str]) -> list:  # fmt: skip
    """A template's ports as placements of its component, each with its ``Meta``."""
    from .keys import port_key, unique_key

    t, kind, out = row.template, row.kind, []
    # A port's key says the side of the device it is on, as in the IFC model.
    own, on = key.removeprefix("device:"), "rear" if kind == "rear" else "front"
    for place, name in zip(places, row.names, strict=True):
        data = (("device", dev.label), ("port", name), ("type", t.type), ("side", kind),
                ("positions", str(t.positions)))  # fmt: skip
        meta = Meta(unique_key(port_key(own, on, name), taken), "port", data, part_of=key)
        what = "interface" if kind == "interface" else f"{kind} port"
        out.append(Use(row.component(row.footprint.slug), translate(x0 + place.x, y + place.y),
                       title=f"{dev.label} · {what} {name} · {t.type}",
                       meta=meta, layer=_PORTS))  # fmt: skip
    return out


_PORTS = "equipment/ports"  # the layer of ports placed on devices


def elevation(rack: Rack, faces: tuple[str, ...] = FACES, *, report: RackReport | None = None,
              ports: bool = False, see_through: bool = False,
              ids: Sequence[str] = (), key: str = "") -> Drawing:  # fmt: skip
    """Front and rear elevations side by side, in mm, with unit numbers on the rails, each device
    labeled to fit, full-depth devices shown from behind on the other face, and devices with a
    problem outlined. As NetBox draws a rack, a face shows the devices mounted on it in their
    role's color and the full-depth devices mounted on the other face from behind, in gray
    under their own name; a half-depth device on the other face leaves its units free, unless
    ``see_through`` outlines it, so a panel's rear ports (an enclosure's MPO trunks) can be
    reviewed from the rear. Devices carry a ``Meta`` (kind ``device``, its id the device's key
    in ``spaces.keys``, ``device:<name>``, which stays when other devices come and go) for
    ``to_svg(interactive=True)``. With ``ports``, devices with port templates show their ports
    (front ports on the face they are mounted on, rear ports from behind when full depth), each
    a ``Meta`` of kind ``port`` with id ``port:<device>:<front|rear>:<name>``, and the
    label moves to the left of the ports; shapes are styled by name (``rail``, ``unit``, ``behind``,
    ``problem``, ``role-<slug>``) for ``to_svg(classes=True)``.

    Parameters
    ----------
    rack
        The rack.
    faces
        The faces to draw.
    report
        The rack's report; worked out by default.
    ports
        Whether to draw the devices' ports.
    see_through
        Whether to outline half-depth devices mounted on the other face, with their rear ports.
    ids
        An id for each device, when the rack is drawn beside others (``keys.device_keys``);
        its own devices' keys by default.
    key
        The rack's own id, when it isn't ``rack:`` and its name (``keys.rack_key``).

    Returns
    -------
    Drawing
        The elevations, in mm.
    """
    from .keys import device_keys

    rt = rack.rack_type
    ids = ids or device_keys([rack])[0]
    if len(ids) != len(rack.devices):
        raise RackError(f"{len(ids)} ids for {len(rack.devices)} devices: give one for each.")
    key = key or (f"rack:{rack.name}" if rack.name else "")
    report = report or rack_report(rack)
    flagged = {i for p in report.problems if p.kind != "airflow" for i in p.refs}
    height = rt.u_height * rt.unit_mm
    title_h = 24.0
    pitch = RACK_WIDTH_MM + GAP_MM
    left = 30.0  # unit numbers
    styles = {
        "rail": Style(layer="equipment", fill="#d6d5cf", stroke=MUTED, width=0.5),
        "opening": Style(layer="equipment", fill="#fbfbf9", stroke=MUTED, width=0.5),
        "unit": Style(layer="equipment", stroke="#e3e3df", width=0.35),
        "unit-label": Style(layer="equipment/labels", color=MUTED),
        "face-title": Style(layer="notes", color=INK),
        "behind": Style(layer="equipment", fill="#efeeea", stroke="#b5b4ad", width=0.35, dash=True),
        "see-through": Style(layer="equipment", stroke="#b5b4ad", width=0.35, dash=True),
        "behind-label": Style(layer="equipment/labels", color=MUTED),
        "problem": Style(layer="checks", stroke="#b42318", width=1.2),
        "device": Style(layer="equipment", fill="#898781", stroke="#52514e", width=0.35),
        "device-label": Style(layer="equipment/labels", color="#ffffff"),
    }
    if ports:
        from ..cabling.connectors import PORT_STYLES

        styles.update(PORT_STYLES)
    for dev in rack.devices:
        role = dev.device_type.role
        if role:
            styles[f"role-{_key(role.slug)}"] = Style(fill=role.color, stroke="#52514e",
                                                      width=0.35, layer="equipment")  # fmt: skip
            styles[f"role-{_key(role.slug)}-label"] = Style(
                color=_on(role.color), layer="equipment/labels"
            )
    width = left + pitch * len(faces) - GAP_MM + 4
    d = Drawing(
        view=(-left, -title_h, width, height + title_h + 6), units="mm", stroke=0.35,
        font=_UNIT_LABEL_MM, title=f"Elevation of {rack.label}",
        desc=f"{rt.u_height}U {rt.model}, {len(rack.devices)} devices, "
        f"{report.u_used:g}U used.", styles=styles, layers=standard_layers(),
    )  # fmt: skip

    def unit_top(u: float, h: float) -> float:
        """y of the top edge of something ``h`` units high whose lowest unit is ``u``."""
        k = (u - rt.starting_unit) if rt.desc_units else (rt.top_unit + 1 - (u + h))
        return k * rt.unit_mm

    for n, face in enumerate(faces):
        x0 = n * pitch
        d.add(Text(x0 + RACK_WIDTH_MM / 2, -title_h / 2, face.capitalize(), 12, style="face-title"))
        empty = (Rect(x0, 0, RACK_WIDTH_MM, height, style="rail"),
                 Rect(x0 + RAIL_MM, 0, RACK_WIDTH_MM - 2 * RAIL_MM, height,
                      style="opening"))  # fmt: skip
        d.add(*((Group(empty, meta=Meta.of(key, "rack")),) if key else empty))
        for k in range(rt.u_height):
            u = rt.starting_unit + k
            y = unit_top(u, 1)
            if k:
                edge = y + rt.unit_mm if not rt.desc_units else y
                d.add(Line(x0 + RAIL_MM, edge, x0 + RACK_WIDTH_MM - RAIL_MM, edge, style="unit"))
            d.add(Text(x0 - 3, y + rt.unit_mm / 2, str(u), _UNIT_LABEL_MM * 0.8, anchor="end",
                       style="unit-label"))  # fmt: skip

        for i, dev in enumerate(rack.devices):
            dt = dev.device_type
            through = see_through and face not in dev.faces  # a half-depth device, from behind
            if dev.position is None or dt.u_height == 0 or (face not in dev.faces
                                                             and not through):  # fmt: skip
                continue
            if dev.position < rt.starting_unit or dev.top > rt.top_unit + 1:
                continue
            y, h = unit_top(dev.position, dt.u_height), dt.u_height * rt.unit_mm
            seen_from_behind = face != dev.face
            own_style = f"role-{_key(dt.role.slug)}" if dt.role else "device"
            style = "see-through" if through else "behind" if seen_from_behind else own_style
            label = dev.label
            meta = Meta.of(id=ids[i], kind="device", name=dev.label,
                           position=f"{dev.position:g}", face=dev.face,
                           u_height=f"{dt.u_height:g}")  # fmt: skip
            mine = Meta(part_of=ids[i])  # what moves with it in an animation
            title = f"{dev.label} · U{dev.position:g} · {dt.u_height:g}U · {dev.face}"
            d.add(Rect(x0 + 0.6, y + 0.4, RACK_WIDTH_MM - 1.2, h - 0.8, rx=1.0, style=style,
                       title=title, meta=meta))  # fmt: skip
            if i in flagged:
                d.add(Rect(x0 + 0.6, y + 0.4, RACK_WIDTH_MM - 1.2, h - 0.8, rx=1.0,
                           style="problem", meta=mine))  # fmt: skip
            side = "rear" if seen_from_behind else "front"
            shown = []
            if ports and (not seen_from_behind or dt.is_full_depth or through):
                shown = _port_shapes(ids[i], dev, face, x0, y, side)
            room = (_PORT_LABEL_MM - 4) if shown else RACK_WIDTH_MM - 2 * RAIL_MM - 16
            size = fit_size(label, min(LABEL_MM, h * 0.5), room, smallest=4.0)
            if size is None:
                size = 4.0
                label = truncate(label, size, room)
            text_style = "behind-label" if seen_from_behind else f"{style}-label"
            if shown:
                d.add(Text(x0 + RAIL_MM + 2, y + h / 2, label, size, anchor="start",
                           style=text_style, meta=mine))  # fmt: skip
                d.add(*shown)
            else:
                d.add(Text(x0 + RACK_WIDTH_MM / 2, y + h / 2, label, size, style=text_style,
                           meta=mine))  # fmt: skip
    return d


__all__ = ["RackError",
    "AIRFLOWS", "FACES", "FORM_FACTORS", "WIDTHS_IN", "Airflow", "Face", "FormFactor",
    "RackProblemKind", "RailWidthIn", "Device", "DeviceType", "InterfaceTemplate",
    "PortMapping", "PortTemplate", "PowerPortTemplate", "PowerOutletTemplate", "FEED_LEGS",
    "Problem",
    "InstalledModule", "ModuleBayTemplate", "ModuleType", "Rack", "RackReport",
    "RackHeight", "FRAME_ALLOWANCE_MM", "OPEN_U_MM", "UNIT_PITCHES_MM", "rack_height",
    "Opening", "OPENING_FACES", "OPENING_SERVICES", "VerticalManager",
    "roof_openings", "with_managers",
    "RackType", "Role", "rack_report", "check", "free_positions", "highest_free",
    "nearest_free",
    "device_type", "device_types", "elevation", "module_type", "module_types",
    "port_map", "rack_type", "rack_types", "roles",
]  # fmt: skip

"""A fitted rack: a rack product with everything placed in it, defined once, so it can be
checked, counted, drawn and placed as one part (#519).

``fitted_rack`` reads one from ``data/fitted_racks.toml``. The example there is the
configuration that the Open Compute Project's MGX 1.2 specification works its busbar heat out
for: twelve power shelves, eighteen compute trays, nine switch trays and two management switches.

>>> rack = fitted_rack("mgx-1.2-example")
>>> rack.load_w(), rack.free_units()
(490720, [1, 2, 9, 37, 44, 47, 48])

Its bill of materials is the frame's, its options' and everything placed in it:

>>> for quantity, unit, slug, name, level in rack.bom():
...     print(quantity, name)
1 MGX rack frame, on the Open Rack V3 frame
12 Power shelf, 1 RU, for an MGX rack
18 Compute tray, 1 RU, liquid cooled
9 Interconnect switch tray, 1 RU, liquid cooled
2 Management switch, 1 RU
1 Rear rack extender, to 1200 mm
1 Busbar, 48 V DC, 5000 A, liquid cooled
2 Rack manifold, blind mate

``busbar_current_a`` gives the current in the busbar at each unit, from shelves that share the
load evenly, and ``check`` holds the rack to its limits. The published example is 7 A over its
own busbar, and its power shelves and weights are not given:

>>> max(rack.busbar_current_a())
5007.3
>>> for p in rack.check():
...     print(p)
error (busbar): The busbar carries 5007 A at 49 V: it is rated for 5000 A.
warning (power): No output given for Power shelf, 1 RU, for an MGX rack: the supply can't be \
checked against the load of 490.7 kW.
warning (weight): No weight given for Power shelf, 1 RU, for an MGX rack; Compute tray, 1 RU, \
liquid cooled; Interconnect switch tray, 1 RU, liquid cooled; Management switch, 1 RU: the load \
leaves them out.
warning (weight): No weight given for manifold: the load leaves them out.

Build one with ``RackProduct`` and ``Placed``. ``fitted_view`` draws its front, rear, either
side, its plan or a solid view, ``fitted_views`` all of them on one drawing, and
``fitted_solids`` gives its boxes; ``ifc.racks`` makes it a 3D model.
"""

from collections import Counter
from dataclasses import dataclass, replace
from functools import cache
from typing import Any, cast

from .._frozen import read_only
from ..cabling.build import NETBOX_FIELD
from ..data import rows
from ..draw import (
    INK,
    MUTED,
    Dim,
    Drawing,
    Group,
    Meta,
    Rect,
    Style,
    Text,
    standard_layers,
    translate,
)
from ..draw import Line as Stroke
from ..draw.parts import Blocks
from ..optical.transceivers import transceiver
from ..parts.assembly import AssemblyType, Line, Occurrence, part_key
from ..parts.assembly import bom as _bom
from ..problems import Problem
from .device_faces import face_layout
from .module_bays import seated_modules
from .rack_cabling import Link, Seated, cabling_parts, cabling_problems, link_up, rack_cables
from .rack_equipment import (
    EQUIPMENT_STYLES,
    Equipment,
    PowerSpec,
    equipment,
    equipment_face,
    equipment_isometric,
    equipment_rear,
    equipment_side_style,
    isometric_box,
    isometric_point,
)
from .rack_products import RackProduct, rack_parts, rack_product
from .rack_products import check as _check_product
from .racks import Airflow, Device, DeviceType, Rack, RackError, roles
from .solids import Solid

__all__ = ["RACK_VIEWS", "Placed", "FittedRack", "fitted_racks", "fitted_rack",
           "fitted_elevation", "fitted_view", "fitted_views", "fitted_isometric",
           "fitted_solids", "fitted_to_netbox"]  # fmt: skip


# The role of each kind of part in spaces.racks, which colors it in a drawing.
_ROLES = {"compute": "server", "switch": "network", "power-shelf": "power",
          "battery-shelf": "power", "psu": "power", "bbu": "power"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Placed:
    """A piece of equipment in a rack: its lowest unit, counted from 1 at the bottom, what it
    draws (``load_w``, the equipment's own when left out), and its weight when the catalog has
    none."""

    unit: int
    item: Equipment
    load_w: float | None = None
    weight_kg: float | None = None
    name: str = ""

    @property
    def draws_w(self) -> float | None:
        """Its load, or the equipment's own; None when neither is known."""
        return self.item.load_w if self.load_w is None else self.load_w

    @property
    def weighs_kg(self) -> float | None:
        """Its weight, or the equipment's own; None when neither is known."""
        return self.item.weight_kg if self.weight_kg is None else self.weight_kg


@dataclass(frozen=True, slots=True)
class FittedRack:
    """A rack product with its equipment. ``unit`` is what positions count in, ``RU`` or
    ``OU``: the frame's own when left out. ``busbar_v`` is the voltage currents are worked out
    at. ``modules`` are its transceivers and ``links`` its cables (``spaces.rack_cabling``)."""

    product: RackProduct
    placed: tuple[Placed, ...] = ()
    name: str = ""
    slug: str = "fitted-rack"
    unit: str = ""
    busbar_v: float = 50.0
    modules: tuple[Seated, ...] = ()
    links: tuple[Link, ...] = ()
    source: str = ""

    def __post_init__(self):
        object.__setattr__(self, "placed", tuple(sorted(self.placed, key=lambda p: p.unit)))
        if not self.name:
            object.__setattr__(self, "name", self.product.name)
        if self.busbar_v <= 0:
            raise RackError("The busbar needs a voltage of more than 0 V.")
        self.product.frame.pitch(self.unit)
        for p in self.placed:
            p.item.size_mm()
            if p.unit != int(p.unit):
                raise RackError(f"{p.item.name}: give a whole unit, not {p.unit}.")

    def units(self, p: Placed) -> range:
        """The units a piece takes."""
        height = p.item.size_mm()[1]
        return range(p.unit, p.unit + self.product.frame.pitch(self.unit).units_for(height))

    @property
    def own_key(self) -> str:
        """The rack's own stable key: ``rack:mgx-1.2-example``."""
        return f"rack:{self.slug}"

    def label(self, p: Placed) -> str:
        """What a piece is called in this rack: its own name, else its label and unit."""
        return p.name or f"{p.item.label} {p.unit}"

    def key(self, p: Placed) -> str:
        """The stable key of a piece: ``rack:mgx-1.2-example/compute:10``."""
        return f"{self.own_key}/{p.item.kind}:{p.unit}"

    @property
    def front_mm(self) -> float:
        """How far behind the frame's front edge the equipment starts: on a two-post rack at its
        channel, behind the base's front leg, else behind an upright as drawn."""
        angle = self.product.frame.base_angle_mm
        return angle[1] if angle else _POST_MM

    def at_mm(self, p: Placed) -> tuple[float, float, float]:
        """The lower front left corner of a piece, in mm to the right, back and up from the
        rack's own."""
        f = self.product.frame
        z = _heights(self)[0] + (p.unit - 1) * f.pitch(self.unit).unit_mm
        x = (f.outer_width_mm - p.item.size_mm()[0]) / 2
        return round(x, 3), self.front_mm, round(z, 3)

    def frame_sizes_mm(self) -> tuple[float, float, float, float, float, float, float]:
        """The frame as the drawings and the 3D model draw it: its width, height and depth, an
        upright's width and depth, unit 1 over the floor (an allowance: it is not published), and
        the height of all the units."""
        f = self.product.frame
        side = (f.outer_width_mm - _opening(self)) / 2
        base, units = _heights(self)
        return (f.outer_width_mm, f.outer_height_mm, f.outer_depth_mm, side, _POST_MM, base,
                units)  # fmt: skip

    def cartridges_mm(self) -> list[tuple[float, float, float, float, float, float]]:
        """The interconnect cartridges behind the trays, up to two on each side of the busbar:
        the lower front left corner of each (right, back, up), then its width, depth and
        height. They stand against the trays, from the lowest one up, two and two about the
        busbar as in the MGX specification 1.2.0 (figures 81 and 82). Their places across the
        rack are schematic: closer together than there, clear of the wider manifold of the
        Open Rack V3."""
        trays = [p for p in self.placed if p.item.kind in ("compute", "switch") and p.item.ports]
        count = min(self.product.options.get("cartridge", 0), 4)
        if not count or not trays:
            return []
        w, h, d = equipment("interconnect-cartridge-27ru").size_mm()
        low = min((p for p in trays if p.item.kind == "compute"), default=trays[0],
                  key=lambda p: p.unit)  # fmt: skip
        z = self.at_mm(low)[2]
        back = _POST_MM + low.item.size_mm()[2]
        middle = self.product.frame.outer_width_mm / 2
        lefts = [middle + s for s in (-18 - w, 18, -18 - 2 * w, 18 + w)][:count]
        return [(round(x, 3), back, z, w, d, h) for x in sorted(lefts)]

    def free_units(self) -> list[int]:
        """The units with nothing in them."""
        taken = {u for p in self.placed for u in self.units(p)}
        return [u for u in range(1, self.product.frame.pitch(self.unit).count + 1)
                if u not in taken]  # fmt: skip

    def load_w(self) -> float:
        """What the equipment draws, leaving out what is not known."""
        return sum(p.draws_w or 0 for p in self.placed)

    def supply_w(self) -> float:
        """What the power shelves deliver with one module spare in each, leaving out what is
        not known."""
        return sum(p.item.supply_w or 0 for p in self.placed)

    def gear_kg(self) -> float:
        """The weight of the equipment, leaving out what is not known."""
        return sum(p.weighs_kg or 0 for p in self.placed)

    def connections(self) -> dict[str, int]:
        """What has to be connected to the equipment, counted by kind. The interconnect that
        comes with the rack is apart, in ``interconnect``."""
        out: Counter[str] = Counter()
        for p in self.placed:
            for c in p.item.connections:
                if c.kind != "interconnect":
                    out[c.kind] += c.quantity
        return dict(out)

    def interconnect(self) -> dict[str, int]:
        """The rack's own high-speed copper: its ``cartridges``, the blind-mate ``connectors``
        the trays plug into them with, and the differential ``pairs`` that run from the compute
        trays to the switches. Empty for a rack with no cartridges.

        >>> fitted_rack("mgx-1.2-cabled").interconnect()
        {'cartridges': 4, 'connectors': 108, 'pairs': 5184}
        """
        if not (cartridges := len(self.cartridges_mm())):
            return {}
        mates = [(p.item.kind, c) for p in self.placed for c in p.item.connections
                  if c.kind == "interconnect"]  # fmt: skip
        return {
            "cartridges": cartridges,
            "connectors": sum(c.quantity for _, c in mates),
            "pairs": sum(c.quantity * c.pairs for k, c in mates if k == "compute"),
        }

    def parts(self) -> tuple[Line, ...]:
        """The frame, its options, the equipment and its modules, the transceivers and the
        cables, as lines of an assembly."""
        counts: dict[Equipment, int] = {}
        for p in self.placed:
            counts[p.item] = counts.get(p.item, 0) + 1
        inside: Counter[Equipment] = Counter()
        for e, n in counts.items():
            for _, m in seated_modules(e):
                inside[replace(m, slug=m.slug.removesuffix("-upright"), width_mm=None,
                               height_mm=None)] += n  # fmt: skip
        return (*self.product.parts(), *(ln for e, n in counts.items() for ln in e.lines(n)),
                *(ln for m, n in inside.items() for ln in m.lines(n)),
                *cabling_parts(self))  # fmt: skip

    def assembly_type(self) -> AssemblyType:
        """The rack as a plain ``AssemblyType``."""
        return AssemblyType(f"generic:{self.slug}", self.name, "fitted-rack", self.parts())

    def bom(self, racks: int = 1) -> list[tuple]:
        """The bill of materials of ``racks`` of them, as ``parts.assembly.bom`` gives it."""
        return _bom([Occurrence("rack", self.assembly_type(), quantity=racks)])

    def as_rack(self, name: str = "") -> Rack:
        """The rack with its equipment as ``spaces.racks`` knows it, to place on a floor. Its rack
        type is the whole product: it has this rack's slug, so a saved floor still says which
        product stands there, and ``planning.fitted_hall`` counts a hall of them.

        Each piece is a device type with the weight and the load it has here; one that is not
        known is left out, so see ``check`` too.

        Parameters
        ----------
        name
            The rack's name on the floor.

        Returns
        -------
        Rack
            A rack with a device for each piece.

        Examples
        --------
        >>> rack = fitted_rack("mgx-1.2-example").as_rack("A01")
        >>> rack.rack_type.slug, rack.rack_type.outer_depth_mm, len(rack.devices)
        ('mgx-1.2-example', 1200.0, 41)
        """
        pitch = self.product.frame.pitch(self.unit)
        kind = replace(self.product.rack_type(pitch.unit), model=self.name, slug=self.slug,
                       source=self.source)  # fmt: skip
        types: dict[tuple, DeviceType] = {}
        used: Counter[str] = Counter()
        devices = []
        for p in self.placed:
            e, key = p.item, (p.item, p.draws_w, p.weighs_kg)
            if key not in types:
                used[e.slug] += 1  # the same part with another load is a type of its own
                slug = e.slug if used[e.slug] == 1 else f"{e.slug}-{used[e.slug]}"
                _, high, deep = e.size_mm()
                flow = cast("Airflow | None", e.airflow or None)
                types[key] = DeviceType(
                    e.name, pitch.units_for(high), airflow=flow,
                    depth_mm=deep, weight_kg=p.weighs_kg, maximum_draw=p.draws_w,
                    role=roles().get(_ROLES.get(e.kind, "")), slug=slug, source=e.source,
                    interfaces=e.ports)  # fmt: skip
            devices.append(Device(types[key], p.unit, name=p.name))
        return Rack(kind, devices, name)

    def busbar_current_a(self) -> list[float]:
        """The current in the busbar at the top of each unit, from unit 1 up, in A. Every
        power shelf is taken to carry an equal share of the load."""
        shelves = [p for p in self.placed if p.item.kind == "power-shelf"]
        if not shelves:
            return [0.0] * self.product.frame.pitch(self.unit).count
        share = self.load_w() / len(shelves)
        flow = [0.0] * (self.product.frame.pitch(self.unit).count + 1)
        for p in self.placed:
            net = share if p.item.kind == "power-shelf" else -(p.draws_w or 0)
            if p.unit < len(flow):
                flow[p.unit] += net
        out, total = [], 0.0
        for net in flow[1:]:
            total += net
            out.append(round(abs(total) / self.busbar_v, 1))
        return out

    def check(self) -> list[Problem]:
        """What is wrong with the rack: positions (``position``, ``overlap``), sizes (``width``,
        ``depth``), power (``power``, ``busbar``), its cabling
        (``rack_cabling.cabling_problems``), parts that don't say where their values come from
        (``source``), and what ``rack_products.check`` finds. Unknown outputs, loads and weights
        are warnings."""
        f, pitch = self.product.frame, self.product.frame.pitch(self.unit)
        out: list[Problem] = []
        seen: dict[int, int] = {}
        for i, p in enumerate(self.placed):
            w, _, d = p.item.size_mm()
            units = self.units(p)
            if p.item.floor_standing:
                out.append(Problem("position", f"{p.item.name} stands on the floor, not in a "
                                   "rack.", (i,)))  # fmt: skip
                continue
            if units[0] < 1 or units[-1] > pitch.count:
                out.append(Problem("position", f"{p.item.name} at {pitch.unit} {p.unit} takes "
                                   f"{len(units)}, outside the rack's 1 to {pitch.count}.",
                                   (i,), source=pitch.source))  # fmt: skip
            if clash := sorted({seen[u] for u in units if u in seen}):
                out.append(Problem("overlap", f"{p.item.name} at {pitch.unit} {p.unit} takes "
                                   f"{len(units)} and overlaps "
                                   f"{self.placed[clash[0]].item.name} at {pitch.unit} "
                                   f"{self.placed[clash[0]].unit}.", (*clash, i)))  # fmt: skip
            seen |= {u: i for u in units if u not in seen}
            if f.opening_width_mm is not None and w > f.opening_width_mm:
                out.append(Problem("width", f"{p.item.name} is {w:g} mm wide: the opening of "
                                   f"{f.name} is {f.opening_width_mm:g} mm.", (i,),
                                   source=f.source))  # fmt: skip
            if d > f.outer_depth_mm and not f.base_angle_mm:  # open at the rear
                out.append(Problem("depth", f"{p.item.name} is {d:g} mm deep: {f.name} is "
                                   f"{f.outer_depth_mm:g} mm.", (i,), source=f.source))  # fmt: skip
        out += self._power_problems()
        out += cabling_problems(self)
        for name in dict.fromkeys(p.item.name for p in self.placed if not p.item.source.strip()):
            at = tuple(i for i, p in enumerate(self.placed) if p.item.name == name)
            out.append(Problem("source", f"{name} has no source: say where its values come from.",
                               at))  # fmt: skip
        if unknown := self._unknown("weighs_kg", lambda p: True):
            out.append(Problem("weight", f"No weight given for {'; '.join(unknown)}: the load "
                               "leaves them out.", (), "warning"))  # fmt: skip
        taken = len({u for p in self.placed for u in self.units(p)})
        return out + _check_product(self.product, gear_kg=self.gear_kg(), units=taken,
                                    unit=self.unit)  # fmt: skip

    def _unknown(self, value: str, when) -> list[str]:
        """The names of the equipment with no ``value``, each once."""
        return list(dict.fromkeys(p.item.name for p in self.placed
                                  if when(p) and getattr(p, value) is None))  # fmt: skip

    def _power_problems(self) -> list[Problem]:
        out: list[Problem] = []
        load, supply = self.load_w(), self.supply_w()
        bar = rack_parts(self.product.frame.slug).get("busbar")
        if bar and bar.rating_a and "busbar" in self.product.options:
            most = max(self.busbar_current_a(), default=0.0)
            if most > bar.rating_a:
                out.append(Problem("busbar", f"The busbar carries {most:.0f} A at "
                                   f"{self.busbar_v:g} V: it is rated for {bar.rating_a:g} A.",
                                   ("busbar",), source=bar.type.source))  # fmt: skip
        shelves = [p for p in self.placed if p.item.kind == "power-shelf"]
        silent = list(dict.fromkeys(p.item.name for p in shelves if p.item.supply_w is None))
        if silent:
            out.append(Problem("power", f"No output given for {'; '.join(silent)}: the supply "
                               f"can't be checked against the load of {load / 1000:.1f} kW.",
                               (), "warning"))  # fmt: skip
        elif shelves and load > supply:
            out.append(Problem("power", f"The equipment draws {load / 1000:.1f} kW and the power "
                               f"shelves deliver {supply / 1000:.1f} kW with one module "
                               "spare in each."))  # fmt: skip
        if dark := self._unknown("draws_w", lambda p: p.item.kind in ("compute", "switch")):
            out.append(Problem("power", f"No load given for {'; '.join(dark)}: the total leaves "
                               "them out.", (), "warning"))  # fmt: skip
        return out


def _cabled(rack: FittedRack, names: tuple) -> FittedRack:
    """The rack with the transceivers and cables its rows give."""
    modules = [Seated(f"{p.unit}/{cage}", transceiver(m["transceiver"]))
               for m in rows("fitted_racks", "module") if m["rack"] in names
               for p in rack.placed if p.item.slug == m["item"]
               for cage in m["cages"]]  # fmt: skip
    rack = replace(rack, modules=tuple(modules))
    for c in rows("fitted_racks", "patch"):
        if c["rack"] not in names:
            continue
        near = [f"{p.unit}/{n}" for p in rack.placed if p.item.slug == c["item"]
                for n in c["ports"]]  # fmt: skip
        far = [""] * len(near)
        if "to_item" in c:
            taken = {k.b for k in rack.links}
            free = [ref for p in rack.placed if p.item.slug == c["to_item"]
                    for t in p.item.ports if not t.cage for n in t.names()
                    if (ref := f"{p.unit}/{n}") not in taken]  # fmt: skip
            far = free[: len(near)]
        rack = link_up(rack, zip(near, far, strict=True), c["cable"], stock=c.get("stock", ""),
                       length_m=c.get("length_m"), to=c.get("to", ""))  # fmt: skip
    return rack


@cache
@read_only
def fitted_racks() -> dict[str, FittedRack]:
    """The racks in ``data/fitted_racks.toml``, by slug.

    >>> list(fitted_racks())
    ['mgx-1.2-example', 'mgx-1.2-cabled']
    """
    out: dict[str, FittedRack] = {}
    for r in rows("fitted_racks", "rack"):
        mine = (r.get("like"), r["slug"])
        options = {o["kind"]: o["quantity"] for o in rows("fitted_racks", "option")
                   if o["rack"] in mine}  # fmt: skip
        product = rack_product(r["frame"], options)
        placed = []
        for p in rows("fitted_racks", "place"):
            if p["rack"] not in mine:
                continue
            item = equipment(p["item"])
            step = product.frame.pitch().units_for(item.size_mm()[1])
            placed += [Placed(p["unit"] + i * step, item, p.get("load_w"))
                       for i in range(p["quantity"])]  # fmt: skip
        rack = FittedRack(product, tuple(placed), r["name"], r["slug"], busbar_v=r["busbar_v"],
                          source=r["source"])  # fmt: skip
        out[r["slug"]] = _cabled(rack, mine)
    return out


def fitted_rack(slug: str) -> FittedRack:
    """One fitted rack, by slug."""
    try:
        return fitted_racks()[slug]
    except KeyError:
        raise RackError(f"No fitted rack “{slug}”: use {', '.join(fitted_racks())}.") from None


_STYLES = EQUIPMENT_STYLES | {
    "frame": Style(layer="equipment", fill="#898781", stroke=INK, width=1.5),
    "frame-side": Style(layer="equipment", fill="#6b6964", stroke=INK, width=1.0),
    "frame-top": Style(layer="equipment", fill="#a9a8a1", stroke=INK, width=1.0),
    "slot": Style(layer="equipment", stroke="#c3c2b7", width=0.8),
    "number": Style(layer="equipment/labels", color="#ffffff"),
    "floor": Style(layer="equipment", stroke="#52514e", width=2.0),
    "note": Style(layer="notes", color=MUTED),
    "hidden": Style(layer="equipment", stroke=INK, width=1.0, dash=True),
}

_MANIFOLD_MM = 50.8  # a manifold's width: rack_equipment's blind-mate-manifold


def _heights(rack: FittedRack) -> tuple[float, float]:
    """The bottom of unit 1 over the floor and the height of all the units, by the allowance
    ``rack_products.product_elevation`` uses."""
    f = rack.product.frame
    return f.first_unit_mm, f.pitch(rack.unit).height_mm


def _opening(rack: FittedRack) -> float:
    return rack.product.frame.opening_width_mm or 450.0


RACK_VIEWS = ("front", "rear", "left", "right", "plan", "isometric")
"""The views ``fitted_view`` draws."""
_POST_MM = 50.0  # an upright's depth as drawn


def _drawing(rack: FittedRack, view: str) -> Drawing:
    return Drawing(units="mm", title=f"{rack.name}, {view}",
                   desc=f"{rack.name} with {len(rack.placed)} pieces of equipment, {view}.",
                   font=30.0, stroke=1.0, styles=dict(_STYLES),
                   layers=standard_layers())  # fmt: skip


def _whole(rack: FittedRack, items: list) -> Group:
    """The rack, or a piece of its picture, as one part."""
    return Group(tuple(items), title=rack.name,
                 meta=Meta.of(rack.own_key, "rack", type=rack.product.slug))  # fmt: skip


def _part(rack: FittedRack, role: str, n: int, *shapes, name: str = "") -> Group:
    """A piece of the rack itself, by its role and number: an upright, the busbar."""
    return Group(shapes, title=name or role.replace("-", " "),
                 meta=Meta.of(part_key(rack.own_key, role, n), role))  # fmt: skip


def _device(rack: FittedRack, p: Placed) -> Meta:
    pitch = rack.product.frame.pitch(rack.unit)
    return Meta.of(rack.key(p), "device", name=rack.label(p), type=p.item.slug,
                   position=f"{pitch.unit} {p.unit}")  # fmt: skip


def _face_items(rack: FittedRack, rear: bool, x: float = 0.0, loads: bool = False) -> list:
    """The front or the rear of the rack with its top left corner at ``x``, 0: the rack as one
    group with its parts in it, and with ``loads`` what each piece draws, beside it."""
    f, pitch = rack.product.frame, rack.product.frame.pitch(rack.unit)
    w, h, side = f.outer_width_mm, f.outer_height_mm, (f.outer_width_mm - _opening(rack)) / 2
    base, units = _heights(rack)
    bottom = h - base
    # Uprights are numbered from the left as you stand at the front.
    posts = (2, 1) if rear else (1, 2)
    frame = [
        _part(rack, "upright", posts[0], Rect(x, 0, side, h, style="frame")),
        _part(rack, "upright", posts[1], Rect(x + w - side, 0, side, h, style="frame")),
        _part(rack, "top", 1, Rect(x, 0, w, min(bottom - units, 60.0), style="frame")),
        _part(rack, "base", 1, Rect(x, bottom, w, base if f.base_angle_mm else min(base, 60.0),
                                    style="frame")),
    ]  # fmt: skip
    # Units are numbered on the left upright, as you stand at that face.
    scale: list = []
    for n in range(pitch.count):
        y = bottom - n * pitch.unit_mm
        scale.append(Stroke(x + side, y, x + w - side, y, style="slot"))
        scale.append(Text(x + side / 2, y - pitch.unit_mm / 2, f"{n + 1}", min(22.0, side * 0.6),
                          style="number"))  # fmt: skip
    items: list = [*frame, _part(rack, "units", 1, *scale)]
    covered = rear and bool(rack.cartridges_mm())
    blocks = Blocks(EQUIPMENT_STYLES)
    notes = []
    for p in rack.placed:
        gw, gh, _ = p.item.size_mm()
        top = bottom - (p.unit - 1) * pitch.unit_mm - gh
        seated = frozenset() if rear else frozenset(
            s.cage.partition("/")[2] for s in rack.modules
            if s.cage.partition("/")[0] == str(p.unit))  # fmt: skip

        def drawn(key: str, p: Placed = p, seated: frozenset = seated) -> list:
            if not rear:
                return equipment_face(p.item, seated=seated, key=key, blocks=blocks)
            hidden = "interconnect " if covered else "\0"  # behind the cartridges
            return [i for i in equipment_rear(p.item, key=key)
                    if not (getattr(i, "title", None) or "").startswith(hidden)]  # fmt: skip

        items.append(blocks.place(f"{p.item.slug}-{'rear' if rear else 'front'}", drawn,
                                  (x + (w - gw) / 2, top), _device(rack, p), title=rack.label(p),
                                  like=(p.item, seated)))  # fmt: skip
        if loads and p.draws_w:
            notes.append(Text(x + w + 24, top + gh / 2, f"{p.draws_w / 1000:g} kW", 24,
                              anchor="start", style="note"))  # fmt: skip
    if rear:
        for i, (cx, _, cz, cw, _, ch) in enumerate(rack.cartridges_mm(), 1):
            items.append(_part(rack, "cartridge", i, Rect(
                x + w - cx - cw, h - cz - ch, cw, ch, style="switch-side"),
                name="interconnect cartridge"))  # fmt: skip
    if rear and "busbar" in rack.product.options:
        items.append(_part(rack, "busbar", 1, Rect(x + w / 2 - 17.5, bottom - units, 35, units,
                                                   style="copper")))  # fmt: skip
    if rear:  # schematic places, numbered from the left as you stand at the front
        for i in range(min(rack.product.options.get("manifold", 0), 2)):
            at = x + w - side - 8 - _MANIFOLD_MM if i == 0 else x + side + 8
            items.append(_part(rack, "manifold", i + 1, Rect(
                at, bottom - units, _MANIFOLD_MM, units, style="cooling-front")))  # fmt: skip
    return [_whole(rack, items), *notes]


def _side_items(rack: FittedRack, view: str, x: float = 0.0) -> list:
    """A side of the rack, without its panel, with its top left corner at ``x``, 0. Seen from
    the right the front is on the left, and the other way round."""
    f, pitch = rack.product.frame, rack.product.frame.pitch(rack.unit)
    h, deep = f.outer_height_mm, f.outer_depth_mm
    base, units = _heights(rack)
    bottom = h - base

    def box(front: float, y: float, wide: float, high: float, style: str) -> Rect:
        """A box that starts ``front`` mm behind the rack's front."""
        at = front if view == "right" else deep - front - wide
        return Rect(x + at, y, wide, high, style=style)

    items: list = []
    if not f.base_angle_mm:
        items = [
            _part(rack, "top", 1, box(0, 0, deep, min(bottom - units, 60.0), "frame")),
            _part(rack, "base", 1, box(0, bottom, deep, min(base, 60.0), "frame")),
        ]
    for p in rack.placed:
        _, gh, gd = p.item.size_mm()
        top = bottom - (p.unit - 1) * pitch.unit_mm - gh
        items.append(Group((box(rack.front_mm, top, gd, gh, equipment_side_style(p.item)),),
                           title=rack.label(p), meta=_device(rack, p)))  # fmt: skip
    for i, (_, front, up, _, thick, high) in enumerate(rack.cartridges_mm()[:1], 1):
        items.append(_part(rack, "cartridge", i, box(front, h - up - high, thick, high,
                                                     "switch-side"),
                           name="interconnect cartridges"))  # fmt: skip
    near = 2 if view == "right" else 1  # the upright on this side
    if f.base_angle_mm:
        for role, n, (_, y, z), (_, thick, high) in _two_post_parts(rack):
            if role != "upright" or n == near:
                items.append(_part(rack, role, n, box(y, h - z - high, thick, high, "frame")))
        return [_whole(rack, items)]
    items.append(_part(rack, "upright", near, box(0, 0, _POST_MM, h, "frame"),
                       box(deep - _POST_MM, 0, _POST_MM, h, "frame")))  # fmt: skip
    return [_whole(rack, items)]


def _two_post_parts(rack: FittedRack) -> list[tuple[str, int, tuple, tuple]]:
    """A two-post rack's metal, back to front: the role and number of each piece, its lower
    front left corner and its size. The boxes of one angle share a number."""
    boxes = rack.product.frame.two_post_boxes()
    middle = rack.product.frame.outer_depth_mm / 2
    out = []
    for name, at, size in boxes:
        # Uprights are numbered from the left, the rest from the front.
        first = at[0] < size[0] if name == "upright" else at[1] < middle
        out.append((name.replace(" ", "-"), 1 if first else 2, at, size))
    return out


def frame_parts(rack: FittedRack) -> list[tuple[str, str, list[tuple[tuple, tuple]]]]:
    """The metal of the rack itself, piece by piece: its key, its name and its boxes, each the
    lower front left corner (right, back and up, mm) and the width, depth and height. An upright is
    a rack's whole left or right side, one post or two.

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    list[tuple[str, str, list[tuple[tuple, tuple]]]]
        The pieces.

    Examples
    --------
    >>> [key for key, _, _ in frame_parts(fitted_rack("mgx-1.2-example"))]
    ['rack:mgx-1.2-example/base:1', 'rack:mgx-1.2-example/upright:1', \
'rack:mgx-1.2-example/upright:2', 'rack:mgx-1.2-example/top:1']
    """
    w, h, deep, side, post, base, units = rack.frame_sizes_mm()
    top = base + units
    pieces = _two_post_parts(rack) or [
        ("base", 1, (0, 0, 0), (w, deep, base)),
        *(("upright", n, (x, y, base), (side, post, units))
          for n, x in ((1, 0), (2, w - side)) for y in (0, deep - post)),
        ("top", 1, (0, 0, top), (w, deep, h - top)),
    ]  # fmt: skip
    found: dict[str, tuple[str, list]] = {}
    for role, n, at, size in pieces:
        key = part_key(rack.own_key, role, n)
        found.setdefault(key, (role.replace("-", " ").capitalize(), []))[1].append((at, size))
    return [(key, name, boxes) for key, (name, boxes) in found.items()]


def _plan_items(rack: FittedRack, x: float = 0.0, y: float = 0.0) -> list:
    """The rack from above with its top left corner at ``x``, ``y``: its footprint, the front at
    the lower edge, its uprights, and the outline of the largest piece under its top."""
    f = rack.product.frame
    w, deep, side = f.outer_width_mm, f.outer_depth_mm, (f.outer_width_mm - _opening(rack)) / 2
    items: list = [_part(rack, "top", 1, Rect(x, y, w, deep, style="frame-top"))]
    items += [_part(rack, role, n, Rect(x + a, y + deep - b - thick, wide, thick, style="frame"))
              for role, n, (a, b, _), (wide, thick, _) in _two_post_parts(rack)
              if role == "upright"]  # fmt: skip
    if not f.base_angle_mm:
        items += [_part(rack, "upright", n, *(Rect(x + a, y + b, side, _POST_MM, style="frame")
                                              for b in (0, deep - _POST_MM)))
                  for n, a in ((1, 0), (2, w - side))]  # fmt: skip
    if rack.placed:
        gw = max(p.item.size_mm()[0] for p in rack.placed)
        gd = max(p.item.size_mm()[2] for p in rack.placed)
        items.append(Rect(x + (w - gw) / 2, y + deep - rack.front_mm - gd, gw, gd, style="hidden",
                          title="equipment below"))  # fmt: skip
    items.append(Text(x + w / 2, y + deep - 100, "FRONT", 36, style="gear-label", halo="#ffffff"))
    return [_whole(rack, items)]


def fitted_elevation(rack: FittedRack, *, loads: bool = True) -> Drawing:
    """The front of the rack at full size in mm, with its units numbered on its upright, every
    piece at its published size and, with ``loads``, what each draws beside it."""
    f, pitch = rack.product.frame, rack.product.frame.pitch(rack.unit)
    w, h = f.outer_width_mm, f.outer_height_mm
    base, units = _heights(rack)
    bottom = h - base
    d = _drawing(rack, "front")
    d.add(
        *_face_items(rack, rear=False, loads=loads),
        Stroke(-80, h, w + 80, h, style="floor"),
        Dim(0, 0, w, 0, f"{w:g}", 70, layer="equipment/dimensions"),
        Dim(w, 0, w, h, f"{h:g}", 220, vertical=True, layer="equipment/dimensions"),
        Dim(0, bottom - units, 0, bottom, f"{pitch.count} {pitch.unit} × {pitch.unit_mm:g} = "
            f"{units:g}", -90, vertical=True, layer="equipment/dimensions"),
        Text(w / 2, h + 70, rack.name, 34.0),
        Text(w / 2, h + 120, f"Equipment load {rack.load_w() / 1000:.1f} kW", 26, style="note"),
    )  # fmt: skip
    return d.fit(40)


def fitted_view(rack: FittedRack, view: str = "front") -> Drawing:
    """One view of the rack at full size in mm: ``front``, ``rear``, ``left`` or ``right`` side
    without its panel, ``plan`` or ``isometric``."""
    if view == "front":
        return fitted_elevation(rack)
    if view == "isometric":
        return fitted_isometric(rack)
    f = rack.product.frame
    w, h, deep = f.outer_width_mm, f.outer_height_mm, f.outer_depth_mm
    d = _drawing(rack, view)
    if view == "rear":
        across, down, items = w, h, _face_items(rack, rear=True)
    elif view in ("left", "right"):
        across, down, items = deep, h, _side_items(rack, view)
    elif view == "plan":
        across, down, items = w, deep, _plan_items(rack)
    else:
        raise RackError(f"No view “{view}”: use {', '.join(RACK_VIEWS)}.")
    d.add(
        *items,
        Dim(0, 0, across, 0, f"{across:g}", 70, layer="equipment/dimensions"),
        Dim(across, 0, across, down, f"{down:g}", 90, vertical=True,
            layer="equipment/dimensions"),
        Text(across / 2, down + 70, f"{rack.name}, {view}", 34.0),
    )  # fmt: skip
    return d.fit(40)


def fitted_views(rack: FittedRack) -> Drawing:
    """Every flat view of the rack and an isometric one on one drawing, at full size in mm: the
    left side, front, right side and rear in a row on the floor, with the plan over the front."""
    f = rack.product.frame
    w, h, deep = f.outer_width_mm, f.outer_height_mm, f.outer_depth_mm
    gap = 260.0
    d = _drawing(rack, "all views")
    row = (("LEFT SIDE", -gap - deep, deep, _side_items(rack, "left", -gap - deep)),
           ("FRONT", 0.0, w, _face_items(rack, rear=False)),
           ("RIGHT SIDE", w + gap, deep, _side_items(rack, "right", w + gap)),
           ("REAR", w + 2 * gap + deep, w,
            _face_items(rack, True, w + 2 * gap + deep)))  # fmt: skip
    for name, x, wide, items in row:
        d.add(*items, Stroke(x - 60, h, x + wide + 60, h, style="floor"),
              Text(x + wide / 2, h + 80, name, 44, style="note"))  # fmt: skip
    solid = fitted_isometric(rack, title=False)
    box = solid.bounds()
    if box:
        dx, dy = w + 2 * gap - box[0], -gap * 0.6 - box[3]
        d.add(Group(tuple(solid.items), translate(dx, dy)))
    top_y = -gap - deep
    d.add(
        *_plan_items(rack, 0, top_y),
        Text(w / 2, top_y - 160, "PLAN", 44, style="note"),
        Dim(0, top_y, w, top_y, f"{w:g}", 60, layer="equipment/dimensions"),
        Dim(0, top_y, 0, top_y + deep, f"{deep:g}", -60, vertical=True,
            layer="equipment/dimensions"),
        Dim(-gap - deep, 0, -gap - deep, h, f"{h:g}", -80, vertical=True,
            layer="equipment/dimensions"),
        Text(-gap - deep, top_y - 60, rack.name, 64, anchor="start"),
        Text(-gap - deep, top_y + 40, f"Equipment load {rack.load_w() / 1000:.1f} kW", 44,
             anchor="start", style="note"),
    )  # fmt: skip
    return d.fit(60)


def fitted_isometric(rack: FittedRack, *, title: bool = True) -> Drawing:
    """The rack in isometric view, from the front, the right and above, without side panels:
    its uprights, base and top, and every piece as a solid at its published size."""
    f = rack.product.frame
    w, h, deep = f.outer_width_mm, f.outer_height_mm, f.outer_depth_mm
    side = (w - _opening(rack)) / 2
    base, _ = _heights(rack)
    pitch = f.pitch(rack.unit)
    d = _drawing(rack, "isometric")
    faces = ("frame", "frame-side", "frame-top")
    foot = min(base, 60.0)

    def solid(role: str, n: int, size: tuple, at: tuple) -> Group:
        return _part(rack, role, n, *isometric_box(size, at, faces))

    def posts(y: float) -> list:
        size = (side, h - 60 - base, _POST_MM)
        return [solid("upright", n, size, (x, y, base)) for n, x in ((1, 0), (2, w - side))]

    # Back to front, bottom to top, so nearer parts cover farther ones.
    two = [(at[1], solid(role, n, (wide, high, thick), at))
           for role, n, at, (wide, thick, high) in _two_post_parts(rack)]  # fmt: skip
    middle = f.outer_depth_mm / 2
    items: list = (
        [i for y, i in two if y >= middle]
        if two
        else [solid("base", 1, (w, foot, deep), (0, 0, base - foot)), *posts(deep - _POST_MM)]
    )
    blocks = Blocks(EQUIPMENT_STYLES)
    for p in rack.placed:

        def drawn(key: str, p: Placed = p) -> list:
            return equipment_isometric(p.item, key=key, blocks=blocks)

        at = (w - p.item.size_mm()[0]) / 2, rack.front_mm, base + (p.unit - 1) * pitch.unit_mm
        items.append(blocks.place(f"{p.item.slug}-isometric", drawn, isometric_point(*at),
                                  _device(rack, p), title=rack.label(p),
                                  like=p.item))  # fmt: skip
    items += (
        [i for y, i in two if y < middle]
        if two
        else [*posts(0), solid("top", 1, (w, 60, deep), (0, 0, h - 60))]
    )
    d.add(_whole(rack, items))
    box = d.bounds()
    if box and title:
        d.add(Text((box[0] + box[2]) / 2, box[3] + 60, rack.name, 40.0))
    return d.fit(40)


def fitted_solids(rack: FittedRack) -> list[Solid]:
    """The rack's outline and every piece in it as boxes, in mm from the rack's lower front left
    corner: x to the right, y to the back and z up, the frame ``spaces.solids`` uses for a rack
    that faces south.

    >>> [frame, *gear] = fitted_solids(fitted_rack("mgx-1.2-example"))
    >>> frame.size, len(gear)
    ((600.0, 1200.0, 2286.0), 41)
    """
    f = rack.product.frame
    out = [Solid(f"rack:{rack.slug}", "rack", rack.name, "box",
                 size=(f.outer_width_mm, f.outer_depth_mm, f.outer_height_mm))]  # fmt: skip
    for p in rack.placed:
        w, h, d = p.item.size_mm()
        out.append(Solid(rack.key(p), p.item.kind,
                         p.name or p.item.name, "box", origin=rack.at_mm(p),
                         size=(float(w), float(d), float(h)),
                         attributes=(("unit", str(p.unit)),
                                     ("part", p.item.slug))))  # fmt: skip
    return out


_WIDTHS_IN = {600.0: 21, 1200.0: 23}  # NetBox has 10, 19, 21 and 23 in: the nearest it takes
_POWER_KINDS = {"ac-power": "AC{n}", "hvdc-power": "HVDC{n}", "busbar": "Busbar"}


def _input_for(e: Equipment, kind: str) -> PowerSpec | None:
    """The power that comes in by a kind of connection."""
    if kind not in _POWER_KINDS:
        return None
    return next((p for p in e.power_in or () if (p.supply == "ac") == (kind == "ac-power")), None)


def _module_type(m: Equipment) -> dict[str, Any]:
    row: dict[str, Any] = {"manufacturer": "generic", "model": m.name}
    if m.purpose:
        row["description"] = m.purpose
    if m.airflow:
        row["airflow"] = m.airflow
    if m.weight_kg is not None:
        row.update(weight=m.weight_kg, weight_unit="kg")
    return row


def _control_templates(e: Equipment, owner: dict[str, str], prefix: str = "") -> list[dict]:
    return [{**owner, "name": f"{prefix}{n}", "type": c.type, "description": c.carries}
            for c in e.controls for n in c.names()]  # fmt: skip


# NetBox refuses a value for a custom field it does not have, so the records define the two used.
_FIELDS = {
    "unit_mm": ("Unit height (mm)", "decimal", "dcim.racktype",
                "Height of one rack unit: 44.45 mm, or 48 mm in an Open Rack"),
    NETBOX_FIELD: ("ictdesign assembly", "text", "dcim.cable",
                   "The cable assembly, as ictdesign.cabling.build reads it"),
}  # fmt: skip


def fitted_to_netbox(rack: FittedRack, name: str, site: str, *, status: str = "planned",
                     power_panel: str = "") -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """The rack and everything in it as NetBox objects, in the order they are created, in the
    shape of its REST API: ``custom_fields``, ``manufacturers``, ``rack_types``,
    ``device_types``, ``module_types``, ``power_port_templates``, ``console_port_templates``,
    ``interface_templates``, ``module_bay_templates``, ``racks``, ``device_roles``, ``devices``,
    ``modules``, ``cables`` and ``power_feeds``. They refer to each other by slug, model or name,
    as ``spaces.netbox.to_netbox`` does.

    Units are the rack's own: NetBox counts positions and has no unit height, so a rack of 44 OU
    is 44 units high, with the unit in custom field ``unit_mm``, which ``custom_fields`` defines.
    A device type is the part in those units, and its slug ends in the unit. NetBox has no rail
    width for an Open Rack Wide, so it gets the widest, 23 in. Send the data with pynetbox or the
    REST API: this only shapes it.

    The kind of power goes in each power port's description, as NetBox has no field for it there,
    and in ``power_feeds``: with a ``power_panel``, one feed for each input from outside the rack
    (supply, phase, voltage, amperage), left out without one, because a feed needs its panel.
    ``console_port_templates`` are the RS-485 and signal jacks, which are no network interfaces.
    A module's own ports hang on its ``module_type``, and ``{module}`` in their names is where
    NetBox puts the bay's position. A cable that leaves the rack is not in ``cables``: it has no
    far end yet.

    >>> data = fitted_to_netbox(fitted_rack("mgx-1.2-example"), "R01", "hall-1")
    >>> [(k, len(v)) for k, v in data.items() if k in ("device_types", "racks", "devices")]
    [('device_types', 4), ('racks', 1), ('devices', 41)]
    >>> data["devices"][6]["name"], data["devices"][6]["position"]
    ('R01-compute-10', 10)
    """
    f, pitch = rack.product.frame, rack.product.frame.pitch(rack.unit)
    suffix = pitch.unit.lower()
    rack_type = {
        "manufacturer": "generic", "model": f.name, "slug": f"{f.slug}-{suffix}",
        "form_factor": f.form_factor, "u_height": pitch.count, "starting_unit": 1,
        "desc_units": False, "outer_width": round(f.outer_width_mm),
        "width": 19 if _opening(rack) <= 450 else _WIDTHS_IN.get(f.outer_width_mm, 19),
        "outer_height": round(f.outer_height_mm), "outer_depth": round(f.outer_depth_mm),
        "outer_unit": "mm", "max_weight": round(f.load_kg), "weight_unit": "kg",
        "custom_fields": {"unit_mm": pitch.unit_mm},
    }  # fmt: skip
    items = list(dict.fromkeys(p.item for p in rack.placed))
    loads: dict[Equipment, float] = {}
    for p in rack.placed:
        if p.draws_w is not None:
            loads[p.item] = max(loads.get(p.item, 0), p.draws_w)
    types, ports, bays, interfaces = [], [], [], []
    consoles: list[dict[str, Any]] = []
    modules: dict[str, dict[str, Any]] = {}
    for e in items:
        slug = f"{e.slug}-{suffix}"
        row: dict[str, Any] = {"manufacturer": "generic", "model": e.name, "slug": slug,
                               "u_height": pitch.units_for(e.size_mm()[1]),
                               "is_full_depth": True}  # fmt: skip
        if e.weight_kg is not None:
            row.update(weight=e.weight_kg, weight_unit="kg")
        if e.airflow:
            row["airflow"] = e.airflow
        if e.purpose:
            row["description"] = e.purpose
        types.append(row)
        seated = seated_modules(e)
        for _, m in seated:
            if m.name not in {r["model"] for r in modules.values()}:
                modules[m.slug] = _module_type(m)
                ports += [{"module_type": m.name, "name": f"{m.label} {{module}}", "type": "other",
                           "description": p.text()} for p in m.power_in or ()]  # fmt: skip
        for c in e.connections:
            if c.kind not in _POWER_KINDS or (c.kind == "busbar" and e.kind == "power-shelf"):
                continue  # NetBox has no pipe ports, and a power shelf feeds the busbar
            if c.kind == "ac-power" and any(m.power_in for _, m in seated):
                continue  # each power supply in a bay brings its own inlet
            for n in range(1, c.quantity + 1):
                port: dict[str, Any] = {"device_type": slug, "type": "other",
                                        "name": _POWER_KINDS[c.kind].format(n=n)}  # fmt: skip
                spec = _input_for(e, c.kind)
                if c.kind == "busbar" and e in loads:
                    port["maximum_draw"] = round(loads[e])
                elif spec and spec.power_w is not None:
                    port["maximum_draw"] = round(spec.power_w)
                if spec:
                    port["description"] = spec.text()
                ports.append(port)
        interfaces += [{"device_type": slug, "name": f"interconnect{n}", "type": "other",
                        "mgmt_only": False,
                        "description": f"{c.pairs} differential pairs to the {c.to}, blind mate"}
                       for c in e.connections if c.kind == "interconnect"
                       for n in range(1, c.quantity + 1)]  # fmt: skip
        consoles += _control_templates(e, {"device_type": slug})
        for t in e.ports:
            interfaces += [{"device_type": slug, "name": n, "type": t.type,
                            "mgmt_only": t.mgmt_only} for n in t.names()]  # fmt: skip
            bays += [{"device_type": slug, "name": c, "position": c} for c in t.cages()]
        if not e.holds:  # drive bays and card slots
            for bay, at in face_layout(e).places("bay").items():
                bays.append({"device_type": slug, "name": bay, "position": bay})
                if at.takes:
                    bays[-1]["description"] = f"Takes: {', '.join(at.takes)}"
        for m, n in e.holds:
            if m.slug not in modules:
                modules[m.slug] = _module_type(m)
                own = {"module_type": m.name}
                consoles += _control_templates(m, own, f"{m.label} {{module}} ")
                ports += [{**own, "name": f"{m.label} {{module}}", "type": "other",
                           "description": p.text()} for p in m.power_in or ()]  # fmt: skip
            bays += [{"device_type": slug, "name": f"{m.label} {i}", "position": str(i)}
                     for i in range(1, n + 1)]  # fmt: skip
    for s in rack.modules:
        modules.setdefault(s.transceiver.slug, {
            "manufacturer": "generic", "model": s.transceiver.name,
            "part_number": s.transceiver.part_number})  # fmt: skip
    roles = {e.kind: {"name": e.kind.replace("-", " ").capitalize(), "slug": e.kind}
             for e in items}  # fmt: skip
    devices, fitted = [], []
    named: dict[str, str] = {}
    for p in rack.placed:
        device = p.name or f"{name}-{p.item.kind}-{p.unit}"
        named[str(p.unit)] = device
        devices.append({"name": device, "site": site, "rack": name, "role": p.item.kind,
                        "device_type": f"{p.item.slug}-{suffix}", "position": p.unit,
                        "face": "front", "status": status})  # fmt: skip
        fitted += [{"device": device, "module_bay": f"{m.label} {i}", "module_type": m.name,
                    "status": status} for m, n in p.item.holds
                   for i in range(1, n + 1)]  # fmt: skip
        fitted += [{"device": device, "module_bay": at.name, "module_type": m.name,
                    "status": status} for at, m in seated_modules(p.item)]  # fmt: skip
    for s in rack.modules:
        unit, _, cage = s.cage.partition("/")
        fitted.append({"device": named[unit], "module_bay": cage,
                       "module_type": s.transceiver.name, "status": status})  # fmt: skip
    cables = [c.to_netbox() for c in rack_cables(rack, named)]
    feeds = [{"power_panel": power_panel, "name": f"{named[str(p.unit)]}-{port}", "rack": name,
              "status": status, "type": "primary", **spec.to_netbox()}
             for p in rack.placed for c in p.item.connections if c.kind != "busbar"
             if (spec := _input_for(p.item, c.kind)) and power_panel
             for port in (_POWER_KINDS[c.kind].format(n=n)
                          for n in range(1, c.quantity + 1))]  # fmt: skip
    used = {f: _FIELDS[f] for r in (rack_type, *cables) for f in r.get("custom_fields", ())}
    return {
        "custom_fields": [
            {"name": f, "label": label, "type": kind, "object_types": [what], "description": says}
            for f, (label, kind, what, says) in used.items()],
        "manufacturers": [{"name": "Generic", "slug": "generic"}],
        "rack_types": [rack_type], "device_types": types, "module_types": list(modules.values()),
        "power_port_templates": ports, "console_port_templates": consoles,
        "interface_templates": interfaces,
        "module_bay_templates": bays, "racks": [{"name": name, "site": site, "status": status,
                   "rack_type": rack_type["slug"]}],
        "device_roles": list(roles.values()), "devices": devices, "modules": fitted,
        "cables": cables, "power_feeds": feeds,
    }  # fmt: skip

"""What fastens the devices of a rack to it, and the rack with everything in it as one assembly:
screws and cage nuts, rail kits, brackets (#519, phase 5).

A rack of ``spaces.racks`` says which devices stand where. ``rack_mounting`` counts what each
needs, from the rules in ``data/assemblies_racks.toml``: screws for a panel, with a cage nut
behind each on square-hole rails; a rail kit for a full-depth device between four posts; a pair
of brackets in an Open Rack.

>>> from .racks import Device, Rack, device_type
>>> from .rack_products import rack_product
>>> cabinet = rack_product("cabinet-42u", {"front-door": 1, "rear-door": 1, "side-panel": 2})
>>> rack = Rack(cabinet.rack_type(), [
...     Device(device_type("patch-panel-48-2u"), 41, name="PP-1"),
...     Device(device_type("switch-48-1u"), 40, name="SW-1"),
...     Device(device_type("server-2u"), 10, name="SRV-1")], name="A01")
>>> for device, lines in rack_mounting(rack).items():
...     print(device, [(ln.part.kind, ln.quantity) for ln in lines])
PP-1 [('cage-nut', 4), ('screw', 4)]
SW-1 [('cage-nut', 4), ('screw', 4)]
SRV-1 [('rail-kit', 1)]

``filled_rack`` adds the devices and their hardware to the product, as an assembly that
``parts.assembly`` counts and explodes like any other:

>>> from ..parts.assembly import Occurrence, bom
>>> for quantity, unit, slug, name, level in bom([Occurrence("rack:A01",
...         filled_rack(rack, cabinet))], levels=("accessory", "hardware")):
...     print(quantity, name)
4 Leveling foot
4 Caster
1 Front door, perforated, with its bonding strap
1 Rear door, perforated and split, with its bonding straps
2 Side panel, with its bonding strap
1 Equipment rail kit, pair, with its screws
8 Cage nut, M6
8 Equipment mounting screw, M6, with washer

``mounting_to_netbox`` writes the kits as NetBox inventory items of their devices.
"""

from __future__ import annotations

from collections import Counter
from functools import cache
from math import ceil
from typing import Any, cast

from .._frozen import read_only
from ..data import rows
from ..parts.assembly import AssemblyType, Line, PartType
from .rack_products import RackFrame, RackProduct, rack_frame, rack_frames, rack_parts
from .racks import OPEN_U_MM, Device, DeviceType, Rack, RackError, RackType

__all__ = ["mounting", "rack_mounting", "filled_rack", "mounting_to_netbox"]


@cache
@read_only
def _rules() -> dict[str, dict[str, Any]]:
    return {r["rails"]: r for r in rows("assemblies_racks", "mounting")}


def _frame_of(rack_type: RackType) -> RackFrame:
    """The frame a rack type is, or the nearest one: what matters is how its rails are made."""
    for f in rack_frames().values():
        if rack_type.slug and rack_type.slug in (f.catalog_type, f.slug):
            return f
    if rack_type.unit_mm == OPEN_U_MM:
        return rack_frame("orv3")
    return rack_frame("two-post-45u" if rack_type.form_factor == "2-post-frame"
                      else "cabinet-42u")  # fmt: skip


def mounting(device: DeviceType, frame: str | RackFrame = "cabinet-42u") -> tuple[Line, ...]:
    """What one device needs to be fastened in a rack.

    Parameters
    ----------
    device
        The device's type. One with no height is a power strip that hangs beside the rails.
    frame
        The rack's frame, or its slug (``rack_products.rack_frames``).

    Returns
    -------
    tuple[Line, ...]
        The parts and how many of each; empty when the rack has no part for it.

    Examples
    --------
    A 10U chassis of a two-post rack takes twenty screws and no cage nuts:

    >>> [(ln.part.name, ln.quantity) for ln in mounting(DeviceType("Chassis", 10), "two-post-45u")]
    [('Equipment mounting screw, 12-24', 20)]
    """
    f = frame if isinstance(frame, RackFrame) else rack_frame(frame)
    rule, parts = _rules()[f.rails], rack_parts(f.slug)
    if device.u_height == 0:
        kit = rule.get("zero_u", "")
    else:
        kit = rule.get("full_depth", "") if device.is_full_depth else ""
    if kit:
        return (Line(parts[kit].type, 1),) if kit in parts else ()
    if device.u_height == 0 or not rule.get("step_units"):
        return ()
    fasteners = rule["fasteners"] * ceil(device.u_height / rule["step_units"])
    return tuple(Line(parts[kind].type, fasteners) for kind in rule["parts"])


def _each(rack: Rack) -> list[tuple[Device, tuple[Line, ...]]]:
    """Every device that is fastened, with its parts. One with no position is on a shelf, unless
    it has no height."""
    f = _frame_of(rack.rack_type)
    return [(d, mounting(d.device_type, f)) for d in rack.devices
            if d.position is not None or d.device_type.u_height == 0]  # fmt: skip


def rack_mounting(rack: Rack) -> dict[str, tuple[Line, ...]]:
    """What fastens each device of a rack, by the device's label. Devices that share a label are
    counted together.

    Parameters
    ----------
    rack
        The rack with its devices. A device with no position stands on a shelf and needs
        nothing, unless it has no height: then it is a vertical power strip.

    Returns
    -------
    dict[str, tuple[Line, ...]]
        The parts of each device.
    """
    found: dict[str, Counter[PartType]] = {}
    for d, lines in _each(rack):
        mine = found.setdefault(d.label, Counter())
        for ln in lines:
            mine[cast(PartType, ln.part)] += int(ln.quantity)
    return {name: tuple(Line(part, n) for part, n in c.items()) for name, c in found.items()}


def filled_rack(rack: Rack, product: RackProduct | None = None) -> AssemblyType:
    """A rack as one assembly: its product, the devices in it, and what fastens them.

    Parameters
    ----------
    rack
        The rack with its devices.
    product
        The rack as a product, with its doors, panels and other options. Without one, only the
        devices and their hardware are counted.

    Returns
    -------
    AssemblyType
        The assembly. Its parts are in order: the product's, the devices, their hardware.

    Raises
    ------
    RackError
        For a product that is another rack than ``rack``: its units or outer size differ.
    """
    if product is not None:
        want, have = product.rack_type(_unit_of(product, rack.rack_type)), rack.rack_type
        for name in ("u_height", "outer_width_mm", "outer_height_mm", "outer_depth_mm"):
            a, b = getattr(want, name), getattr(have, name)
            if None not in (a, b) and a != b:
                raise RackError(f"{rack.label} is not the product {product.name}: its {name} "
                                f"is {b:g}, not {a:g}.")  # fmt: skip
    lines: Counter[PartType] = Counter()
    devices: Counter[PartType] = Counter()
    for d in rack.devices:
        t = d.device_type
        devices[PartType(f"generic:{t.slug}" if t.slug else t.model, t.model, "device",
                         "element", source=t.source)] += 1  # fmt: skip
    for _, each in _each(rack):
        for ln in each:
            lines[cast(PartType, ln.part)] += int(ln.quantity)
    given = Counter({ln.part: ln.quantity for ln in product.parts()} if product else {})
    return AssemblyType(
        f"rack:{rack.name or rack.rack_type.slug or rack.rack_type.model}", rack.label, "rack",
        tuple(Line(part, n) for part, n in (given + devices + lines).items()))  # fmt: skip


def _unit_of(product: RackProduct, rack_type: RackType) -> str:
    """The name of the units of ``rack_type`` on a product's frame, ``RU`` or ``OU``."""
    for p in product.frame.pitches:
        if p.unit_mm == rack_type.unit_mm:
            return p.unit
    raise RackError(f"{product.name} has no units of {rack_type.unit_mm:g} mm.")


def mounting_to_netbox(
    rack: Rack, product: RackProduct | None = None
) -> dict[str, list[dict[str, Any]]]:
    """The rack's accessories in the shape of NetBox's REST API: ``inventory_item_roles``,
    ``inventory_items`` and ``racks``.

    An inventory item belongs to a device, so the kit that holds a device is one of its items.
    NetBox has nowhere to list the parts of a rack itself: a ``product``'s doors, panels and
    other options go in the rack's comments. Screws and cage nuts are left out, as they are
    counted for an order and not tracked. NetBox 4.3 and later deprecate inventory items in
    favor of modules, so check that your release still has them (4.7.8 does).

    Parameters
    ----------
    rack
        The rack with its devices. A device with a kit needs a name.
    product
        The rack as a product.

    Returns
    -------
    dict[str, list]
        The objects, to send after the rack and its devices.

    Examples
    --------
    >>> from .racks import device_type
    >>> from .rack_products import rack_product
    >>> cabinet = rack_product("cabinet-42u", {"side-panel": 2})
    >>> server = Device(device_type("server-2u"), 10, name="SRV-1")
    >>> data = mounting_to_netbox(Rack(cabinet.rack_type(), [server], name="A01"), cabinet)
    >>> data["inventory_items"][0]["device"], data["inventory_items"][0]["name"]
    ('SRV-1', 'Equipment rail kit, pair, with its screws')
    >>> print(data["racks"][0]["comments"])
    2 x Side panel, with its bonding strap
    """
    items = []
    for d, lines in _each(rack):
        for ln in lines:
            part = cast(PartType, ln.part)
            if part.level == "hardware":
                continue
            if not d.name:
                raise RackError(f"{d.label}: name the device, so its {part.name} can be listed "
                                "under it in NetBox.")  # fmt: skip
            items.append({"device": d.name, "name": part.name, "role": "mounting-kit",
                          "manufacturer": "generic", "part_id": part.slug})  # fmt: skip
    out: dict[str, list[dict[str, Any]]] = {
        "inventory_item_roles": [{"name": "Mounting kit", "slug": "mounting-kit",
                                  "color": "9e9e9e"}] if items else [],
        "inventory_items": items, "racks": []}  # fmt: skip
    if product is not None and product.options:
        known = rack_parts(product.frame.slug)
        out["racks"].append({"name": rack.label, "comments": "\n".join(
            f"{n} x {known[k].type.name}" for k, n in product.options.items())})  # fmt: skip
    return out

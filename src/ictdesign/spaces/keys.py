"""Stable keys for the elements of a layout, the same on every run.

A key names one element of a layout for as long as the element is the same thing: a rack by its
TIA-606 identifier, a space, keepout or pathway by its name, a straight run of a pathway by its
number, a device by its name, a port by its device, side and name, and a cable by its label or
its first terminations. IFC GlobalIds (``ifc.guid.global_id``), drawing ``Meta`` ids and NetBox
names are derived from them, so a re-issued model or drawing shows what changed instead of
deleting and adding everything.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, rect
>>> layout = Layout(Floor("TR 1", rect(0, 0, 4000, 3000), code="1TR"))
>>> layout.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 4000, 3000)))
>>> layout.pathways.append(Pathway("Ladder A", ((500, 500), (3500, 500), (3500, 2500))))
>>> space_key(layout.spaces[0]), pathway_key(layout.pathways[0]), run_key(layout.pathways[0], 2)
('space:TR-1', 'pathway:Ladder A', 'pathway:Ladder A:2')
>>> port_key("PP-A01-1", "front", "12")
'port:PP-A01-1:front:12'

An element read from another model keeps its id there as ``source_id``. An IFC one (``ifc:``
and its GlobalId, as ``ifc.site`` and ``ifc.read`` give it) is its key, so the IFC export
writes the same GlobalId and a drawing's ``Meta`` id follows it through a rename; any other
(``netbox:12``) is kept with the element but does not change its key:

>>> tr2 = Space("telecommunications-room", "TR 2", rect(0, 0, 3000, 3000),
...              source_id="ifc:1UDCtQ03jLNfxWLWWK5dJF")
>>> space_key(tr2), space_key(Space("other", "Store", rect(0, 0, 1, 1), source_id="netbox:7"))
('ifc:1UDCtQ03jLNfxWLWWK5dJF', 'space:Store')

A part of an element (a splice kit of a fitting, a rod of a support) is keyed under it:
its parent's key, a slash, its role and a number (``parts.assembly.part_key``), and
``parent_key`` finds the parent again:

>>> part_key("fitting:Ladder A:v1", "splice-kit", 2)
'fitting:Ladder A:v1/splice-kit:2'
>>> parent_key("fitting:Ladder A:v1/splice-kit:2")
'fitting:Ladder A:v1'

Unnamed elements fall back to their place in the layout (``rack:#3``), which holds only while
the layout's lists keep their order; ``duplicates`` reports names that would give two elements
the same key, and ``Layout.check`` includes it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from ..parts.assembly import parent_key, part_key

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from collections.abc import Sequence

    from ..cabling.connections import Cable
    from ..cabling.devices import Device as ServedDevice
    from ..cabling.horizontal import Outlet
    from ..pathways.aerial import Span
    from ..pathways.underground import DuctRoute
    from .floor import Keepout, Layout, Pathway, PlacedRack, Problem, Space
    from .hall import Containment, CoordinationZone
    from .racks import Device, Rack
    from .site import SiteSpace

__all__ = ["rack_key", "rack_name", "row_key", "find_rack", "space_key", "keepout_key",
           "zone_key", "containment_key",
           "pathway_key", "run_key", "device_key", "device_keys", "port_key", "cable_key",
           "outlet_key", "served_device_key", "item_key", "link_key",
           "part_key", "parent_key", "unique_key", "keys", "duplicates"]  # fmt: skip


class Item(Protocol):
    """An element with a ``tag``."""

    @property
    def tag(self) -> str: ...


def _source(element) -> str:
    sid = getattr(element, "source_id", "")
    return sid if sid.startswith("ifc:") else ""


def rack_key(layout: Layout, p: PlacedRack) -> str:
    """A placed rack: its IFC ``source_id``, else its facility ID, else its name, else its
    TIA-606 identifier, else its place in the layout.

    Parameters
    ----------
    layout
        The floor layout.
    p
        The placed rack.

    Returns
    -------
    str
        The key.
    """
    if _source(p):
        return _source(p)
    name = p.facility_id or p.rack.name or layout.identifier(p)
    return f"rack:{name}" if name else f"rack:#{layout.racks.index(p) + 1}"


def row_key(name: str) -> str:
    """A row of racks, or another NetBox rack group, by its name (``PlacedRack.group``).

    Parameters
    ----------
    name
        The group's name.

    Returns
    -------
    str
        The key.

    Examples
    --------
    >>> row_key("Row A")
    'rack-group:Row A'
    """
    return f"rack-group:{name}"


def rack_name(layout: Layout, p: PlacedRack) -> str:
    """What people call a placed rack: its facility ID, else its name, else its identifier or
    place, whatever its key is (a rack read from an IFC model is keyed by its GlobalId).

    Parameters
    ----------
    layout
        The floor layout.
    p
        The placed rack.

    Returns
    -------
    str
        The name.
    """
    return p.facility_id or p.rack.name or layout.identifier(p) or f"#{layout.racks.index(p) + 1}"


def find_rack(layout: Layout, name: str) -> str:
    """The key of the rack called ``name``, by its key or by what people call it.

    Parameters
    ----------
    layout
        The floor layout.
    name
        The rack's key (``rack:MDA``, ``ifc:…``) or its name (``MDA``).

    Returns
    -------
    str
        The rack's key; ``rack:`` and the name when no rack, or more than one, has it.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> from ictdesign.spaces.racks import Rack, rack_type
    >>> lay = Layout(Floor("Hall", rect(0, 0, 9000, 9000)))
    >>> cab = Rack(rack_type("generic-cabinet-42u-600x1070"), name="MDA")
    >>> p = lay.place(cab, 0, 0, source_id="ifc:1UDCtQ03jLNfxWLWWK5dJF")
    >>> find_rack(lay, "MDA"), find_rack(lay, "rack:MDA")
    ('ifc:1UDCtQ03jLNfxWLWWK5dJF', 'ifc:1UDCtQ03jLNfxWLWWK5dJF')
    """
    keys = {rack_key(layout, p) for p in layout.racks}
    if name in keys or f"rack:{name}" in keys:
        return name if name in keys else f"rack:{name}"
    called = name.removeprefix("rack:")
    found = [rack_key(layout, p) for p in layout.racks if rack_name(layout, p) == called]
    return found[0] if len(found) == 1 else f"rack:{called}"


def space_key(s: Space | SiteSpace) -> str:
    """A space, by its IFC ``source_id``, else its name.

    Parameters
    ----------
    s
        The space.

    Returns
    -------
    str
        The key.
    """
    return _source(s) or f"space:{s.name}"


def keepout_key(k: Keepout) -> str:
    """A keepout, by its IFC ``source_id``, else its name.

    Parameters
    ----------
    k
        The keepout.

    Returns
    -------
    str
        The key.
    """
    return _source(k) or f"keepout:{k.name}"


def zone_key(z: CoordinationZone) -> str:
    """A coordination zone, by its name.

    Parameters
    ----------
    z
        The zone.

    Returns
    -------
    str
        The key.
    """
    return f"zone:{z.name}"


def containment_key(c: Containment) -> str:
    """An aisle's containment, by its label: its name, or which kind of aisle it closes.

    Parameters
    ----------
    c
        The containment.

    Returns
    -------
    str
        The key.
    """
    return f"containment:{c.label}"


def pathway_key(w: Pathway | DuctRoute | Span) -> str:
    """A pathway, by its name.

    Parameters
    ----------
    w
        The pathway.

    Returns
    -------
    str
        The key.
    """
    return f"pathway:{w.name}"


def run_key(w: Pathway, n: int) -> str:
    """The ``n``-th straight run of a pathway, counted from 1 at its first point; the run of a
    straight pathway read from IFC (an existing segment) keeps its ``source_id``.

    Parameters
    ----------
    w
        The pathway.
    n
        The run, counted from 1.

    Returns
    -------
    str
        The key.
    """
    if _source(w) and len(w.points) == 2:
        return _source(w)
    return f"{pathway_key(w)}:{n}"


def device_key(rack: str, d: Device) -> str:
    """A device: its name, which a ``Plant`` needs unique, else its rack key, unit and face.

    Parameters
    ----------
    rack
        The rack's key.
    d
        The device.

    Returns
    -------
    str
        The key.
    """
    if d.name:
        return f"device:{d.name}"
    where = "0U" if d.position is None else f"U{d.position:g}"
    return f"device:{rack.removeprefix('rack:')}:{where}:{d.face}:{d.device_type.slug}"


def device_keys(racks: Sequence[Rack]) -> list[tuple[str, ...]]:
    """The key of every device of some racks, none twice, for a drawing that shows them.

    Each is its ``device_key``. A name that comes again, which ``cabling.connections.Plant``
    refuses, gets a number after it, so that every device can still be pointed at.

    Parameters
    ----------
    racks
        The racks, in order.

    Returns
    -------
    list[tuple[str, ...]]
        For each rack, a key for each of its devices.

    Examples
    --------
    >>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
    >>> switch, rt = device_type("switch-48-1u"), rack_type("generic-cabinet-42u-600x1070")
    >>> a = Rack(rt, [Device(switch, 40, name="SW-1"), Device(switch, 39)], name="A")
    >>> b = Rack(rt, [Device(switch, 40, name="SW-1")], name="B")
    >>> device_keys([a, b])
    [('device:SW-1', 'device:A:U39:front:switch-48-1u'), ('device:SW-1#2',)]
    """
    taken: set[str] = set()
    return [
        tuple(unique_key(device_key(f"rack:{r.name or f'#{n}'}", d), taken) for d in r.devices)
        for n, r in enumerate(racks, 1)
    ]


def unique_key(key: str, taken: set[str]) -> str:
    """``key``, with a number after it when it is among the ``taken`` ones, which it joins.

    Parameters
    ----------
    key
        The key.
    taken
        The keys in use; the result is added.

    Returns
    -------
    str
        The key to use.
    """
    out, n = key, 1
    while out in taken:
        n += 1
        out = f"{key}#{n}"
    taken.add(out)
    return out


def port_key(device: str, side: str, port: str) -> str:
    """A port: its device's name, its side (front or rear) and its name.

    Parameters
    ----------
    device
        The device's name.
    side
        ``front`` or ``rear``.
    port
        The port's name.

    Returns
    -------
    str
        The key.
    """
    return f"port:{device}:{side}:{port}"


def cable_key(cable: Cable) -> str:
    """A ``cabling.connections.Cable``: its label, else its first termination at each end.

    Parameters
    ----------
    cable
        The cable.

    Returns
    -------
    str
        The key.
    """
    if cable.label:
        return f"cable:{cable.label}"
    a, b = cable.a_terminations[0], cable.b_terminations[0]
    return f"cable:{a.device}:{a.side}:{a.port}>{b.device}:{b.side}:{b.port}"


def outlet_key(outlet: Outlet) -> str:
    """A telecommunications outlet: its tag.

    Parameters
    ----------
    outlet
        The outlet (``cabling.horizontal.Outlet``).

    Returns
    -------
    str
        The key.
    """
    return f"outlet:{outlet.tag}"


def served_device_key(device: ServedDevice) -> str:
    """A device at an outlet: its tag. A device in a rack has a ``device_key``.

    Parameters
    ----------
    device
        The device (``cabling.devices.Device``).

    Returns
    -------
    str
        The key.
    """
    return f"served-device:{device.tag}"


# What an element of the physical channel is called in its key, by its class; a sleeve and a pull
# box are named as their parts are (``pathways.assemblies``).
_ITEMS = {
    "ConsolidationPoint": "consolidation-point", "Enclosure": "enclosure", "Drop": "drop",
    "Sleeve": "sleeve", "SurfaceRaceway": "raceway", "PullBox": "pull-box",
    "Penetration": "penetration", "Busbar": "busbar", "Bond": "bond",
    "EntranceConduit": "entrance-conduit", "EntranceCable": "entrance-cable",
    "Protector": "protector", "Demarc": "demarc",
    "Structure": "structure", "Pole": "pole", "Closure": "closure",
}  # fmt: skip


def item_key(item: Item) -> str:
    """A tagged element of the physical channel: a consolidation point, an enclosure, an element
    of ``Layout.pathway_items``, ``Layout.bonding`` or ``Layout.entrance``, a penetration
    (``pathways.firestop.penetrations``), or a structure, pole or closure of a ``spaces.site.Site``.

    Parameters
    ----------
    item
        The element.

    Returns
    -------
    str
        The key.

    Examples
    --------
    >>> from ictdesign.pathways.drops import Sleeve
    >>> from ictdesign.spaces.bonding import Busbar
    >>> item_key(Sleeve("SL-1", 0, 0, diameter_mm=100)), item_key(Busbar("SBB-1", 0, 0))
    ('sleeve:SL-1', 'busbar:SBB-1')
    """
    return f"{_ITEMS[type(item).__name__]}:{item.tag}"


def link_key(panel_port: str) -> str:
    """A horizontal cable, by the panel port it ends on, which both its ends are labeled with.

    Parameters
    ----------
    panel_port
        The panel port's TIA-606 identifier (``cabling.horizontal.Link.panel_port``).

    Returns
    -------
    str
        The key.

    Examples
    --------
    >>> link_key("2TR.A01-35:01")
    'cable:2TR.A01-35:01'
    """
    return f"cable:{panel_port}"


def keys(layout: Layout) -> list[tuple[str, str]]:
    """Every element's (key, what it is), in the layout's order: racks, devices, spaces,
    keepouts and pathways with their runs.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[tuple[str, str]]
        (key, what it is) for each element.
    """
    out = []
    for p in layout.racks:
        rk = rack_key(layout, p)
        out.append((rk, layout.label(p)))
        out += [(device_key(rk, d), d.label) for d in p.rack.devices]
    out += [(space_key(s), s.name) for s in layout.spaces]
    out += [(keepout_key(k), k.name) for k in layout.floor.keepouts]
    for w in layout.pathways:
        out.append((pathway_key(w), w.name))
        out += [(run_key(w, n), f"{w.name}, run {n}") for n in range(1, len(w.points))]
    return out


def duplicates(layout: Layout) -> list[Problem]:
    """A problem for each key that two elements share: name them apart.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from .floor import Problem

    seen: dict[str, int] = {}
    for k, _ in keys(layout):
        seen[k] = seen.get(k, 0) + 1
    return [Problem("key", f"{n} elements share the key “{k}”: name them apart.", keys=(k,))
            for k, n in seen.items() if n > 1]  # fmt: skip

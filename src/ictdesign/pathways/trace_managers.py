"""A TRACE record's cables carried into their racks, and the cable managers on its rack sheets.

The gutters on a rack sheet (``cabling.racksheet``) are where a rack's vertical cable managers
stand. ``pathways.rack_paths`` works out how full each manager gets, once it knows where every
cable plugs in, and a `TRACE <https://www.ictdesign.dev/standards/trace/>`_ record already says so:

* ``landings_from_trace(doc, layout, plan)`` reads each routed cable's two ``Landing``s from the
  record: the rack unit of the device it plugs into, and the face its port is on.
* ``sheet_managers(doc, layout, inside)`` gives the layout's managers by the record's rack
  identifiers, each with its real width and its fill, for
  ``rack_sheet(doc, racks, managers=...)``.

So a rack sheet and the route elevation show the same manager with the same fill.

>>> from ictdesign.cabling import trace
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.rack_paths import rack_paths
>>> from ictdesign.pathways.routing import cables_from_trace, route_cables
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type, with_managers
>>> doc = trace.loads('''{"trace": "0.1", "racks": [
...   {"id": "AA01", "rack_type": "generic-cabinet-45u-800x1200", "devices": [
...     {"name": "FE-1", "device_type": "fiber-enclosure-1u", "position": 40}]},
...   {"id": "AA02", "rack_type": "generic-cabinet-45u-800x1200", "devices": [
...     {"name": "FE-2", "device_type": "fiber-enclosure-1u", "position": 20}]}],
...  "connections": [{"label": "T1", "a": ["FE-1 rear MPO 1"], "b": ["FE-2 rear MPO 1"],
...                   "assembly": "mpo12-trunk-om4-15m"}]}''')
>>> kind = with_managers(rack_type("generic-cabinet-45u-800x1200"), 100, 150, face="rear")
>>> lay = Layout(Floor("Room", rect(0, 0, 9000, 4000), ceiling_mm=3600))
>>> for name, x in (("AA01", 1000), ("AA02", 5000)):
...     p = lay.place(Rack(kind, name=name), x, 1000)
>>> lay.pathways.append(Pathway("Row", ((500, 2300), (7000, 2300)), 304.8, 2700))
>>> trunk = CableLine.custom(8.0, 1, label="OM4 trunk")
>>> plan = route_cables(lay, cables_from_trace(doc, lay, lines={"multimode": trunk}))
>>> ends = landings_from_trace(doc, lay, plan)
>>> [(x.cable, x.end, x.u, x.face) for x in ends]
[('T1', 'a', 40.0, 'rear'), ('T1', 'b', 20.0, 'rear')]
>>> managers = sheet_managers(doc, lay, rack_paths(lay, plan, ends))
>>> [(m.name, m.side, m.width_mm, round(m.fill_pct, 2)) for m in managers["AA01"]]
[('rear left manager', 'right', 100, 0.34), ('rear right manager', 'left', 100, 0.0)]
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from ..cabling.racksheet import SheetManager
from ..cabling.trace import is_power, port
from .rack_paths import Landing, RackPaths, horizontal_managers, vertical_managers
from .routing import CablePlan, _trace_rack

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.trace import Trace
    from ..spaces.floor import Layout

__all__ = ["landings_from_trace", "sheet_managers"]

_OTHER: dict[str, Literal["front", "rear"]] = {"front": "rear", "rear": "front"}


def landings_from_trace(doc: Trace, layout: Layout, plan: CablePlan) -> list[Landing]:
    """Where each of the plan's cables plugs in at both ends, as the record has it.

    Parameters
    ----------
    doc
        The TRACE record.
    layout
        The floor layout its cables were routed through.
    plan
        The cables routed: ``route_cables`` of ``cables_from_trace``, each named by its
        connection's identifier.

    Returns
    -------
    list of Landing
        Two for each cable, in the record's order, at the middle of its device's units. An end is
        left out where the plan brings it to another rack than the record's, or its device is not
        mounted in a unit.
    """
    where = {p.name: (r.id, p) for r in doc.racks for p in r.devices}
    routed = {c.cable.name: c for c in plan.cables}
    rows = doc.schedule()
    out = []
    for i, c in enumerate(doc.connections):
        if is_power(c) or not c.a or not c.b or (cable := routed.get(rows[i]["id"])) is None:
            continue
        ends: tuple[tuple[Literal["a", "b"], tuple[str, ...], int], ...] = (
            ("a", c.a, cable.route.a), ("b", c.b, cable.route.b))  # fmt: skip
        for end, terms, index in ends:
            t = port(terms[0])
            rack, placed = where.get(t.device, ("", None))
            if placed is None or placed.position is None or _trace_rack(layout, rack) != index:
                continue
            kind = doc.device_type(placed.device_type)
            face = placed.face if t.side == "front" else _OTHER[placed.face]
            u = placed.position + (kind.u_height - 1) / 2
            out.append(Landing(rows[i]["id"], end, u, face))
    return out


def sheet_managers(doc: Trace, layout: Layout,
                   inside: RackPaths | None = None) -> dict[str, list[SheetManager]]:  # fmt: skip
    """The layout's cable managers for the record's rack sheets, with their fill.

    Parameters
    ----------
    doc
        The TRACE record.
    layout
        The floor layout with the record's racks placed.
    inside
        The cables carried into their racks (``rack_paths``), for the fills. Without it the
        managers are drawn with none.

    Returns
    -------
    dict
        Each rack's managers by its identifier in the record. A vertical manager is on the side it
        stands on as seen from its own face, so the left one at the rear is on the right. A
        horizontal one has the name of the record's device in its units.
    """
    from ..spaces.keys import rack_name
    from ..spaces.rack_views import frame

    out = {}
    for entry in doc.racks:
        p = layout.racks[_trace_rack(layout, entry.id)]
        name = rack_name(layout, p)
        middle = frame(p.rack.rack_type).width_mm / 2
        found = []

        def fill(manager: str, rack: str = name) -> tuple[float | None, float | None]:
            if inside is None:
                return None, None
            made = inside.manager(rack, manager)
            return (made.fill_pct, made.limit_pct) if made else (0.0, None)

        def down(manager: str, rack: str = name) -> tuple[tuple[str, str], ...]:
            return tuple((e.cable, e.end) for e in (inside.ends if inside else ())
                         if (e.rack, e.vertical) == (rack, manager))  # fmt: skip

        for face in ("front", "rear"):
            for m in vertical_managers(p, face):
                left = (m.left_mm < middle) == (face == "front")
                found.append(SheetManager(m.name, face, "left" if left else "right", m.width_mm,
                                          *fill(m.name), down(m.name)))  # fmt: skip
        named = {(d.position, d.face): d.name for d in entry.devices}
        found += [SheetManager(named.get((d.position, d.face), d.label), d.face, "", None,
                               *fill(d.label)) for d in horizontal_managers(p)]  # fmt: skip
        out[entry.id] = found
    return out

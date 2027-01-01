"""A planned hall's bill part by part, each line with the part's id, and a check that the ids in
one output are those of another (#942).

Every part of a hall has one id, the one ``spaces.keys`` gives it from its name or its place in the
design: ``rack:MDA-A-01``, ``pathway:Row 1 tray:1:s2`` for the second length of a tray's first run,
``served-device:CAM-01``. Each output writes that id:

* an SVG as ``data-id``, and any ``draw.Drawing`` as its parts' ``Meta``;
* an IFC model in the property ``Id`` of ``ICT_Id``, and the GlobalId is made from it;
* NetBox records in the custom field ``part_id`` (``planning.floor.hall_netbox``);
* ``part_list`` as the first column of a bill, where ``planning.floor.quantities`` has one line for
  all the parts of a kind.

An id lasts as long as the part's name does. It says nothing of the hall: two halls of a building
may both have a ``rack:MDA-A-01``.

``ids_in`` reads the ids out of any of these, and ``check_ids`` says which of them another doesn't
have:

>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.planning.floor.hall_netbox import hall_netbox
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Hall 1", rect(0, 0, 6000, 6000), ceiling_mm=3500))
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> _ = lay.row([Rack(cabinet, name=n) for n in ("A-01", "A-02")], (1200, 1330),
...             group=RackGroup("row-a", "Row A"))
>>> lay.pathways.append(Pathway("Row A tray", ((1000, 1800), (4000, 1800)), elevation_mm=2600,
...                             product="generic:basket-12x4"))
>>> for line in part_list(lay)[:3]:
...     print(line.id, "|", line.part, "|", line.quantity)
rack:A-01 | generic-cabinet-42u-600x1070 | 1
rack:A-02 | generic-cabinet-42u-600x1070 | 1
pathway:Row A tray:1:s1 | generic:basket-12x4-straight | 1
>>> model = ids_in(ifc_model(lay))
>>> check_ids(ids_in(floor_plan(lay)), [*model, "pathway:Row A tray:1"])
[]
>>> check_ids(ids_in(hall_netbox(lay, "hq")), model)
[]
>>> check_ids(["rack:A-03"], model)[0].message
'rack:A-03 is not a part of this design: make the two from the same issue of it.'
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import astuple, dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...draw import Drawing
from ...draw.parts import part_tree
from ...parts.assembly import bom
from ...pathways.assemblies import occurrences
from ...pathways.services import service_parts
from ...pathways.trapezes import fit_trapezes
from ...problems import Problem
from ...spaces.keys import device_key, rack_key, rack_name
from ...spaces.netbox import slugify
from .quantities import CABINETS, EQUIPMENT, LEVELS, SECTIONS, sized_parts

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ...pathways.trapezes import Trapeze
    from ...spaces.floor import Layout

__all__ = ["PartLine", "check_ids", "ids_in", "part_list", "part_rows"]

# What a layout's services are made of: each list, and what its parts' ids start with.
_SERVICES = {"service_runs": "service", "service_fittings": "service-fitting",
             "tap_boxes": "tap-box", "connections": "connection"}  # fmt: skip
COLUMNS = ("id", "name", "section", "part", "description", "quantity", "unit")


@dataclass(frozen=True, slots=True)
class PartLine:
    """What one part of the hall takes: its ``id`` and ``name``, and ``quantity`` of a ``part``, in
    ``unit``. ``section`` and ``part`` are those of ``quantities``. A support has a line for its
    strut, one for its rods and so on, all with the support's id."""

    id: str
    name: str
    section: str
    part: str
    description: str
    quantity: float
    unit: str = "each"


def part_list(layout: Layout, *, share: bool = False, hung: Iterable[Trapeze] | None = None
              ) -> list[PartLine]:  # fmt: skip
    """What ``quantities.quantities`` counts, for each part by itself. The lines of one kind of
    part add up to its line there. Cables have no id in a layout, so they aren't here, nor are
    backboards, which are ordered by the sheet.

    Parameters
    ----------
    layout
        The hall's layout, with its cabinets and trays placed.
    share
        Hang trays and busways that line up from one trapeze, as for ``quantities``.
    hung
        The trapezes to count, as for ``quantities``.

    Returns
    -------
    list[PartLine]
        The lines: cabinets, the equipment in them, pathways, then services.
    """
    hung = [t for t, _ in fit_trapezes(layout, share=share)] if hung is None else hung
    lines = [*_racks(layout), *_ways(layout, hung), *_services(layout)]
    return sorted(lines, key=lambda x: SECTIONS.index(x.section) if x.section == EQUIPMENT else 0)


def part_rows(lines: Iterable[PartLine]) -> list[tuple[str | float, ...]]:
    """The lines for a file, after the names of the columns.

    Parameters
    ----------
    lines
        The lines, from ``part_list``.

    Returns
    -------
    list[tuple[str | float, ...]]
        The rows.
    """
    return [COLUMNS, *(astuple(x) for x in lines)]


def _racks(layout: Layout) -> Iterator[PartLine]:
    for p in layout.racks:
        t, key = p.rack.rack_type, rack_key(layout, p)
        yield PartLine(key, rack_name(layout, p), CABINETS, t.slug or slugify(t.model), t.model, 1)
        for d in p.rack.devices:
            kind = d.device_type
            yield PartLine(device_key(key, d), d.label, EQUIPMENT,
                           kind.slug or slugify(kind.model), kind.model, 1)  # fmt: skip


def _ways(layout: Layout, hung: Iterable[Trapeze]) -> Iterator[PartLine]:
    layout = layout.unstacked()
    sized, hung = sized_parts(layout), list(hung)
    # what holds a pathway to a trapeze is a part of that trapeze
    ids = {key: t.key for t in hung for key in (t.frame.name, *(h.key for h in t.holds))}
    for o in occurrences(layout, hung=hung):
        for n, unit, part, name, level in bom([o]):
            part, name, _ = sized(part, name)
            yield PartLine(ids.get(o.key, o.key), o.type.name, LEVELS[level], part, name, n, unit)


def _services(layout: Layout) -> Iterator[PartLine]:
    none: dict[str, Any] = {field: [] for field in _SERVICES}
    for field, kind in _SERVICES.items():
        for x in getattr(layout, field):
            for n, unit, part, name, level in service_parts(
                replace(layout, **{**none, field: [x]})
            ):
                yield PartLine(f"{kind}:{x.name}", x.name, LEVELS[level], part, name, n, unit)


# --- ids between outputs --------------------------------------------------------------------------


def ids_in(output: Any) -> list[str]:
    """The ids of the parts that an output shows.

    Parameters
    ----------
    output
        A ``draw.Drawing``, a sheet set's PDF (its bytes or ``Path``), an ``ifc.model.IfcModel``,
        an open ``ifcopenshell.file``, the NetBox objects of ``hall_netbox`` or the lines of
        ``part_list``.

    Returns
    -------
    list[str]
        Each id once for every part that has it, in the output's order. A drawing shows one part in
        several places, and a part has several lines in a list: they give its id once.
    """
    if isinstance(output, Drawing):
        every = (p for top in part_tree(output) for p in top.walk())
        return [p.id for p in every if p.kind != "contents"]  # what stands in a room: not a part
    if isinstance(output, bytes | Path):
        from ...markups import read_part_map

        mapped = read_part_map(output)
        pages = mapped.pages if mapped is not None else ()
        return list(dict.fromkeys(p.id for g in pages for p in g.parts if p.kind != "contents"))
    if isinstance(output, Mapping):
        fields = (x.get("custom_fields") or {} for made in output.values() for x in made)
        return [f["part_id"] for f in fields if f.get("part_id")]
    if hasattr(output, "by_type"):
        sets = (s for s in output.by_type("IfcPropertySet") if s.Name == "ICT_Id")
        return [s.HasProperties[0].NominalValue.wrappedValue for s in sets]
    if hasattr(output, "elements"):
        return [e.key for e in (*output.spaces, *output.elements, *output.zones, *output.groups)]
    return list(dict.fromkeys(x.id for x in output))


def check_ids(shown: Iterable[str], parts: Iterable[str]) -> list[Problem]:
    """Whether each id that one output shows is one part of another, such as the model's. A
    part may be in pieces there: a run of tray on a plan is its lengths in the model.

    Parameters
    ----------
    shown
        The ids to look for, from ``ids_in``.
    parts
        The ids to find them among.

    Returns
    -------
    list[Problem]
        An ``unknown-id`` for each that is not there, and a ``repeated-id`` for each that is there
        more than once.
    """
    count = Counter(parts)
    whole = {k[:i] for k in count for i, c in enumerate(k) if c in ":/"}
    out = []
    for key in dict.fromkeys(shown):
        if count[key] > 1:
            out.append(Problem("repeated-id", f"{key} is {count[key]} parts of this design: give "
                               "each a name of its own.", (key,)))  # fmt: skip
        elif not count[key] and key not in whole:
            out.append(Problem("unknown-id", f"{key} is not a part of this design: make the two "
                               "from the same issue of it.", (key,)))  # fmt: skip
    return out

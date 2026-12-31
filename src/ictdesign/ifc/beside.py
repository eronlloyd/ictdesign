"""A layout in an IFC file of its own that lies exactly on the architect's model: the cabinets,
trays, racking and pods you planned, and nothing that the building already has (#945, #980).

``ifc.site.site_from_ifc`` reads a hall out of a building and a design fills it.
``write_ifc_beside`` writes that design as a second file for the building team to open together
with theirs:

* **only what you added.** Rooms, walls, columns and doors stay in the architect's file, which is
  read and never written (``ifc.into`` writes the parts into a copy of it);
* **at the same place.** The site, building and story have the architect's names, GlobalIds and
  placements, and the file the same map conversion, true north and latitude, whatever units theirs
  is in;
* **pods as zones.** A pod or an MDA is an ``IfcSpatialZone``, not a second ``IfcSpace`` in a room
  that has one, so no floor area is counted twice;
* **doors as notes.** What a door is for and who may use it (``planning.floor.doors``) is an
  ``IfcAnnotation`` on the floor in that door, with the door's own GlobalId;
* **with a link back.** ``ICT_HostModel`` on the story names the building's file and the room.
  ``ICT_HostRef`` on a part names the architect's object it is in, on or about.

**GlobalIds.** Two halls of one building both have a cabinet 1-GPU1-01, and their files are opened
together. So each GlobalId comes from two things: the architect's GlobalId of the room (of the
story, for a layout with several rooms) and the part's own key (``spaces.keys``). A part keeps it
from one issue to the next for as long as it keeps its name, when the room is renamed, and when the
building is issued again. ``beside_id`` gives it for any key. Two layouts that are both to be opened
in one room need a ``scope`` each.

``part_changes`` says what is different between two layouts, each line with the GlobalId to find the
part by. ``since`` marks the same in the model, as ``ICT_Change``.

>>> from ictdesign.ifc.guid import global_id
>>> hall_1, hall_2 = global_id("the architect's hall 1"), global_id("the architect's hall 2")
>>> beside_id("rack:1-GPU1-01", hall_1) == beside_id("rack:1-GPU1-01", hall_2)
False
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..geometry.plan import bounding_box
from ..spaces.keys import keepout_key, pathway_key, rack_key, run_key, space_key
from .guid import from_uuid, global_id, to_uuid
from .mapping import SCHEMAS
from .model import Element, Geometry, IfcModel, IfcModelError, Value, added_parts, ifc_model
from .read import IfcReadError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from datetime import date, datetime

    from ..cabling.connections import Plant
    from ..draw.styles import StyleSheet
    from ..pathways.trapezes import Trapeze
    from ..spaces.floor import Layout, Space
    from ..spaces.layout_changes import LayoutChange
    from ..spaces.raised_floor import RaisedFloor
    from ..spaces.raised_floor_bonding import BondingGrid

__all__ = ["Host", "HostPlace", "PartChange", "beside_id", "beside_model", "change_counts",
           "change_rows",
           "host_of", "part_changes", "scope_of", "to_ifc_beside", "write_ifc_beside"]  # fmt: skip

Matrix = tuple[tuple[float, float, float, float], ...]
Pset = tuple[str, tuple[tuple[str, Value], ...]]
_NOTE_MM = 10.0  # how thick a door's note is drawn on the floor
_SCALE = 0.9, 1.1  # a map scale outside this is a unit left out, not a projection's


@dataclass(frozen=True, slots=True)
class HostPlace:
    """The architect's site, building or story: its name, GlobalId and place in the model (mm)."""

    name: str
    global_id: str
    matrix: Matrix


@dataclass(frozen=True, slots=True)
class Host:
    """What a file must share with the architect's model to lie on it: the ``story`` a layout is on,
    the ``building`` and ``site`` when the model has them, its ``schema``, and where it is on the
    earth. ``scope`` is the GlobalId that the layout's own are made with, and ``space`` the name of
    the one room it is for, if there is one."""

    file: str
    schema: str
    project: str
    project_id: str
    story: HostPlace
    building: HostPlace | None
    site: HostPlace | None
    scope: str
    space: str = ""
    space_id: str = ""
    earth: tuple[tuple[str, Any], ...] = ()  # the site's latitude, longitude and elevation
    axes: Matrix | None = None  # the model's own coordinate system, when it is not the plain one
    north: tuple[float, ...] = ()
    crs: tuple[tuple[str, Any], ...] = ()
    conversion: tuple[tuple[str, Any], ...] = ()
    map_unit: tuple[str, float] = ("METRE", 1.0)  # its name and its length in m


@dataclass(frozen=True, slots=True)
class PartChange:
    """One thing that is different between two issues of a layout: its ``kind`` (``added``,
    ``removed``, ``moved``, ``resized``, ``renamed`` or ``changed``), the ``part`` it is about and
    its ``name``, the ``message`` that says it, and the part's ``global_id`` in the IFC files: in
    the earlier one when it was removed. It is empty for what has no single object there."""

    kind: str
    part: str
    name: str
    message: str
    global_id: str = ""


# --- ids ------------------------------------------------------------------------------------------


def beside_id(key: str, scope: str) -> str:
    """The GlobalId of a part in a file written beside a building.

    Parameters
    ----------
    key
        The part's key (``spaces.keys``), such as ``rack:1-GPU1-01`` or ``pathway:Row 1 tray``.
    scope
        The GlobalId the layout's own are made with (``scope_of``).

    Returns
    -------
    str
        The GlobalId; the architect's own for a key that was read from their model.

    Raises
    ------
    GlobalIdError
        The key is empty or the scope is not a GlobalId.
    """
    own = global_id(key)
    return own if key == f"ifc:{own}" else _scoped(own, scope)


def _scoped(own: str, scope: str) -> str:
    return from_uuid(uuid.uuid5(to_uuid(scope), own))


def _read_spaces(layout: Layout) -> list[Space]:
    """The layout's rooms that the architect's model has."""
    return [s for s in layout.spaces if s.source_id.startswith("ifc:")]


def _room(layout: Layout) -> Space | None:
    """The one room a layout is for: the only one read, or the one that holds the others."""
    rooms = _read_spaces(layout)
    big = max(rooms, key=lambda s: s.area_m2, default=None)
    if big is None:
        return None
    return big if all(s is big or big.holds(bounding_box(s.outline)) for s in rooms) else None


def scope_of(layout: Layout, story_id: str = "") -> str:
    """The GlobalId that a layout's own GlobalIds are made with: its room's in the architect's
    model.

    Parameters
    ----------
    layout
        The layout, from ``ifc.site.site_from_ifc``.
    story_id
        The GlobalId of its story there, for a layout with several rooms or none.

    Returns
    -------
    str
        The room's GlobalId, else the story's.

    Raises
    ------
    IfcModelError
        The layout is not for one room that was read from IFC, and no story is given.
    """
    room = _room(layout)
    if room is not None:
        return room.source_id[4:]
    if story_id:
        return story_id
    raise IfcModelError("This layout isn't for one room of an IFC model, so give the GlobalId of "
                        "the story it is on.")  # fmt: skip


# --- the architect's model ------------------------------------------------------------------------


def _up_to(obj: Any, ifc_class: str) -> Any:
    """What holds an object, of a class; None when nothing does."""
    import ifcopenshell.util.element as ue

    seen = 0
    while obj is not None and seen < 64 and not obj.is_a(ifc_class):
        obj, seen = ue.get_aggregate(obj) or ue.get_container(obj), seen + 1
    return obj if obj is not None and obj.is_a(ifc_class) else None


def _matrix(m: Any, mm: float) -> Matrix:
    rows = [[float(v) for v in row] for row in m]
    for row in rows[:3]:
        row[3] = round(row[3] * mm, 6) + 0.0
    return tuple((r[0], r[1], r[2], r[3]) for r in rows)


def _story(f: Any, layout: Layout, story: str | None, name: str) -> Any:
    """The story of the architect's model that a layout is on."""
    stories = sorted(f.by_type("IfcBuildingStorey"), key=lambda s: s.id())
    if story is not None:
        found = [s for s in stories if story in (s.Name, s.GlobalId)]
        if not found:
            raise IfcReadError(f"{name} has no story “{story}”.")
        return found[0]
    rooms = {s.source_id[4:]: s for s in _read_spaces(layout)}
    there = {s.GlobalId: s for s in f.by_type("IfcSpace")}
    if gone := [s.name for k, s in rooms.items() if k not in there]:
        raise IfcReadError(f"{name} doesn't have the room {', '.join(gone)} that this layout was "
                           "planned in. Read the hall from this file again, or give the file it "
                           "was read from.")  # fmt: skip
    on = {at.id(): at for k in rooms if (at := _up_to(there[k], "IfcBuildingStorey")) is not None}
    if len(on) > 1:
        raise IfcReadError(f"This layout has rooms on {len(on)} stories of {name}: say which story "
                           "it is on.")  # fmt: skip
    found = list(on.values()) or [s for s in stories if s.Name == layout.floor.name]
    if len(found) != 1:
        raise IfcReadError(f"Nothing says which story of {name} this layout is on. It has "
                           f"{', '.join(s.Name or s.GlobalId for s in stories) or 'none'}: give "
                           "one's name or GlobalId.")  # fmt: skip
    return found[0]


def host_of(building: str | Path | Any, layout: Layout, *, story: str | None = None,
            scope: str = "") -> Host:  # fmt: skip
    """What a file beside an architect's model shares with it.

    Parameters
    ----------
    building
        The architect's IFC file, or an open ``ifcopenshell.file``. It is only read.
    layout
        The layout, from ``ifc.site.site_from_ifc`` on that file.
    story
        The story's name or GlobalId; the one the layout's rooms are on by default.
    scope
        A GlobalId of your own to make the layout's with, for a second layout in the same room
        that is opened together with the first; ``scope_of`` by default.

    Returns
    -------
    Host
        The site, building, story and place on the earth.

    Raises
    ------
    IfcReadError
        The file cannot be read, doesn't have the layout's rooms, or has no such story.
    """
    import ifcopenshell.util.placement as up
    import ifcopenshell.util.unit as uu

    from .read import _open

    if isinstance(building, str | Path):
        name, f = Path(building).name, _open(building)
    else:
        name, f = "The building's model", building
    mm = uu.calculate_unit_scale(f) * 1000.0
    at = _story(f, layout, story, name)
    whole = _up_to(at, "IfcBuilding")
    site = _up_to(whole or at, "IfcSite")

    def place(obj: Any) -> HostPlace | None:
        if obj is None:
            return None
        m = _IDENTITY if obj.ObjectPlacement is None else _matrix(
            up.get_local_placement(obj.ObjectPlacement), mm)  # fmt: skip
        return HostPlace(obj.Name or "", obj.GlobalId, m)

    room = _room(layout)
    on = place(at)
    assert on is not None
    earth: list[tuple[str, Any]] = []
    if site is not None:
        earth = [(k, v) for k in ("RefLatitude", "RefLongitude") if (v := getattr(site, k))]
        if site.RefElevation is not None:
            earth.append(("RefElevation", site.RefElevation * mm))
    context = next((c for c in f.by_type("IfcGeometricRepresentationContext",
                                         include_subtypes=False)
                    if c.ContextType in ("Model", None)), None)  # fmt: skip
    axes, north = None, ()
    if context is not None:
        m = _matrix(up.get_axis2placement(context.WorldCoordinateSystem), mm)
        axes = m if m != _IDENTITY else None
        north = tuple(context.TrueNorth.DirectionRatios[:2]) if context.TrueNorth else ()
    project = f.by_type("IfcProject")[0]
    crs, conversion, unit = _on_the_map(f, mm / 1000)
    schema = {"IFC4X3": "IFC4X3_ADD2"}.get(f.schema, f.schema_identifier)
    return Host(name if isinstance(building, str | Path) else "",
                schema if schema in SCHEMAS else "IFC4", project.Name or "", project.GlobalId, on,
                place(whole), place(site), scope or scope_of(layout, at.GlobalId),
                room.name if room else "", room.source_id[4:] if room else "", tuple(earth), axes,
                north, crs, conversion, unit)  # fmt: skip


_IDENTITY: Matrix = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0),
                     (0.0, 0.0, 0.0, 1.0))  # fmt: skip


def _on_the_map(f: Any, project_m: float) -> tuple[Any, Any, tuple[str, float]]:
    """The map conversion for a file in millimeters, from one in units of ``project_m``."""
    found = f.by_type("IfcMapConversion") if f.schema != "IFC2X3" else ()
    if not found:
        return (), (), ("METRE", 1.0)
    c, crs = found[0], found[0].TargetCRS
    unit = getattr(crs, "MapUnit", None)
    if unit is None:  # the project's own, which ours is not
        map_m, name = project_m, "METRE" if project_m == 1.0 else "MAP UNIT"
    else:
        map_m, name = _meters(unit), unit.Name
    true = 1.0 if c.Scale is None else c.Scale * map_m / project_m
    # Many tools leave the scale at 1 when the project is in mm and the map in m: a scale is close
    # to 1 once both are in the same unit, and one that isn't was left out.
    true = true if _SCALE[0] < true < _SCALE[1] else 1.0
    said = [(k, getattr(c, k)) for k in ("Eastings", "Northings", "OrthogonalHeight",
                                         "XAxisAbscissa", "XAxisOrdinate")]  # fmt: skip
    said += [(k, getattr(c, k)) for k in ("FactorX", "FactorY", "FactorZ") if hasattr(c, k)]
    told = [
        (k, getattr(crs, k, None))
        for k in (
            "Name",
            "Description",
            "GeodeticDatum",
            "VerticalDatum",
            "MapProjection",
            "MapZone",
        )
    ]
    return (tuple((k, v) for k, v in told if v is not None),
            (*((k, v) for k, v in said if v is not None), ("Scale", true * 0.001 / map_m)),
            (name, map_m))  # fmt: skip


def _meters(unit: Any) -> float:
    """How long a length unit is."""
    import ifcopenshell.util.unit as uu

    if unit.is_a("IfcConversionBasedUnit"):
        by = unit.ConversionFactor
        return float(by.ValueComponent.wrappedValue) * _meters(by.UnitComponent)
    prefix = getattr(unit, "Prefix", None)
    multiplier: Any = uu.get_prefix_multiplier  # IfcOpenShell gives it no types
    return float(multiplier(prefix))


# --- the model ------------------------------------------------------------------------------------


def _host_ref(**ids: str) -> Pset:
    return "ICT_HostRef", tuple((k, ("IfcIdentifier", v)) for k, v in ids.items() if v)


def _zone(s: Element, schema: str) -> Element:
    """A pod, MDA or other part of a room that you marked out, as a zone."""
    kind = next((v[1] for name, props in s.psets if name == "ICT_Space" for k, v in props
                 if k == "Kind"), "area")  # fmt: skip
    host = (_host_ref(Space=s.parent[4:]),) if s.parent.startswith("ifc:") else ()
    return replace(s, ifc_class="IfcSpatialZone", predefined="USERDEFINED",
                   object_type=str(kind).upper(), quantities=(), parent="", style="zone",
                   psets=(*s.psets, *host))  # fmt: skip


def _notes(layout: Layout, schema: str) -> Iterator[Element]:
    """What each door is for, on the floor in the door."""
    for k in layout.floor.keepouts:
        if k.kind != "door" or not k.uses:
            continue
        said = f"{', '.join(k.uses).capitalize()}. Access: {k.access or 'not given'}."
        note: Pset = ("ICT_DoorNote", (("Door", ("IfcLabel", k.name)),
                                        ("Use", ("IfcLabel", ", ".join(k.uses))),
                                        *([("Access", ("IfcLabel", k.access))] if k.access
                                          else [])))  # fmt: skip
        door = k.source_id[4:] if k.source_id.startswith("ifc:") else ""
        yield Element(f"note:door:{door or k.name}", "IfcAnnotation",
                      "" if schema == "IFC4" else "USERDEFINED", "DOORNOTE",
                      f"Door {k.name}: {', '.join(k.uses)}", (0.0, 0.0, 0.0), description=said,
                      geometry=(Geometry("prism", outline=tuple((x + 0.0, -y + 0.0)
                                                                for x, y in k.outline),
                                         dz=_NOTE_MM),),
                      style="zone", psets=(note, _host_ref(Door=door)) if door
                      else (note,))  # fmt: skip


def beside_model(
    layout: Layout,
    host: Host,
    plant: Plant | None = None,
    *,
    schema: str = "",
    since: Layout | None = None,
    detail: str = "usual",
    raised_floor: RaisedFloor | None = None,
    bonding_grid: BondingGrid | None = None,
    hung: Iterable[Trapeze] | None = None,
) -> IfcModel:
    """The parts of a layout that are not in the architect's model, on the architect's story.

    Parameters
    ----------
    layout
        The layout.
    host
        The architect's model, from ``host_of``.
    plant
        The plant of its devices and cables.
    schema
        The IFC schema; the architect's own by default, and IFC4 beside a file in an older one.
    since
        The layout as it was last issued: what is new or different since then says so
        (``ICT_Change``).
    detail
        ``usual`` or ``fine``, as for ``ifc.model.ifc_model``.
    raised_floor
        The raised floor under it, when that is yours and not the architect's.
    bonding_grid
        The bonding grid under that floor.
    hung
        The trapezes to draw, as for ``ifc.model.ifc_model``.

    Returns
    -------
    IfcModel
        The model. Its keys are the layout's own: ``to_ifc_beside`` gives them their GlobalIds.

    Raises
    ------
    IfcModelError
        The schema isn't one the library writes, two parts have one key, or there is nothing in the
        layout but the building.
    """
    schema = schema or host.schema
    whole = ifc_model(layout, plant, schema=schema, project=layout.name or layout.floor.name,
                      site=host.site.name if host.site else "",
                      building=host.building.name if host.building else "", detail=detail,
                      raised_floor=raised_floor, bonding_grid=bonding_grid, hung=hung)  # fmt: skip
    if not layout.spaces:  # the room that ifc_model makes of a floor that has none
        whole.spaces = []
    m = added_parts(whole)
    if not (m.elements or m.spaces or m.zones):
        raise IfcModelError("There is nothing in this layout that isn't in the building already.")

    def linked(e: Element) -> Element:
        space = e.space[4:] if e.space.startswith("ifc:") else ""
        part_of = e.parent[4:] if e.parent.startswith("ifc:") else ""
        if not (space or part_of):
            return e
        return replace(e, space="" if space else e.space, parent="" if part_of else e.parent,
                       psets=(*e.psets, _host_ref(Space=space, PartOf=part_of)))  # fmt: skip

    m.elements = [*map(linked, m.elements), *_notes(layout, schema)]
    m.zones = [*(_zone(s, schema) for s in m.spaces), *m.zones]
    m.spaces = []
    m.story, m.story_key = host.story.name, f"ifc:{host.story.global_id}"
    m.elevation_mm = host.story.matrix[2][3]
    m.story_psets = (("ICT_HostModel", tuple(
        (k, (kind, v)) for k, kind, v in (
            ("File", "IfcLabel", host.file), ("Project", "IfcLabel", host.project),
            ("ProjectId", "IfcIdentifier", host.project_id), ("Space", "IfcLabel", host.space),
            ("SpaceId", "IfcIdentifier", host.space_id)) if v)),)  # fmt: skip
    if since is not None:
        _mark(m, layout, since)
    return m


def _mark(m: IfcModel, layout: Layout, since: Layout) -> None:
    """Says on each part what is different about it since the layout before."""
    told: dict[str, list[LayoutChange]] = {}
    keys = _keys(layout)
    for c in _compared(since, layout):
        if c.kind != "removed" and (key := keys.get((c.part, c.name))):
            told.setdefault(key, []).append(c)

    def marked(e: Any) -> Any:
        if not (mine := told.get(e.key)):
            return e
        kinds = ", ".join(dict.fromkeys(c.kind for c in mine))
        said = " ".join(c.message for c in mine)
        return replace(e, psets=(*e.psets, ("ICT_Change", (
            ("Kind", ("IfcLabel", kinds)), ("Description", ("IfcText", said))))))  # fmt: skip

    m.elements, m.zones, m.groups = ([marked(e) for e in x]
                                     for x in (m.elements, m.zones, m.groups))  # fmt: skip


# --- the file -------------------------------------------------------------------------------------


def _axis(f: Any, m: Any) -> Any:
    def point(name: str, *v: float) -> Any:
        return f.create_entity(name, tuple(round(float(x), 12) + 0.0 for x in v))

    return f.create_entity("IfcAxis2Placement3D",
                           f.create_entity("IfcCartesianPoint", tuple(round(float(m[i][3]), 6) + 0.0
                                                                      for i in range(3))),
                           point("IfcDirection", *(m[i][2] for i in range(3))),
                           point("IfcDirection", *(m[i][0] for i in range(3))))  # fmt: skip


def _put(f: Any, host: Host) -> None:
    """Gives the site, building and story the architect's GlobalIds and places, and the file its
    place on the earth."""
    import numpy as np

    before = np.identity(4)
    for cls, place in (("IfcSite", host.site), ("IfcBuilding", host.building),
                       ("IfcBuildingStorey", host.story)):  # fmt: skip
        if place is None:
            continue
        obj = f.by_type(cls)[0]
        obj.GlobalId, obj.Name = place.global_id, place.name or None
        here = np.array(place.matrix)
        was = obj.ObjectPlacement.RelativePlacement
        obj.ObjectPlacement.RelativePlacement = _axis(f, np.linalg.inv(before) @ here)
        f.remove(was)
        before = here
    for k, v in host.earth:
        setattr(f.by_type("IfcSite")[0], k, v)
    context = f.by_type("IfcGeometricRepresentationContext", include_subtypes=False)[0]
    if host.axes is not None:
        context.WorldCoordinateSystem = _axis(f, host.axes)
    if host.north:
        context.TrueNorth = f.create_entity("IfcDirection", host.north)
    if not host.conversion:
        return
    name, meters = host.map_unit
    unit = f.create_entity("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")
    if meters != 1.0:
        size = f.create_entity("IfcDimensionalExponents", 1, 0, 0, 0, 0, 0, 0)
        length = f.create_entity("IfcLengthMeasure", meters)
        by = f.create_entity("IfcMeasureWithUnit", length, unit)
        unit = f.create_entity("IfcConversionBasedUnit", size, "LENGTHUNIT", name, by)
    crs = f.create_entity("IfcProjectedCRS", **dict(host.crs), MapUnit=unit)
    said = dict(host.conversion)
    scaled = "FactorX" in said and f.schema != "IFC4"
    if not scaled:
        said = {k: v for k, v in said.items() if not k.startswith("Factor")}
    f.create_entity(
        "IfcMapConversionScaled" if scaled else "IfcMapConversion", context, crs, **said
    )


def _rename(f: Any, host: Host, theirs: set[str]) -> None:
    """Gives every other object the GlobalId it has in this layout. ``theirs`` are the architect's
    trays, which a cable or support may name."""
    keep = {p.global_id for p in (host.site, host.building, host.story) if p is not None}
    for obj in f.by_type("IfcRoot"):
        if obj.GlobalId not in keep:
            obj.GlobalId = _scoped(obj.GlobalId, host.scope)
    project = f.by_type("IfcProject")[0]
    project.GlobalId = beside_id("project", host.scope)  # the same whatever the layout is called
    for p in f.by_type("IfcPropertySingleValue"):  # GlobalIds that parts give of each other
        if p.Name in ("Carriers", "Holds"):
            ids = " ".join(i if i in theirs else _scoped(i, host.scope)
                           for i in p.NominalValue.wrappedValue.split())  # fmt: skip
            p.NominalValue = f.create_entity(p.NominalValue.is_a(), ids)


def to_ifc_beside(
    layout: Layout,
    building: str | Path | Host | Any,
    plant: Plant | None = None,
    *,
    story: str | None = None,
    scope: str = "",
    schema: str = "",
    since: Layout | None = None,
    detail: str = "usual",
    issued: datetime | date | str | None = None,
    author: str = "",
    organization: str = "",
    notice: str = "",
    style: StyleSheet | None = None,
    raised_floor: RaisedFloor | None = None,
    bonding_grid: BondingGrid | None = None,
    hung: Iterable[Trapeze] | None = None,
) -> Any:
    """A layout as an ``ifcopenshell.file`` that lies on the architect's model.

    Parameters
    ----------
    layout
        The layout, from ``ifc.site.site_from_ifc`` on the architect's file, with your design in it.
    building
        The architect's IFC file, or an open ``ifcopenshell.file``, which is only read, or what
        ``host_of`` found in it.
    plant
        The plant of its devices and cables.
    story
        The story's name or GlobalId; the one the layout's rooms are on by default.
    scope
        A GlobalId of your own to make the layout's with (``host_of``).
    schema
        The IFC schema; the architect's own by default, and IFC4 beside a file in an older one.
    since
        The layout as it was last issued: what is new or different since then says so.
    detail
        ``usual`` or ``fine``, as for ``ifc.model.ifc_model``.
    issued
        The header's time stamp; ``SOURCE_DATE_EPOCH`` or now by default.
    author
        The header's author.
    organization
        The header's organization.
    notice
        A copyright notice for the header.
    style
        A style sheet for the surface colors, as for ``ifc.write.to_ifc``.
    raised_floor
        The raised floor under it, when that is yours and not the architect's.
    bonding_grid
        The bonding grid under that floor.
    hung
        The trapezes to draw, as for ``ifc.model.ifc_model``.

    Returns
    -------
    object
        The ``ifcopenshell.file``.

    Raises
    ------
    IfcReadError
        The building's file cannot be read, doesn't have the layout's rooms, or has no such story.
    IfcModelError
        There is nothing in the layout but the building, or it cannot be written as it stands.
    """
    from .write import model_to_ifc

    host = building if isinstance(building, Host) else host_of(building, layout, story=story,
                                                               scope=scope)  # fmt: skip
    m = beside_model(layout, host, plant, schema=schema, since=since, detail=detail,
                     raised_floor=raised_floor, bonding_grid=bonding_grid, hung=hung)  # fmt: skip
    f = model_to_ifc(m, issued=issued, author=author, organization=organization, notice=notice,
                     style=style)  # fmt: skip
    _put(f, host)
    _rename(f, host, {w.source_id[4:] for w in layout.pathways if w.source_id.startswith("ifc:")})
    return f


def write_ifc_beside(layout: Layout, path: str | Path, building: str | Path,
                     plant: Plant | None = None, *, story: str | None = None, scope: str = "",
                     **options: Any) -> Host:  # fmt: skip
    """Write a layout to an IFC file that lies on the architect's model.

    Parameters
    ----------
    layout
        The layout, from ``ifc.site.site_from_ifc`` on the architect's file, with your design in it.
    path
        The file to write.
    building
        The architect's IFC file. It is only read.
    plant
        The plant of its devices and cables.
    story
        The story's name or GlobalId; the one the layout's rooms are on by default.
    scope
        A GlobalId of your own to make the layout's with (``host_of``).
    **options
        The others of ``to_ifc_beside``.

    Returns
    -------
    Host
        What the file shares with the architect's: its story, room and ``scope``.

    Raises
    ------
    IfcModelError
        ``path`` is the building's own file, or the layout cannot be written.
    IfcReadError
        The building's file cannot be read, doesn't have the layout's rooms, or has no such story.
    """
    out = Path(path)
    if out.exists() and Path(building).exists() and out.samefile(building):
        raise IfcModelError(f"{path} is the building's own file, which stays as it is: give "
                            "another name for the layout's.")  # fmt: skip
    host = host_of(building, layout, story=story, scope=scope)
    f = to_ifc_beside(layout, host, plant, **options)
    out.write_text(f.to_string(), encoding="utf-8", newline="\n")
    return host


# --- what changed ---------------------------------------------------------------------------------


def _keys(layout: Layout) -> dict[tuple[str, str], str]:
    """The key of each part, by what ``spaces.layout_changes`` calls it. A name that two parts of a
    kind have is left out, since it says neither."""

    def every() -> Iterator[tuple[str, str, str]]:
        for r in layout.racks:
            yield "rack", r.facility_id or r.rack.name, rack_key(layout, r)
        for w in layout.pathways:
            read = w.source_id.startswith("ifc:") and len(w.points) == 2
            yield "pathway", w.name, run_key(w, 1) if read else pathway_key(w)
        for s in layout.spaces:
            yield "room", s.name, space_key(s)
        for k in layout.floor.keepouts:
            yield k.kind, k.name, keepout_key(k)
        for c in layout.containment:
            yield "containment", c.name, f"containment:{c.label}"
        for z in layout.zones:
            yield "coordination zone", z.name, f"zone:{z.name}"

    found = list(every())
    times = Counter((part, name) for part, name, _ in found)
    return {(part, name): key for part, name, key in found if name and times[part, name] == 1}


def _compared(before: Layout, after: Layout) -> list[LayoutChange]:
    from ..spaces.layout_changes import compare

    return compare(before, after)


def part_changes(before: Layout, after: Layout, scope: str = "") -> list[PartChange]:
    """What is different between two layouts of a hall, each with the GlobalId of the part it is
    about in the files ``write_ifc_beside`` makes of them.

    Parameters
    ----------
    before
        The layout as it was issued.
    after
        The layout as it is.
    scope
        The GlobalId that their own are made with; ``scope_of`` the later layout by default.

    Returns
    -------
    list[PartChange]
        The differences, as ``spaces.layout_changes`` finds and says them; empty when there are
        none.

    Raises
    ------
    IfcModelError
        The layout is not for one room that was read from IFC, and no scope is given.
    """
    scope = scope or scope_of(after)
    old, new = _keys(before), _keys(after)
    theirs = {s.name for x in (before, after) for s in _read_spaces(x)}
    out = []
    for c in _compared(before, after):
        if c.part == "room" and c.name not in theirs:  # a pod, which the file has as a zone
            message = c.message.replace(f"Room {c.name}", c.name, 1)
            out.append(PartChange(c.kind, "zone", c.name, message, beside_id(f"space:{c.name}",
                                                                             scope)))  # fmt: skip
            continue
        key = (old if c.kind == "removed" else new).get((c.part, c.name), "")
        out.append(PartChange(c.kind, c.part, c.name, c.message,
                              beside_id(key, scope) if key else ""))  # fmt: skip
    return out


def change_counts(changes: Iterable[PartChange]) -> dict[tuple[str, str], int]:
    """How many parts of each sort changed in each way: a line or two on a big revision.

    Parameters
    ----------
    changes
        The changes, from ``part_changes``.

    Returns
    -------
    dict[tuple[str, str], int]
        The number of parts by what they are and the kind of change, such as ``("rack", "moved")``,
        the most first. A part counts once for each kind.
    """
    once = {(c.part, c.kind, c.global_id or c.name) for c in changes}
    found = Counter((part, kind) for part, kind, _ in once)
    return dict(sorted(found.items(), key=lambda x: (-x[1], x[0])))


def change_rows(changes: Iterable[PartChange]) -> list[tuple[str, ...]]:
    """Changes as the rows of a table, its header first.

    Parameters
    ----------
    changes
        The changes, from ``part_changes``.

    Returns
    -------
    list[tuple[str, ...]]
        The rows.
    """
    return [("Change", "Part", "Name", "What changed", "GlobalId"),
            *((c.kind, c.part, c.name, c.message, c.global_id) for c in changes)]  # fmt: skip

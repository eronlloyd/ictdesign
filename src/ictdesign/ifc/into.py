"""A layout written into the architect's IFC model itself, with everything that was there left as
it is (#945).

``ifc.beside`` gives the building team a second file to open together with theirs.
``add_to_ifc`` writes the same parts into their open model instead, for a tool that takes one file:

* **nothing of theirs changes.** Openings, doors in their walls, what stands on the site, the other
  stories and every GlobalId stay, because the model is added to and never written anew;
* **in their schema and units.** A model in feet gets feet;
* **the same GlobalIds** as in the file beside the building (``beside_id``), so a comment on a
  cabinet in one finds it in the other;
* **again and again.** The parts say in their ``IfcOwnerHistory`` that ictdesign.dev wrote them and
  for which room. Adding a later layout to the same model updates them in place, takes out those
  that the layout no longer has, and leaves what others have attached to the rest.

``write_ifc_into`` does it from file to file. The architect's file is read and never written.

>>> _whose("0PApbNC79Qhwk1Vocqb0Bq")
'Parts of the layout with GlobalIds made for 0PApbNC79Qhwk1Vocqb0Bq'
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .beside import Host, _rename, _up_to, beside_model, host_of
from .mapping import SCHEMAS
from .model import IfcModelError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from datetime import date

    from ..cabling.connections import Plant
    from ..draw.styles import StyleSheet
    from ..pathways.trapezes import Trapeze
    from ..spaces.floor import Layout
    from ..spaces.raised_floor import RaisedFloor
    from ..spaces.raised_floor_bonding import BondingGrid

__all__ = ["Written", "add_to_ifc", "write_ifc_into"]

_PLACES = ("IfcProject", "IfcSite", "IfcBuilding", "IfcBuildingStorey")


@dataclass(frozen=True, slots=True)
class Written:
    """What was written into a model: the ``host`` it went to, and how many objects (cabinets,
    devices, sections of tray, supports, cables, pods) were ``added``, ``updated`` because an
    earlier layout had them, and ``removed`` because this one has them no more."""

    host: Host
    added: int
    updated: int
    removed: int


def _whose(scope: str) -> str:
    """What the owner history of a layout's parts says, to find them again."""
    return f"Parts of the layout with GlobalIds made for {scope}"


# --- units ----------------------------------------------------------------------------------------


class _Units:
    """How to say a measure of one file in the units of another."""

    def __init__(self, ours: Any, theirs: Any):
        import ifcopenshell

        schema: Any = ifcopenshell.schema_by_name(theirs.schema_identifier)
        self.known = {x for name in ("IfcUnitEnum", "IfcDerivedUnitEnum")
                      for x in schema.declaration_by_name(name).enumeration_items()}  # fmt: skip
        self.ours, self.theirs = ours, theirs
        self.factors: dict[str, float] = {}
        self.missing: dict[str, Any] = {}  # measure -> our unit, which their project doesn't have

    def factor(self, measure: str) -> float:
        """What a measure of ours is multiplied by."""
        import ifcopenshell.util.unit as uu

        if measure not in self.factors:
            unit_type: Any = uu.get_measure_unit_type  # typed for five measures only
            kind, by = unit_type(measure), 1.0
            if kind in self.known and kind != "USERDEFINED":
                mine, other = (uu.get_project_unit(f, kind) for f in (self.ours, self.theirs))
                if mine is not None and other is None and kind != "LENGTHUNIT":
                    self.missing[measure] = mine
                else:
                    by = (uu.calculate_unit_scale(self.ours, kind)
                          / uu.calculate_unit_scale(self.theirs, kind))  # fmt: skip
            self.factors[measure] = by
        return self.factors[measure]


def _scaled(v: Any, by: float) -> Any:
    if isinstance(v, tuple):
        return tuple(_scaled(x, by) for x in v)
    return v if v is None else float(f"{v * by:.12g}")  # no float noise in the file


def _measure(kind: Any) -> str:
    """The measure type of an attribute, or of the numbers in its lists; empty for another."""
    while kind.as_aggregation_type() is not None:
        kind = kind.as_aggregation_type().type_of_element()
    named = kind.as_named_type()
    declared = named.declared_type() if named is not None else None
    name = declared.name() if declared is not None and declared.as_type_declaration() else ""
    return name if name.endswith("Measure") else ""


# --- entities -------------------------------------------------------------------------------------


def _entities(v: Any) -> Iterator[Any]:
    """The entities that an attribute's value refers to, typed values left out."""
    if isinstance(v, tuple):
        for x in v:
            yield from _entities(x)
    elif hasattr(v, "is_a") and v.id():
        yield v


def _refers_to(e: Any) -> list[int]:
    return [x.id() for v in e for x in _entities(v)]


class _Into:
    """Copies the objects of a file of ours into the architect's, or over their earlier copies."""

    def __init__(self, ours: Any, theirs: Any, story: Any, history: Any):
        import ifcopenshell

        self.ours, self.f, self.history = ours, theirs, history
        self.schema: Any = ifcopenshell.schema_by_name(theirs.schema_identifier)
        self.units = _Units(ours, theirs)
        self.measures: dict[str, list[str]] = {}
        self.there = {e.GlobalId: e for e in theirs.by_type("IfcRoot")}
        self.enums = {e.Name: e for e in theirs.by_type("IfcPropertyEnumeration")}
        self.to: dict[int, Any] = {}  # an entity of ours -> the one in their file
        self.loose: list[int] = []  # what an updated or removed object referred to
        self.new: set[str] = set()
        self.updated: set[str] = set()
        self._places(story)

    def _places(self, story: Any) -> None:
        """Their site, building, story and drawing contexts stand for ours."""
        whole = _up_to(story, "IfcBuilding")
        for cls, obj in zip(_PLACES, (self.f.by_type("IfcProject")[0],
                                      _up_to(whole or story, "IfcSite"), whole, story),
                            strict=True):  # fmt: skip
            mine = self.ours.by_type(cls)[0]
            self.to[mine.id()] = obj
            if cls != "IfcProject":
                self.to[mine.ObjectPlacement.id()] = obj.ObjectPlacement if obj else None
        main, body = "IfcGeometricRepresentationContext", "IfcGeometricRepresentationSubContext"
        mine = self.ours.by_type(main, include_subtypes=False)[0]
        contexts = [c for c in self.f.by_type(main, include_subtypes=False)
                    if c.ContextType in ("Model", None)]  # fmt: skip
        if not contexts:
            raise IfcModelError("The building's model has no context for 3D shapes, so nothing can "
                                "be added to it: write the layout beside it.")  # fmt: skip
        self.to[mine.id()] = contexts[0]
        mine = self.ours.by_type(body)[0]
        found = [c for c in self.f.by_type(body) if c.ContextIdentifier == mine.ContextIdentifier
                 and c.TargetView == mine.TargetView]  # fmt: skip
        self.to[mine.id()] = found[0] if found else self.f.create_entity(
            body, ContextIdentifier=mine.ContextIdentifier, ContextType=mine.ContextType,
            ParentContext=contexts[0], TargetView=mine.TargetView)  # fmt: skip

    def all(self) -> None:
        """Copies every object that is not a place, every relation of one, and the colors."""
        places = {self.ours.by_type(cls)[0].id() for cls in _PLACES}
        for e in sorted(self.ours.by_type("IfcRoot"), key=lambda e: e.id()):
            if e.id() in places:
                continue
            if e.is_a("IfcRelationship"):
                ends = _ends(e)
                if all(i in places for i in ends):  # theirs has its own site, building and story
                    continue
                if any(i in self.to and self.to[i] is None for i in ends):
                    continue  # a system of a building that their model doesn't have
            self.copy(e)
        for e in self.ours.by_type("IfcStyledItem"):
            self.copy(e)

    def value(self, v: Any, measure: str) -> Any:
        if isinstance(v, tuple):
            if measure:
                return _scaled(v, self.units.factor(measure))
            return tuple(self.value(x, "") for x in v)
        if hasattr(v, "is_a"):
            if v.id():
                return self.copy(v)
            kind = v.is_a()
            by = self.units.factor(kind) if kind.endswith("Measure") else 1.0
            return self.f.create_entity(kind, _scaled(v.wrappedValue, by) if by != 1.0
                                        else v.wrappedValue)  # fmt: skip
        return _scaled(v, self.units.factor(measure)) if measure and v is not None else v

    def copy(self, e: Any) -> Any:
        """Theirs for an entity of ours."""
        if e.id() in self.to:
            return self.to[e.id()]
        cls = e.is_a()
        if cls == "IfcPropertyEnumeration" and _values(self.enums.get(e.Name)) == _values(e):
            return self.to.setdefault(e.id(), self.enums[e.Name])  # its name is unique in a file
        if cls not in self.measures:
            about = self.schema.declaration_by_name(cls).all_attributes()
            self.measures[cls] = [_measure(a.type_of_attribute()) for a in about]
        measures = self.measures[cls]
        if cls == "IfcMeasureWithUnit":  # it has a unit of its own
            values = [e.ValueComponent, self.copy(e.UnitComponent)]
            values[0] = self.f.create_entity(values[0].is_a(), values[0].wrappedValue)
        else:
            values = [self.value(v, m) for v, m in zip(e, measures, strict=True)]
        self._say_unit(e, cls, measures, values)
        got = self._root(e, cls, values) if e.is_a("IfcRoot") else self._make(cls, values)
        self.to[e.id()] = got
        return got

    def _say_unit(self, e: Any, cls: str, measures: list[str], values: list[Any]) -> None:
        """A property or quantity in a unit that their project doesn't have names it."""
        if cls == "IfcPropertySingleValue":
            kind = e.NominalValue.is_a() if e.NominalValue is not None else ""
        elif e.is_a("IfcPhysicalSimpleQuantity"):
            kind = next((m for m in measures if m), "")
        else:
            return
        if e.Unit is None and (unit := self.units.missing.get(kind)) is not None:
            names = [a.name() for a in self.schema.declaration_by_name(cls).all_attributes()]
            values[names.index("Unit")] = self.copy(unit)

    def _make(self, cls: str, values: list[Any]) -> Any:
        if cls == "IfcSIUnit":  # its dimensions come from its name
            values[0] = None
        return self.f.create_entity(cls, *values)

    def _root(self, e: Any, cls: str, values: list[Any]) -> Any:
        values[1] = self.history
        was = self.there.get(e.GlobalId)
        if was is not None and was.is_a() == cls:
            self.loose += _refers_to(was)
            for i, v in enumerate(values):
                was[i] = v
            self.updated.add(e.GlobalId)
            return was
        if was is not None:  # the same part as something else, such as a tray that is a duct now
            self.remove([e.GlobalId])
        self.new.add(e.GlobalId)
        return self._make(cls, values)

    # --- taking out -------------------------------------------------------------------------------

    def remove(self, global_ids: Iterable[str]) -> None:
        """Takes objects out, and the relations that are nothing without them."""
        gone = {self.there[g].id() for g in global_ids}
        while gone:
            about = {r.id() for i in gone for r in self.f.get_inverse(self.f.by_id(i))
                     if r.is_a("IfcRelationship")} - gone  # fmt: skip
            for i in sorted(gone):
                self._drop(i)
            gone = {i for i in about if self._broken(self.f.by_id(i))}

    def _drop(self, i: int) -> None:
        e = self.f.by_id(i)
        self.loose += _refers_to(e)
        if e.is_a("IfcRoot"):
            self.there.pop(e.GlobalId, None)
        self.f.remove(e)

    def _broken(self, e: Any) -> bool:
        """Whether something that an entity must have is gone."""
        attributes = self.schema.declaration_by_name(e.is_a()).all_attributes()
        return any(v in (None, ()) and not a.optional()
                   for v, a in zip(e, attributes, strict=True))  # fmt: skip

    def sweep(self) -> None:
        """Takes out the shapes, places and values that nothing uses since the change."""
        while self.loose:
            i = self.loose.pop()
            try:
                e = self.f.by_id(i)
            except RuntimeError:  # taken out already
                continue
            root = e.is_a("IfcRoot") and not e.is_a("IfcPropertySetDefinition")
            if root or e.is_a("IfcRepresentationContext") or e.is_a("IfcOwnerHistory"):
                continue
            users = list(self.f.get_inverse(e))
            on_it = [u for u in users if u.is_a("IfcStyledItem") and not self.f.get_inverse(u)]
            layers = [u for u in users if u.is_a("IfcPresentationLayerAssignment")]
            if len(users) > len(on_it) + len(layers):
                continue
            for u in on_it:
                self._drop(u.id())
            self._drop(i)
            for u in layers:
                if self._broken(u):
                    self._drop(u.id())


def _values(enumeration: Any) -> list[Any]:
    return [x.wrappedValue for x in enumeration.EnumerationValues] if enumeration else []


def _ends(rel: Any) -> list[int]:
    """The objects that a relation is between."""
    return [x.id() for v in list(rel)[4:] for x in _entities(v) if x.is_a("IfcRoot")]


# --- the owner history ----------------------------------------------------------------------------


def _earlier(f: Any, scope: str) -> tuple[Any, set[str]]:
    """The owner history of a layout's parts in a model, None before the first, and their
    GlobalIds."""
    for h in f.by_type("IfcOwnerHistory"):
        if h.OwningUser.TheOrganization.Description == _whose(scope):
            return h, {e.GlobalId for e in f.get_inverse(h) if e.is_a("IfcRoot")}
    return None, set()


def _history(f: Any, scope: str, when: int) -> Any:
    """The owner history for a layout's parts: theirs from before, or a new one."""
    from .. import __version__
    from .write import CREDIT

    app = next((a for a in f.by_type("IfcApplication") if a.ApplicationIdentifier == CREDIT), None)
    if app is None:
        app = f.create_entity("IfcApplication", f.create_entity("IfcOrganization", None, CREDIT),
                              __version__, CREDIT, CREDIT)  # fmt: skip
    app.Version = __version__
    history, _ = _earlier(f, scope)
    if history is not None:
        history.LastModifiedDate, history.ChangeAction = when, "MODIFIED"
        return history
    user = f.create_entity("IfcPersonAndOrganization", f.create_entity("IfcPerson", CREDIT),
                           f.create_entity("IfcOrganization", None, CREDIT,
                                           _whose(scope)))  # fmt: skip
    return f.create_entity("IfcOwnerHistory", OwningUser=user, OwningApplication=app,
                           CreationDate=when)  # fmt: skip


def _read_from_it(layout: Layout, before: set[str]) -> list[str]:
    """The parts of a layout that were read from what an earlier one wrote."""
    parts = [(r.source_id, r.facility_id or r.rack.name) for r in layout.racks]
    parts += [(x.source_id, x.name) for those in (layout.pathways, layout.spaces,
                                                  layout.floor.keepouts)
              for x in those]  # fmt: skip
    return [name for source, name in parts if source.startswith("ifc:") and source[4:] in before]


# --- the model ------------------------------------------------------------------------------------


def add_to_ifc(
    file: Any,
    layout: Layout,
    plant: Plant | None = None,
    *,
    story: str | None = None,
    scope: str = "",
    since: Layout | None = None,
    detail: str = "usual",
    issued: datetime | date | str | None = None,
    style: StyleSheet | None = None,
    raised_floor: RaisedFloor | None = None,
    bonding_grid: BondingGrid | None = None,
    hung: Iterable[Trapeze] | None = None,
) -> Written:
    """Write a layout's parts into the architect's open model, which keeps all it has.

    Parameters
    ----------
    file
        The architect's model, an open ``ifcopenshell.file`` in IFC4 or IFC4X3_ADD2. It is changed
        in place.
    layout
        The layout, from ``ifc.site.site_from_ifc`` on the architect's model, with your design in
        it. What was read from the model is there already and is not written.
    plant
        The plant of its devices and cables.
    story
        The story's name or GlobalId; the one the layout's rooms are on by default.
    scope
        A GlobalId of your own to make the layout's with (``ifc.beside.host_of``), for a second
        layout in the same room.
    since
        The layout as it was last issued: what is new or different since then says so
        (``ICT_Change``).
    detail
        ``usual`` or ``fine``, as for ``ifc.model.ifc_model``.
    issued
        The time in the header and in the parts' owner history; ``SOURCE_DATE_EPOCH`` or now by
        default.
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
    Written
        Where it went, and how many objects were added, updated and removed.

    Raises
    ------
    IfcReadError
        The model doesn't have the layout's rooms, or has no such story.
    IfcModelError
        The model is in another schema, there is nothing in the layout but the building, or the
        layout was read from a model that has these parts already.
    """
    from .write import header_time, model_to_ifc

    if file.schema_identifier not in SCHEMAS:
        raise IfcModelError(f"The building's model is in {file.schema_identifier}, and a layout is "
                            f"added only to {' or '.join(SCHEMAS)}: write it beside the model "
                            "(ifc.beside).")  # fmt: skip
    host = host_of(file, layout, story=story, scope=scope)
    m = beside_model(layout, host, plant, since=since, detail=detail, raised_floor=raised_floor,
                     bonding_grid=bonding_grid, hung=hung)  # fmt: skip
    m.story_psets = ()  # they say which file the building is in, and it is this one
    stamp = header_time(issued)
    ours = model_to_ifc(m, issued=stamp, style=style)
    _rename(ours, host, {w.source_id[4:] for w in layout.pathways
                         if w.source_id.startswith("ifc:")})  # fmt: skip

    when = int(datetime.fromisoformat(stamp).replace(tzinfo=UTC).timestamp())
    _, before = _earlier(file, host.scope)
    if again := _read_from_it(layout, before):
        raise IfcModelError(f"This layout was read from a model that it was already added to "
                            f"({', '.join(again[:3])}{' ...' if len(again) > 3 else ''}). Give the "
                            "layout that you saved, or read the hall from the architect's own "
                            "file.")  # fmt: skip
    history = _history(file, host.scope, when)
    objects = {e.GlobalId for e in file.by_type("IfcProduct")}
    into = _Into(ours, file, file.by_guid(host.story.global_id), history)
    into.all()
    stale = before - into.new - into.updated
    into.remove(sorted(stale & set(into.there)))
    into.sweep()
    file.header.file_name.time_stamp = stamp
    now = {e.GlobalId for e in file.by_type("IfcProduct")}
    return Written(host, len(now - objects), len(into.updated & now), len(objects - now))


def write_ifc_into(layout: Layout, path: str | Path, building: str | Path,
                   plant: Plant | None = None, **options: Any) -> Written:  # fmt: skip
    """Write the architect's whole model to a new file, with a layout's parts in it.

    Parameters
    ----------
    layout
        The layout, from ``ifc.site.site_from_ifc`` on the architect's file, with your design in it.
    path
        The file to write.
    building
        The architect's IFC file, or one that this function wrote before, whose parts of this
        layout are brought up to date. It is only read.
    plant
        The plant of its devices and cables.
    **options
        The others of ``add_to_ifc``.

    Returns
    -------
    Written
        Where it went, and how many objects were added, updated and removed.

    Raises
    ------
    IfcReadError
        The building's file cannot be read, doesn't have the layout's rooms, or has no such story.
    IfcModelError
        ``path`` is the building's own file, or ``add_to_ifc`` cannot add the layout.
    """
    from .read import _open

    out = Path(path)
    if out.exists() and Path(building).exists() and out.samefile(building):
        raise IfcModelError(f"{path} is the building's own file, which stays as it is: give "
                            "another name for the one with the layout in it.")  # fmt: skip
    f = _open(building)
    written = add_to_ifc(f, layout, plant, **options)
    out.write_text(f.to_string(), encoding="utf-8", newline="\n")
    return replace(written, host=replace(written.host, file=Path(building).name))

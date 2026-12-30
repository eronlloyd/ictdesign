"""An IFC model checked against an IDS file (``ifc.ids``): what it lacks, element by element.

``check_model(model, ids)`` runs every specification of the file on a model of IFC2X3, IFC4 or
IFC4X3, from any program, and gives an ``IdsReport``: what each specification applies to, and
each element that fails it, with its GlobalId and why. ``IdsReport.to_bcf`` makes issues of
them for the people who make the model (``ifc.bcf``).

>>> import importlib.util
>>> from ictdesign.ifc.ids import Attribute, Entity, Ids, Specification
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> asked = Ids("Rooms", (Specification(
...     "Rooms are described", (Entity("IFCSPACE"),), (Attribute("Description"),)),))
>>> if importlib.util.find_spec("ifcopenshell"):
...     from ictdesign.ifc.write import to_ifc
...     lay = Layout(Floor("L1", rect(0, 0, 9000, 6000)))
...     lay.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 3000, 3000)))
...     [found] = check_model(to_ifc(lay, issued="2027-01-04"), asked).results
...     print(found.status, [(f.name, f.reasons) for f in found.failures])
... else:
...     print("fail [('TR-1', ('attribute Description has a value: it has none',))]")
fail [('TR-1', ('attribute Description has a value: it has none',))]

How it reads a model, where IDS leaves room or people are surprised:

* Measures are compared in SI units, whatever units the model is in, and an equal number may be
  off by a millionth, as IDS says. A bound is exact.
* Properties, materials and classifications of an element's type are the element's own, unless it
  has its own instead. Attributes are never taken from the type.
* In IFC2X3, a class that came later, such as ``IFCOUTLET``, is found by the type of the element
  (``IfcOutletType``).
* The IFC versions that a specification names don't stop it: it runs on any model, and
  ``Result.for_this_version`` says whether the model's version was one of them.

It needs the extra ``ictdesign[ifc]``. Tested against buildingSMART's own cases by
``scripts/ids_cases.py``.
"""

import math
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, time
from functools import cache, lru_cache
from pathlib import Path
from typing import Any, Literal, cast
from uuid import UUID, uuid5

from ..precision import IDS_TOLERANCE
from ..problems import Problem
from . import require_ifcopenshell
from .bcf import Bcf, Component, ModelFile, Topic, Viewpoint
from .ids import (
    _BOUNDS,
    FORMS,
    Attribute,
    Classification,
    Entity,
    Facet,
    Ids,
    IdsError,
    Material,
    PartOf,
    Property,
    Restriction,
    Specification,
    Value,
    pattern,
)

__all__ = ["Failure", "IdsReport", "Result", "check_model", "schema_problems"]

_LISTED = 200  # elements in the words of an issue
_TOPICS = UUID("0b0a3c5e-5b7e-5f43-9c0d-2f1a4e6b8d10")  # what the ids of issues are derived from


# --- one value ---


def _number(text: str) -> float | None:
    return float(text) if re.fullmatch(FORMS["xs:double"], text) else None


def _same(asked: str, got: object) -> bool:
    """Whether a value in a model is the one that a text in an IDS file stands for."""
    if isinstance(got, bool):
        return asked in (("true", "1") if got else ("false", "0"))
    if isinstance(got, int | float):
        if (v := _number(asked)) is None or not math.isfinite(v):
            return False
        # A number at the very edge is in: only the last bits of the arithmetic are let go.
        slack = 4 * math.ulp(max(abs(v), abs(got), IDS_TOLERANCE))
        return abs(got - v) <= abs(v) * IDS_TOLERANCE + IDS_TOLERANCE + slack
    return asked == got


_PERIOD = re.compile(
    r"(-?)P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)W)?(?:(\d+)D)?"
    r"(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?")  # fmt: skip


def _ordered(text: object, base: str) -> float | None:
    """A number, date, time or duration as a number to compare, or None when it isn't one."""
    if isinstance(text, bool):
        return None
    if isinstance(text, int | float):
        return float(text)
    if not isinstance(text, str):
        return None
    try:
        if base == "xs:duration":
            if not (m := _PERIOD.fullmatch(text)):
                return None
            y, mo, w, d, h, mi, s = (float(g or 0) for g in m.groups()[1:])
            days = y * 365.2425 + mo * 30.436875 + w * 7 + d
            return (-1 if m[1] else 1) * (days * 86400 + h * 3600 + mi * 60 + s)
        if base == "xs:time":
            t = time.fromisoformat(text)
            off = t.utcoffset()
            return (t.hour * 3600 + t.minute * 60 + t.second + t.microsecond / 1e6
                    - (off.total_seconds() if off else 0))  # fmt: skip
        if base in ("xs:date", "xs:dateTime"):
            when = datetime.fromisoformat(text)
            return (when if when.tzinfo else when.replace(tzinfo=UTC)).timestamp()
    except ValueError:
        return None
    return _number(text)


def _in_range(r: Restriction, got: object) -> bool:
    if all(getattr(r, b) is None for b in _BOUNDS):
        return True
    dated = isinstance(got, str) and r.base in ("xs:integer", "xs:double")
    if dated or (v := _ordered(got, r.base)) is None:
        return False  # a text isn't a number, even one made of digits
    for name, holds in ((("min_inclusive"), v.__ge__), (("max_inclusive"), v.__le__),
                        (("min_exclusive"), v.__gt__), (("max_exclusive"), v.__lt__)):  # fmt: skip
        if (text := getattr(r, name)) is not None:
            limit = _ordered(text, r.base)
            if limit is None or not holds(limit):
                return False
    return True


def _fits(asked: Value, got: object) -> bool:
    if isinstance(asked, str):
        return _same(asked, got)
    if asked.enumeration and not any(_same(one, got) for one in asked.enumeration):
        return False
    if asked.patterns and not (
        isinstance(got, str) and any(pattern(p).fullmatch(got) for p in asked.patterns)
    ):
        return False
    for n, holds in ((asked.length, int.__eq__), (asked.min_length, int.__ge__),
                     (asked.max_length, int.__le__)):  # fmt: skip
        if n is not None and not (isinstance(got, str) and holds(len(got), n)):
            return False
    return _in_range(asked, got)


def _has_range(asked: Value | None) -> bool:
    return isinstance(asked, Restriction) and any(getattr(asked, b) is not None for b in _BOUNDS)


def _shown(got: object) -> str:
    if isinstance(got, bool):
        return "true" if got else "false"
    text = f"{got:.10g}" if isinstance(got, float) else str(got)
    return text if len(text) <= 80 else text[:79] + "…"


# --- the IFC schemas ---


@cache
def _schema(name: str) -> Any:
    return require_ifcopenshell().ifcopenshell_wrapper.schema_by_name(name)


@lru_cache(maxsize=4096)
def _declared(schema: str, name: str) -> Any:
    """A class or a type of a schema, by its name in any case; None when it has none."""
    try:
        return _schema(schema).declaration_by_name(name)
    except RuntimeError:
        return None


def _class(schema: str, name: str) -> Any:
    found = _declared(schema, name)
    return found if found is not None and found.as_entity() else None


@cache
def _classes(schema: str) -> dict[str, Any]:
    """Every class of a schema, by its name in capitals."""
    return {d.name_uc(): d for d in _schema(schema).declarations() if d.as_entity()}


def _leaf(kind: Any) -> tuple[str, str]:
    """What an attribute or a type holds (``"string"``, ``"number"``, ``"integer"``,
    ``"boolean"``, ``"logical"``, ``"enum"``, ``"entity"``, ``"select"``, ``"list"``), and the
    name of its IFC type."""
    name = ""
    while True:
        if hasattr(kind, "as_aggregation_type") and kind.as_aggregation_type():
            return "list", name
        if hasattr(kind, "as_simple_type") and (simple := kind.as_simple_type()):
            held = simple.declared_type()
            return {"real": "number", "number": "number"}.get(held, held), name
        if type(kind).__name__ == "named_type":
            kind = kind.declared_type()
            continue
        name = name or kind.name()
        if kind.as_entity():
            return "entity", name
        if kind.as_select_type():
            return "select", name
        if kind.as_enumeration_type():
            return "enum", name
        kind = kind.declared_type()


@lru_cache(maxsize=4096)
def _attributes(schema: str, name: str) -> tuple[tuple[str, str, str], ...]:
    """The attributes of a class: the name, what it holds and its IFC type. Those that IFC
    derives have an empty kind: a file never holds them."""
    c = _class(schema, name)
    return tuple(
        (a.name(), *(("", "") if derived else _leaf(a.type_of_attribute())))
        for a, derived in zip(c.all_attributes(), c.derived(), strict=True)
    )


# --- units ---

_PREFIX = {"EXA": 18, "PETA": 15, "TERA": 12, "GIGA": 9, "MEGA": 6, "KILO": 3, "HECTO": 2,
           "DECA": 1, "DECI": -1, "CENTI": -2, "MILLI": -3, "MICRO": -6, "NANO": -9,
           "PICO": -12, "FEMTO": -15, "ATTO": -18}  # fmt: skip
_UNIT_OF = {"NONNEGATIVELENGTH": "LENGTH", "POSITIVELENGTH": "LENGTH",
            "POSITIVEPLANEANGLE": "PLANEANGLE", "WARPINGMOMENT": "WARPINGMOMENT",
            "THERMALCONDUCTIVITY": "THERMALCONDUCTANCE"}  # fmt: skip


def _scale(unit: Any) -> tuple[float, float]:
    """What a number in this unit is multiplied by, and what is added, for the SI unit."""
    if unit.is_a("IfcSIUnit"):
        name = unit.Name
        power = 2 if name.startswith("SQUARE_") else 3 if name.startswith("CUBIC_") else 1
        factor = 10.0 ** (_PREFIX.get(unit.Prefix or "", 0) * power)
        if name == "GRAM":
            factor /= 1000  # the SI unit of mass is the kilogram
        return factor, 273.15 if name == "DEGREE_CELSIUS" else 0.0
    if unit.is_a("IfcConversionBasedUnit"):
        measure = unit.ConversionFactor
        factor, _ = _scale(measure.UnitComponent)
        offset = float(getattr(unit, "ConversionOffset", None) or 0.0)
        factor *= float(measure.ValueComponent.wrappedValue)
        return factor, offset * factor
    if unit.is_a("IfcDerivedUnit"):
        return math.prod(_scale(e.Unit)[0] ** e.Exponent for e in unit.Elements), 0.0
    return 1.0, 0.0


# --- a model ---


@dataclass(slots=True)
class _Held:
    """A property as it was found: its values with their IFC types, or its two ends."""

    values: list[tuple[str, object]]
    ends: tuple[object, object] | None = None
    supported: bool = True


Verdict = Literal["met", "wrong", "empty", "missing"]
Found = list[tuple[Verdict, str]]


def _empty(kind: str, got: object) -> bool:
    """Whether a value says nothing, as IDS sees it."""
    return got is None or got in ("", ()) or (got == "UNKNOWN" and kind.upper() == "IFCLOGICAL")


def _key(e: Any) -> str:
    return str(getattr(e, "GlobalId", None) or f"#{e.id()}")


class _Model:
    def __init__(self, file: Any) -> None:
        self.file = file
        self.schema: str = file.schema_identifier
        self.old = file.schema == "IFC2X3"
        self.units: dict[str, tuple[float, float]] = {}
        for project in file.by_type("IfcContext" if not self.old else "IfcProject"):
            assigned = project.UnitsInContext
            for u in assigned.Units if assigned else ():
                if kind := getattr(u, "UnitType", None):
                    self.units.setdefault(kind, _scale(u))
        self._sets: dict[int, dict[str, dict[str, _Held]]] = {}

    # --- what a value is ---

    def si(self, got: object, kind: str, unit: Any = None) -> object:
        """A value in the SI unit of its IFC type."""
        if isinstance(got, bool) or not isinstance(got, int | float):
            return got
        if unit is not None:
            factor, plus = _scale(unit)
        else:
            what = kind.upper().removeprefix("IFC").removesuffix("MEASURE")
            factor, plus = self.units.get(_UNIT_OF.get(what, what) + "UNIT", (1.0, 0.0))
        return got if (factor, plus) == (1.0, 0.0) else got * factor + plus

    def wrapped(self, v: Any, unit: Any = None) -> tuple[str, object] | None:
        """A value that says its own type, such as ``IfcLabel('A')``."""
        if v is None:
            return None
        return v.is_a(), self.si(v.wrappedValue, v.is_a(), unit)

    # --- the classes ---

    def type_of(self, e: Any) -> Any:
        rels = getattr(e, "IsDefinedBy" if self.old else "IsTypedBy", None) or ()
        return next((r.RelatingType for r in rels if r.is_a("IfcRelDefinesByType")), None)

    def names(self, e: Any) -> tuple[str, ...]:
        """The classes an element is of: its own and, in IFC2X3, the one its type says."""
        own = (e.is_a().upper(),)
        if not self.old:
            return own
        kind = self.type_of(e)
        said = kind.is_a().upper().removesuffix("TYPE") if kind is not None else ""
        return (*own, said) if said and said not in _classes(self.schema) else own

    def predefined(self, e: Any) -> tuple[str, ...]:
        """The predefined type, as the word for it and, for one of the user's own, that name."""
        kind = self.type_of(e)
        names = ("ObjectType", "ElementType", "ProcessType", "ResourceType")
        for one in (kind, e):
            said = getattr(one, "PredefinedType", None) if one is not None else None
            if not said or (one is kind and said == "NOTDEFINED"):
                continue
            if said != "USERDEFINED":
                return (said,)
            named = next((v for n in names if (v := getattr(one, n, None))), None)
            return (said, named) if named else (said,)
        return ()

    def is_entity(self, e: Any, f: Entity) -> Found:
        names = self.names(e)
        if not any(_fits(f.name, n) for n in names):
            return [("wrong", f"it is {e.is_a()}")]
        if f.predefined_type is not None:
            kinds = self.predefined(e)
            if not any(_fits(f.predefined_type, k) for k in kinds):
                return [("wrong", f"its type is {kinds[-1]}" if kinds else "it has no type")]
        return [("met", "")]

    # --- the attributes ---

    def attribute(self, e: Any, f: Attribute) -> Found:
        got, empty, there = [], False, False
        for i, (name, kind, ifc_type) in enumerate(_attributes(self.schema, e.is_a())):
            if not _fits(f.name, name):
                continue
            there = True
            v = e[i] if kind else None
            if _empty(ifc_type, v):
                empty = empty or v is not None
            else:
                got.append((kind, self.si(v, ifc_type)))
        if not got:
            said = "it is empty" if empty else "it has none" if there else "its class has none"
            return [("wrong" if empty else "missing", said)]
        if f.value is None or any(_fits(f.value, v) for k, v in got if k not in ("entity", "list")
                                  and not hasattr(v, "is_a")):  # fmt: skip
            return [("met", "")]
        shown = (v.is_a() if hasattr(v, "is_a") else _shown(v) for _, v in got)
        return [("wrong", f"it is {', '.join(shown)}")]

    # --- the properties ---

    def held(self, p: Any) -> _Held | None:
        """A property or a quantity; None for one with no value."""
        unit = getattr(p, "Unit", None)
        if p.is_a("IfcPhysicalSimpleQuantity"):
            kind = _attributes(self.schema, p.is_a())[3][2]
            return None if p[3] is None else _Held([(kind, self.si(p[3], kind, unit))])
        ends: tuple[object, object] | None = None
        if p.is_a("IfcPropertySingleValue"):
            raw = [self.wrapped(p.NominalValue, unit)]
        elif p.is_a("IfcPropertyEnumeratedValue"):
            unit = getattr(p.EnumerationReference, "Unit", None)
            raw = [self.wrapped(v, unit) for v in p.EnumerationValues or ()]
        elif p.is_a("IfcPropertyListValue"):
            raw = [self.wrapped(v, unit) for v in p.ListValues or ()]
        elif p.is_a("IfcPropertyBoundedValue"):
            low, high = (self.wrapped(v, unit) for v in (p.LowerBoundValue, p.UpperBoundValue))
            point = self.wrapped(getattr(p, "SetPointValue", None), unit)
            raw = [low, high, point]
            ends = (low and low[1], high and high[1])
        elif p.is_a("IfcPropertyTableValue"):
            raw = [self.wrapped(v, p.DefiningUnit) for v in p.DefiningValues or ()]
            raw += [self.wrapped(v, p.DefinedUnit) for v in p.DefinedValues or ()]
        else:
            return _Held([], supported=False)
        values = [v for v in raw if v is not None]
        return _Held(values, ends) if values else None

    def one_set(self, d: Any) -> tuple[str, dict[str, _Held]]:
        if d.is_a("IfcPropertySet"):
            members = d.HasProperties or ()
        elif d.is_a("IfcElementQuantity"):
            members = d.Quantities or ()
        elif d.is_a("IfcExtendedMaterialProperties"):
            members = d.ExtendedProperties or ()
        elif d.is_a("IfcExtendedProperties"):
            members = d.Properties or ()
        else:  # one of IFC's own, such as IfcDoorPanelProperties: its attributes are the names
            own = list(enumerate(_attributes(self.schema, d.is_a())))[4:]
            return d.Name or "", {
                n: _Held([] if d[i] is None else [(t, self.si(d[i], t))])
                for i, (n, kind, t) in own if kind not in ("", "entity", "list")}  # fmt: skip
        return d.Name or "", {p.Name: self.held(p) or _Held([]) for p in members}

    def definitions(self, e: Any) -> Iterator[Any]:
        for rel in getattr(e, "IsDefinedBy", None) or ():
            if rel.is_a("IfcRelDefinesByProperties"):
                d = rel.RelatingPropertyDefinition
                yield from (d,) if d.id() else d.wrappedValue
        yield from getattr(e, "HasPropertySets", None) or ()
        if e.is_a("IfcMaterialDefinition") or e.is_a("IfcProfileDef") or e.is_a("IfcMaterial"):
            if self.old:
                yield from (i for i in self.file.get_inverse(e)
                            if i.is_a("IfcExtendedMaterialProperties"))  # fmt: skip
            else:
                yield from e.HasProperties or ()

    def sets(self, e: Any) -> dict[str, dict[str, _Held]]:
        """The property and quantity sets of an element, over those of its type."""
        if (known := self._sets.get(e.id())) is not None:
            return known
        kind = self.type_of(e)
        out = {n: dict(p) for n, p in self.sets(kind).items()} if kind is not None else {}
        for d in self.definitions(e):
            name, members = self.one_set(d)
            out.setdefault(name, {}).update(members)
        self._sets[e.id()] = out
        return out

    def property(self, e: Any, f: Property) -> Found:
        out: Found = []
        for name, members in self.sets(e).items():
            if not _fits(f.property_set, name):
                continue
            chosen = [(n, h) for n, h in members.items() if _fits(f.name, n)]
            if not chosen:
                out.append(("missing", f"{name} doesn't have it"))
            out += [self.one_property(f"{name}.{n}", h, f) for n, h in chosen]
        return out or [("missing", "it has no such set")]

    def one_property(self, name: str, h: _Held, f: Property) -> tuple[Verdict, str]:
        if not h.supported:
            return "wrong", f"{name} is of a kind that IDS doesn't read"
        if not h.values:
            return "empty", f"{name} has no value"
        values = [v for t, v in h.values if not _empty(t, v)]
        if not values:
            return "wrong", f"{name} is empty"
        if f.data_type:
            kinds = dict.fromkeys(t.upper() for t, _ in h.values)
            values = [v for t, v in h.values if t.upper() == f.data_type and not _empty(t, v)]
            if not values:
                return "wrong", f"{name} is {', '.join(kinds)}, not {f.data_type}"
        if f.value is None or self.meets(f.value, values, h):
            return "met", ""
        return "wrong", f"{name} is {', '.join(_shown(v) for v in values)}"

    @staticmethod
    def meets(asked: Value, values: list[object], h: _Held) -> bool:
        ranged = _has_range(asked)
        if h.ends is not None:
            low, high = h.ends
            if ranged:  # the whole of it has to be inside
                return None not in h.ends and _fits(asked, low) and _fits(asked, high)
            # Between two ends and no point given, it may be any number there.
            v = _number(asked) if isinstance(asked, str) else None
            if (v is not None and len(h.values) == 2 and isinstance(low, int | float)
                    and isinstance(high, int | float) and low <= v <= high):  # fmt: skip
                return True
        return (all if ranged else any)(_fits(asked, v) for v in values)

    # --- the classifications ---

    def references(self, e: Any) -> Iterator[Any]:
        for rel in getattr(e, "HasAssociations", None) or ():
            if rel.is_a("IfcRelAssociatesClassification"):
                yield rel.RelatingClassification
        for rel in getattr(e, "HasExternalReferences", None) or ():
            yield rel.RelatingReference

    def codes(self, e: Any) -> dict[str, set[str]]:
        """The codes an element has in each classification system, with those above them."""
        out: dict[str, set[str]] = {}
        for ref in self.references(e):
            codes, seen = set(), set()
            while ref is not None and ref.is_a("IfcClassificationReference"):
                if ref.id() in seen:
                    break
                seen.add(ref.id())
                code = ref.ItemReference if self.old else ref.Identification
                codes |= {code} if code else set()
                ref = ref.ReferencedSource
            if ref is not None and ref.is_a("IfcClassification"):
                out.setdefault(ref.Name or "", set()).update(codes)
        return out

    def classification(self, e: Any, f: Classification) -> Found:
        own = self.codes(e)
        kind = self.type_of(e)
        every = (self.codes(kind) if kind is not None else {}) | own
        chosen = {s: codes for s, codes in every.items() if _fits(f.system, s)}
        if not chosen:
            if "" in every:  # it can't be told from the one that is asked for
                return [("wrong", "it is in a system without a name")]
            has = f", only {', '.join(sorted(every))}" if every else ""
            return [("missing", f"it has none{has}")]
        if f.value is None or any(_fits(f.value, c) for codes in chosen.values() for c in codes):
            return [("met", "")]
        codes = sorted(c for some in chosen.values() for c in some)
        return [("wrong", f"it is {', '.join(codes) or 'without a code'}")]

    # --- the materials ---

    def materials(self, e: Any) -> list[Any]:
        return [r.RelatingMaterial for r in getattr(e, "HasAssociations", None) or ()
                if r.is_a("IfcRelAssociatesMaterial") and r.RelatingMaterial]  # fmt: skip

    def material_names(self, m: Any) -> Iterator[str]:
        for usage, held in (("IfcMaterialLayerSetUsage", "ForLayerSet"),
                            ("IfcMaterialProfileSetUsage", "ForProfileSet")):  # fmt: skip
            if m.is_a(usage):
                m = getattr(m, held)
        names = [getattr(m, n, None) for n in ("Name", "LayerSetName", "Category")]
        for parts in ("MaterialLayers", "MaterialProfiles", "MaterialConstituents", "Materials"):
            for p in getattr(m, parts, None) or ():
                names += [getattr(p, "Name", None), getattr(p, "Category", None)]
                if (of := getattr(p, "Material", None)) is not None:
                    names += [of.Name, getattr(of, "Category", None)]
        if m.is_a("IfcMaterialLayer") and m.Material is not None:
            names.append(m.Material.Name)
        yield from (n for n in names if n)

    def material(self, e: Any, f: Material) -> Found:
        found = self.materials(e)
        if not found and (kind := self.type_of(e)) is not None:
            found = self.materials(kind)
        if not found:
            return [("missing", "it has none")]
        names = list(dict.fromkeys(n for m in found for n in self.material_names(m)))
        if f.value is None or any(_fits(f.value, n) for n in names):
            return [("met", "")]
        return [("wrong", f"it is {', '.join(names) or 'without a name'}")]

    # --- what an element is part of ---

    def above(self, e: Any, relation: str) -> Iterator[Any]:
        """What an element is directly part of."""
        if relation in ("", "IFCRELAGGREGATES", "IFCRELNESTS"):
            for inverse in ("Decomposes", "Nests"):
                for r in getattr(e, inverse, None) or ():
                    if relation in ("", r.is_a().upper()):
                        yield r.RelatingObject
        if relation in ("", "IFCRELASSIGNSTOGROUP"):
            for r in getattr(e, "HasAssignments", None) or ():
                if r.is_a("IfcRelAssignsToGroup"):
                    yield r.RelatingGroup
        if relation in ("", "IFCRELCONTAINEDINSPATIALSTRUCTURE"):
            for r in getattr(e, "ContainedInStructure", None) or ():
                yield r.RelatingStructure
        if relation in ("", "IFCRELVOIDSELEMENT IFCRELFILLSELEMENT"):
            for r in getattr(e, "FillsVoids", None) or ():
                yield r.RelatingOpeningElement
            for r in getattr(e, "VoidsElements", None) or ():
                yield r.RelatingBuildingElement

    def part_of(self, e: Any, f: PartOf) -> Found:
        seen, left = {e.id()}, list(self.above(e, f.relation))
        while left:
            one = left.pop()
            if one is None or one.id() in seen:
                continue
            seen.add(one.id())
            if self.is_entity(one, f.entity)[0][0] == "met":
                return [("met", "")]
            left += self.above(one, f.relation)
        return [("missing", "it isn't")]

    # --- the facets ---

    def find(self, e: Any, f: Facet) -> Found:
        if isinstance(f, Entity):
            return self.is_entity(e, f)
        if isinstance(f, Attribute):
            return self.attribute(e, f)
        if isinstance(f, Property):
            return self.property(e, f)
        if isinstance(f, Classification):
            return self.classification(e, f)
        if isinstance(f, Material):
            return self.material(e, f)
        return self.part_of(e, f)

    def applies(self, e: Any, f: Facet) -> bool:
        return all(v == "met" for v, _ in self.find(e, f))

    def fault(self, e: Any, f: Facet) -> str:
        """Why an element doesn't meet a requirement, or ""."""
        found = self.find(e, f)
        must = "required" if isinstance(f, Entity) else f.cardinality
        if must == "prohibited":
            whole = isinstance(f, PartOf) or _value_of(f) is None
            broken = any(v == "met" or (whole and v != "missing") for v, _ in found)
            return f"{f.describe()}: that is prohibited" if broken else ""
        fine = ("met",) if must == "required" else ("met", "missing", "empty")
        wrong = [why for v, why in found if v not in fine]
        return f"{f.describe()}: {'; '.join(wrong)}" if wrong else ""

    def candidates(self, facets: Iterable[Facet]) -> Iterable[Any]:
        """The elements that may match: those of the classes that are named, when any are."""
        named = next((f.name for f in facets if isinstance(f, Entity)), None)
        if named is None:
            return cast("Iterable[Any]", self.file)
        out: dict[int, Any] = {}
        for name in _classes(self.schema):
            if _fits(named, name):
                out |= {e.id(): e for e in self.file.by_type(name, include_subtypes=False)}
        if self.old:
            for name in _classes(self.schema):
                plain = name.removesuffix("TYPE")
                if plain != name and plain not in _classes(self.schema) and _fits(named, plain):
                    for kind in self.file.by_type(name, include_subtypes=False):
                        out |= {e.id(): e for r in kind.ObjectTypeOf for e in r.RelatedObjects}
        return [out[i] for i in sorted(out)]


def _value_of(f: Facet) -> Value | None:
    """The value a facet asks for, when it has one."""
    return getattr(f, "value", None)


# --- the report ---


@dataclass(frozen=True, slots=True)
class Failure:
    """An element that fails a specification: its GlobalId (or ``#12``, its number in the file,
    for one without), its IFC class, its name and each reason."""

    id: str
    ifc_class: str
    name: str
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Result:
    """What one specification found: the number of elements it applies to, those that fail, and
    whether the model is of an IFC version it names."""

    specification: Specification
    applicable: int
    failures: tuple[Failure, ...]
    for_this_version: bool = True

    @property
    def absent(self) -> bool:
        """Whether there had to be something it applies to, and there is nothing."""
        return self.specification.occurs == "required" and not self.applicable

    @property
    def passes(self) -> bool:
        """Whether the model meets it."""
        return not self.failures and not self.absent

    @property
    def status(self) -> str:
        """``"pass"``, ``"fail"``, or ``"nothing"`` for one that passes because the model has
        nothing it applies to."""
        if not self.passes:
            return "fail"
        optional = self.specification.occurs == "optional"
        return "nothing" if optional and not self.applicable else "pass"


@dataclass(frozen=True, slots=True)
class IdsReport:
    """What came of checking a model: a ``Result`` for each specification of the file."""

    ids: Ids
    ifc_version: str
    results: tuple[Result, ...]
    model: str = ""

    @property
    def passes(self) -> bool:
        """Whether the model meets every specification."""
        return all(r.passes for r in self.results)

    def problems(self) -> list[Problem]:
        """Each failure as a ``Problem``, with the specification and the element in ``refs``."""
        out = []
        for r in self.results:
            name = r.specification.name
            if r.absent:
                out.append(Problem("absent", f"{name}: the model has nothing this applies to.",
                                   (name,)))  # fmt: skip
            out += [Problem("ids", f"{name}: {f.ifc_class} {f.name or f.id}: {why}", (name, f.id))
                    for f in r.failures for why in f.reasons]  # fmt: skip
        return out

    def as_dict(self) -> dict[str, object]:
        """The report as plain data, for JSON."""
        return {
            "title": self.ids.title, "model": self.model, "ifc_version": self.ifc_version,
            "passes": self.passes,
            "specifications": [
                {"name": r.specification.name, "identifier": r.specification.identifier,
                 "status": r.status, "applicable": r.applicable, "failed": len(r.failures),
                 "for_this_version": r.for_this_version,
                 "failures": [{"id": f.id, "ifc_class": f.ifc_class, "name": f.name,
                               "reasons": list(f.reasons)} for f in r.failures]}
                for r in self.results],
        }  # fmt: skip

    def text(self, limit: int = 20) -> str:
        """The report to read, with at most ``limit`` failures of each specification."""
        met = sum(r.passes for r in self.results)
        out = [f"{self.ids.title}: {met} of {len(self.results)} specifications met"]
        for r in self.results:
            said = {"pass": "PASS", "fail": "FAIL", "nothing": "----"}[r.status]
            count = f"{r.applicable - len(r.failures)} of {r.applicable} elements"
            if not r.applicable:
                count = "nothing in the model to check"
            other = "" if r.for_this_version else f"; not written for {self.ifc_version}"
            out.append(f"{said}  {r.specification.name}: {count}{other}")
            for f in r.failures[:limit]:
                out.append(f"      {f.ifc_class} {f.name or '(no name)'} [{f.id}]")
                out += [f"        {why}" for why in f.reasons]
            if (more := len(r.failures) - limit) > 0:
                out.append(f"      and {more} more")
        return "\n".join(out)

    def to_bcf(self, author: str, date: str) -> Bcf:
        """What fails as issues for the people who make the model: a topic for each specification
        that fails, with the elements that fail it selected.

        A specification has the same topic every time, by the title of the file and its own
        identifier or name, so the next check of the model updates the issue and doesn't make
        another. Viewpoints have no camera, which BCF 2.1 can hold and 3.0 can't.

        Parameters
        ----------
        author
            Who says so, such as an email address.
        date
            When, as ISO 8601.

        Returns
        -------
        Bcf
            The issues, for ``ifc.bcf.write_bcf``.
        """
        topics = []
        for r in self.results:
            if r.passes:
                continue
            s = r.specification
            said = [s.description, s.instructions]
            if r.absent:
                said.append("The model has nothing this applies to.")
            said += [f"{f.ifc_class} {f.name or f.id}: {'; '.join(f.reasons)}"
                     for f in r.failures[:_LISTED]]  # fmt: skip
            if (more := len(r.failures) - _LISTED) > 0:
                said.append(f"And {more} more.")
            chosen = tuple(Component(f.id) for f in r.failures if not f.id.startswith("#"))
            topics.append(
                Topic(
                    s.name,
                    author,
                    date,
                    "\n".join(filter(None, said)),
                    kind="Request",
                    labels=(self.ids.title,),
                    files=(ModelFile(self.model),) if self.model else (),
                    viewpoints=(Viewpoint(selection=chosen),) if chosen else (),
                    guid=str(uuid5(_TOPICS, f"{self.ids.title}|{s.identifier or s.name}")),
                )
            )
        return Bcf(tuple(topics))


def _run(model: _Model, s: Specification) -> Result:
    # The class picks the candidates and is the cheapest to look at again.
    facets = sorted(s.applicability, key=lambda f: not isinstance(f, Entity))
    found = [e for e in model.candidates(facets) if all(model.applies(e, f) for f in facets)]
    failures = []
    for e in found:
        if s.occurs == "prohibited":
            why: tuple[str, ...] = ("the model must not have it",)
        else:
            why = tuple(w for f in s.requirements if (w := model.fault(e, f)))
        if why:
            failures.append(Failure(_key(e), e.is_a(), str(getattr(e, "Name", None) or ""), why))
    versions = {model.schema, model.file.schema}
    known = any(v in versions or v.split("_")[0] in versions for v in s.ifc_versions)
    return Result(s, len(found), tuple(failures), known)


def check_model(model: Any, ids: Ids) -> IdsReport:
    """Check an IFC model against an IDS file.

    Parameters
    ----------
    model
        The path of an IFC file, or an ``ifcopenshell.file``.
    ids
        What to ask of it (``ifc.ids.read_ids``). ``ifc.ids.check`` says first whether that makes
        sense: this runs it as it is, and an element can't meet what is written wrong.

    Returns
    -------
    IdsReport
        What each specification found. A specification with no elements to check passes when it is
        optional; look at ``Result.status`` to tell it from one that was met.

    Raises
    ------
    IdsError
        A pattern in the file can't be read.
    IfcReadError
        The model can't be read.
    """
    name = ""
    if isinstance(model, str | Path):
        from .read import _open

        name, model = Path(model).name, _open(model)
    else:
        require_ifcopenshell()
    read = _Model(model)
    return IdsReport(ids, read.schema, tuple(_run(read, s) for s in ids.specifications), name)


# --- the file against the IFC schemas ---

_DATED = {"IFCDATE": "xs:date", "IFCDATETIME": "xs:dateTime", "IFCTIME": "xs:time",
          "IFCDURATION": "xs:duration"}  # fmt: skip
_WRITTEN = {"number": "xs:double", "integer": "xs:integer", "boolean": "xs:boolean"}
_NEWER = "IFCELEMENT"  # stands for a class that IFC2X3 only knows by its type


def _named(schema: str, name: Value) -> dict[str, str]:
    """The classes a name stands for in a schema, and the class to look up its attributes in."""
    every = _classes(schema)
    out = {n: n for n in every if _fits(name, n)}
    if schema == "IFC2X3":
        for n in every:
            plain = n.removesuffix("TYPE")
            if plain != n and plain not in every and _fits(name, plain):
                out[plain] = _NEWER
    return out


def _texts(v: Value) -> tuple[str, ...]:
    if isinstance(v, str):
        return (v,)
    return (*v.enumeration, *(t for b in _BOUNDS if (t := getattr(v, b)) is not None))


def _written(v: Value, kind: str, base: str) -> str:
    """What is wrong with how a value is written for what it is compared with, or ""."""
    if kind in ("entity", "select", "list"):
        said = {"entity": "another object", "select": "one of several kinds", "list": "a list"}
        return f"it holds {said[kind]}, which can't be compared with a value"
    form = base or _WRITTEN.get(kind, "")
    if not form:
        return ""
    if (
        isinstance(v, Restriction)
        and kind in _WRITTEN
        and (v.patterns or any(n is not None for n in (v.length, v.min_length, v.max_length)))
    ):
        return "it isn't a text, so a pattern or a length can't be asked of it"
    bad = next((t for t in _texts(v) if not re.fullmatch(FORMS[form], t)), None)
    what = {"number": "a number", "integer": "a whole number", "boolean": "true or false"}
    return f"{bad!r} isn't written as {what.get(kind, form)}" if bad is not None else ""


def _entity_faults(schema: str, e: Entity) -> Iterator[str]:
    for name in (e.name,) if isinstance(e.name, str) else e.name.enumeration:
        if name != name.upper():
            continue  # ``ids.check`` says so
        found = _named(schema, name)
        if not found:
            yield f"{schema} has no class {name}"
        elif found.get(name) == name and _classes(schema)[name].is_abstract():
            yield f"{name} is abstract in {schema}: no element is one, only its subclasses"
    chosen = _named(schema, e.name)
    if not chosen:
        if isinstance(e.name, Restriction) and not e.name.enumeration:
            yield f"{schema} has no class like that"
        return
    if e.predefined_type is not None:
        for n in chosen:
            for one in (n, f"{n}TYPE", f"{n}STYLE"):
                if _class(schema, one) is not None and any(
                        a == "PredefinedType" for a, _, _ in _attributes(schema, one)):  # fmt: skip
                    return
        yield f"no such class has a predefined type in {schema}"


def _attribute_faults(schema: str, f: Attribute, classes: Iterable[str]) -> Iterator[str]:
    every = {a for c in classes for a in _attributes(schema, c)}
    for name in (f.name,) if isinstance(f.name, str) else f.name.enumeration or (f.name,):
        found = [(k, t) for n, k, t in every if k and _fits(name, n)]
        if not found:
            said = name if isinstance(name, str) else name.describe()
            why = "derives" if any(_fits(name, n) for n, _, _ in every) else "has no attribute"
            yield f"{schema} {why} {said}" + (", so no file holds it" if why == "derives" else "")
        elif f.value is not None:
            faults = [_written(f.value, k, _DATED.get(t.upper(), "")) for k, t in found]
            if all(faults):
                yield sorted(faults)[0]


def _property_faults(schema: str, f: Property) -> Iterator[str]:
    if not f.data_type:
        return
    d = _declared(schema, f.data_type)
    if d is None or d.as_entity() or f.data_type != f.data_type.upper():
        yield f"{schema} has no data type {f.data_type}"
    elif f.value is not None:
        kind, _ = _leaf(d)
        if fault := _written(f.value, kind, _DATED.get(f.data_type, "")):
            yield fault


def _faults(schema: str, s: Specification) -> Iterator[str]:
    picked = [f for f in s.applicability if isinstance(f, Entity)]
    classes = _named(schema, picked[0].name) if picked else {n: n for n in _classes(schema)}
    for f in (*s.applicability, *s.requirements):
        if isinstance(f, Attribute):
            found = _attribute_faults(schema, f, dict.fromkeys(classes.values()))
        elif isinstance(f, Property):
            found = _property_faults(schema, f)
        elif isinstance(f, Entity | PartOf):
            found = _entity_faults(schema, f.entity if isinstance(f, PartOf) else f)
        else:
            continue
        # With no class to look in, only the class is worth a word.
        yield from (f"{f.describe()}: {fault}" for fault in found
                    if classes or isinstance(f, Entity))  # fmt: skip
    for f in s.requirements:
        if isinstance(f, Entity) and classes and not set(classes) & set(_named(schema, f.name)):
            yield f"{f.describe()}: none of the classes it applies to is that"


def schema_problems(ids: Ids) -> list[Problem]:
    """What an IDS file names that the IFC versions it is for don't have, and values that can't
    be compared with what they are for. ``ifc.ids.check`` includes these.

    Parameters
    ----------
    ids
        The file.

    Returns
    -------
    list[Problem]
        What is wrong; one warning when IfcOpenShell isn't installed to look it up with.
    """
    try:
        require_ifcopenshell()
    except ImportError as e:
        return [Problem("schemas", f"Not checked against the IFC schemas. {e}", (), "warning")]
    out = []
    for s in ids.specifications:
        said: dict[str, None] = {}
        for v in s.ifc_versions:
            if v not in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
                continue  # ``ids.check`` says so
            try:
                for fault in _faults(v, s):
                    said[fault] = None
            except IdsError:
                continue  # a pattern that can't be read, which ``ids.check`` says
        out += [Problem("schema", f"{s.name}: {fault}", (s.name,)) for fault in said]
    return out

"""IDS files: what an IFC model must hold, written so that a program can check it.

`IDS <https://github.com/buildingSMART/IDS>`_ (Information Delivery Specification, by
buildingSMART) is how an owner or an engineer asks for information: "every telecommunications room
has a name and a net area". A file holds specifications, each with two lists of facets. The
applicability picks elements of the model, and the requirements say what each of them must have.

* ``read_ids`` and ``write_ids`` read and write version 1.0 with nothing lost.
* ``check`` says what is wrong with the file itself.
* ``ifc.ids_check.check_model`` checks a model against it.

There are six facets: ``Entity`` (the IFC class), ``Attribute``, ``Classification``, ``Property``
(properties and quantities), ``Material`` and ``PartOf``. What a facet asks for is a text, or a
``Restriction``: a list, a pattern or a range.

>>> rooms = Specification(
...     "Telecommunications rooms are named",
...     applicability=(Entity("IFCSPACE"),
...                    Attribute("LongName", "Telecommunications room")),
...     requirements=(Attribute("Name", Restriction(patterns=("TR-[0-9]{2}",))),),
... )
>>> file = Ids("Telecom rooms", (rooms,))
>>> loads_ids(dumps_ids(file)) == file
True
>>> rooms.requirements[0].describe()
'attribute Name is like TR-[0-9]{2}'

Reading, writing and most of ``check`` need no other package. Checking names against the IFC
schemas, and checking a model, need the extra ``ictdesign[ifc]``.
"""

import re
import string
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal, cast
from xml.etree import ElementTree as ET

from ..errors import ICTDesignError
from ..problems import Problem

__all__ = ["IFC_VERSIONS", "RELATIONS", "Attribute", "Cardinality", "Classification", "Entity",
           "Facet", "Ids", "IdsError", "Material", "Occurs", "PartOf", "Property", "Restriction",
           "Specification", "Value", "check", "dumps_ids", "loads_ids", "read_ids",
           "write_ids"]  # fmt: skip

NAMESPACE = "http://standards.buildingsmart.org/IDS"
_XS = "http://www.w3.org/2001/XMLSchema"
_XSI = "http://www.w3.org/2001/XMLSchema-instance"
_LOCATION = f"{NAMESPACE} http://standards.buildingsmart.org/IDS/1.0/ids.xsd"

IFC_VERSIONS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
RELATIONS = (
    "IFCRELAGGREGATES",
    "IFCRELASSIGNSTOGROUP",
    "IFCRELCONTAINEDINSPATIALSTRUCTURE",
    "IFCRELNESTS",
    "IFCRELVOIDSELEMENT IFCRELFILLSELEMENT",
)

Cardinality = Literal["required", "optional", "prohibited"]
Occurs = Literal["required", "optional", "prohibited"]
_CARDINALITIES: dict[str, Cardinality] = {
    "required": "required", "optional": "optional", "prohibited": "prohibited"}  # fmt: skip


class IdsError(ICTDesignError):
    """A file that isn't IDS 1.0, or a pattern or a number in one that can't be read."""


# --- what a facet asks for ---

_BOUNDS = ("min_inclusive", "max_inclusive", "min_exclusive", "max_exclusive")
_TESTS = {
    "enumeration": "enumeration",
    "patterns": "pattern",
    "length": "length",
    "min_length": "minLength",
    "max_length": "maxLength",
    "min_inclusive": "minInclusive",
    "max_inclusive": "maxInclusive",
    "min_exclusive": "minExclusive",
    "max_exclusive": "maxExclusive",
}
_NUMBER = r"[-+]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][-+]?[0-9]+)?"
_ZONE = r"(Z|[+-][0-9]{2}:[0-9]{2})?"
_DAY, _CLOCK = r"[0-9]{4}-[0-9]{2}-[0-9]{2}", r"[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?"
# How a value of each XML type is written
FORMS = {
    "xs:string": r"(?s).*",
    "xs:boolean": r"true|false|0|1",
    "xs:integer": r"[+-]?[0-9]+",
    "xs:double": _NUMBER,
    "xs:date": _DAY + _ZONE,
    "xs:dateTime": f"{_DAY}T{_CLOCK}{_ZONE}",
    "xs:time": _CLOCK + _ZONE,
    "xs:duration": r"-?P(?=.)([0-9]+Y)?([0-9]+M)?([0-9]+D)?"
                   r"(T(?=.)([0-9]+H)?([0-9]+M)?([0-9]+(\.[0-9]+)?S)?)?",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Restriction:
    """A value that isn't one text: one of a list (``enumeration``), like one of some
    ``patterns``, of a length, or in a range. Every one that is given must hold.

    ``base`` is the XML type that values are compared as, such as ``"xs:string"`` or
    ``"xs:double"``. Patterns are XML Schema's: they match a whole text, and ``^`` and ``$`` are
    plain characters. Bounds are kept as they are written, in SI units.
    """

    base: str = "xs:string"
    enumeration: tuple[str, ...] = ()
    patterns: tuple[str, ...] = ()
    length: int | None = None
    min_length: int | None = None
    max_length: int | None = None
    min_inclusive: str | None = None
    max_inclusive: str | None = None
    min_exclusive: str | None = None
    max_exclusive: str | None = None
    note: str = ""

    def describe(self) -> str:
        """What it allows, in words."""
        said = []
        if self.enumeration:
            said.append("is " + ("one of " if len(self.enumeration) > 1 else "")
                        + ", ".join(self.enumeration))  # fmt: skip
        if self.patterns:
            said.append("is like " + " or ".join(self.patterns))
        for name, words in (("length", "has {} characters"),
                            ("min_length", "has at least {} characters"),
                            ("max_length", "has at most {} characters"),
                            ("min_inclusive", "is at least {}"),
                            ("max_inclusive", "is at most {}"),
                            ("min_exclusive", "is more than {}"),
                            ("max_exclusive", "is less than {}")):  # fmt: skip
            if (v := getattr(self, name)) is not None:
                said.append(words.format(v))
        return " and ".join(said) or "is anything"


Value = str | Restriction


def _says(value: Value | None) -> str:
    """A name in a facet, as words."""
    if isinstance(value, Restriction):
        if value.enumeration and value == Restriction(value.base, value.enumeration):
            return " or ".join(value.enumeration)
        return f"that {value.describe()}"
    return value or ""


def _asks(value: Value | None) -> str:
    """The end of a sentence about a value."""
    if value is None:
        return "has a value"
    return value.describe() if isinstance(value, Restriction) else f"is {value}"


@dataclass(frozen=True, slots=True)
class Entity:
    """Elements of an IFC class, by its name in capitals (``"IFCSPACE"``), and of a predefined
    type. A class doesn't stand for its subclasses."""

    name: Value
    predefined_type: Value | None = None
    instructions: str = ""

    def describe(self) -> str:
        """What it asks for, in words."""
        kind = f" of type {_says(self.predefined_type)}" if self.predefined_type else ""
        return f"is {_says(self.name)}{kind}"


@dataclass(frozen=True, slots=True)
class Attribute:
    """An attribute of the IFC class, such as ``Name``, that has a value, or this ``value``."""

    name: Value
    value: Value | None = None
    cardinality: Cardinality = "required"
    instructions: str = ""

    def describe(self) -> str:
        """What it asks for, in words."""
        return f"attribute {_says(self.name)} {_asks(self.value)}"


@dataclass(frozen=True, slots=True)
class Classification:
    """A reference to a classification ``system``, such as OmniClass, and to a code in it. A code
    stands for those below it that the model puts there."""

    system: Value
    value: Value | None = None
    cardinality: Cardinality = "required"
    uri: str = ""
    instructions: str = ""

    def describe(self) -> str:
        """What it asks for, in words."""
        return f"classification in {_says(self.system)} {_asks(self.value)}"


@dataclass(frozen=True, slots=True)
class Property:
    """A property or a quantity in a set: that it has a value, a ``data_type``
    (``"IFCLENGTHMEASURE"``) and this ``value``, which for a measure is in SI units."""

    property_set: Value
    name: Value
    data_type: str = ""
    value: Value | None = None
    cardinality: Cardinality = "required"
    uri: str = ""
    instructions: str = ""

    def describe(self) -> str:
        """What it asks for, in words."""
        return f"property {_says(self.property_set)}.{_says(self.name)} {_asks(self.value)}"


@dataclass(frozen=True, slots=True)
class Material:
    """A material, by its name or category; any at all without a ``value``."""

    value: Value | None = None
    cardinality: Cardinality = "required"
    uri: str = ""
    instructions: str = ""

    def describe(self) -> str:
        """What it asks for, in words."""
        return f"material {_asks(self.value)}" if self.value else "has a material"


@dataclass(frozen=True, slots=True)
class PartOf:
    """Something the element is part of, directly or through others: a room, a system or an
    assembly. ``relation`` is one of ``RELATIONS``, or "" for any."""

    entity: Entity
    relation: str = ""
    cardinality: Cardinality = "required"
    instructions: str = ""

    def describe(self) -> str:
        """What it asks for, in words."""
        kind = self.entity.predefined_type
        return f"is part of {_says(self.entity.name)}" + (f" of type {_says(kind)}" if kind else "")


Facet = Entity | Attribute | Classification | Property | Material | PartOf


@dataclass(frozen=True, slots=True)
class Specification:
    """One thing asked of a model: the elements that match every facet of the ``applicability``
    must meet every one of the ``requirements``.

    ``occurs`` says whether there must be such elements (``"required"``), may be
    (``"optional"``) or must not be (``"prohibited"``, with no requirements).
    """

    name: str
    applicability: tuple[Facet, ...] = ()
    requirements: tuple[Facet, ...] = ()
    ifc_versions: tuple[str, ...] = ("IFC4", "IFC4X3_ADD2")
    occurs: Occurs = "required"
    identifier: str = ""
    description: str = ""
    instructions: str = ""
    requirements_description: str = ""


@dataclass(frozen=True, slots=True)
class Ids:
    """An IDS file. ``author`` is an email address and ``date`` is ``YYYY-MM-DD``."""

    title: str
    specifications: tuple[Specification, ...] = ()
    copyright: str = ""
    version: str = ""
    description: str = ""
    author: str = ""
    date: str = ""
    purpose: str = ""
    milestone: str = ""


# --- writing ---

_INFO = ("title", "copyright", "version", "description", "author", "date", "purpose", "milestone")
_OCCURS: dict[Occurs, tuple[str, str]] = {
    "required": ("1", "unbounded"), "optional": ("0", "unbounded"),
    "prohibited": ("0", "0")}  # fmt: skip
_ORDER: tuple[type, ...] = (Entity, PartOf, Classification, Attribute, Property, Material)
_UNWRITABLE = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _clean(text: object) -> str:
    return _UNWRITABLE.sub("", str(text))  # XML can't hold most control characters


def _add(to: ET.Element, tag: str, text: str | None = None, **attributes: str) -> ET.Element:
    out = ET.SubElement(to, tag, {k: _clean(v) for k, v in attributes.items() if v})
    if text is not None:
        out.text = _clean(text)
    return out


def _put(to: ET.Element, tag: str, value: Value | None) -> None:
    if value is None:
        return
    out = _add(to, tag)
    if isinstance(value, str):
        _add(out, "simpleValue", value)
        return
    limits = _add(out, "xs:restriction", base=value.base)
    if value.note:
        _add(_add(limits, "xs:annotation"), "xs:documentation", value.note)
    for name, xs in _TESTS.items():
        got = getattr(value, name)
        for one in got if isinstance(got, tuple) else () if got is None else (got,):
            ET.SubElement(limits, f"xs:{xs}", {"value": _clean(one)})


def _entity(to: ET.Element, e: Entity, **attributes: str) -> None:
    out = _add(to, "entity", **attributes)
    _put(out, "name", e.name)
    _put(out, "predefinedType", e.predefined_type)


def _facet(to: ET.Element, f: Facet, required: bool) -> None:
    if isinstance(f, Entity):
        return _entity(to, f, instructions=f.instructions if required else "")
    more = {}
    if required:
        more = {"cardinality": f.cardinality, "instructions": f.instructions,
                "uri": getattr(f, "uri", "")}  # fmt: skip
    if isinstance(f, PartOf):
        return _entity(_add(to, "partOf", relation=f.relation, **more), f.entity)
    if isinstance(f, Property):
        out = _add(to, "property", dataType=f.data_type, **more)
        _put(out, "propertySet", f.property_set)
        _put(out, "baseName", f.name)
        _put(out, "value", f.value)
    elif isinstance(f, Attribute):
        out = _add(to, "attribute", **more)
        _put(out, "name", f.name)
        _put(out, "value", f.value)
    elif isinstance(f, Classification):
        out = _add(to, "classification", **more)
        _put(out, "value", f.value)
        _put(out, "system", f.system)
    else:
        _put(_add(to, "material", **more), "value", f.value)
    return None


def dumps_ids(ids: Ids) -> bytes:
    """An IDS file's bytes: the same for the same ``ids``.

    Parameters
    ----------
    ids
        What to write. It is written as it is: ``check`` says what is wrong with it.

    Returns
    -------
    bytes
        The XML, in UTF-8.
    """
    root = ET.Element("ids", {"xmlns": NAMESPACE, "xmlns:xs": _XS, "xmlns:xsi": _XSI,
                              "xsi:schemaLocation": _LOCATION})  # fmt: skip
    info = _add(root, "info")
    for name in _INFO:
        if (text := getattr(ids, name)) or name == "title":
            _add(info, name, text)
    every = _add(root, "specifications")
    for s in ids.specifications:
        spec = ET.SubElement(every, "specification", {"name": _clean(s.name)})
        for k, v in (("ifcVersion", " ".join(s.ifc_versions)), ("identifier", s.identifier),
                     ("description", s.description), ("instructions", s.instructions)):  # fmt: skip
            if v or k == "ifcVersion":
                spec.set(k, _clean(v))
        least, most = _OCCURS[s.occurs]
        to = _add(spec, "applicability", minOccurs=least, maxOccurs=most)
        for f in sorted(s.applicability, key=lambda f: _ORDER.index(type(f))):
            _facet(to, f, required=False)
        if s.requirements or s.requirements_description:
            to = _add(spec, "requirements", description=s.requirements_description)
            for f in s.requirements:
                _facet(to, f, required=True)
    ET.indent(root)
    text = cast("bytes", ET.tostring(root, "utf-8"))
    return b"<?xml version='1.0' encoding='utf-8'?>\n" + text + b"\n"


def write_ids(ids: Ids, path: str | Path) -> None:
    """Write an IDS file (``dumps_ids``).

    Parameters
    ----------
    ids
        What to write.
    path
        Where to, by custom ending in ``.ids``.
    """
    Path(path).write_bytes(dumps_ids(ids))


# --- reading ---


class _Plain(ET.TreeBuilder):
    """Refuses a document type, which is where XML hides entities that grow or fetch a file."""

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise IdsError("This IDS file has a document type, which none needs.")


def _tag(e: ET.Element) -> str:
    """The name of an element, as ``xs:`` and the name for one of XML Schema's."""
    space, _, name = e.tag.rpartition("}")
    if space == "{" + NAMESPACE:
        return name
    if space == "{" + _XS:
        return f"xs:{name}"
    raise IdsError(f"<{name}> isn't part of IDS 1.0.")


def _parts(e: ET.Element, allowed: Iterable[str], attributes: Iterable[str] = ()) -> None:
    """Refuse what the format doesn't have, rather than lose it."""
    for child in e:
        if _tag(child) not in allowed:
            raise IdsError(f"<{_tag(child)}> has no place in <{_tag(e)}>.")
    for name in e.keys():  # noqa: SIM118 (an Element is no mapping: iterating it gives children)
        if name not in attributes and not name.startswith(f"{{{_XSI}}}"):
            raise IdsError(f"<{_tag(e)}> has no attribute {name!r}.")


def _one(e: ET.Element, name: str) -> ET.Element | None:
    found = [c for c in e if _tag(c) == name]
    if len(found) > 1:
        raise IdsError(f"<{_tag(e)}> has {len(found)} of <{name}>, not one.")
    return found[0] if found else None


def _needed(e: ET.Element, name: str) -> ET.Element:
    if (found := _one(e, name)) is None:
        raise IdsError(f"<{_tag(e)}> has no <{name}>.")
    return found


def _count(text: str) -> int:
    if not re.fullmatch(r"\s*\+?[0-9]{1,9}\s*", text):
        raise IdsError(f"{text!r} isn't a number of characters.")
    return int(text)


def _value(e: ET.Element) -> Value:
    _parts(e, ("simpleValue", "xs:restriction"))
    if len(e) != 1:
        raise IdsError(f"<{_tag(e)}> has {len(e)} values, not one.")
    if _tag(e[0]) == "simpleValue":
        _parts(e[0], ())
        return e[0].text or ""
    limits = e[0]
    names = {f"xs:{xs}": name for name, xs in _TESTS.items()}
    _parts(limits, (*names, "xs:annotation"), ("base",))
    several: dict[str, list[str]] = {"enumeration": [], "patterns": []}
    single: dict[str, str] = {}
    note = ""
    for test in limits:
        if (tag := _tag(test)) == "xs:annotation":
            note = "\n".join("".join(d.itertext()).strip() for d in test)
            continue
        if (text := test.get("value")) is None:
            raise IdsError(f"<{tag}> has no value.")
        if (name := names[tag]) in several:
            several[name].append(text)
        elif name in single:
            raise IdsError(f"A restriction has more than one <{tag}>.")
        else:
            single[name] = text
    counts = {n: _count(single[n]) if n in single else None
              for n in ("length", "min_length", "max_length")}  # fmt: skip
    return Restriction(
        limits.get("base", "xs:string"),
        tuple(several["enumeration"]),
        tuple(several["patterns"]),
        **counts,
        min_inclusive=single.get("min_inclusive"),
        max_inclusive=single.get("max_inclusive"),
        min_exclusive=single.get("min_exclusive"),
        max_exclusive=single.get("max_exclusive"),
        note=note,
    )


def _maybe(e: ET.Element, name: str) -> Value | None:
    found = _one(e, name)
    return None if found is None else _value(found)


def _read_entity(e: ET.Element, *attributes: str) -> Entity:
    _parts(e, ("name", "predefinedType"), attributes)
    return Entity(_value(_needed(e, "name")), _maybe(e, "predefinedType"),
                  e.get("instructions", ""))  # fmt: skip


def _read_facet(e: ET.Element, required: bool) -> Facet:
    tag, words = _tag(e), e.get("instructions", "")
    more = ("cardinality", "instructions") if required else ()
    if tag == "entity":
        return _read_entity(e, *more[1:])
    given = e.get("cardinality", "required")
    if given not in _CARDINALITIES or (tag == "partOf" and given == "optional"):
        raise IdsError(f"<{tag}> can't be {given!r}.")
    must = _CARDINALITIES[given]
    linked = (*more, "uri") if required else ()
    uri = e.get("uri", "")
    if tag == "partOf":
        _parts(e, ("entity",), (*more, "relation"))
        relation = e.get("relation", "")
        if relation and relation not in RELATIONS:
            raise IdsError(f"{relation!r} isn't a relation of IDS: use one of {RELATIONS}.")
        return PartOf(_read_entity(_needed(e, "entity")), relation, must, words)
    if tag == "classification":
        _parts(e, ("value", "system"), linked)
        return Classification(_value(_needed(e, "system")), _maybe(e, "value"), must, uri, words)
    if tag == "attribute":
        _parts(e, ("name", "value"), more)
        return Attribute(_value(_needed(e, "name")), _maybe(e, "value"), must, words)
    if tag == "property":
        _parts(e, ("propertySet", "baseName", "value"), (*linked, "dataType"))
        return Property(_value(_needed(e, "propertySet")), _value(_needed(e, "baseName")),
                        e.get("dataType", ""), _maybe(e, "value"), must, uri, words)  # fmt: skip
    if tag == "material":
        _parts(e, ("value",), linked)
        return Material(_maybe(e, "value"), must, uri, words)
    raise IdsError(f"<{tag}> isn't a facet.")


def _read_occurs(e: ET.Element, name: str) -> Occurs:
    """How often a specification applies. XML's own default for the most is 1, which IDS has no
    meaning for, so a file that says nothing is read as one that says any number."""
    given = (e.get("minOccurs", "1"), e.get("maxOccurs", "unbounded"))
    for occurs, pair in _OCCURS.items():
        if given == pair:
            return occurs
    raise IdsError(f"{name}: minOccurs {given[0]!r} with maxOccurs {given[1]!r} has no meaning "
                   "in IDS.")  # fmt: skip


def _read_specification(e: ET.Element) -> Specification:
    _parts(e, ("applicability", "requirements"),
           ("name", "ifcVersion", "identifier", "description", "instructions"))  # fmt: skip
    name = e.get("name")
    if name is None:
        raise IdsError("A specification has no name.")
    versions = tuple(e.get("ifcVersion", "").split())
    if not versions or (wrong := [v for v in versions if v not in IFC_VERSIONS]):
        said = f"{wrong[0]!r} isn't" if versions else "there is no"
        raise IdsError(f"{name}: {said} an IFC version of IDS 1.0: {', '.join(IFC_VERSIONS)}.")
    where = _needed(e, "applicability")
    facets = ("entity", "partOf", "classification", "attribute", "property", "material")
    _parts(where, facets, ("minOccurs", "maxOccurs"))
    _one(where, "entity")
    needs = _one(e, "requirements")
    if needs is not None:
        _parts(needs, facets, ("description",))
    return Specification(
        name,
        tuple(_read_facet(f, False) for f in where),
        () if needs is None else tuple(_read_facet(f, True) for f in needs),
        versions,
        _read_occurs(where, name),
        e.get("identifier", ""),
        e.get("description", ""),
        e.get("instructions", ""),
        "" if needs is None else needs.get("description", ""),
    )


def loads_ids(data: bytes | str) -> Ids:
    """What an IDS file says.

    Parameters
    ----------
    data
        The XML, of version 1.0.

    Returns
    -------
    Ids
        The file. ``check`` says whether what it asks for makes sense.

    Raises
    ------
    IdsError
        It isn't an IDS file, or has something that IDS 1.0 doesn't. Nothing is skipped.
    """
    try:
        root = ET.fromstring(data, ET.XMLParser(target=_Plain()))
    except IdsError:
        raise
    except (ET.ParseError, LookupError, ValueError) as e:
        raise IdsError(f"This isn't XML: {e}.") from None
    if root.tag != f"{{{NAMESPACE}}}ids":
        raise IdsError("This isn't an IDS 1.0 file.")
    _parts(root, ("info", "specifications"))
    info = _needed(root, "info")
    _parts(info, _INFO)
    _needed(info, "title")
    every = _needed(root, "specifications")
    _parts(every, ("specification",))
    if not len(every):
        raise IdsError("This IDS file has no specifications.")
    said = {n: (found.text or "").strip() if (found := _one(info, n)) is not None else ""
            for n in _INFO}  # fmt: skip
    return Ids(specifications=tuple(_read_specification(s) for s in every), **said)


def read_ids(path: str | Path) -> Ids:
    """What an IDS file on disk says (``loads_ids``).

    Parameters
    ----------
    path
        The file.

    Returns
    -------
    Ids
        The file.

    Raises
    ------
    IdsError
        The file can't be opened, or isn't IDS 1.0.
    """
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        raise IdsError(f"Cannot read {path}: {e.strerror}.") from None
    return loads_ids(data)


# --- patterns ---

_CLASSES = {"i": "A-Za-z_:", "c": r"A-Za-z0-9_:.\-"}  # XML names, without the rarer letters


@lru_cache(maxsize=512)
def pattern(text: str) -> re.Pattern[str]:
    r"""An XML Schema pattern as one of Python's, which must match a whole text.

    Parameters
    ----------
    text
        The pattern, as XML Schema has them.

    Returns
    -------
    re.Pattern[str]
        The pattern to use with ``fullmatch``.

    Raises
    ------
    IdsError
        It isn't a pattern of XML Schema, or uses a part of it that isn't supported: the
        Unicode groups ``\p{...}``, and one set of characters less another.

    >>> bool(pattern("DT[0-9]{2}").fullmatch("DT01")), bool(pattern("^DT").fullmatch("DT"))
    (True, False)
    """
    out: list[str] = []
    inside, i, start, repeated = False, 0, 0, False
    while i < len(text):
        c, after = text[i], text[i + 1 : i + 2]
        again, repeated = repeated, False
        if c == "\\":
            i += 2
            if after in ("i", "c"):
                out.append(_CLASSES[after] if inside else f"[{_CLASSES[after]}]")
            elif after in ("I", "C") and not inside:
                out.append(f"[^{_CLASSES[after.lower()]}]")
            elif after and (after in "dDsSwWnrt" or after in string.punctuation):
                # Any mark may be escaped: strictly not "/", but the official examples do it.
                out.append(c + after)
            elif after in ("p", "P", "I", "C"):
                raise IdsError(f"The pattern {text!r} uses \\{after}, which isn't supported here.")
            else:
                raise IdsError(f"The pattern {text!r} has \\{after}, which XML Schema doesn't.")
            continue
        if inside:
            if c == "]" and i > start:
                inside = False
            elif c == "[" and out[-1] == "-":
                raise IdsError(f"The pattern {text!r} takes one set from another, which isn't "
                               "supported here.")  # fmt: skip
            out.append("\\" + c if c in "[&|~" or (c == "]" and inside) else c)
        elif c == "[":
            inside = True
            start = i + (2 if after == "^" else 1)
            out.append(c + ("^" if after == "^" else ""))
            i = start
            continue
        elif c in "^$":
            out.append("\\" + c)
        elif c == "(" and after == "?":
            raise IdsError(f"The pattern {text!r} has (?, which XML Schema doesn't.")
        elif c in "?*+{":
            if again:
                raise IdsError(f"The pattern {text!r} repeats a repeat.")
            repeated = c != "{"
            if c == "{":
                found = re.match(r"\{[0-9]+(,[0-9]*)?\}", text[i:])
                if not found:
                    raise IdsError(f"The pattern {text!r} has a {{ that isn't a count.")
                out.append(found[0])
                i += len(found[0])
                repeated = True
                continue
            out.append(c)
        else:
            out.append(r"[^\n\r]" if c == "." else c)
        i += 1
    try:
        return re.compile("".join(out))
    except (re.error, OverflowError, RecursionError) as e:
        raise IdsError(f"{text!r} isn't a pattern: {e}.") from None


# --- checking the file ---


def _values(f: Facet) -> Iterator[tuple[str, Value]]:
    """Every value a facet has, and what it is."""
    if isinstance(f, PartOf):
        yield from _values(f.entity)
        return
    for name in ("property_set", "name", "predefined_type", "system", "value"):
        if (v := getattr(f, name, None)) is not None:
            yield name, v


def _restriction_faults(r: Restriction) -> Iterator[str]:
    given = [n for n in _TESTS if getattr(r, n) not in ((), None)]
    if r.base not in FORMS:
        yield f"{r.base} isn't a type that IDS uses"
        return
    if not given:
        yield "a restriction restricts nothing"
    ordered = r.base not in ("xs:string", "xs:boolean")
    for n in given:
        if n in _BOUNDS and not ordered:
            yield f"{r.base} has no order, so {_TESTS[n]} means nothing"
        elif "length" in n and r.base != "xs:string":
            yield f"{_TESTS[n]} is for xs:string, not {r.base}"
    for text in (*r.enumeration, *(getattr(r, n) for n in _BOUNDS if n in given)):
        if not re.fullmatch(FORMS[r.base], text):
            yield f"{text!r} isn't written as {r.base}"
    for one in r.patterns:
        try:
            pattern(one)
        except IdsError as e:
            yield str(e).removesuffix(".")


def _facet_faults(f: Facet, required: bool) -> Iterator[str]:
    for what, v in _values(f):
        if isinstance(v, Restriction):
            yield from _restriction_faults(v)
        elif not v and what != "value":
            yield f"its {what.replace('_', ' ')} is empty"
    entity = f.entity if isinstance(f, PartOf) else f
    if isinstance(entity, Entity):
        named = entity.name.enumeration if isinstance(entity.name, Restriction) else (entity.name,)
        for name in named:
            if name != name.upper():
                yield f"{name} must be in capitals"
    if isinstance(f, Entity) or not required:
        return
    if isinstance(f, Property):
        if f.value is not None and not f.data_type:
            yield "a value needs a data type"
        if f.cardinality == "optional" and not f.data_type:
            yield "it is optional and asks for nothing more, so nothing can fail it"
        if f.cardinality == "prohibited" and (f.data_type or f.value is not None):
            yield "a property can only be prohibited whole, without a data type or a value"
    elif f.cardinality == "optional" and (isinstance(f, PartOf) or f.value is None):
        yield "it is optional and asks for nothing more, so nothing can fail it"


def check(ids: Ids, *, schemas: bool = True) -> list[Problem]:
    """What is wrong with an IDS file, such as a class that IFC doesn't have or a number that
    isn't written as one. A model can't meet what doesn't make sense.

    Parameters
    ----------
    ids
        The file.
    schemas
        Whether to look up its classes, attributes and data types in the IFC schemas too, which
        takes the extra ``ictdesign[ifc]``. Without that package there is a warning that says so.

    Returns
    -------
    list[Problem]
        What is wrong, each with the name of its specification in ``refs``.

    >>> bad = Ids("Rooms", (Specification("Rooms", (Entity("IfcSpace"),)),))
    >>> [p.message for p in check(bad, schemas=False)]
    ['Rooms: is IfcSpace: IfcSpace must be in capitals']
    """
    out = []
    if ids.author and not re.fullmatch(r"[^@]+@[^.]+\..+", ids.author):
        out.append(Problem("info", f"The author {ids.author!r} isn't an email address."))
    if ids.date:
        try:
            date.fromisoformat(ids.date[:10])
        except ValueError:
            out.append(Problem("info", f"The date {ids.date!r} isn't written as 2027-01-31."))
    if not ids.specifications:
        out.append(Problem("empty", "The file has no specifications."))
    for s in ids.specifications:
        if not s.applicability:
            out.append(Problem("applicability", f"{s.name}: it applies to no kind of element.",
                               (s.name,)))  # fmt: skip
        if s.occurs == "prohibited" and s.requirements:
            out.append(Problem("requirements", f"{s.name}: what is prohibited can't have "
                               "requirements.", (s.name,)))  # fmt: skip
        if wrong := [v for v in s.ifc_versions if v not in IFC_VERSIONS] or not s.ifc_versions:
            said = "it names no IFC version" if wrong is True else f"IDS has no version {wrong[0]}"
            out.append(Problem("version", f"{s.name}: {said}.", (s.name,)))
        if sum(isinstance(f, Entity) for f in s.applicability) > 1:
            out.append(Problem("applicability", f"{s.name}: it applies to more than one entity "
                               "facet; list the classes in one.", (s.name,)))  # fmt: skip
        for facets, required in ((s.applicability, False), (s.requirements, True)):
            out += [Problem("facet", f"{s.name}: {f.describe()}: {fault}", (s.name,))
                    for f in facets for fault in _facet_faults(f, required)]  # fmt: skip
    if schemas:
        from .ids_check import schema_problems

        out += schema_problems(ids)
    return out

"""A ``spaces.floor.Layout`` as a record, ``ictdesign.layout`` (#622): a whole floor, from a data
hall to an office, with its spaces, racks, pathways, outlets, devices and the rest, written and
read by ``ictdesign.serialize`` as any other model.

Most of a layout is written as its fields are, leaving out those at their default. Three things
are written differently, so that the record says each thing once and never by its place in a
list (the ictdesign format, R-8):

* a **space** is written once, in ``spaces``; everything that stands in one or is fed from one
  (``Space.parent``, ``Space.served_by``, ``PlacedRack.space``, ``CoordinationZone.parent``)
  gives its name. Names of spaces are unique in a layout;
* a **rack type**, **device type** or **module type** is written as its slug. One from the
  catalog (``data/racks.toml``) is the slug alone; one of the designer's own, or a catalog one
  that was changed, is written once in ``types`` under its slug (its model, if it has none);
* where a list or field can hold more than one kind of thing, such as ``pathway_items`` (drops,
  sleeves, surface raceways and pull boxes) or ``devices`` (which can hold Wi-Fi access points),
  each entry says what it is in ``is``: ``{"is": "sleeve", "tag": "S1", ...}``.

A splice plan in an enclosure is written as its own record, with its header; a pathway system's
``style`` as a style file writes it (``draw.styles``). Lists keep their order.

>>> from ictdesign import serialize
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> office = Layout(Floor("Level 2", rect(0, 0, 20000, 12000)), name="Level 2")
>>> tr = Space("telecommunications-room", "TR-2A", rect(0, 0, 3000, 3000))
>>> wa = Space("work-area", "Open office", rect(3000, 0, 20000, 12000), served_by=tr)
>>> office.spaces += [tr, wa]
>>> data = serialize.to_dict(office)
>>> data["format"], data["spaces"][1]["served_by"]
('ictdesign.layout', 'TR-2A')
>>> again = serialize.from_dict(data)
>>> again.spaces[1].served_by is again.spaces[0]
True
"""

from __future__ import annotations

import re
import types
import typing
from dataclasses import MISSING, fields, is_dataclass
from functools import cache
from typing import Any

from .. import serialize
from ..serialize import SerializationError

__all__ = ["TAG"]

TAG = "is"  # the field that says what an entry is, where more than one kind can stand

_TYPE_KINDS = ("rack-type", "device-type", "module-type", "module")


def _default(f) -> Any:
    if f.default is not MISSING:
        return f.default
    if f.default_factory is not MISSING:
        return f.default_factory()
    return MISSING


def _fields(cls: type) -> list:
    """The fields a model is built from: those ``__init__`` takes, not private ones."""
    return [f for f in fields(cls) if f.init and not f.name.startswith("_")]


def _kind(value: Any) -> str:
    """A value as an error message names it."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return repr(value)
    return "an object" if isinstance(value, dict) else type(value).__name__


def _summary(cls: type) -> str:
    doc = (cls.__doc__ or "").strip()
    if not doc or doc.startswith(cls.__name__ + "("):
        return cls.__name__
    return " ".join(doc.split("\n\n")[0].split())


# --- the classes a layout is made of ------------------------------------------------------------


# Where each class named only for type checkers lives (``spaces.floor`` and its neighbors
# import them under ``TYPE_CHECKING``, as they import ``floor``).
_WHERE = {
    "cabling.devices": ("AccessSwitch", "Device", "DeviceType"),
    "cabling.enclosures": ("Enclosure",),
    "cabling.horizontal": ("ConsolidationPoint", "Outlet"),
    "draw": ("Style",),
    "modules.interfaces": ("Interface",),
    "modules.rollup": ("Supply",),
    "modules.stamps": ("Module",),
    "network.wireless.wifi": ("AccessPoint",),  # a Device: imported, it is one to read
    "pathways.connections": ("Connection",),
    "pathways.drops": ("Drop", "PullBox", "Sleeve", "SurfaceRaceway"),
    "pathways.firestop": ("RatedBarrier",),
    "pathways.guide_lines": ("GuideLine",),
    "pathways.pipe_fittings": ("PipeFitting",),
    "pathways.services": ("ServiceRun",),
    "pathways.systems": ("PathwaySystem",),
    "pathways.tap_boxes": ("TapBox",),
    "references": ("Basis",),
    "routing.rules": ("Plenum",),
    "spaces.backboards": ("Backboard",),
    "spaces.backbone": ("Riser",),
    "spaces.bonding": ("Bond", "Busbar"),
    "spaces.capacity": ("RackProfile",),
    "spaces.clearances": ("Clearance",),
    "spaces.entrance": ("Demarc", "EntranceCable", "EntranceConduit", "Protector"),
    "spaces.floor": ("BuildingRoom", "Keepout", "Layout", "Pathway", "Rack", "RackRole", "Space"),
    "spaces.hall": ("Containment", "CoordinationZone", "Heights"),
    "supports.racking": ("Joist", "Racking"),
}


@cache
def _names() -> dict[str, Any]:
    """The classes that hints name only for type checkers, so that they resolve."""
    from importlib import import_module

    return {name: getattr(import_module(f"ictdesign.{where}"), name)
            for where, names in _WHERE.items() for name in names}  # fmt: skip


def _members() -> Any:
    """What a module's ``members`` hold, which its own hint leaves open."""
    from ..modules.stamps import ModuleRack, SubModule
    from .floor import Keepout, Pathway, Space

    return tuple[ModuleRack | Keepout | Pathway | Space | SubModule, ...]


@cache
def _hints(cls: type) -> dict[str, Any]:
    import sys

    module = vars(sys.modules[cls.__module__])
    hints: dict[str, Any] = {}
    for base in reversed(cls.__mro__):
        if base is object or not is_dataclass(base):
            continue
        own = vars(sys.modules[base.__module__])
        hints |= typing.get_type_hints(base, globalns={**_names(), **module, **own})
    if cls is _names()["Module"]:
        hints["members"] = _members()
    return hints


def _tag(cls: type) -> str:
    """What an entry of a class is called in ``is``: ``SurfaceRaceway`` is ``surface-raceway``."""
    return re.sub(r"(?<!^)(?=[A-Z])", "-", cls.__name__).lower()


def _options(hint: Any) -> list:
    """The kinds a hint allows, without None."""
    if typing.get_origin(hint) in (types.UnionType, typing.Union):
        return [a for a in typing.get_args(hint) if a is not type(None)]
    return [hint]


def _subclasses(cls: type) -> list[type]:
    """A model and those made from it. A subclass that is no dataclass of its own only behaves
    differently, so it is not another kind of entry."""
    out = [cls]
    sub: type
    for sub in cls.__subclasses__():
        if "__dataclass_fields__" in vars(sub):
            out += [s for s in _subclasses(sub) if s not in out]
    return out


@cache
def _kinds(hint: Any) -> dict[str, type]:
    """The models that may stand where ``hint`` is, by their ``is`` name."""
    _names()
    out: dict[str, type] = {}
    for option in _options(hint):
        if is_dataclass(option):
            for cls in _subclasses(typing.cast(type, option)):
                out.setdefault(_tag(cls), cls)
    return out


def _tagged(cls: type, hint: Any) -> bool:
    """An entry of ``cls`` must say what it is where ``hint`` stands: more than one model fits
    there, or a subclass of the one that does."""
    return len(_kinds(hint)) > 1 and _tag(cls) in _kinds(hint)


def _special() -> dict[str, type]:
    from ..draw import Style
    from ..modules.stamps import Module
    from .clearances import Clearance
    from .floor import Space
    from .racks import DeviceType, ModuleType, RackType

    return {"space": Space, "style": Style, "rack-type": RackType, "device-type": DeviceType,
            "module-type": ModuleType, "module": Module, "clearance": Clearance}  # fmt: skip


def _published(slug: str):
    from .clearances import clearances

    return clearances().get(slug)


def _catalog(kind: str) -> dict:
    from ..modules.catalog import catalog
    from .racks import device_types, module_types, rack_types

    tables: dict[str, Any] = {"rack-type": rack_types, "device-type": device_types,
                              "module-type": module_types, "module": catalog}  # fmt: skip
    return tables[kind]()


# --- writing ------------------------------------------------------------------------------------


class _Writer:
    """Writes a model's fields; in a layout (``spaces`` given), spaces by name."""

    def __init__(self, spaces: list | None):
        from .floor import LayoutError

        self.error = LayoutError
        named: dict[str, Any] = {}
        for s in spaces or ():
            if s.name in named:
                raise LayoutError(f"Two spaces are named “{s.name}”; a layout's spaces need "
                                  "names of their own to be saved.")  # fmt: skip
            named[s.name] = s
        self.spaces: dict[str, Any] | None = None if spaces is None else named
        self.types: dict[str, dict[str, Any]] = {k: {} for k in _TYPE_KINDS}
        self.special = _special()

    def space(self, s: Any) -> str:
        name: str = s.name
        if self.spaces is None or self.spaces.get(name) is not s:
            raise self.error(f"The space “{name}” is not one of the layout's spaces; add it "
                             "to layout.spaces before saving.")  # fmt: skip
        return name

    def type_ref(self, kind: str, t) -> str:
        key = t.slug or getattr(t, "model", "")
        known = _catalog(kind).get(key)
        if known == t and key not in self.types[kind]:
            return key
        data = self.fields(t)
        if self.types[kind].setdefault(key, data) != data:
            raise self.error(f"Two different {kind.replace('-', ' ')}s are named “{key}”; give "
                             "each a slug of its own to save the layout.")  # fmt: skip
        return key

    def value(self, v: Any, hint: Any) -> Any:
        if v is None or isinstance(v, (str, int, float, bool)):
            return v
        sp = self.special
        if isinstance(v, sp["space"]) and self.spaces is not None:
            return self.space(v)
        for kind in _TYPE_KINDS:
            if type(v) is sp[kind]:
                return self.type_ref(kind, v)
        if type(v) is sp["clearance"]:
            slug: str = typing.cast(Any, v).slug
            if slug and _published(slug) == v:
                return slug
        if isinstance(v, sp["style"]):
            from ..draw.styles import style_to_data

            return style_to_data(typing.cast(Any, v))
        if is_dataclass(v) and not isinstance(v, type):
            if any(h in (Any, object) for h in _options(hint)):
                return serialize.to_dict(v)
            out = self.fields(v)
            return {TAG: _tag(type(v)), **out} if _tagged(type(v), hint) else out
        if isinstance(v, (list, tuple)):
            args = [a for o in _options(hint) for a in typing.get_args(o)]
            if (
                len(args) == len(v)
                and Ellipsis not in args
                and typing.get_origin(_options(hint)[0]) is tuple
            ):
                return [self.value(x, a) for x, a in zip(v, args, strict=True)]
            item = args[0] if args else Any
            return [self.value(x, item) for x in v]
        if isinstance(v, dict):
            args = [a for o in _options(hint) for a in typing.get_args(o)]
            item = args[1] if len(args) == 2 else Any
            return {str(k): self.value(x, item) for k, x in v.items()}
        raise TypeError(f"Cannot save a {type(v).__name__} in a layout.")

    def fields(self, obj: Any) -> dict:
        hints = _hints(type(obj))  # type: ignore[arg-type]
        out = {}
        for f in _fields(type(obj)):
            v, default = getattr(obj, f.name), _default(f)
            # 2700 is not left out for a default of 2700.0: it would read back as a float,
            # and a hash of the layout (routing.graph.inputs) would change
            if default is not MISSING and v == default and type(v) is type(default):
                continue
            out[f.name] = self.value(v, hints[f.name])
        return out


def to_data(obj: Any) -> dict:
    """A layout's or a module's record without its header: its fields, then the ``types`` it
    uses that the catalog doesn't have."""
    from .floor import Layout

    layout = isinstance(obj, Layout)
    w = _Writer(obj.spaces if layout else None)
    out = w.fields(obj)
    if layout and "spaces" in out:  # written out here, and by name everywhere else
        out["spaces"] = [w.fields(s) for s in obj.spaces]
    used = {k: dict(sorted(t.items())) for k, t in w.types.items() if t}
    if used:
        out["types"] = used
    return out


# --- reading ------------------------------------------------------------------------------------


class _Reader:
    """Reads a model's fields; in a layout (``by_name``), spaces by name."""

    def __init__(self, data: dict, path: str, by_name: bool = True):
        self.by_name = by_name
        self.special = _special()
        self.path = path
        raw = data.get("types", {})
        if not isinstance(raw, dict) or set(raw) - set(_TYPE_KINDS):
            extra = sorted(set(raw) - set(_TYPE_KINDS)) if isinstance(raw, dict) else []
            raise SerializationError(
                self.at("types"),
                "expected an object of "
                f"{', '.join(_TYPE_KINDS)}" + (f"; not {', '.join(extra)}." if extra else "."),
            )
        self.raw = {k: raw.get(k, {}) for k in _TYPE_KINDS}
        for k, table in self.raw.items():
            if not isinstance(table, dict):
                raise SerializationError(self.at(f"types.{k}"), "expected an object by slug.")
        self.made: dict[tuple[str, str], Any] = {}
        self.spaces: dict[str, Any] = {}

    def at(self, where: str) -> str:
        return f"{self.path}.{where}" if self.path else where

    def type_ref(self, kind: str, data: Any, path: str) -> Any:
        if not isinstance(data, str):
            raise SerializationError(path, f"expected the slug of a {kind.replace('-', ' ')}, "
                                           f"got {_kind(data)}.")  # fmt: skip
        if (kind, data) in self.made:
            return self.made[(kind, data)]
        if data in self.raw[kind]:
            made = self.object(self.raw[kind][data], self.special[kind],
                               self.at(f"types.{kind}.{data}"))  # fmt: skip
        else:
            made = _catalog(kind).get(data)
            if made is None:
                raise SerializationError(path, f"no {kind.replace('-', ' ')} “{data}” in the "
                                               "catalog or the record's types.")  # fmt: skip
        self.made[(kind, data)] = made
        return made

    def space(self, data: Any, path: str) -> Any:
        if not isinstance(data, str):
            raise SerializationError(path, f"expected the name of a space, got {_kind(data)}.")
        if data not in self.spaces:
            names = ", ".join(self.spaces) or "none"
            raise SerializationError(path, f"no space “{data}” in the layout; it has {names}.")
        return self.spaces[data]

    def value(self, data: Any, hint: Any, path: str) -> Any:
        options = _options(hint)
        if data is None and len(options) < len(_options_with_none(hint)):
            return None
        sp = self.special
        if any(o in (Any, object) for o in options):
            if isinstance(data, dict) and "format" in data:
                return serialize.from_dict(data)
            return data
        if sp["space"] in options and self.by_name:
            return self.space(data, path)
        for kind in _TYPE_KINDS:
            if sp[kind] in options:
                return self.type_ref(kind, data, path)
        if sp["clearance"] in options and isinstance(data, str):
            if _published(data) is None:
                raise SerializationError(path, f"no published clearance “{data}”.")
            return _published(data)
        if sp["style"] in options:
            from ..draw.styles import StyleFileError, style_from_data

            try:
                return style_from_data(data, path)
            except StyleFileError as exc:
                raise SerializationError(path, str(exc)) from None
        models = [o for o in options if is_dataclass(o)]
        if models and isinstance(data, dict):
            kinds = _kinds(hint)
            if TAG in data:
                name = data[TAG]
                if name not in kinds:
                    raise SerializationError(
                        f"{path}.{TAG}", f"expected one of {', '.join(kinds)}, got {_kind(name)}."
                    )
                return self.object({k: v for k, v in data.items() if k != TAG}, kinds[name],
                                   path)  # fmt: skip
            if len(models) > 1:
                raise SerializationError(path, f"say what it is in “{TAG}”: one of "
                                               f"{', '.join(kinds)}.")  # fmt: skip
            return self.object(data, typing.cast(type, models[0]), path)
        others = [o for o in options if not is_dataclass(o)]
        if len(others) == 1 and not models:
            return self.plain(data, others[0], path)
        for o in others:
            try:
                return self.plain(data, o, path)
            except SerializationError:
                continue
        what = " or ".join(getattr(o, "__name__", str(o)) for o in options)
        raise SerializationError(path, f"expected {what}, got {_kind(data)}.")

    def plain(self, data: Any, hint: Any, path: str) -> Any:
        origin, args = typing.get_origin(hint), typing.get_args(hint)
        if origin in (tuple, list) or hint in (tuple, list):
            if not isinstance(data, list):
                raise SerializationError(path, f"expected a list, got {_kind(data)}.")
            if origin is tuple and args and args[-1] is not Ellipsis:
                if len(data) != len(args):
                    raise SerializationError(path, f"expected {len(args)} items, got "
                                                   f"{len(data)}.")  # fmt: skip
                return tuple(self.value(v, a, f"{path}[{i}]")
                             for i, (v, a) in enumerate(zip(data, args, strict=True)))  # fmt: skip
            item = args[0] if args else Any
            out = [self.value(v, item, f"{path}[{i}]") for i, v in enumerate(data)]
            return tuple(out) if (origin or hint) is tuple else out
        if origin is dict or hint is dict:
            if not isinstance(data, dict):
                raise SerializationError(path, f"expected an object, got {_kind(data)}.")
            item = args[1] if args else Any
            out_of = {k: self.value(v, item, f"{path}.{k}") for k, v in data.items()}
            if args and args[0] is int:  # JSON writes every key as text
                try:
                    return {int(k): v for k, v in out_of.items()}
                except ValueError:
                    raise SerializationError(path, "expected whole numbers as keys.") from None
            return out_of
        return serialize.decode(data, hint, path)

    def object(self, data: Any, cls: type, path: str, skip: tuple[str, ...] = ()) -> Any:
        if not isinstance(data, dict):
            raise SerializationError(path, f"expected an object ({cls.__name__}), got "
                                           f"{_kind(data)}.")  # fmt: skip
        known = _fields(cls)
        unknown = set(data) - {f.name for f in known}
        if unknown:
            raise SerializationError(path, f"unknown field(s) {', '.join(sorted(unknown))} "
                                           f"for a {cls.__name__}.")  # fmt: skip
        hints = _hints(cls)
        kwargs = {}
        for f in known:
            where = f"{path}.{f.name}" if path else f.name
            if f.name not in data:
                if _default(f) is MISSING:
                    raise SerializationError(where, f"missing; a {cls.__name__} needs it.")
                continue
            if f.name in skip:
                continue
            kwargs[f.name] = self.value(data[f.name], hints[f.name], where)
        try:
            return cls(**kwargs)
        except SerializationError:
            raise
        except (ValueError, TypeError, KeyError) as exc:
            message = exc.args[0] if exc.args else str(exc)
            raise SerializationError(path, str(message)) from exc

    def spaces_of(self, data: Any, path: str) -> list:
        """The spaces first, then the spaces they nest in and are fed from, by name: a space
        may name one listed after it."""
        sp = self.special["space"]
        if not isinstance(data, list):
            raise SerializationError(path, f"expected a list, got {_kind(data)}.")
        made = []
        for i, d in enumerate(data):
            where = f"{path}[{i}]"
            s = self.object(d, sp, where, skip=("parent", "served_by"))
            if s.name in self.spaces:
                raise SerializationError(f"{where}.name", f"“{s.name}” names two spaces.")
            self.spaces[s.name] = s
            made.append(s)
        for i, (d, s) in enumerate(zip(data, made, strict=True)):
            for name in ("parent", "served_by"):
                if name in d:
                    setattr(s, name, self.space(d[name], f"{path}[{i}].{name}"))
        return made


def _options_with_none(hint: Any) -> list:
    if typing.get_origin(hint) in (types.UnionType, typing.Union):
        return list(typing.get_args(hint))
    return [hint]


def from_data(data: Any, path: str = "", cls: type | None = None) -> Any:
    """A layout (or a module, ``cls``) from ``to_data``'s data. Raises ``SerializationError``,
    naming the field."""
    from .floor import Layout

    cls = cls or Layout
    if not isinstance(data, dict):
        raise SerializationError(path, f"expected an object ({cls.__name__}), got "
                                       f"{_kind(data)}.")  # fmt: skip
    r = _Reader(data, path, by_name=cls is Layout)
    body = {k: v for k, v in data.items() if k != "types"}
    if cls is not Layout:
        return r.object(body, cls, path)
    spaces = r.spaces_of(body.get("spaces", []), r.at("spaces"))
    layout = r.object(body, Layout, path, skip=("spaces",))
    layout.spaces = spaces
    return layout


# --- the schema ---------------------------------------------------------------------------------


class _Schema:
    def __init__(self, by_name: bool = True):
        self.by_name = by_name
        self.defs: dict[str, dict] = {}
        self.special = _special()
        self.names: dict[type, str] = {}

    def name(self, cls: type) -> str:
        """The definition's name: the class's, or with its module's for a second class of
        that name (``spaces.racks.Device`` and ``cabling.devices.Device``)."""
        if cls not in self.names:
            name = cls.__name__
            if name in self.names.values():
                name = f"{cls.__module__.rsplit('.', 1)[-1]}.{name}"
            self.names[cls] = name
        return self.names[cls]

    def ref(self, cls: type) -> dict:
        return {"$ref": f"#/$defs/{self.name(cls)}"}

    def of(self, hint: Any, owner: tuple[str, str] | None = None) -> dict:
        options = _options(hint)
        nullable = len(options) < len(_options_with_none(hint))
        out = self.one(options, hint, owner)
        return {"anyOf": [out, {"type": "null"}]} if nullable else out

    def one(self, options: list, hint: Any, owner) -> dict:
        sp = self.special
        text = {"type": "string"}
        if any(o in (Any, object) for o in options):
            return {"type": "object", "required": ["format", "schema"],
                    "description": "a record of any model, with its header"}  # fmt: skip
        if sp["space"] in options and self.by_name:
            return {**text, "description": "the name of a space in the layout"}
        for kind in _TYPE_KINDS:
            if sp[kind] in options:
                return {**text, "description": f"the slug of a {kind.replace('-', ' ')}, in "
                                               "the record's types or the catalog"}  # fmt: skip
        if sp["style"] in options:
            return {"type": "object", "description": "a style, as a style file writes it"}
        if sp["clearance"] in options:
            self.define(sp["clearance"])
            return {"anyOf": [{**text, "description": "the slug of a published clearance"},
                              self.ref(sp["clearance"])]}  # fmt: skip
        models = [o for o in options if is_dataclass(o)]
        found = []
        kinds = _kinds(hint)
        for cls in kinds.values() if models else ():
            self.define(cls, tagged=len(kinds) > 1)
            found.append(self.ref(cls))
        for o in options:
            if not is_dataclass(o):
                found.append(self.plain(o, owner))
        return found[0] if len(found) == 1 else {"anyOf": found}

    def plain(self, hint: Any, owner) -> dict:
        origin, args = typing.get_origin(hint), typing.get_args(hint)
        if origin in (tuple, list) or hint in (tuple, list):
            if origin is tuple and args and args[-1] is not Ellipsis:
                return {"type": "array", "prefixItems": [self.of(a) for a in args],
                        "minItems": len(args), "maxItems": len(args)}  # fmt: skip
            return {"type": "array", **({"items": self.of(args[0])} if args else {})}
        if origin is dict or hint is dict:
            return {"type": "object",
                    **({"additionalProperties": self.of(args[1])} if args else {})}  # fmt: skip
        return serialize.schema_of(hint, owner)

    def define(self, cls: type, tagged: bool = False) -> None:
        name = self.name(cls)
        if name in self.defs:
            if tagged:
                self.defs[name]["properties"].setdefault(TAG, {"const": _tag(cls)})
            return
        self.defs[name] = {}
        props, required = self.properties(cls)
        if tagged:
            props = {TAG: {"const": _tag(cls)}, **props}
        self.defs[name] = {"type": "object", "title": cls.__name__,
                           "description": _summary(cls), "properties": props,
                           "required": required, "additionalProperties": False}  # fmt: skip

    def properties(self, cls: type) -> tuple[dict, list]:
        hints = _hints(cls)
        props, required = {}, []
        for f in _fields(cls):
            props[f.name] = self.of(hints[f.name], (cls.__name__, f.name))
            if _default(f) is MISSING:
                required.append(f.name)
        return props, required


def json_schema(cls: type | None = None) -> dict:
    """The schema of a layout's (or a module's, ``cls``) record body, with its models under
    ``$defs``."""
    from .floor import Layout

    cls = cls or Layout
    s = _Schema(by_name=cls is Layout)
    for kind in ("space", *_TYPE_KINDS):  # first, so that they keep their own names
        if s.special[kind] is not cls:
            s.define(s.special[kind])
    props, required = s.properties(cls)
    if cls is Layout:
        props["spaces"] = {"type": "array", "items": s.ref(s.special["space"])}
    props["types"] = {
        "type": "object",
        "description": "the rack, device and module types and the modules it uses that the "
        "catalog doesn't have, by slug",
        "properties": {k: {"type": "object", "additionalProperties": s.ref(s.special[k])}
                       for k in _TYPE_KINDS},
        "additionalProperties": False,
    }  # fmt: skip
    return {"type": "object", "properties": props, "required": required,
            "additionalProperties": False, "$defs": dict(sorted(s.defs.items()))}  # fmt: skip

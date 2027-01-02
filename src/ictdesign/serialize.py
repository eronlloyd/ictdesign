"""Serialization: the library's models as JSON and back, with a JSON Schema for each.

Racks, rack and device types, port templates, splice plans, cable assemblies, assembly
types, cables, network topologies, planning graphs, PON distribution networks
(``network.pon.Odn``), room plans (``spaces.placing``) and whole designs (``ictdesign.design``)
all save, travel through an API and load back the same way. Each model has ``to_dict()`` and
``from_dict()``, and the functions here do the same for any of them:

* ``to_dict(obj)`` gives plain data, ready for ``json.dumps``: a header naming the model and
  the version of its layout, then the model's own fields by their names in the library
  (NetBox's names where NetBox has the concept). Fields left at their defaults are left out;
* ``from_dict(data)`` builds the model back, checking every value against the field's type
  and running the model's own checks. A bad value raises ``SerializationError`` naming the
  field by its path, as ``devices[1].device_type.u_height``;
* ``dumps``, ``loads``, ``save`` and ``load`` do the same as JSON text and files;
* ``json_schema(model)`` gives the JSON Schema (draft 2020-12) of a model's data, made from
  the same dataclasses, and ``schema_file(model)`` the copy shipped with the package.

A record starts with its header::

    {"format": "ictdesign.rack", "schema": 1, "rack_type": {…}, "devices": [{…}]}

``schema`` is the version of the model's layout. It goes up when a field is renamed or
removed; a record of an older schema is migrated when read, and one of a newer schema is
refused, naming the version this library reads. Data without a header is read as the
current schema when the model is named (``Rack.from_dict(data)``), so hand-written records
can leave it out.

A model whose data does not follow its fields (a planning ``Graph``, whose nodes and edges
carry free attributes) defines three hooks that this module calls in place of its fields:
``_to_data(self)`` gives its data, ``_from_data(cls, data, path)`` builds it and raises
``SerializationError`` naming ``path``, and ``_json_schema(cls)`` gives its schema. One whose
fields can each be right and still not make a whole (a room plan) defines ``_check_read(self)``,
which raises ValueError.

``ictdesign.package`` keeps several records together in one ``*.ict`` file. ``content_hash``
names what a record holds, from its ``canonical`` JSON.

TRACE records (``cabling.trace``), stored drawings (``draw.store``) and OTDR traces keep their
own formats.

>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"),
...             [Device(device_type("patch-panel-24-1u"), 42, name="PP-A")], name="AD02")
>>> data = to_dict(rack)
>>> data["format"], data["schema"], data["devices"][0]["position"]
('ictdesign.rack', 1, 42)
>>> from_dict(data) == rack
True
>>> try:
...     from_dict({**data, "devices": [{"device_type": {"model": "X", "u_height": "two"}}]})
... except SerializationError as exc:
...     print(exc)
devices[0].device_type.u_height: expected a number, got 'two'.
"""

import hashlib
import importlib
import json
import math
import types
import typing
from dataclasses import MISSING, fields, is_dataclass
from decimal import Decimal
from functools import cache, partial
from importlib import resources
from pathlib import Path
from typing import Any

from ._reading import json_data
from .errors import ICTDesignError

__all__ = ["MODELS", "SerializationError", "model_name", "to_dict", "from_dict", "dumps",
           "loads", "save", "load", "json_schema", "schema_file", "canonical",
           "content_hash", "digest", "decode", "schema_of",
           "json_schema_of"]  # fmt: skip

PREFIX = "ictdesign."
# Records written before the library was renamed (0.4 and earlier) carry this prefix; they
# still read.
OLD_PREFIX = "ictdesigntools."
_SCHEMA_ID = "https://ictdesign.dev/schemas/{name}-{schema}.schema.json"

# Each model by its name in a record's "format": where it lives and the schema it writes.
MODELS: dict[str, tuple[str, int]] = {
    "rack": ("ictdesign.spaces.racks:Rack", 1),
    "rack-type": ("ictdesign.spaces.racks:RackType", 1),
    "device-type": ("ictdesign.spaces.racks:DeviceType", 1),
    "port-template": ("ictdesign.spaces.racks:PortTemplate", 1),
    "module-type": ("ictdesign.spaces.racks:ModuleType", 1),
    "project-parts": ("ictdesign.spaces.project_parts:ProjectParts", 1),
    "splice-plan": ("ictdesign.cabling.splices:SplicePlan", 1),
    "assembly": ("ictdesign.cabling.assemblies:Assembly", 1),
    "assembly-type": ("ictdesign.parts.assembly:AssemblyType", 1),
    "hybrid": ("ictdesign.cabling._hybrid:Hybrid", 1),  # in files from before 0.5.3
    "cable": ("ictdesign.cabling.connections:Cable", 1),
    "topology": ("ictdesign.network.topology:Topology", 1),
    "graph": ("ictdesign.planning.graphs:Graph", 1),
    "odn": ("ictdesign.network.pon.odn:Odn", 1),
    "design": ("ictdesign.design:Design", 1),
    "osp-records": ("ictdesign.cabling.osp_records:OspRecords", 1),
    "part-product": ("ictdesign.parts.products:PartProduct", 1),
    "cable-product": ("ictdesign.cabling.products:CableProduct", 1),
    "tray-study": ("ictdesign.routing.tray_records:TrayRecords", 1),
    "room-plan": ("ictdesign.spaces.placing:RoomPlan", 1),
    "markups": ("ictdesign.markups.design:DesignMarkups", 1),
    "sequence": ("ictdesign.draw.sequence:Sequence", 1),
    "tracker": ("ictdesign.tracking:Tracker", 1),
    "version": ("ictdesign.versions:Version", 1),
    "layout": ("ictdesign.spaces.floor:Layout", 1),
    "module": ("ictdesign.modules.stamps:Module", 1),
    "campus": ("ictdesign.spaces.campus:Campus", 1),
}

# Migrations of each model's data from one schema to the next, keyed (model, old schema).
MIGRATIONS: dict[tuple[str, int], Any] = {}


class SerializationError(ICTDesignError):
    """Data that does not make the model: the message starts with the field's path."""

    def __init__(self, path: str, message: str):
        self.path = path
        super().__init__(f"{path}: {message}" if path else message)


# --- the models ----------------------------------------------------------------------------------


def _load(spec: str) -> type:
    module, _, name = spec.partition(":")
    return getattr(importlib.import_module(module), name)


@cache
def _classes() -> dict[type, str]:
    return {_load(spec): name for name, (spec, _) in MODELS.items()}


def _model(model: str | type) -> tuple[str, type, int]:
    """A model's name, class and current schema, from either its name or its class."""
    if isinstance(model, str):
        name = model.removeprefix(PREFIX).removeprefix(OLD_PREFIX)
        if name not in MODELS:
            raise SerializationError("format", f"unknown model “{model}”; the models are "
                                               f"{', '.join(MODELS)}.")  # fmt: skip
    else:
        try:
            name = _classes()[model]
        except KeyError:
            raise TypeError(f"{model.__name__} is not a serializable model.") from None
    spec, schema = MODELS[name]
    return name, _load(spec), schema


def model_name(obj: Any) -> str:
    """The name of a model in a record's ``format`` (``rack``, ``splice-plan``), from the
    model, its class or its data.

    Parameters
    ----------
    obj
        The model, its class or its data.

    Returns
    -------
    str
        The model's name.

    Examples
    --------
    >>> from ictdesign.cabling.splices import SplicePlan
    >>> model_name(SplicePlan)
    'splice-plan'
    """
    if isinstance(obj, dict):
        return _model(obj.get("format", ""))[0]
    return _model(obj if isinstance(obj, type) else type(obj))[0]


# --- canonical JSON ------------------------------------------------------------------------------


def digest(data: Any) -> str:
    """The SHA-256 of ``data`` written as ``canonical`` JSON (RFC 8785), encoded as UTF-8, in
    hex.

    Parameters
    ----------
    data
        Plain data, as ``canonical`` takes it.

    Returns
    -------
    str
        64 hexadecimal digits.

    Examples
    --------
    >>> digest({"a": 1, "b": 2}) == digest({"b": 2, "a": 1})
    True
    >>> len(digest([]))
    64
    """
    return hashlib.sha256(canonical(data).encode("utf-8", "surrogatepass")).hexdigest()


# --- to data -------------------------------------------------------------------------------------


def _default(f) -> Any:
    if f.default is not MISSING:
        return f.default
    if f.default_factory is not MISSING:
        return f.default_factory()
    return MISSING


def _fields(cls: type) -> list:
    """The fields a model is built from: those ``__init__`` takes, not private ones."""
    return [f for f in fields(cls) if f.init and not f.name.startswith("_")]


def _encode(value: Any) -> Any:
    if hasattr(value, "_to_data") and not isinstance(value, type):
        return value._to_data()
    if is_dataclass(value) and not isinstance(value, type):
        out = {}
        for f in _fields(type(value)):
            v = getattr(value, f.name)
            if _default(f) is not MISSING and v == _default(f):
                continue
            out[f.name] = _encode(v)
        return out
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _encode(v) for k, v in value.items()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"Cannot serialize a {type(value).__name__}.")


def to_dict(obj: Any) -> dict:
    """A model as plain data: its header (``format`` and ``schema``), then its fields.

    Parameters
    ----------
    obj
        A rack, rack type, device type, port template, splice plan, assembly, cable, topology,
        planning graph or design.

    Returns
    -------
    dict
        Data that ``json.dumps`` writes as it is, and ``from_dict`` reads back.
    """
    name, _, schema = _model(type(obj))
    return {"format": PREFIX + name, "schema": schema, **_encode(obj)}


def dumps(obj: Any, indent: int | None = 2) -> str:
    """A model as JSON text, from ``to_dict``: keys in field order, a newline at the end.
    Raises ValueError for a NaN or infinite number, which is not JSON.

    Parameters
    ----------
    obj
        The model.
    indent
        The indent; None for one line.

    Returns
    -------
    str
        The JSON text.

    Raises
    ------
    ValueError
        A number is NaN or infinite.
    """
    return json.dumps(to_dict(obj), indent=indent, ensure_ascii=False, allow_nan=False) + "\n"


def canonical(data: Any) -> str:
    """Plain data as canonical JSON (RFC 8785): the same data in one way, whatever order its keys
    were in and however its numbers were written.

    Parameters
    ----------
    data
        Plain data, as ``to_dict`` or ``json.loads`` gives it. A whole number past 2**53, which
        the RFC has no place for, keeps all its digits.

    Returns
    -------
    str
        The JSON text, on one line.

    Raises
    ------
    ICTDesignError
        A number is NaN or infinite.

    Examples
    --------
    >>> canonical({"b": 40.0, "a": [0.00001, None, "é"]})
    '{"a":[0.00001,null,"é"],"b":40}'
    """
    if isinstance(data, dict):
        keys = sorted(data, key=lambda k: k.encode("utf-16-be", "surrogatepass"))
        return "{" + ",".join(f"{canonical(k)}:{canonical(data[k])}" for k in keys) + "}"
    if isinstance(data, (list, tuple)):
        return "[" + ",".join(map(canonical, data)) + "]"
    if isinstance(data, float):
        if not math.isfinite(data):
            raise ICTDesignError(f"{data} is not a JSON number.")
        text = repr(data + 0.0)  # + 0.0 makes -0.0 plain 0.0
        exponent = text.partition("e")[2]
        if exponent and -7 < int(exponent) < 21:  # where the RFC writes the digits out
            text = format(Decimal(text), "f")
        return text.removesuffix(".0").replace("e-0", "e-")
    return json.dumps(data, ensure_ascii=False)


def content_hash(record: Any) -> str:
    """What a record holds as one short text, ``"sha256:…"``: equal for two that hold the same.

    Parameters
    ----------
    record
        A model, or a record's plain data.

    Returns
    -------
    str
        SHA-256 of the canonical JSON.
    """
    return "sha256:" + digest(record if isinstance(record, dict) else to_dict(record))


def save(obj: Any, path: str | Path) -> None:
    """Write a model to a JSON file, as ``dumps`` gives it.

    Parameters
    ----------
    obj
        The model.
    path
        The file.
    """
    Path(path).write_text(dumps(obj), encoding="utf-8")


# --- from data -----------------------------------------------------------------------------------


def _kind(value: Any) -> str:
    return repr(value) if isinstance(value, (str, int, float, bool)) or value is None \
        else f"{type(value).__name__ if not isinstance(value, dict) else 'an object'}"  # fmt: skip


def _decode(data: Any, hint: Any, path: str) -> Any:
    if hint is Any or hint is object:
        return data
    origin = typing.get_origin(hint)
    args = typing.get_args(hint)
    if origin in (types.UnionType, typing.Union):
        if data is None and type(None) in args:
            return None
        options = [a for a in args if a is not type(None)]
        if len(options) == 1:
            return _decode(data, options[0], path)
        return _union(data, options, path)
    if hint is type(None):
        if data is not None:
            raise SerializationError(path, f"expected null, got {_kind(data)}.")
        return None
    if isinstance(hint, type) and is_dataclass(hint):
        return _object(data, hint, path)
    if origin is typing.Literal:
        # bool is an int, so 1 must not pass for True nor True for 1: compare types too.
        if not any(type(data) is type(a) and data == a for a in args):
            raise SerializationError(path, f"expected one of {', '.join(map(repr, args))}, "
                                           f"got {_kind(data)}.")  # fmt: skip
        return data
    if origin in (tuple, list) or hint in (tuple, list):
        if not isinstance(data, list):
            raise SerializationError(path, f"expected a list, got {_kind(data)}.")
        if origin is tuple and args and args[-1] is not Ellipsis:
            if len(data) != len(args):
                raise SerializationError(path, f"expected {len(args)} items, got {len(data)}.")
            return tuple(
                _decode(v, a, f"{path}[{i}]")
                for i, (v, a) in enumerate(zip(data, args, strict=True))
            )
        item = args[0] if args else Any
        out = [_decode(v, item, f"{path}[{i}]") for i, v in enumerate(data)]
        return tuple(out) if (origin or hint) is tuple else out
    if origin is dict or hint is dict:
        if not isinstance(data, dict):
            raise SerializationError(path, f"expected an object, got {_kind(data)}.")
        item = args[1] if args else Any
        return {k: _decode(v, item, f"{path}.{k}" if path else k) for k, v in data.items()}
    if hint is bool:
        if not isinstance(data, bool):
            raise SerializationError(path, f"expected true or false, got {_kind(data)}.")
        return data
    if hint is int:
        if isinstance(data, bool) or not isinstance(data, int):
            raise SerializationError(path, f"expected a whole number, got {_kind(data)}.")
        return data
    if hint is float:
        if isinstance(data, bool) or not isinstance(data, (int, float)):
            raise SerializationError(path, f"expected a number, got {_kind(data)}.")
        if not math.isfinite(data):
            raise SerializationError(path, f"expected a finite number, got {_kind(data)}.")
        return data
    if hint is str:
        if not isinstance(data, str):
            raise SerializationError(path, f"expected text, got {_kind(data)}.")
        return data
    raise TypeError(f"{path}: cannot read a {hint}.")


def decode(data: Any, hint: Any, path: str = "") -> Any:
    """A value of type ``hint`` from JSON data, checked as a record's fields are: for a model
    with a record layout of its own (``_from_data``), such as ``spaces.floor.Layout``.

    Parameters
    ----------
    data
        The JSON value.
    hint
        The type it must be: a class, ``Literal``, list, tuple, dict or union of them.
    path
        Where the value is, to start an error's message with.

    Returns
    -------
    Any
        The value.

    Raises
    ------
    SerializationError
        The data is not of that type.

    Examples
    --------
    >>> decode([1, 2.5], tuple[float, float])
    (1, 2.5)
    >>> decode("3", int, "racks[0].u_height")
    Traceback (most recent call last):
    ...
    ictdesign.serialize.SerializationError: racks[0].u_height: expected a whole number, got '3'.
    """
    return _decode(data, hint, path)


def _union(data: Any, options: list, path: str) -> Any:
    """One of several models, told apart by their fields: the one whose fields take every
    key given and that has every key it needs."""
    if isinstance(data, dict) and all(is_dataclass(o) for o in options):
        fits = []
        for cls in options:
            names = {f.name for f in _fields(cls)}
            needed = {f.name for f in _fields(cls) if _default(f) is MISSING}
            if set(data) <= names and needed <= set(data):
                fits.append(cls)
        if len(fits) == 1:
            return _object(data, fits[0], path)
        what = " or ".join(o.__name__ for o in options)
        raise SerializationError(path, f"expected a {what}; the keys "
                                       f"{', '.join(sorted(data))} fit "
                                       f"{'none' if not fits else 'more than one'}.")  # fmt: skip
    for cls in options:
        try:
            return _decode(data, cls, path)
        except SerializationError:
            continue
    what = " or ".join(getattr(o, "__name__", str(o)) for o in options)
    raise SerializationError(path, f"expected {what}, got {_kind(data)}.")


@cache
def _hints(cls: type) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def _object(data: Any, cls: type, path: str) -> Any:
    if hasattr(cls, "_from_data"):
        return cls._from_data(data, path)
    if not isinstance(data, dict):
        raise SerializationError(path, f"expected an object ({cls.__name__}), got {_kind(data)}.")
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
        kwargs[f.name] = _decode(data[f.name], hints[f.name], where)
    try:
        made = cls(**kwargs)
        if hasattr(made, "_check_read"):
            made._check_read()
        return made
    except SerializationError:
        raise
    except (ValueError, TypeError, KeyError) as exc:
        message = exc.args[0] if exc.args else str(exc)
        raise SerializationError(path, str(message)) from exc


def from_dict(data: dict, model: str | type | None = None) -> Any:
    """A model from the data ``to_dict`` gives.

    Parameters
    ----------
    data
        A record, as ``to_dict`` or ``json.loads`` gives it.
    model
        The model expected, by name (``"rack"``) or class. Without it, the record's
        ``format`` says which; with it, the record may leave its header out.

    Raises
    ------
    SerializationError
        A field is missing, unknown or of the wrong type, a value fails the model's own
        check, or the record is of another model or a newer schema. The message starts with
        the field's path.
    """
    if not isinstance(data, dict):
        raise SerializationError("", f"expected an object, got {_kind(data)}.")
    data = dict(data)
    fmt = data.pop("format", None)
    version = data.pop("schema", None)
    if model is None:
        if fmt is None and "trace" in data:
            raise SerializationError("format", "missing: this is a TRACE record, which "
                                               "cabling.trace.loads reads.")  # fmt: skip
        if fmt is None:
            raise SerializationError("format", "missing; name the model or give its format.")
        model = fmt
    name, cls, current = _model(model)
    if fmt is not None and fmt not in (PREFIX + name, OLD_PREFIX + name):
        raise SerializationError("format", f"expected {PREFIX + name}, got {fmt!r}.")
    if version is None:
        version = current
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise SerializationError("schema", f"expected a version number, got {_kind(version)}.")
    if version > current:
        raise SerializationError("schema", f"this {name} is in schema {version}; this version "
                                           f"of ictdesign reads up to {current}.")  # fmt: skip
    for v in range(version, current):
        data = MIGRATIONS[(name, v)](data)
    return _object(data, cls, "")


def _not_json(token: str) -> Any:
    raise SerializationError("", f"{token} is not a JSON number; write a finite number.")


def loads(text: str, model: str | type | None = None) -> Any:
    """A model from JSON text (see ``from_dict``). ``NaN``, ``Infinity`` and ``-Infinity``,
    which Python's ``json`` reads but JSON does not allow, are refused.

    Parameters
    ----------
    text
        The JSON text.
    model
        The model, by name or class; the record's ``format`` by default.

    Returns
    -------
    object
        The model.

    Raises
    ------
    SerializationError
        The text is not a valid record.
    """
    return from_dict(
        json_data(text, "Not JSON", partial(SerializationError, ""), parse_constant=_not_json),
        model,
    )


def load(path: str | Path, model: str | type | None = None) -> Any:
    """A model from a JSON file (see ``from_dict``).

    Parameters
    ----------
    path
        The file.
    model
        The model, by name or class; the record's ``format`` by default.

    Returns
    -------
    object
        The model.

    Raises
    ------
    SerializationError
        The file is not a valid record.
    """
    return loads(Path(path).read_text(encoding="utf-8"), model)


# --- JSON Schema ---------------------------------------------------------------------------------


_JSON_TYPES = {bool: "boolean", int: "integer", float: "number", str: "string"}


@cache
def _choices() -> dict[tuple[str, str], tuple]:
    """Closed sets of values that come from data rather than a ``Literal`` type, by (class,
    field): JSON Schema enums. A field typed with a ``Literal`` gets its enum from the type."""
    from .cabling import assemblies as asm
    from .draw.transmittal import PURPOSES
    from .spaces.placing import COMPASS, EDGES, KINDS

    cable_types = asm.NETBOX_CABLE_TYPES
    sides = tuple(COMPASS)
    return {
        ("Assembly", "type"): cable_types,
        ("Assembly", "length_unit"): tuple(asm.LENGTH_UNITS),
        ("Cable", "type"): ("", *cable_types),
        ("Cable", "length_unit"): tuple(asm.LENGTH_UNITS),
        ("Version", "purpose"): ("", *PURPOSES),
        ("Item", "kind"): KINDS,
        ("Item", "facing"): sides,
        ("Door", "from_wall"): sides,
        ("Door", "hinge"): ("", *sides),
        ("Statement", "edge"): ("", *EDGES, *sides),
        ("Statement", "to_edge"): ("", *EDGES, *sides),
    }


def _schema_of(hint: Any, defs: dict, owner: tuple[str, str] | None = None) -> dict:
    choices = _choices().get(owner) if owner else None
    origin = typing.get_origin(hint)
    args = typing.get_args(hint)
    if origin in (types.UnionType, typing.Union):
        options = [_schema_of(a, defs, owner) for a in args]
        return {"anyOf": options}
    if hint is type(None):
        return {"type": "null"}
    if isinstance(hint, type) and is_dataclass(hint):
        _define(hint, defs)
        return {"$ref": f"#/$defs/{hint.__name__}"}
    if origin is typing.Literal:
        kinds = {_JSON_TYPES[type(a)] for a in args}
        return {"type": kinds.pop() if len(kinds) == 1 else sorted(kinds), "enum": list(args)}
    if origin in (tuple, list) or hint in (tuple, list):
        if origin is tuple and args and args[-1] is not Ellipsis:
            return {"type": "array", "prefixItems": [_schema_of(a, defs) for a in args],
                    "minItems": len(args), "maxItems": len(args)}  # fmt: skip
        return {"type": "array", **({"items": _schema_of(args[0], defs)} if args else {})}
    if origin is dict or hint is dict:
        return {
            "type": "object",
            **({"additionalProperties": _schema_of(args[1], defs)} if args else {}),
        }
    if hint is Any:
        return {}
    kind = _JSON_TYPES[hint]
    out: dict[str, Any] = {"type": kind}
    if choices:
        out["enum"] = list(choices)
    return out


def schema_of(hint: Any, owner: tuple[str, str] | None = None) -> dict:
    """The JSON Schema of a value of type ``hint``, as a record's field is described: for a
    model with a schema of its own (``_json_schema``). A text field of a closed set of values,
    by its (class, field) ``owner``, is an enum.

    Parameters
    ----------
    hint
        The type: a class, ``Literal``, list, tuple, dict or union of them.
    owner
        The class and field it is the type of.

    Returns
    -------
    dict
        The schema.

    Examples
    --------
    >>> schema_of(tuple[float, float])["prefixItems"]
    [{'type': 'number'}, {'type': 'number'}]
    """
    return _schema_of(hint, {}, owner)


def json_schema_of(cls: type) -> dict:
    """The JSON Schema of a class whose data has no ``format`` of ours, such as a file that
    ``decode`` reads.

    Parameters
    ----------
    cls
        The dataclass.

    Returns
    -------
    dict
        Its ``properties``, the ``required`` ones, and the classes they use, under ``$defs``.
    """
    defs: dict[str, dict] = {}
    props, required = _properties(cls, defs)
    return {"type": "object", "properties": props, "required": required,
            "additionalProperties": False, "$defs": dict(sorted(defs.items()))}  # fmt: skip


def _properties(cls: type, defs: dict) -> tuple[dict, list]:
    hints = _hints(cls)
    props, required = {}, []
    for f in _fields(cls):
        props[f.name] = _schema_of(hints[f.name], defs, (cls.__name__, f.name))
        if _default(f) is MISSING:
            required.append(f.name)
    return props, required


def _define(cls: type, defs: dict) -> None:
    if cls.__name__ in defs:
        return
    defs[cls.__name__] = {}  # placeholder, for models that refer to themselves
    if hasattr(cls, "_json_schema"):
        defs[cls.__name__] = cls._json_schema()
        return
    props, required = _properties(cls, defs)
    defs[cls.__name__] = {"type": "object", "title": cls.__name__,
                          "description": _summary(cls), "properties": props,
                          "required": required, "additionalProperties": False}  # fmt: skip


def _summary(cls: type) -> str:
    doc = (cls.__doc__ or "").strip()
    if not doc or doc.startswith(cls.__name__ + "("):
        return cls.__name__
    return " ".join(doc.split("\n\n")[0].split())


def json_schema(model: str | type) -> dict:
    """The JSON Schema (draft 2020-12) of a model's record, as ``to_dict`` writes it.

    Each nested model is a definition under ``$defs``; text fields with a closed set of values
    (a face, a NetBox cable type, a polarity) are enums.

    Parameters
    ----------
    model
        The model, by name or class.

    Returns
    -------
    dict
        The schema.

    Examples
    --------
    >>> s = json_schema("rack")
    >>> s["$id"], s["required"]
    ('https://ictdesign.dev/schemas/rack-1.schema.json', ['format', 'schema', 'rack_type'])
    >>> s["$defs"]["Device"]["properties"]["face"]["enum"]
    ['front', 'rear']
    """
    name, cls, schema = _model(model)
    defs: dict[str, dict] = {}
    if hasattr(cls, "_json_schema"):
        body = cls._json_schema()
    else:
        props, required = _properties(cls, defs)
        body = {"type": "object", "properties": props, "required": required,
                "additionalProperties": False}  # fmt: skip
    header = {"format": {"enum": [PREFIX + name, OLD_PREFIX + name]}, "schema": {"const": schema}}
    out = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": _SCHEMA_ID.format(name=name, schema=schema),
        "title": f"ictdesign {name}, schema {schema}",
        "description": _summary(cls),
        **body,
        "properties": {**header, **body["properties"]},
        "required": ["format", "schema", *body.get("required", [])],
    }
    if defs:
        out["$defs"] = dict(sorted(defs.items()))
    return out


def schema_file(model: str | type) -> Path:
    """The path of a model's JSON Schema as shipped in the package
    (``ictdesign/schemas/<model>-<schema>.schema.json``), to hand to a validator.

    Parameters
    ----------
    model
        The model, by name or class.

    Returns
    -------
    Path
        The schema's path.
    """
    name, _, schema = _model(model)
    return Path(str(resources.files("ictdesign") / "schemas" / f"{name}-{schema}.schema.json"))

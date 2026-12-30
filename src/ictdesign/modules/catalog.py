"""Modules as data: a catalog of generic module types, and modules saved to and read from TOML.

A module is written as a table: its ``slug``, ``name``, ``kind``, ``size_mm``, ``prefab`` and
``source``, its ``supplies``, and arrays of tables for its members: ``rack`` (one rack, or a
lineup of ``count`` racks named ``<name>1`` to ``<name><count>``), ``interface``, ``keepout``,
``space`` and ``submodule`` (a module of the same file or the catalog, by slug). Positions are
``at_mm = [x, y]`` in the module's own coordinates, with ``size_mm = [x, y]`` for boxes.

``data/modules.toml`` holds generic types in this form: an AI row and pod, a power block, a
cooling block, a network room and a prefab hall block of pods. Their ratings are planning
assumptions to replace with a project's own, and say so in their ``source``. ``catalog()``
reads them; ``module(slug)`` gives one. ``loads`` and ``dumps`` read and write the same form,
so a project's own modules live in a file beside its plan:

>>> pod = module("pod-ai-10x40")
>>> pod.kind, len(pod.members), [i.name for i in pod.interfaces]
('pod', 10, ['PWR-A', 'PWR-B', 'TCS', 'FIBER'])
>>> sorted({m.kind for m in catalog().values()})
['cooling', 'hall', 'network', 'pod', 'power', 'row']
>>> again = loads(dumps([pod]))["pod-ai-10x40"]
>>> again == pod
True
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import fields
from functools import cache
from pathlib import Path
from typing import Any

from .. import data
from .._reading import toml
from ..spaces.capacity import Parameter, RackProfile
from ..spaces.floor import Keepout, Space, rect
from ..spaces.racks import Rack, RackError, rack_type
from .interfaces import Interface
from .rollup import Supply
from .stamps import Module, ModuleError, ModuleRack, SubModule

__all__ = ["catalog", "module", "from_record", "to_record", "loads", "dumps", "load"]

_INTERFACE = [f.name for f in fields(Interface) if f.name not in ("name", "kind", "at")]
_PROFILE = [f.name for f in fields(RackProfile) if f.name != "slug"]


def _v(x):
    return x.value if isinstance(x, Parameter) else x


def _point(rec: Mapping, where: str) -> tuple[float, float]:
    at = rec.get("at_mm", (0, 0))
    if len(at) != 2:
        raise ModuleError(f"{where}: at_mm is [x, y].")
    return float(at[0]), float(at[1])


def _box(rec: Mapping, where: str):
    x, y = _point(rec, where)
    if "outline" in rec:
        return tuple((float(a), float(b)) for a, b in rec["outline"])
    if "size_mm" not in rec:
        raise ModuleError(f"{where}: give size_mm or outline.")
    w, d = rec["size_mm"]
    return rect(x, y, float(w), float(d))


def _profile(rec) -> RackProfile | None:
    if rec is None:
        return None
    if isinstance(rec, str):
        return RackProfile(rec)
    return RackProfile(**rec)


def from_record(rec: Mapping[str, Any], known: Mapping[str, Module] | None = None) -> Module:
    """A module from its table (as ``data/modules.toml`` and ``dumps`` write it).

    Parameters
    ----------
    rec
        The table.
    known
        Modules its sub-modules may name, by slug; the catalog's are always known.

    Returns
    -------
    Module
        The module.

    Raises
    ------
    ModuleError
        A field is missing or wrong, or a sub-module names an unknown module.
    """
    slug = rec.get("slug", "")
    where = f"module {slug or '?'}"
    if not slug or not rec.get("name"):
        raise ModuleError(f"{where}: give slug and name.")
    members: list = []
    for r in rec.get("rack", ()):
        try:
            rt = rack_type(r["rack_type"])
        except (KeyError, RackError) as e:
            raise ModuleError(f"{where}: rack {r.get('name', '?')} needs a known rack_type.") from e
        x, y = _point(r, where)
        count = int(r.get("count", 1))
        names = (
            [r["name"]] if "count" not in r else [f"{r['name']}{i}" for i in range(1, count + 1)]
        )
        w = ModuleRack(Rack(rt, name=names[0]), 0, 0).size_mm[0]
        for n, name in enumerate(names):
            members.append(ModuleRack(Rack(rt, name=name), x + n * w, y,
                                      facing=r.get("facing", "south"), group=r.get("group", ""),
                                      tags=tuple(r.get("tags", ())),
                                      profile=_profile(r.get("profile"))))  # fmt: skip
    for k in rec.get("keepout", ()):
        members.append(Keepout(k["name"], _box(k, where), kind=k.get("kind", "other")))
    for s in rec.get("space", ()):
        members.append(Space(s["kind"], s["name"], _box(s, where)))
    pool = dict(known or {})
    if any(s.get("module") not in pool for s in rec.get("submodule", ())):
        pool = {**catalog(), **pool}
    for s in rec.get("submodule", ()):
        if s.get("module") not in pool:
            raise ModuleError(f"{where}: sub-module {s.get('name', '?')} names an unknown "
                              f"module {s.get('module')!r}.")  # fmt: skip
        x, y = _point(s, where)
        members.append(
            SubModule(
                pool[s["module"]],
                s["name"],
                x,
                y,
                float(s.get("rotation_deg", 0)),
                bool(s.get("mirror", False)),
            )
        )
    interfaces = tuple(Interface(i["name"], i["kind"], _point(i, where),
                                 **{k: i[k] for k in _INTERFACE if k in i})
                       for i in rec.get("interface", ()))  # fmt: skip
    supplies = tuple(Supply(s["service"], s["rating"], s.get("path", ""), s.get("name", ""))
                     for s in rec.get("supplies", ()))  # fmt: skip
    size = rec.get("size_mm")
    return Module(slug, rec["name"], tuple(members), kind=rec.get("kind", "module"),
                  size_mm=(float(size[0]), float(size[1])) if size else None,
                  source=rec.get("source", ""), supplies=supplies, interfaces=interfaces,
                  prefab=bool(rec.get("prefab", False)))  # fmt: skip


def to_record(m: Module) -> dict[str, Any]:
    """A module as a table that ``from_record`` reads back: each rack on its own (a rack's
    devices are not kept), and sub-modules by slug, so their modules are written too. Members
    come back grouped by kind: racks, keepouts, spaces, then sub-modules."""
    rec: dict[str, Any] = {"slug": m.slug, "name": m.name, "kind": m.kind}
    if m.size_mm is not None:
        rec["size_mm"] = [float(m.size_mm[0]), float(m.size_mm[1])]
    if m.prefab:
        rec["prefab"] = True
    if m.source:
        rec["source"] = m.source
    if m.supplies:
        rec["supplies"] = [{k: v for k, v in (("service", s.service), ("rating", _v(s.rating)),
                                              ("path", s.path), ("name", s.name)) if v != ""}
                           for s in m.supplies]  # fmt: skip
    racks, keepouts, spaces, subs = [], [], [], []
    for x in m.members:
        if isinstance(x, ModuleRack):
            r: dict[str, Any] = {
                "name": x.name,
                "rack_type": x.rack.rack_type.slug,
                "at_mm": [float(x.x_mm), float(x.y_mm)],
                "facing": x.facing,
            }
            if x.group:
                r["group"] = x.group
            if x.tags:
                r["tags"] = list(x.tags)
            if x.profile is not None:
                p = {"slug": x.profile.slug}
                p |= {k: _v(getattr(x.profile, k)) for k in _PROFILE
                      if _v(getattr(x.profile, k)) is not None}  # fmt: skip
                r["profile"] = p
            racks.append(r)
        elif isinstance(x, Keepout):
            keepouts.append(
                {
                    "name": x.name,
                    "kind": x.kind,
                    "outline": [[float(a), float(b)] for a, b in x.outline],
                }
            )
        elif isinstance(x, Space):
            spaces.append(
                {
                    "name": x.name,
                    "kind": x.kind,
                    "outline": [[float(a), float(b)] for a, b in x.outline],
                }
            )
        elif isinstance(x, SubModule):
            s: dict[str, Any] = {
                "module": x.module.slug,
                "name": x.name,
                "at_mm": [float(x.x_mm), float(x.y_mm)],
            }
            if x.rotation_deg:
                s["rotation_deg"] = float(x.rotation_deg)
            if x.mirror:
                s["mirror"] = True
            subs.append(s)
        else:
            raise ModuleError(f"{m.slug}: {type(x).__name__} members are not written yet.")
    for key, items in (("rack", racks), ("keepout", keepouts), ("space", spaces),
                       ("submodule", subs)):  # fmt: skip
        if items:
            rec[key] = items
    if m.interfaces:
        rec["interface"] = []
        for i in m.interfaces:
            d: dict[str, Any] = {
                "name": i.name,
                "kind": i.kind,
                "at_mm": [float(i.at[0]), float(i.at[1])],
            }
            for k in _INTERFACE:
                v = getattr(i, k)
                default = next(f.default for f in fields(Interface) if f.name == k)
                if v != default:
                    d[k] = v
            rec["interface"].append(d)
    return rec


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(v)
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(x)}" for k, x in v.items()) + " }"
    if isinstance(v, list | tuple):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)  # a JSON string is a TOML basic string


def _tables(rec: dict, head: str) -> str:
    plain = [f"{k} = {_toml_value(v)}" for k, v in rec.items()
             if not (isinstance(v, list) and v and all(isinstance(x, dict) for x in v)
                     and k != "supplies")]  # fmt: skip
    out = f"[[{head}]]\n" + "\n".join(plain) + "\n"
    for k, v in rec.items():
        if k != "supplies" and isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            for x in v:
                out += f"\n[[{head}.{k}]]\n" + "\n".join(
                    f"{a} = {_toml_value(b)}" for a, b in x.items()) + "\n"  # fmt: skip
    return out


def _with_submodules(modules: Iterable[Module]) -> list[Module]:
    """The modules, each after the modules its sub-modules use, once each."""
    out: dict[str, Module] = {}

    def add(m: Module):
        for x in m.members:
            if isinstance(x, SubModule):
                add(x.module)
        out.setdefault(m.slug, m)

    for m in modules:
        add(m)
    return list(out.values())


def dumps(modules: Iterable[Module]) -> str:
    """Modules as TOML that ``loads`` reads back, each after the modules it uses."""
    return "\n".join(_tables(to_record(m), "module") for m in _with_submodules(modules))


def loads(text: str) -> dict[str, Module]:
    """Modules from TOML text, by slug, in the order written."""
    out: dict[str, Module] = {}
    for rec in toml(text, "The modules can't be read as TOML", ModuleError).get("module", ()):
        m = from_record(rec, out)
        out[m.slug] = m
    return out


def load(path: str | Path) -> dict[str, Module]:
    """Modules from a TOML file, by slug."""
    return loads(Path(path).read_text(encoding="utf-8"))


@cache
def _catalog() -> tuple[Module, ...]:
    out: dict[str, Module] = {}
    for rec in data.rows("modules", "module"):
        out[rec["slug"]] = from_record(rec, out)
    return tuple(out.values())


def catalog() -> dict[str, Module]:
    """The generic module types of ``data/modules.toml``, by slug."""
    return {m.slug: m for m in _catalog()}


def module(slug: str) -> Module:
    """A generic module type of ``data/modules.toml`` by its slug."""
    found = catalog()
    if slug not in found:
        raise ModuleError(f"No module {slug!r} in the catalog; one of {', '.join(found)}.")
    return found[slug]

"""An IFC model as a native IngeTrazo document (``.igz``).

`IngeTrazo <https://ingetrazo.com>`_ is a free 3D modeler for architecture and engineering. It
writes IFC but does not read it, so ``write_igz`` gives it its own file instead: format 1, plain
JSON, which every version since 0.2.4 opens. Compared with a mesh (``ifc.mesh``) it keeps:

* **components**: a part placed many times is one definition with many placements;
* **the tree**: a tray is in its shelf and a shelf in its rack, as in the model, down to the
  ports, handles and vents on a device (``ifc.model.Detail``), which stand out as thin plates;
* **IFC classes and names**: each part carries its class as a BIM tag, so IngeTrazo's own IFC
  export gives them back (a class it doesn't know becomes a proxy that names it);
* **identity**: ids come from the model's stable keys, so the same design gives the same ids in
  every file and in every IFC file exported from it;
* **layers and materials**: a layer for each system, and the model's colors;
* **saved scenes**: plan, front, rear, left, right and isometric;
* **properties**: kept as extension data under ``ictdesign``, for a plugin to read.

Shapes are in meters with z up. A cable is its center line. Spaces go on a hidden layer. It takes
any ``ifc.model.IfcModel``: a layout's, an outside plant's or a rack's. IngeTrazo has no
written specification of its files, so the layout was learned from the source of IngeTrazo 0.6. The
writer is separate and holds none of that code.

>>> from ictdesign.ifc.racks import rack_model
>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> doc = igz_document(rack_model(fitted_rack("mgx-1.2-example")))
>>> scene = doc["scene"]
>>> [(g["name"], g["ifc"]["class"], len(g["children"])) for g in scene["groups"]]
[('MGX 1.2 example rack, 490 kW', 'IfcFurniture', 48)]
>>> [layer["name"] for layer in scene["layers"]]
['Layer 0', 'Furniture', 'Electrical', 'Telecommunications', 'Technology cooling']
>>> [view["name"] for view in scene["saved_views"]]
['Plan', 'Front', 'Rear', 'Left side', 'Right side', 'Isometric']
"""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

from ..parts.assembly import part_key
from .guid import NAMESPACE
from .model import (
    Detail,
    Element,
    ElementType,
    Geometry,
    IfcModel,
    Point3,
    at_elevation,
    element_record,
    surface,
)
from .view import _normal, _world

__all__ = ["igz_document", "write_igz"]

_SOFT_COS = math.cos(math.radians(30))  # faces that turn less than this read as one curve
_VIEWS = (  # name, yaw and pitch in degrees: where the camera stands from the middle
    ("Plan", -90.0, 89.9), ("Front", -90.0, 0.0), ("Rear", 90.0, 0.0),
    ("Left side", 180.0, 0.0), ("Right side", 0.0, 0.0), ("Isometric", -45.0, 35.264),
)  # fmt: skip
_DETAILS = {  # the color of what is on a device
    "port": (0.10, 0.10, 0.11), "bay": (0.36, 0.38, 0.41), "inlet": (0.16, 0.16, 0.18),
    "vent": (0.27, 0.29, 0.31), "connector": (0.16, 0.16, 0.18), "handle": (0.80, 0.82, 0.84),
    "latch": (0.15, 0.45, 0.80), "light": (0.15, 0.75, 0.35), "button": (0.80, 0.82, 0.84),
    "label": (0.95, 0.95, 0.93), "busbar-clip": (0.78, 0.45, 0.23),
}  # fmt: skip


def _id(key: str) -> str:
    return uuid.uuid5(NAMESPACE, f"igz:{key}").hex


def _m(p) -> list[float]:
    return [round(v / 1000, 6) + 0.0 for v in p]


def _shape(geometry: tuple[Geometry, ...], paint: dict[str, Any]) -> dict[str, list]:
    """A shape's edges and faces. An edge between two faces of a curve is soft."""
    from .write import _mesh

    edges: dict[tuple, dict[str, Any]] = {}
    normals: dict[tuple, list] = {}
    faces = []
    for g in geometry:
        if g.kind == "disk":  # a cable: its center line
            for a, b in pairwise(_m(p) for p in g.path):
                if a != b:
                    edges.setdefault(tuple(sorted((tuple(a), tuple(b)))), {"a": a, "b": b})
            continue
        points, rings = _mesh(g)
        for outer, holes in rings:
            loop = [points[i] for i in outer]
            face: dict[str, Any] = {"vertices": [_m(p) for p in loop]}
            inner = [[_m(points[i]) for i in hole] for hole in holes]
            if inner:
                face["holes"] = inner
            faces.append(face | paint)
            n = _normal(loop)
            size = math.hypot(*n) or 1.0
            unit = tuple(v / size for v in n)
            for ring in (face["vertices"], *inner):
                for a, b in pairwise([*ring, ring[0]]):
                    k = tuple(sorted((tuple(a), tuple(b))))
                    edges.setdefault(k, {"a": a, "b": b})
                    normals.setdefault(k, []).append(unit)
    for k, sides in normals.items():
        if len(sides) == 2 and _SOFT_COS < sum(a * b for a, b in zip(*sides, strict=True)):
            edges[k]["soft"] = True
    return {"edges": list(edges.values()), "faces": faces}


def _placed(e: Element, parent: Element | None) -> list[float]:
    """An element's 4 by 4 matrix in its parent's frame, column by column, in meters."""
    (x, y, z), (ax, ay) = e.origin, e.x_axis
    if parent is not None:
        (px, py, pz), (pax, pay) = parent.origin, parent.x_axis
        dx, dy = x - px, y - py
        x, y, z = dx * pax + dy * pay, dy * pax - dx * pay, z - pz
        ax, ay = ax * pax + ay * pay, ay * pax - ax * pay
    x, y, z = _m((x, y, z))
    return [ax, ay, 0.0, 0.0, -ay + 0.0, ax, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, x, y, z, 1.0]


def _properties(psets) -> dict[str, dict[str, Any]]:
    return {name: {k: value[1] for k, value in props} for name, props in psets}


def _views(points: list) -> list[dict[str, Any]]:
    if not points:
        return []
    low = [min(p[i] for p in points) for i in range(3)]
    high = [max(p[i] for p in points) for i in range(3)]
    middle = _m([(a + b) / 2 for a, b in zip(low, high, strict=True)])
    away = round(max(math.dist(low, high) / 1000 * 1.5, 0.1), 3)
    return [{"name": name, "target": middle, "distance": away, "yaw": math.radians(yaw),
             "pitch": math.radians(pitch), "parallel": True}
            for name, yaw, pitch in _VIEWS]  # fmt: skip


def igz_document(model: IfcModel) -> dict[str, Any]:
    """A model as the data of an IngeTrazo document, ready for JSON.

    Parameters
    ----------
    model
        The model.

    Returns
    -------
    dict[str, Any]
        The document.
    """
    from .. import __version__

    types = {t.key: t for t in model.types}
    systems = {s.key: s.name for s in model.systems}
    # its rooms and elements together, so that they move alike
    everything = at_elevation(replace(model, elements=[*model.spaces, *model.elements]))
    by_key = {e.key: e for e in everything}
    children: dict[str, list[Element]] = {}
    for e in everything:
        children.setdefault(e.parent if e.parent in by_key else "", []).append(e)

    protos: list[dict[str, list]] = []
    shared: dict[tuple, int] = {}
    materials: dict[str, dict[str, Any]] = {}
    layers: dict[str, dict[str, Any]] = {"Layer 0": {"name": "Layer 0"}}
    corners: list = []

    def paint(e: Element, t: ElementType | None) -> dict[str, Any]:
        red, green, blue, clear = surface(element_record(e, types))
        base = e.style or (t.style if t else "") or "plain"
        entry: dict[str, Any] = {"color": [red, green, blue]}
        if clear:
            entry["opacity"] = round(1 - clear, 4)
        name, n = base, 1
        while name in materials and materials[name] != {"name": name} | entry:
            n += 1
            name = f"{base} {n}"
        materials[name] = {"name": name} | entry
        return entry | {"mat": name}

    def group(e: Element, parent: Element | None) -> dict[str, Any]:
        t = types.get(e.type_key)
        geometry = e.geometry or (t.geometry if t else ())
        look = paint(e, t)
        own = bool(e.geometry) or t is None
        key = (e.key if own else e.type_key, look["mat"])
        if key not in shared:
            shared[key] = len(protos)
            protos.append(_shape(geometry, look))
        proto = protos[shared[key]]
        for face in proto["faces"]:
            corners.extend(_world(e, [v * 1000 for v in p]) for p in face["vertices"])
        space = e.ifc_class == "IfcSpace"
        layer = ("Spaces" if space else systems.get(e.systems[0], "") if e.systems else "") or (
            (parent or e).ifc_class.removeprefix("Ifc"))  # fmt: skip
        layers.setdefault(layer, {"name": layer} | ({"visible": False} if space else {}))
        out: dict[str, Any] = {
            "proto": shared[key], "xform": _placed(e, parent), "component": not own,
            "name": e.name or e.key, "layer": layer,
            "ifc": {"class": e.ifc_class, "name": e.name or e.key}, "uid": _id(e.key),
            "ext": {"ictdesign": {"key": e.key, "type": e.type_key,
                                  "predefined": e.predefined, "object_type": e.object_type,
                                  "properties": _properties(e.psets)}},
        }  # fmt: skip
        if t is not None:
            out["definition"] = t.name
        kids = {k.key: group(k, e) for k in children.get(e.key, [])}
        inside = [] if t is None else [
            detail(d, t.key, e, layer, (0.0, 0.0, 0.0), kids) for d in t.details]  # fmt: skip
        if kids or inside:
            held = [*kids.values()] if inside else nested(kids, children.get(e.key, []))
            out["children"] = [*held, *inside]
        return out

    def detail(d: Detail, type_key: str, e: Element, layer: str, base: Point3,
               kids: dict[str, dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
        """Something on an element, with the element's part that is in it, taken from ``kids``. It
        has no BIM tag, so that IngeTrazo's IFC export draws it as the element's own shape."""
        key = d.key_on(type_key, e.key)
        look: dict[str, Any] = {}
        if not d.is_open:
            name = f"front {d.kind}"
            look = {"color": list(_DETAILS[d.kind])}
            materials[name] = {"name": name} | look
            look["mat"] = name
        shape = (name if look else "", d.size if look else ())
        if shape not in shared:
            shared[shape] = len(protos)
            box = (Geometry("box", (0.0, 0.0, 0.0, *d.size)),) if look else ()
            protos.append(_shape(box, look))
        x, y, z = _m([a - b for a, b in zip(d.at, base, strict=True)])
        out: dict[str, Any] = {
            "proto": shared[shape], "component": bool(look), "name": d.name, "layer": layer,
            "xform": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, x, y, z, 1.0],
            "uid": _id(key),
            "ext": {"ictdesign": {"key": key, "kind": d.kind}},
        }  # fmt: skip
        if look:
            wide, _, high = d.size
            out["definition"] = f"{d.kind.capitalize()}, {wide:g} x {high:g} mm"
        inside = [detail(p, type_key, e, layer, d.at, kids) for p in d.parts]
        if held := kids.pop(part_key(key, "module", 1), None):
            moved = _m(d.at)
            held["xform"][12:15] = [
                round(a - b, 6) + 0.0 for a, b in zip(held["xform"][12:15], moved, strict=True)
            ]
            inside.insert(0, held)
        if inside:
            out["children"] = inside
        return out

    members = {g.key: g.members for g in model.groups}

    def leaves(key: str) -> set[str]:
        """The elements in a collection, and in the ones it holds, less those part of another."""
        found: set[str] = set()
        for k in members[key]:
            found |= leaves(k) if k in members else {k}
        return {k for k in found if k in by_key and by_key[k].parent not in found}

    def nested(made: dict[str, dict[str, Any]], those: list[Element]) -> list[dict[str, Any]]:
        """Elements put in a plain group for each of the model's collections (a row, a pathway, a
        module copy) and each room, the smaller within the larger one that holds all of it. The
        groups have no BIM tag, so IngeTrazo's IFC export keeps to the elements."""
        rooms: dict[str, set[str]] = {}
        for e in those:
            if e.space in by_key:
                rooms.setdefault(e.space, set()).add(e.key)
        sets = [(g.key, g.name, g.object_type.lower() or "group", leaves(g.key))
                for g in model.groups if g.ifc_class == "IfcGroup"]  # fmt: skip
        sets += [(part_key(k, "contents", 1), by_key[k].name, "contents", v)
                 for k, v in rooms.items()]  # fmt: skip
        sets = sorted((s for s in sets if s[3] and s[3] <= made.keys()), key=lambda s: len(s[3]))
        out: list[dict[str, Any]] = []
        inside: dict[str, list[dict[str, Any]]] = {s[0]: [] for s in sets}
        for k, one in made.items():
            home = next((s[0] for s in sets if k in s[3]), "")
            (inside[home] if home else out).append(one)
        for n, (key, name, kind, those_in) in enumerate(sets):
            if not inside[key]:
                continue
            if ("", ()) not in shared:
                shared[("", ())] = len(protos)
                protos.append(_shape((), {}))
            whole = {
                "proto": shared[("", ())], "component": False, "name": name, "layer": "Layer 0",
                "xform": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0,
                          0.0, 0.0, 0.0, 1.0],
                "uid": _id(key), "ext": {"ictdesign": {"key": key, "kind": kind}},
                "children": inside[key],
            }  # fmt: skip
            home = next((s[0] for s in sets[n + 1 :] if those_in <= s[3]), "")
            (inside[home] if home else out).append(whole)
        return out

    top = children.get("", [])
    groups = nested({e.key: group(e, None) for e in top}, top)
    # two designs for one story are two documents, so that one never takes the other's place
    name = "/".join(filter(None, (model.project, model.story_key)))
    return {
        "igz_format": 1,
        "app_version": f"ictdesign {__version__}",
        "scene": {
            "edges": [], "faces": [], "ifc_namespace": _id(name),
            "groups": groups, "protos": protos, "layers": list(layers.values()),
            "materials": list(materials.values()), "saved_views": _views(corners),
            "plugin_data": {"ictdesign": {
                "generator": "ictdesign.dev", "project": model.project,
                "types": {t.key: {"name": t.name, "class": t.ifc_class,
                                  "predefined": t.predefined,
                                  "properties": _properties(t.psets)} for t in model.types},
            }},
        },
    }  # fmt: skip


def write_igz(model: IfcModel, path: str | Path) -> None:
    """Write a model to ``path`` (an ``.igz`` file), which IngeTrazo opens as its own.

    Parameters
    ----------
    model
        The model.
    path
        The ``.igz`` file to write.
    """
    text = json.dumps(igz_document(model), indent=1, allow_nan=False, ensure_ascii=False)
    Path(path).write_text(text + "\n", encoding="utf-8")

"""The catalog as an `IngeTrazo <https://ingetrazo.com>`_ component library: one ``.igz`` file for
each component, in a folder for each kind (#1060).

IngeTrazo's *My Library* reads a folder tree: the folders are the categories and each file is one
component. ``write_igz_library`` writes the catalog that way, each part with what its front shows
(ports, handles, vents and lights) as thin plates from its ``spaces.device_faces`` record.

``library_components`` also has **dynamic components**, which IngeTrazo 0.6.6 and later lay out
again when an option changes: a ladder tray, a cabinet with doors, a server whose modules are
chosen, a rack whose trays slide out and a row of racks. They are ``Attribute`` records, given to a
part with ``make_dynamic``: a value, a formula that sets it, and how a person may change it.

* A formula names the attributes of a part and of its parent: ``Parent!LenX-38``. ``X``, ``Y`` and
  ``Z`` place a part, ``LenX``, ``LenY`` and ``LenZ`` size it, ``RotZ`` turns it, ``Hidden`` hides
  it and ``Copies`` repeats it, each copy with its number in ``Copy``.
* A click runs an action: ``ANIMATE("RotZ",0,-115)`` opens a door.
* Lengths are in millimeters here and in formulas. The file keeps them in inches, as IngeTrazo does.

IngeTrazo has no written specification of its files, so their layout and attribute names were
learned from the source of IngeTrazo 0.6.6. The writer is separate and holds none of that code. The
sheet, rail and rung sizes of the dynamic tray and cabinet are assumptions, not a product's.

>>> doc = ladder_tray()
>>> tray = doc["scene"]["groups"][0]
>>> tray["name"], len([g for g in tray["children"] if g["name"] == "Rung"])
('Ladder cable tray', 14)
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import KW_ONLY, dataclass
from itertools import combinations, product
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from ..spaces.device_faces import face_layout
from ..spaces.fitted_racks import FittedRack, fitted_rack, fitted_racks
from ..spaces.module_bays import chassis_type, chassis_types, module_standards
from ..spaces.rack_equipment import Equipment, equipment_items
from ..spaces.rack_products import rack_frames, rack_product
from ..spaces.racks import RACK_UNIT_MM
from ..units import MM_PER_IN
from .igz import _id, igz_document
from .racks import equipment_model, rack_model

__all__ = [
    "Attribute", "cabinet", "ladder_tray", "library_components", "make_dynamic", "rack_row",
    "service_rack", "server", "with_fronts", "write_igz_library",
]  # fmt: skip

Doc = dict[str, Any]
Group = dict[str, Any]
Measure = float | tuple[float, str]  # a value, or a value and the formula that sets it

_KEY = "skp_dc_import"  # where a document keeps a dynamic component's attributes
_LENGTHS = ("x", "y", "z", "lenx", "leny", "lenz")
_KINDS = {
    "psu": "Power", "bbu": "Power", "monitor": "Power", "power-shelf": "Power",
    "battery-shelf": "Power", "power-rack": "Power", "compute": "Servers and trays",
    "switch": "Network", "cartridge": "Network", "manifold": "Cooling", "rear-door": "Cooling",
    "cdu": "Cooling",
}  # fmt: skip
_FRONT = {  # what a front shows: its color, and how far it stands out in mm, so that it is seen
    "port": ((0.10, 0.10, 0.11), 0.4), "bay": ((0.36, 0.38, 0.41), 0.2),
    "inlet": ((0.16, 0.16, 0.18), 0.4), "vent": ((0.27, 0.29, 0.31), 0.3),
    "connector": ((0.16, 0.16, 0.18), 0.4), "handle": ((0.80, 0.82, 0.84), 12.0),
    "latch": ((0.15, 0.45, 0.80), 1.5), "light": ((0.15, 0.75, 0.35), 0.8),
    "button": ((0.80, 0.82, 0.84), 1.0), "label": ((0.95, 0.95, 0.93), 0.3),
}  # fmt: skip
_HERE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]


@dataclass(frozen=True, slots=True)
class Attribute:
    """One attribute of a dynamic component. ``value`` is what it is now, in mm for a length, and
    ``formula`` what sets it. ``access`` is how a person meets it under *Component options*: a
    ``"TEXTBOX"`` to type in, a ``"LIST"`` of ``choices`` (a label and a value each), a ``"VIEW"``
    to read, or nothing when empty. ``unit`` is ``"MILLIMETERS"``, ``"INTEGER"``, ``"FLOAT"`` or
    ``"DEGREES"``."""

    name: str
    value: float
    formula: str = ""
    _: KW_ONLY
    label: str = ""
    access: str = ""
    unit: str = ""
    choices: tuple[tuple[str, float], ...] = ()

    @property
    def is_length(self) -> bool:
        """Whether the file keeps it in inches."""
        return self.unit == "MILLIMETERS" or self.name in _LENGTHS

    def _entries(self) -> dict[str, Any]:
        """Its keys in a document."""

        def kept(v: float) -> float:
            return v / MM_PER_IN if self.is_length else v

        out: dict[str, Any] = {self.name: kept(self.value)}
        if self.name.startswith("len"):
            out[f"_{self.name}_nominal"] = kept(self.value)
        if self.formula:
            out[f"_{self.name}_formula"] = self.formula
        if self.label:
            out[f"_{self.name}_label"] = out[f"_{self.name}_formlabel"] = self.label
        if self.access:
            out[f"_{self.name}_access"] = self.access
        if self.unit:
            out[f"_{self.name}_units"] = self.unit
        if self.choices:
            pairs = [(shown, kept(v)) for shown, v in self.choices]
            out[f"_{self.name}_options"] = f"&{urlencode(pairs, quote_via=quote)}&"
        return out


def make_dynamic(group: Group, name: str, attributes: Iterable[Attribute] = (), *,
                 summary: str = "", click: str = "") -> Group:  # fmt: skip
    """Make a group of a document (``ifc.igz.igz_document``) a dynamic component, or a part of one.

    Parameters
    ----------
    group
        The group, which is changed.
    name
        The name that formulas know it by.
    attributes
        Its attributes.
    summary
        What it does, shown over its options.
    click
        The action a click on it runs, such as ``ANIMATE("Y",0,-110)``.

    Returns
    -------
    Group
        The same group.
    """
    kept: dict[str, Any] = {"_name": name, "_lengthunits": "MILLIMETERS"}
    for a in attributes:
        kept |= a._entries()
    if summary:
        kept["summary"] = summary
    if click:
        kept["onclick"] = click
    group.setdefault("ext", {})[_KEY] = {"definition": name, "instance_attributes": kept}
    return group


def _attributes(group: Group) -> dict[str, Any]:
    return group["ext"][_KEY]["instance_attributes"]


# --- shapes -------------------------------------------------------------------------------------


def _box(at: tuple[float, float, float], size: tuple[float, float, float],
         look: dict[str, Any]) -> dict[str, list]:  # fmt: skip
    """A box's edges and faces, in meters from millimeters. A corner is named by the end of each
    axis it is at, 0 or 1; an edge joins two corners that differ on one axis."""

    def point(corner: tuple[int, ...]) -> list[float]:
        return [round((o + end * s) / 1000, 6) + 0.0
                for o, end, s in zip(at, corner, size, strict=True)]  # fmt: skip

    corners = list(product((0, 1), repeat=3))
    edges = [{"a": point(p), "b": point(q)} for p, q in combinations(corners, 2)
             if sum(m != n for m, n in zip(p, q, strict=True)) == 1]  # fmt: skip
    faces = []
    for axis, end in product(range(3), (0, 1)):
        ring = []
        for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):  # counterclockwise, seen from outside
            corner = [end] * 3
            corner[(axis + 1) % 3], corner[(axis + 2) % 3] = (u, v) if end else (v, u)
            ring.append(point(tuple(corner)))
        faces.append({"vertices": ring} | look)
    return {"edges": edges, "faces": faces}


def _material(doc: Doc, name: str, color: tuple[float, float, float],
              opacity: float | None = None) -> dict[str, Any]:  # fmt: skip
    """The paint of a material, added to the document the first time."""
    look = {"color": list(color)} | ({"opacity": opacity} if opacity is not None else {})
    known = doc["scene"]["materials"]
    if all(m["name"] != name for m in known):
        known.append({"name": name} | look)
    return look | {"mat": name}


def _walk(groups: list[Group]) -> Iterator[Group]:
    for g in groups:
        yield g
        yield from _walk(g.get("children", []))


def _parts() -> dict[str, Equipment]:
    """Every part of the catalog, by the key of its type in a model."""
    modules = [m.part(upright=u) for m in module_standards().values() for u in (False, True)]
    parts = [*equipment_items().values(), *(c.equipment() for c in chassis_types().values()),
             *modules]  # fmt: skip
    return {f"type:rack-equipment:{e.slug}": e for e in parts}


def with_fronts(doc: Doc) -> Doc:
    """A document with what each catalog part shows on its front: ports, handles, vents and lights
    as thin plates. A bay is left open where it has a depth or a module.

    Parameters
    ----------
    doc
        A document of a rack or a part (``ifc.igz.igz_document``), which is changed.

    Returns
    -------
    Doc
        The same document.

    Examples
    --------
    >>> from ictdesign.ifc.igz import igz_document
    >>> from ictdesign.ifc.racks import equipment_model
    >>> from ictdesign.spaces.rack_equipment import equipment
    >>> doc = igz_document(equipment_model(equipment("management-switch-1ru")))
    >>> before = len(doc["scene"]["protos"][0]["faces"])
    >>> len(with_fronts(doc)["scene"]["protos"][0]["faces"]) - before  # 6 for each port
    318
    """
    parts, done = _parts(), set()
    for g in _walk(doc["scene"]["groups"]):
        part = parts.get(g.get("ext", {}).get("ictdesign", {}).get("type", ""))
        if part is None or g["proto"] in done:
            continue
        done.add(g["proto"])
        shape = doc["scene"]["protos"][g["proto"]]
        for p in face_layout(part).places().values():
            if p.kind == "bay" and (p.depth_mm or g.get("children")):
                continue
            color, out_mm = _FRONT[p.kind]
            left, low, _, _ = p.box_mm
            plate = _box((left, -out_mm, low), (p.width_mm, out_mm, p.height_mm),
                         _material(doc, f"front {p.kind}", color))  # fmt: skip
            shape["faces"] += plate["faces"]
            shape["edges"] += plate["edges"]
    return doc


# --- dynamic components -------------------------------------------------------------------------


def _document(name: str, ifc_class: str) -> tuple[Doc, Group]:
    """An empty component's document, and its group."""
    top: Group = {"proto": 0, "component": True, "name": name, "definition": name,
                  "xform": [*_HERE, 0, 0, 0, 1], "uid": _id(f"library:{name}"),
                  "ifc": {"class": ifc_class, "name": name}, "children": []}  # fmt: skip
    from .. import __version__

    return {"igz_format": 1, "app_version": f"ictdesign {__version__}", "scene": {
        "edges": [], "faces": [], "ifc_namespace": _id(name), "groups": [top],
        "protos": [{"edges": [], "faces": []}], "layers": [{"name": "Layer 0"}], "materials": [],
        "plugin_data": {"ictdesign": {"generator": "ictdesign.dev"}}}}, top  # fmt: skip


def _piece(doc: Doc, name: str, at: tuple[Measure, Measure, Measure],
           size: tuple[Measure, Measure, Measure], look: dict[str, Any], *, hidden: str = "",
           copies: tuple[int, str] | None = None, click: str = "") -> None:  # fmt: skip
    """Add a box to a dynamic component. Every place and size gets a formula, a number its own, so
    that it stays as it is when the component is stretched."""
    top = doc["scene"]["groups"][0]
    every = [m if isinstance(m, tuple) else (m, f"{m:g}") for m in (*at, *size)]
    v = [value for value, _ in every]
    attrs = [Attribute(n, x, formula) for n, (x, formula) in zip(_LENGTHS, every, strict=True)]
    if hidden:
        attrs.append(Attribute("hidden", 0, hidden))
    if "RotZ" in click:
        attrs.append(Attribute("rotz", 0, unit="DEGREES"))
    if copies:
        attrs.append(Attribute("copies", *copies))
    doc["scene"]["protos"].append(_box((0, 0, 0), (v[3], v[4], v[5]), look))
    g: Group = {"proto": len(doc["scene"]["protos"]) - 1, "component": True, "name": name,
                "definition": name, "uid": _id(f"library:{top['name']}/{name}"),
                "xform": [*_HERE, *(round(x / 1000, 6) for x in v[:3]), 1]}  # fmt: skip
    top["children"].append(make_dynamic(g, name, attrs, click=click))


def _repeat(group: Group, n: int, step_mm: float) -> list[Group]:
    """``group`` and its copies 1 to ``n``, each ``step_mm`` to the right of the one before, as a
    dynamic component keeps them."""
    out = []
    for k in range(n + 1):
        g = copy.deepcopy(group)
        g["xform"][12] = round(g["xform"][12] + k * step_mm / 1000, 6)
        _attributes(g)["x"] += k * step_mm / MM_PER_IN
        if k:
            _attributes(g)["copy"] = float(k)
            for x in _walk([g]):
                x["uid"] = _id(f"{x['uid']}:copy:{k}")
        out.append(g)
    return out


def _choices(values: Iterable[float], unit: str, each: float = 1.0, more: float = 0.0):
    return tuple((f"{v:g} {unit}", v * each + more) for v in values)


def ladder_tray() -> Doc:
    """A straight ladder cable tray, 10 ft long and 12 in wide inside to begin with. Its options are
    the length, the inside width, the height of the rails and the spacing of the rungs, which are
    laid out again for each.

    Returns
    -------
    Doc
        The document.
    """
    doc, top = _document("Ladder cable tray", "IfcCableCarrierSegment")
    steel = _material(doc, "galvanized steel", (0.72, 0.75, 0.78))
    rail, bar, end = 19.0, 25.4, 12.7  # a rail's width, a rung's, and the first rung's from the end
    long, wide, high, space = 3048.0, 304.8 + 2 * rail, 101.6, 228.6
    rungs = int((long - 2 * end - bar) / space) + 1
    make_dynamic(top, "Tray", (
        Attribute("lenx", long, label="Length", access="TEXTBOX", unit="MILLIMETERS"),
        Attribute("leny", wide, label="Inside width", access="LIST", unit="MILLIMETERS",
                  choices=_choices((6, 9, 12, 18, 24, 30, 36), "in", MM_PER_IN, 2 * rail)),
        Attribute("lenz", high, label="Rail height", access="LIST", unit="MILLIMETERS",
                  choices=_choices((4, 5, 6, 7), "in", MM_PER_IN)),
        Attribute("a_spacing", space, label="Rung spacing", access="LIST", unit="MILLIMETERS",
                  choices=_choices((6, 9, 12), "in", MM_PER_IN)),
        Attribute("b_rungs", rungs, f"INT((LenX-{2 * end + bar:g})/a_spacing)+1", label="Rungs",
                  access="VIEW", unit="INTEGER"),
    ), summary="A straight ladder tray. Its rungs are laid out again when its length, width, rail "
               "height or rung spacing changes.")  # fmt: skip
    size = ((long, "Parent!LenX"), rail, (high, "Parent!LenZ"))
    _piece(doc, "Rail left", (0, 0, 0), size, steel)
    _piece(doc, "Rail right", (0, (wide - rail, f"Parent!LenY-{rail:g}"), 0), size, steel)
    _piece(doc, "Rung", ((end, f"{end:g}+Copy*Parent!a_spacing"), rail, 15),
           (bar, (wide - 2 * rail, f"Parent!LenY-{2 * rail:g}"), 20), steel,
           copies=(rungs - 1, "Parent!b_rungs-1"))  # fmt: skip
    top["children"] += _repeat(top["children"].pop(), rungs - 1, space)
    return doc


def cabinet() -> Doc:
    """A server cabinet, 42U, 600 mm wide and 1070 mm deep to begin with. Its options are its rack
    units, width, depth, doors and side panels, and a click opens a door.

    Returns
    -------
    Doc
        The document.
    """
    doc, top = _document("Server cabinet with doors", "IfcFurniture")
    frame = _material(doc, "cabinet", (0.16, 0.17, 0.19))
    steel = _material(doc, "mounting rail", (0.62, 0.65, 0.68))
    mesh = _material(doc, "perforated door", (0.28, 0.30, 0.33), 0.45)
    panel = _material(doc, "side panel", (0.20, 0.21, 0.24))
    units, post, thick, rest = 42, 50.0, 25.0, 3 * RACK_UNIT_MM  # rest: all but the rack units
    low = rest / 2
    wide, deep, high = 600.0, 1070.0, units * RACK_UNIT_MM + rest
    make_dynamic(top, "Cabinet", (
        Attribute("lenx", wide, label="Width", access="LIST", unit="MILLIMETERS",
                  choices=_choices((600, 750, 800), "mm")),
        Attribute("leny", deep, label="Depth", access="LIST", unit="MILLIMETERS",
                  choices=_choices((1070, 1200), "mm")),
        Attribute("lenz", high, f"a_units*{RACK_UNIT_MM:g}+{rest:g}", label="Height",
                  access="VIEW", unit="MILLIMETERS"),
        Attribute("a_units", units, label="Rack units", access="LIST", unit="INTEGER",
                  choices=_choices((42, 45, 48, 52), "U")),
        Attribute("b_doors", 1, label="Doors", access="LIST", unit="INTEGER",
                  choices=(("Front and rear", 1), ("None", 0))),
        Attribute("c_sides", 1, label="Side panels", access="LIST", unit="INTEGER",
                  choices=(("Both", 1), ("None", 0))),
    ), summary="A generic cabinet. Click a door to open or close it.")  # fmt: skip
    w, h = (wide, "Parent!LenX"), (high, "Parent!LenZ")
    inside = (deep - 2 * thick, f"Parent!LenY-{2 * thick:g}")
    # the 19 in rails stand in the middle: 482.6 mm over their outer edges, 15.9 mm wide each
    rails = {"left": (wide / 2 - 241.3, "Parent!LenX/2-241.3"),
             "right": (wide / 2 + 225.4, "Parent!LenX/2+225.4")}  # fmt: skip
    for side, rail_x in rails.items():
        right = side == "right"
        x: Measure = (wide - post, f"Parent!LenX-{post:g}") if right else 0.0
        far: Measure = (deep - thick - post, f"Parent!LenY-{thick + post:g}")
        for end, y in (("front", thick), ("rear", far)):
            _piece(doc, f"Post {side} {end}", (x, y, 0), (post, post, h), frame)
        behind: Measure = (deep - 180, "Parent!LenY-180")
        for end, y in (("front", 130.0), ("rear", behind)):
            _piece(doc, f"Rail {side} {end}", (rail_x, y, low),
                   (15.9, 30, (units * RACK_UNIT_MM, f"Parent!a_units*{RACK_UNIT_MM:g}")),
                   steel)  # fmt: skip
        _piece(doc, f"Side {side}", ((wide - 2, "Parent!LenX-2") if right else 0.0,
                                     thick + post, post),
               (2, (deep - 2 * (thick + post), f"Parent!LenY-{2 * (thick + post):g}"),
                (high - 2 * post, f"Parent!LenZ-{2 * post:g}")), panel,
               hidden="IF(Parent!c_sides=0,1,0)")  # fmt: skip
    _piece(doc, "Base", (0, thick, 0), (w, inside, post), frame)
    _piece(doc, "Top", (0, thick, (high - post, f"Parent!LenZ-{post:g}")), (w, inside, post), frame)
    gone = "IF(Parent!b_doors=0,1,0)"
    _piece(doc, "Front door", (0, 0, 0), (w, thick, h), mesh, hidden=gone,
           click='ANIMATE("RotZ",0,-115)')  # fmt: skip
    _piece(doc, "Rear door", (0, (deep - thick, f"Parent!LenY-{thick:g}"), 0), (w, thick, h), mesh,
           hidden=gone, click='ANIMATE("RotZ",0,115)')  # fmt: skip
    return doc


def _slides(group: Group, out_mm: float, which: Callable[[Group], bool] = lambda _: True) -> None:
    """A click on one of a group's parts slides it out to the front, and the next one back."""
    for g in filter(which, group["children"]):
        y_mm = round(g["xform"][13] * 1000, 3)
        make_dynamic(g, g["name"], (Attribute("y", y_mm),),
                     click=f'ANIMATE("Y",{y_mm:g},{y_mm - out_mm:g})')  # fmt: skip


def server(slug: str = "bay-server-2ru") -> Doc:
    """A server in standard bays (``spaces.module_bays``) with a choice of how many modules are
    fitted, from the first bay on. A click slides a module out. Power supplies always stay.

    Parameters
    ----------
    slug
        The chassis, by slug.

    Returns
    -------
    Doc
        The document.
    """
    part = chassis_type(slug).equipment()
    doc = with_fronts(igz_document(equipment_model(part)))
    top = doc["scene"]["groups"][0]
    top["component"] = True
    top["name"] = top["definition"] = f"{part.name}, modules to choose"
    _slides(top, 110)
    known = _parts()
    chosen = [g for g in top["children"] if known[g["ext"]["ictdesign"]["type"]].kind != "psu"]
    for k, g in enumerate(chosen, 1):
        _attributes(g).update(Attribute("hidden", 0, f"IF(Parent!a_modules<{k},1,0)")._entries())
    n = len(chosen)
    fitted = Attribute("a_modules", n, label="Modules fitted", access="LIST", unit="INTEGER",
                       choices=tuple((str(k), k) for k in range(n + 1)))  # fmt: skip
    make_dynamic(top, "Server", (fitted,),
                 summary="Choose how many modules are fitted. "
                         "Click one to slide it out.")  # fmt: skip
    return doc


def service_rack(slug: str = "mgx-1.2-example") -> Doc:
    """A complete rack whose trays, switches and shelves slide out for service on a click.

    Parameters
    ----------
    slug
        The rack, by slug (``spaces.fitted_racks``).

    Returns
    -------
    Doc
        The document.
    """
    doc = with_fronts(igz_document(rack_model(fitted_rack(slug))))
    top, known = doc["scene"]["groups"][0], _parts()
    top["component"] = True
    top["name"] = top["definition"] = f"{top['name']}, trays slide out"

    def moves(g: Group) -> bool:
        part = known.get(g["ext"]["ictdesign"]["type"])
        return part is not None and part.kind in ("compute", "switch", "power-shelf",
                                                  "battery-shelf")  # fmt: skip

    _slides(top, 700, moves)
    return make_dynamic(top, "Rack", summary="Click a tray or a shelf to slide it out.") and doc


def rack_row(slug: str = "mgx-1.2-example", racks: int = 4) -> Doc:
    """A row of one complete rack, with the number of racks and the gap between them as options, and
    its length and IT load worked out from them.

    Parameters
    ----------
    slug
        The rack, by slug (``spaces.fitted_racks``).
    racks
        How many there are to begin with.

    Returns
    -------
    Doc
        The document.

    Examples
    --------
    >>> row = rack_row(racks=2)["scene"]["groups"][0]
    >>> row["name"], len(row["children"])
    ('Row of MGX 1.2 example rack, 490 kW', 2)
    """
    rack = fitted_rack(slug)
    doc = with_fronts(igz_document(rack_model(rack)))
    one = doc["scene"]["groups"][0]
    one["component"] = True
    wide, load_kw = rack.frame_sizes_mm()[0], round(rack.load_w() / 1000, 1)
    blank, row = _document(f"Row of {one['name']}", "IfcFurniture")
    row["proto"] = len(doc["scene"]["protos"])
    doc["scene"]["protos"] += blank["scene"]["protos"]
    make_dynamic(row, "Row", (
        Attribute("a_racks", racks, label="Racks", access="TEXTBOX", unit="INTEGER"),
        Attribute("b_gap", 0, label="Gap between racks", access="TEXTBOX", unit="MILLIMETERS"),
        Attribute("c_length", racks * wide, f"a_racks*{wide:g}+(a_racks-1)*b_gap",
                  label="Row length", access="VIEW", unit="MILLIMETERS"),
        Attribute("d_load", racks * load_kw, f"a_racks*{load_kw:g}", label="IT load (kW)",
                  access="VIEW", unit="FLOAT"),
    ), summary="Type the number of racks: the row, its length and its load follow.")  # fmt: skip
    make_dynamic(one, "Rack", (Attribute("x", 0, f"Copy*({wide:g}+Parent!b_gap)"),
                               Attribute("copies", racks - 1, "Parent!a_racks-1")))  # fmt: skip
    row["children"] = _repeat(one, racks - 1, wide)
    doc["scene"]["groups"] = [row]
    return doc


# --- the library --------------------------------------------------------------------------------


def _has_size(e: Equipment) -> bool:
    return not {"width_mm", "height_mm", "depth_mm"} & {*e.missing()}


def library_components() -> Iterator[tuple[str, Doc]]:
    """Every component of the library: its folder, and its document. The parts with no published
    size are left out, and so are couplings, which have no shape of their own yet.

    Yields
    ------
    tuple[str, Doc]
        The folder, with ``/`` between levels, and the document.
    """

    def part(e: Equipment) -> Doc:
        return with_fronts(igz_document(equipment_model(e)))

    for f in rack_frames():
        yield "Rack frames", igz_document(rack_model(FittedRack(rack_product(f), ())))
    for e in equipment_items().values():
        if e.kind in _KINDS and _has_size(e):
            yield f"Rack equipment/{_KINDS[e.kind]}", part(e)
    for m in module_standards().values():
        if _has_size(m.part()):
            yield "Modules", part(m.part())
    for c in chassis_types().values():
        yield "Chassis", part(c.equipment())
    for r in fitted_racks().values():
        yield "Complete racks", with_fronts(igz_document(rack_model(r)))
    for doc in (ladder_tray(), cabinet(), server(), service_rack(), rack_row()):
        yield "Dynamic", doc


def write_igz_library(folder: str | Path) -> tuple[Path, ...]:
    """Write the catalog as an IngeTrazo component library: a file for each component, in a folder
    for each kind. Add the folder to *My Library* in IngeTrazo's Components tray. Running it again
    writes the same files over; what else is in the folder stays.

    Parameters
    ----------
    folder
        The folder to write in, made when it isn't there.

    Returns
    -------
    tuple[Path, ...]
        The files.
    """
    out = []
    for where, doc in library_components():
        top = doc["scene"]["groups"][0]
        top["component"] = True
        name = re.sub(r'[<>:"/\\|?*]', "-", top["name"])
        path = Path(folder, where, f"{name}.igz")
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(doc, allow_nan=False, ensure_ascii=False)
        path.write_text(text + "\n", encoding="utf-8")
        out.append(path)
    return tuple(out)

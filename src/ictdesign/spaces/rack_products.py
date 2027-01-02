"""Racks as products: a frame, the parts it comes with and the accessories added to it, so a
rack can be specified, checked, counted and drawn before any equipment goes in (#519, phase 5).

``data/assemblies_racks.toml`` has the classic two-post telecom rack (``two-post-45u``), two
equipment cabinets with their doors, panels and bases (``cabinet-42u``, 600 mm wide, and
``cabinet-45u``, 800 mm) and three frames of the Open Compute Project: Open Rack V3 (``orv3``),
the MGX rack built on it (``mgx``) and Open Rack Wide (``orw``). ``rack_product`` picks a frame
and its options, by the kind of part:

>>> two = rack_product("two-post-45u", {"vertical-manager": 2, "runway-kit": 1,
...                                     "bonding-jumper": 1, "anchor-kit": 1})
>>> for quantity, unit, slug, name, level in two.bom():
...     print(quantity, slug, level)
2 generic:rack-upright-3in element
2 generic:rack-top-angle element
2 generic:rack-base-angle element
2 generic:rack-vertical-manager accessory
1 generic:rack-runway-kit accessory
1 generic:rack-bonding-jumper accessory
1 generic:rack-floor-anchor-kit accessory
12 generic:rack-assembly-bolt hardware
24 generic:rack-screw-12-24 hardware

A product has ``parts()``, so ``parts.assembly`` explodes it, counts it and places it like any
other assembly.

An Open Rack counts in 48 mm OpenU (OU) and takes 44.45 mm rack units (RU) too. A shelf 46.2 mm
high fits one OU but not one RU:

>>> orv3 = rack_frame("orv3")
>>> [(p.unit, p.unit_mm, p.count) for p in orv3.pitches]
[('OU', 48.0, 44), ('RU', 44.45, 47)]
>>> orv3.pitch("OU").units_for(46.2), orv3.pitch("RU").units_for(46.2)
(1, 2)

``check`` holds a product against its frame: the load, accessories included, the cross brace a
heavy Open Rack needs, and the units left for equipment:

>>> for p in check(rack_product("orv3", {"busbar": 1}), gear_kg=1000, units=30,
...                weights_kg={"busbar": 20}):
...     print(p)
error (brace): Open Rack V3 frame, 44 OU carries 1020 kg: over 800 kg it needs a cross brace, at \
OU 18 to 27.

``spaces.rack_mounting`` counts what fastens the devices of a rack to it. ``product_elevation``
draws the front of the rack with its units, ``product_side`` its right side
and ``product_views`` both.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from math import ceil

from .._frozen import read_only
from ..data import rows
from ..draw import INK, MUTED, Dim, Drawing, Rect, Style, Text, standard_layers
from ..draw import Line as Stroke
from ..parts.assembly import AssemblyType, Level, Line, Occurrence, PartType
from ..parts.assembly import bom as _bom
from ..problems import Problem
from .racks import FormFactor, RackError, RackType, RailWidthIn, rack_types

__all__ = ["Pitch", "RackFrame", "RackPart", "RackProduct", "rack_frames", "rack_frame",
           "rack_parts", "rack_product", "check", "product_elevation", "product_side",
           "product_views"]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Pitch:
    """The units a frame numbers its positions in: ``unit`` (``RU`` or ``OU``), its height,
    how many the frame has, and the bottom of unit 1 above the frame's base plate, where that
    is published. Units count from 1 at the bottom."""

    unit: str
    unit_mm: float
    count: int
    above_base_mm: float | None = None
    source: str = ""

    @property
    def height_mm(self) -> float:
        """The height of all the units together.

        >>> rack_frame("orv3").pitch("OU").height_mm
        2112.0
        """
        return round(self.unit_mm * self.count, 6)

    def units_for(self, height_mm: float) -> int:
        """The whole units a piece of equipment ``height_mm`` high takes."""
        if height_mm <= 0:
            raise RackError("Equipment needs a height of more than 0 mm.")
        return ceil(round(height_mm / self.unit_mm, 9))


@dataclass(frozen=True, slots=True)
class RackFrame:
    """A rack frame: its outer size, the load it may carry (accessories included), the
    ``pitches`` it can be numbered in, the first being its own, and the ``lines`` it comes
    with. ``brace_over_kg`` is the load above which it needs a cross brace, which may stand at
    ``brace_units`` (first, last and the usual one). ``base_angle_mm`` is a two-post rack's base
    angle: its upright leg, the leg flat on the floor, and its thickness. ``rails`` is how
    equipment is fastened: ``tapped``, ``square-hole`` or ``bracket``; ``catalog_type`` is the
    slug of the same rack in ``spaces.racks``, where it has one."""

    slug: str
    name: str
    form_factor: FormFactor
    outer_width_mm: float
    outer_height_mm: float
    outer_depth_mm: float
    load_kg: float
    pitches: tuple[Pitch, ...]
    lines: tuple[Line, ...]
    opening_width_mm: float | None = None
    brace_over_kg: float | None = None
    brace_units: tuple[int, int, int] | None = None
    source: str = ""
    base_angle_mm: tuple[float, float, float] | None = None
    rails: str = "square-hole"
    catalog_type: str = ""

    @property
    def first_unit_mm(self) -> float:
        """The bottom of the first unit over the floor: just over a two-post rack's base angles,
        else an allowance, since it is not published."""
        if self.base_angle_mm:
            return self.base_angle_mm[0]
        return (self.outer_height_mm - self.pitch().height_mm) * 0.6

    def two_post_boxes(self) -> list[tuple[str, tuple[float, ...], tuple[float, ...]]]:
        """A two-post rack's metal as boxes, back to front: what each is, its lower front left
        corner (right, back, up) and its width, depth and height in mm. The base is two angles,
        their long legs flat on the floor in front and behind; the top's angles are schematic.
        Empty for any other frame."""
        if not self.base_angle_mm:
            return []
        rise, leg, thick = self.base_angle_mm
        w, h, deep = self.outer_width_mm, self.outer_height_mm, self.outer_depth_mm
        side = (w - (self.opening_width_mm or _EIA_OPENING_MM)) / 2
        behind, channel = deep - leg, deep - 2 * leg
        cap = min(h - rise - self.pitch().height_mm, _TOP_MM)
        return [
            ("base angle", (0, behind, 0), (w, leg, thick)),
            ("base angle", (0, behind, 0), (w, thick, rise)),
            ("top angle", (0, behind, h - cap), (w, thick, cap)),
            ("upright", (0, leg, 0), (side, channel, h)),
            ("upright", (w - side, leg, 0), (side, channel, h)),
            ("top angle", (0, leg - thick, h - cap), (w, thick, cap)),
            ("base angle", (0, leg - thick, 0), (w, thick, rise)),
            ("base angle", (0, 0, 0), (w, leg, thick)),
        ]

    def pitch(self, unit: str = "") -> Pitch:
        """The frame's pitch in ``unit``, or its own when left out."""
        for p in self.pitches:
            if unit in ("", p.unit):
                return p
        have = ", ".join(p.unit for p in self.pitches)
        raise RackError(f"{self.name} has no units called “{unit}”: use {have}.")


@dataclass(frozen=True, slots=True)
class RackPart:
    """A part made for some frames: its ``type``, what one may carry (``load_kg``), the most it
    may weigh (``max_weight_kg``), the units of the rack it uses up, and where they are published
    what it weighs and the current a busbar is made for."""

    type: PartType
    frames: tuple[str, ...]
    load_kg: float | None = None
    max_weight_kg: float | None = None
    takes_units: int = 0
    weight_kg: float | None = None
    rating_a: float | None = None


@dataclass(frozen=True, slots=True)
class RackProduct:
    """A frame with its ``options``: how many of each kind of accessory. ``name`` is the
    frame's unless given."""

    frame: RackFrame
    options: Mapping[str, int] = field(default_factory=dict)
    name: str = ""

    level: Level = "element"
    unit: str = "each"
    kind: str = "rack"

    def __post_init__(self):
        known = rack_parts(self.frame.slug)
        for kind, n in self.options.items():
            if kind not in known:
                raise RackError(f"{self.frame.name} takes no “{kind}”: its parts are "
                                f"{', '.join(known)}.")  # fmt: skip
            if n < 1 or n != int(n):
                raise RackError(f"{kind}: give a whole number of 1 or more.")
        object.__setattr__(self, "options", dict(self.options))
        if not self.name:
            object.__setattr__(self, "name", self.frame.name)

    @property
    def slug(self) -> str:
        """The frame and its options, the same for the same product.

        >>> rack_product("orv3", {"side-panel": 2, "busbar": 1}).slug
        'generic:orv3+busbar-1+side-panel-2'
        """
        return "+".join(
            [f"generic:{self.frame.slug}", *(f"{k}-{n}" for k, n in sorted(self.options.items()))]
        )

    def parts(self) -> tuple[Line, ...]:
        """What the frame comes with, then the options, as lines of an assembly."""
        known = rack_parts(self.frame.slug)
        return (*self.frame.lines, *(Line(known[k].type, n) for k, n in self.options.items()))

    def assembly_type(self) -> AssemblyType:
        """The product as a plain ``AssemblyType``, which can be written to JSON."""
        return AssemblyType(self.slug, self.name, self.kind, self.parts(),
                            source=self.frame.source)  # fmt: skip

    def bom(self, racks: int = 1) -> list[tuple]:
        """The bill of materials of ``racks`` of them, as ``parts.assembly.bom`` gives it."""
        return _bom([Occurrence("rack", self.assembly_type(), quantity=racks)])

    def rack_type(self, unit: str = "") -> RackType:
        """The rack as ``spaces.racks`` knows it, to mount devices in, place on a floor or send
        to NetBox: the same rack of ``data/racks.toml`` where there is one, else its own.

        Parameters
        ----------
        unit
            The units to count in, ``RU`` or ``OU``; the frame's own when left out.

        Returns
        -------
        RackType
            The rack type.

        Examples
        --------
        >>> rack_product("two-post-45u").rack_type().outer_height_mm
        2134.0
        >>> rack_product("orv3").rack_type().unit_mm
        48
        """
        f, p = self.frame, self.frame.pitch(unit)
        if p == f.pitch() and f.catalog_type:
            return rack_types()[f.catalog_type]
        slug = f.slug if p == f.pitch() else f"{f.slug}-{p.unit.lower()}"
        opening = f.opening_width_mm or _EIA_OPENING_MM
        wide: RailWidthIn = 19 if opening <= _EIA_OPENING_MM else 21 if opening < 600 else 23
        return RackType(self.name, p.count, f.form_factor, wide, outer_width_mm=f.outer_width_mm,
                        outer_height_mm=f.outer_height_mm, outer_depth_mm=f.outer_depth_mm,
                        max_weight_kg=f.load_kg, slug=slug, source=f.source,
                        unit_mm=p.unit_mm)  # fmt: skip


@cache
def _parts() -> dict[str, RackPart]:
    return {
        r["slug"]: RackPart(
            PartType(f"generic:{r['slug']}", r["name"], r["kind"], r["level"], r["unit"],
                     source=r["source"]),
            tuple(r["frames"]), r.get("load_kg"), r.get("max_weight_kg"),
            r.get("takes_units", 0), r.get("weight_kg"), r.get("rating_a"),
        )
        for r in rows("assemblies_racks", "part")
    }  # fmt: skip


def rack_parts(frame: str) -> dict[str, RackPart]:
    """The parts made for a frame, by kind: the options ``rack_product`` takes, and the parts
    the frame comes with, of which more can be added as spares.

    >>> rack_parts("orv3")["it-bracket"].load_kg
    80
    """
    rack_frame(frame)
    return {p.type.kind: p for p in _parts().values() if frame in p.frames}


@cache
@read_only
def rack_frames() -> dict[str, RackFrame]:
    """The frames in ``data/assemblies_racks.toml``, by slug.

    >>> list(rack_frames())
    ['two-post-45u', 'cabinet-42u', 'cabinet-45u', 'orv3', 'mgx', 'orw']
    """
    out = {}
    for r in rows("assemblies_racks", "frame"):
        slug = r["slug"]
        pitches = tuple(
            Pitch(p["unit"], float(p["unit_mm"]), p["count"], p.get("above_base_mm"), p["source"])
            for p in rows("assemblies_racks", "pitch")
            if p["frame"] == slug
        )
        lines = tuple(
            Line(_parts()[ln["part"]].type, ln["quantity"])
            for ln in rows("assemblies_racks", "line")
            if ln["frame"] == slug
        )
        brace = None
        if "brace_unit" in r:
            brace = (r["brace_first_unit"], r["brace_last_unit"], r["brace_unit"])
        angle = None
        if "base_angle_mm" in r:
            rise, leg, thick = (float(v) for v in r["base_angle_mm"])
            angle = rise, leg, thick
        out[slug] = RackFrame(
            slug, r["name"], r["form_factor"], float(r["outer_width_mm"]),
            float(r["outer_height_mm"]), float(r["outer_depth_mm"]), float(r["load_kg"]),
            pitches, lines, r.get("opening_width_mm"), r.get("brace_over_kg"), brace, r["source"],
            angle, r["rails"], r.get("rack_type", ""),
        )  # fmt: skip
    return out


def rack_frame(slug: str) -> RackFrame:
    """One frame, by slug."""
    try:
        return rack_frames()[slug]
    except KeyError:
        raise RackError(f"No rack frame “{slug}”: use {', '.join(rack_frames())}.") from None


def rack_product(frame: str, options: Mapping[str, int] | None = None, name: str = "",
                 ) -> RackProduct:  # fmt: skip
    """A frame and how many of each kind of accessory (``rack_parts`` lists them)."""
    return RackProduct(rack_frame(frame), options or {}, name)


def check(product: RackProduct, *, gear_kg: float = 0, units: int = 0, unit: str = "",
          weights_kg: Mapping[str, float] | None = None,
          bracket_loads_kg: Sequence[float] = (), brace_unit: int | None = None,
          ) -> list[Problem]:  # fmt: skip
    """What is wrong with a product for the equipment that goes in it.

    Parameters
    ----------
    product
        The rack.
    gear_kg
        The weight of the equipment.
    units
        The units the equipment takes.
    unit
        What ``units`` are, ``RU`` or ``OU``; the frame's own when left out.
    weights_kg
        The weight of one of each kind of option. Accessories count against the load, and an
        option with no weight here, nor one in the catalog, is named in a warning.
    bracket_loads_kg
        The weight of each chassis that sits on a pair of IT support brackets.
    brace_unit
        The unit the cross brace takes; the frame's usual one when left out.

    Returns
    -------
    list[Problem]
        Problems of the kinds ``load``, ``brace``, ``units``, ``bracket`` and ``weight``.
    """
    f, known, weights = product.frame, rack_parts(product.frame.slug), dict(weights_kg or {})
    pitch = f.pitch(unit)
    out: list[Problem] = []
    if unknown := [k for k in weights if k not in product.options]:
        raise RackError(f"weights_kg has {', '.join(unknown)}, which the product does not.")
    published = {k: known[k].weight_kg for k in product.options}
    weights = {k: w for k, w in published.items() if w is not None} | weights
    if gear_kg < 0 or units < 0 or any(w < 0 for w in (*weights.values(), *bracket_loads_kg)):
        raise RackError("Weights and units can't be negative.")

    total = gear_kg + sum(weights[k] * product.options[k] for k in weights)
    if total > f.load_kg:
        out.append(Problem("load", f"{f.name} carries {total:g} kg with its accessories: its "
                           f"rating is {f.load_kg:g} kg.", (f.slug,), source=f.source))  # fmt: skip
    if f.brace_over_kg is not None and f.brace_units:
        first, last, usual = f.brace_units
        where = f"{f.pitch().unit} {first} to {last}"
        if "cross-brace" not in product.options:
            if total > f.brace_over_kg:
                out.append(Problem("brace", f"{f.name} carries {total:g} kg: over "
                                   f"{f.brace_over_kg:g} kg it needs a cross brace, at {where}.",
                                   (f.slug,), source=f.source))  # fmt: skip
        elif not first <= (brace_unit or usual) <= last:
            out.append(Problem("brace", f"The cross brace is at {f.pitch().unit} {brace_unit}: "
                               f"it goes at {where}.", ("cross-brace",),
                               source=f.source))  # fmt: skip

    # What the options take is in the frame's own units; compare heights, so OU and RU mix.
    own = f.pitch()
    taken = sum(known[k].takes_units * n for k, n in product.options.items())
    left_mm = own.height_mm - taken * own.unit_mm
    room = min(pitch.count, int(round(left_mm / pitch.unit_mm, 9)))
    if units > room:
        out.append(Problem("units", f"The equipment takes {units:g} {pitch.unit} and "
                           f"{max(room, 0)} are left of {pitch.count}, with {taken} {own.unit} "
                           "taken by accessories.", (f.slug,), source=pitch.source))  # fmt: skip

    if bracket_loads_kg and (b := known.get("it-bracket")) and b.load_kg is not None:
        have = product.options.get("it-bracket", 0)
        if len(bracket_loads_kg) > have:
            out.append(Problem("bracket", f"{len(bracket_loads_kg)} chassis sit on brackets and "
                               f"the product has {have} pairs.", ("it-bracket",)))  # fmt: skip
        for i, w in enumerate(bracket_loads_kg):
            if w > b.load_kg:
                out.append(Problem("bracket", f"A chassis of {w:g} kg is over the {b.load_kg:g} "
                                   "kg of a pair of IT support brackets.", (i,),
                                   source=b.type.source))  # fmt: skip
    for k, w in weights.items():
        part, most = known[k].type, known[k].max_weight_kg
        if most is not None and w > most:
            message = f"{part.name}: {w:g} kg is over the {most:g} kg the frame takes."
            out.append(Problem("weight", message, (k,), source=part.source))
    if missing := [k for k in product.options if k not in weights]:
        out.append(Problem("weight", f"No weight given for {', '.join(missing)}: the load leaves "
                           "them out.", tuple(missing), "warning"))  # fmt: skip
    return out


_STYLES = {
    "frame": Style(layer="equipment", fill="#898781", stroke=INK, width=1.5),
    "accessory": Style(layer="equipment", fill="#d6d5cf", stroke=INK, width=1.2),
    "busbar": Style(layer="equipment", fill="#e07a3f", stroke=INK, width=1.0),
    "brace": Style(layer="equipment", fill="#2a78d6", stroke=INK, width=1.2),
    "unit": Style(layer="equipment", stroke="#c3c2b7", width=0.8),
    "number": Style(layer="equipment/labels", color="#52514e"),
    "on-brace": Style(layer="equipment/labels", color="#ffffff"),
    "label": Style(layer="notes", color=INK),
    "note": Style(layer="notes", color=MUTED),
    "floor": Style(layer="equipment", stroke="#52514e", width=2.0),
}
_EIA_OPENING_MM = 450.0  # clear opening between 19 in rails, EIA/ECA-310
_MANAGER_MM = 150.0  # a vertical manager as drawn
_LABEL_MM = 34.0
_TOP_MM = 45.0  # how far a two-post rack's top angles reach down, as drawn
_POST_MM = 50.0  # a four-post upright's depth as drawn
_VIEW_GAP_MM = 420.0  # between the front and the side, clear of their dimensions


def product_elevation(product: RackProduct, *, unit: str = "", brace_unit: int | None = None,
                      ) -> Drawing:  # fmt: skip
    """The front of the rack at full size in mm: its uprights, base and top, every unit it has
    in ``unit``, its busbar, cross brace and vertical managers, and its outer size. The height
    of unit 1 above the floor is not published for either frame, so the units are set by the
    allowance ``rack_views.frame`` uses, and a note says so."""
    f, pitch = product.frame, product.frame.pitch(unit)
    w, h = f.outer_width_mm, f.outer_height_mm
    opening = f.opening_width_mm or _EIA_OPENING_MM
    side = (w - opening) / 2
    two = f.form_factor == "2-post-frame"  # its base stands on the floor, not on casters
    # One datum for every pitch: unit 1 starts at the same height in OU and in RU.
    base = f.first_unit_mm
    bottom = h - base
    d = Drawing(units="mm", title=f"{product.name}, front",
                desc=f"Front elevation of {product.name} with its {pitch.count} {pitch.unit}.",
                font=30.0, stroke=1.0, styles=dict(_STYLES),
                layers=standard_layers())  # fmt: skip
    top_h = min(bottom - f.pitch().height_mm, 60.0)
    foot_h = f.base_angle_mm[0] if f.base_angle_mm else min(base, 60.0)
    items: list = [
        Rect(0, 0, side, h, style="frame", title="upright"),
        Rect(w - side, 0, side, h, style="frame", title="upright"),
        Rect(0, 0, w, top_h, style="frame", title="top"),
        Rect(0, h - foot_h if two else bottom, w, foot_h, style="frame", title="base"),
    ]
    if "busbar" in product.options and not two:
        items.append(Rect(w / 2 - 17.5, top_h, 35, bottom - top_h, style="busbar",
                          title="busbar"))  # fmt: skip
    braced = "cross-brace" in product.options and f.brace_units is not None
    own, at = f.pitch(), brace_unit or (f.brace_units or (0, 0, 0))[2]
    brace_y = bottom - at * own.unit_mm
    for n in range(pitch.count + 1):
        y = bottom - n * pitch.unit_mm
        items.append(Stroke(side, y, w - side, y, style="unit"))
        hidden = braced and brace_y < y < brace_y + own.unit_mm + pitch.unit_mm
        if n < pitch.count and not hidden:
            items.append(Text(side + 24, y - pitch.unit_mm / 2, f"{n + 1}", 22,
                              style="number"))  # fmt: skip
    if braced:
        items += [Rect(side, brace_y, opening, own.unit_mm, style="brace", title="cross brace"),
                  Text(w / 2, brace_y + own.unit_mm / 2, f"CROSS BRACE, {own.unit} {at}", 24,
                       style="on-brace")]  # fmt: skip
    left, right = 0.0, w
    for i in range(min(product.options.get("vertical-manager", 0), 2)):
        x = w if i else -_MANAGER_MM
        if f.form_factor == "4-post-cabinet":  # inside, beside the rails
            x = w - (side + _MANAGER_MM) / 2 if i else (side - _MANAGER_MM) / 2
            items.append(Rect(x, top_h, _MANAGER_MM, bottom - top_h, style="accessory",
                              title="vertical manager"))  # fmt: skip
        else:
            items.append(Rect(x, 0, _MANAGER_MM, h, style="accessory", title="vertical manager"))
        items.append(Text(x + _MANAGER_MM / 2, h / 2, "VERTICAL MANAGER", 28, style="label",
                          rotate=90))  # fmt: skip
        left, right = min(left, x), max(right, x + _MANAGER_MM)
    items.append(Stroke(left - 80, h, right + 80, h, style="floor"))
    items += [
        Dim(0, 0, w, 0, f"{w:g}", 70, layer="equipment/dimensions"),
        Dim(right, 0, right, h, f"{h:g}", 90, vertical=True, layer="equipment/dimensions"),
        Dim(left, bottom - pitch.height_mm, left, bottom,
            f"{pitch.count} {pitch.unit} × {pitch.unit_mm:g} = {pitch.height_mm:g}", -90,
            vertical=True, layer="equipment/dimensions"),
    ]  # fmt: skip
    d.add(*items)
    how = "over the base angle" if two else "by allowance"
    d.add(Text((left + right) / 2, h + 70, product.name, _LABEL_MM, style="label"),
          Text((left + right) / 2, h + 120, "Height of unit 1 over the floor not published: "
               f"drawn {how}", 22, style="note"))  # fmt: skip
    return d.fit(40)


def _side_items(product: RackProduct, x: float) -> list:
    """The right side of the rack without its panel, its front edge at ``x`` and its top at 0."""
    f, own = product.frame, product.frame.pitch()
    h, deep = f.outer_height_mm, f.outer_depth_mm
    base = f.first_unit_mm
    bottom = h - base
    top_h, foot_h = min(bottom - own.height_mm, 60.0), min(base, 60.0)
    items: list = []
    if f.form_factor == "2-post-frame":  # one upright in the middle of its base
        boxes = f.two_post_boxes()
        items += [Rect(x + y, h - z - high, thick, high, style="frame", title=name)
                  for name, (_, y, z), (_, thick, high) in boxes]  # fmt: skip
        post, channel = next((x + y, thick) for name, (_, y, _), (_, thick, _) in boxes
                             if name == "upright")  # fmt: skip
        items += [
            Dim(post, 0, post + channel, 0, f"{channel:g}", 70, layer="equipment/dimensions"),
            Dim(x, h, x + deep, h, f"{deep:g}", -60, layer="equipment/dimensions"),
        ]  # fmt: skip
    else:
        if "busbar" in product.options:  # behind the equipment; its depth is not published here
            items.append(Rect(x + deep - _POST_MM - 95, top_h, 35, bottom - top_h, style="busbar",
                              title="busbar"))  # fmt: skip
        items += [
            Rect(x, 0, _POST_MM, h, style="frame", title="upright"),
            Rect(x + deep - _POST_MM, 0, _POST_MM, h, style="frame", title="upright"),
            Rect(x, 0, deep, top_h, style="frame", title="top"),
            Rect(x, bottom, deep, foot_h, style="frame", title="base"),
            Dim(x, 0, x + deep, 0, f"{deep:g}", 70, layer="equipment/dimensions"),
        ]
    two = f.form_factor == "2-post-frame"
    items += [
        Text(x + deep / 2, h + (140 if two else 70), "Right side", _LABEL_MM, style="label"),
        Text(
            x + deep / 2,
            h + (190 if two else 120),
            "Base angles as typical, top schematic"
            if two
            else "Depth of the uprights is schematic",
            22,
            style="note",
        ),
        Stroke(x - 80, h, x + deep + 80, h, style="floor"),
        Text(x + 24, h / 2, "FRONT", 26, style="note", rotate=-90, halo="#ffffff")
        if two
        else Text(x + _POST_MM + 30, h / 2, "FRONT", 26, style="note", rotate=-90),
    ]
    return items


def product_side(product: RackProduct) -> Drawing:
    """The right side of the rack at full size in mm, its front on the left: its uprights, base
    and top, its busbar, and its outer depth. A two-post rack's channel stands between its two
    base angles, whose long legs lie flat on the floor; how deep a four-post rack's uprights
    are, and where the busbar stands in the depth, are schematic. Doors, side panels and
    cable managers are left off.

    Parameters
    ----------
    product
        The rack.

    Returns
    -------
    Drawing
        The side view.
    """
    f = product.frame
    d = Drawing(units="mm", title=f"{product.name}, right side",
                desc=f"Right side of {product.name}, {f.outer_depth_mm:g} mm deep.",
                font=30.0, stroke=1.0, styles=dict(_STYLES),
                layers=standard_layers())  # fmt: skip
    d.add(*_side_items(product, 0.0),
          Dim(f.outer_depth_mm, 0, f.outer_depth_mm, f.outer_height_mm,
              f"{f.outer_height_mm:g}", 90, vertical=True,
              layer="equipment/dimensions"))  # fmt: skip
    return d.fit(40)


def product_views(product: RackProduct, *, unit: str = "",
                  brace_unit: int | None = None) -> Drawing:  # fmt: skip
    """The front of the rack and its right side together, at one scale and on one floor line.

    Parameters
    ----------
    product
        The rack.
    unit
        The units to number, as in ``product_elevation``.
    brace_unit
        The unit the cross brace takes; the frame's usual one when left out.

    Returns
    -------
    Drawing
        The two views.
    """
    f = product.frame
    d = product_elevation(product, unit=unit, brace_unit=brace_unit)
    d.title = f"{product.name}, front and right side"
    right = f.outer_width_mm + (_MANAGER_MM if product.options.get("vertical-manager", 0) > 1
                                else 0.0)  # fmt: skip
    x = right + _VIEW_GAP_MM
    d.add(*_side_items(product, x))  # fmt: skip
    return d.fit(40)

"""What changed on a floor of your own design, in words: which racks, trays, outlets and devices
came, went, moved or became something else, and what is different in the building around them.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> def hall(x, width):
...     cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A1")
...     return Layout(Floor("Hall 1", rect(0, 0, 9000, 6000)), racks=[PlacedRack(cabinet, x, 900)],
...                   pathways=[Pathway("Tray 1", ((900, 600), (8000, 600)), width)])
>>> for change in compare(hall(1200, 300), hall(1800, 450)):
...     print(change.message)
Rack A1 moves 600 mm east.
Pathway Tray 1: width changes from 300 mm to 450 mm.

``versions.diff`` uses this for the layouts in a package. The rooms, walls, doors and columns are
compared by ``spaces.reissue``, which also finds a building drawn somewhere else as a whole: racks
and trays are then measured from the building, not from the drawing's origin.

**How things are matched.** By the id of the model they were read from (``source_id``), then by
their kind and name. What is left over in the same place, with only another name, was renamed.
Things with no name are matched with an equal one first, then with the nearest.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import pairwise
from math import hypot, inf
from typing import TYPE_CHECKING, Any

from ..geometry.plan import area_and_centroid
from . import reissue

if TYPE_CHECKING:
    from ..geometry.plan import Point
    from .floor import Layout

__all__ = ["LayoutChange", "compare"]

# The lists of a layout, in the order they are told. Spaces come with the building.
LISTS = ("racks", "pathways", "pathway_items", "systems", "guide_lines", "outlets",
         "consolidation_points", "devices", "switches", "enclosures", "containment", "zones",
         "plenums", "barriers", "bonding", "entrance", "risers", "racking", "service_runs",
         "service_fittings", "tap_boxes", "backboards", "connections")  # fmt: skip
_UNITS = {"mm": "mm", "m": "m", "m2": "m²", "w": "W", "kw": "kW", "kg": "kg", "h": "h",
          "kn": "kN", "db": "dB", "dbm": "dBm", "mhz": "MHz", "deg": "°"}  # fmt: skip
_PLACE = ("x_mm", "y_mm", "points", "outline")
_TOLD_BY_BUILDING = {"name", "outline", "ceiling_mm", "tenant", "use"}
_SAME_MM = 0.05  # less than this is how a number is written, not a change


@dataclass(frozen=True, slots=True)
class LayoutChange:
    """One difference between two states of a layout: its ``kind`` (``added``, ``removed``,
    ``moved``, ``resized``, ``renamed`` or ``changed``), the ``part`` it is about (``rack``,
    ``pathway``, ``room``…), that part's ``name``, and the ``message`` that says it."""

    kind: str
    part: str
    name: str
    message: str


@dataclass(slots=True)
class _Item:
    """One thing in a layout: its record, what it is, and where it stands."""

    record: dict[str, Any]
    part: str
    name: str
    source_id: str = ""
    corner: tuple[Point, ...] = ()  # its place as the record has it
    middle: Point = (0.0, 0.0)
    defaults: Any = None  # the model, for a field its record leaves out
    devices: list[dict[str, Any]] = field(default_factory=list)

    @property
    def called(self) -> str:
        if not self.name:
            return f"{self.part.capitalize()} with no name"
        if self.name.casefold().startswith(self.part):
            return self.name[:1].upper() + self.name[1:]
        return f"{self.part.capitalize()} {self.name}"

    def value(self, key: str) -> Any:
        return self.record[key] if key in self.record else getattr(self.defaults, key, None)


# --- reading a layout ----------------------------------------------------------------------------


def _words(name: str) -> str:
    """A class or an ``is`` as words: ``AccessPoint`` and ``access-point`` are access points."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("-", " ").lower()


def _items(layout: Layout, data: dict[str, Any], key: str) -> list[_Item]:
    out = []
    for model, record in zip(getattr(layout, key), data.get(key, ()), strict=True):
        part = "rack" if key == "racks" else _words(type(model).__name__)
        name = getattr(model, "tag", "") or getattr(model, "name", "")
        item = _Item(record, part, name, getattr(model, "source_id", ""), defaults=model)
        if "x_mm" in record:
            item.corner = ((record["x_mm"], record["y_mm"]),)
        else:
            points = record.get("points") or record.get("outline") or ()
            item.corner = tuple((x, y) for x, y in points)
        if key == "racks":
            rack = record["rack"]
            item.name = model.facility_id or model.rack.name
            item.record = {
                **{k: v for k, v in rack.items() if k not in ("name", "devices")},
                **{k: v for k, v in record.items() if k not in ("rack", "facility_id")},
            }
            if model.facility_id and model.rack.name != model.facility_id:
                item.record["rack_name"] = model.rack.name  # it goes by its facility ID
            item.devices = rack.get("devices", [])
            x0, y0, x1, y1 = model.box_mm
            item.middle = (x0 + x1) / 2, (y0 + y1) / 2
        elif item.corner:
            n = len(item.corner)
            item.middle = sum(x for x, _ in item.corner) / n, sum(y for _, y in item.corner) / n
        out.append(item)
    return out


# --- matching ------------------------------------------------------------------------------------


def _away(a: _Item, b: _Item, shift: Point) -> float:
    return hypot(b.middle[0] - a.middle[0] - shift[0], b.middle[1] - a.middle[1] - shift[1])


def _match(old: list[_Item], new: list[_Item], shift: Point,
           ) -> tuple[list[tuple[_Item, _Item]], list[_Item], list[_Item]]:  # fmt: skip
    """Each thing with what it is now, and what is left of either, in their order."""
    pairs: list[tuple[_Item, _Item]] = []
    gone, come = list(old), list(new)

    def take(key, near_mm: float = inf) -> None:
        """Pair those of one key, the nearest two first; a key of None is left alone."""
        known: dict[Any, list[_Item]] = {}
        for b in come:
            if (k := key(b)) is not None:
                known.setdefault(k, []).append(b)
        found = [(_away(a, b, shift), n, m, a, b) for n, a in enumerate(gone)
                 for m, b in enumerate(known.get(key(a), ()))]  # fmt: skip
        used: set[int] = set()
        for mm, _, _, a, b in sorted(found, key=lambda f: f[:3]):
            if mm <= near_mm and id(a) not in used and id(b) not in used:
                used |= {id(a), id(b)}
                pairs.append((a, b))
        for left in (gone, come):
            left[:] = [i for i in left if id(i) not in used]

    take(lambda i: i.source_id or None)
    take(lambda i: (i.part, i.name), _SAME_MM)
    take(lambda i: (i.part, i.name))
    take(lambda i: (i.part, len(i.corner)) if i.corner else None, reissue.SAME_MM)
    rank = {id(b): n for n, b in enumerate(new)}
    pairs.sort(key=lambda p: rank[id(p[1])])
    return pairs, gone, come


# --- what is told --------------------------------------------------------------------------------


def _way(by: Point) -> str:
    return reissue._way(by) or f"less than {reissue.SAME_MM:.0f} mm"


def _label(key: str) -> tuple[str, str]:
    """A field's name in words and its unit: ``width_mm`` is a width in mm."""
    words = key.split("_")
    unit = _UNITS.get(words[-1], "") if len(words) > 1 else ""
    return " ".join(words[:-1] if unit else words), unit


def _said(value: Any, unit: str) -> str | None:
    """A value in words, or None for one too long to say."""
    if value is None or value == "":
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int | float):
        return f"{value:,.10g}{unit if unit == '°' else ' ' + unit if unit else ''}"
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return value.get("name")
    name = getattr(value, "name", None)
    return name if isinstance(name, str) else None


def _fields(a: _Item, b: _Item, skip=()) -> Iterator[str]:
    """What is different in the fields of a thing, but for where it is."""
    for key in dict.fromkeys([*b.record, *a.record]):
        if key in skip or key in _PLACE or key in ("name", "tag", "source_id", "is"):
            continue
        if a.record.get(key) == b.record.get(key):
            continue
        label, unit = _label(key)
        was, now = _said(a.value(key), unit), _said(b.value(key), unit)
        if was is None or now is None or was == now:
            yield f"{b.called} is different in its {label}."
        else:
            yield f"{b.called}: {label} changes from {was} to {now}."


def _length_m(points: tuple[Point, ...]) -> float:
    return sum(hypot(c[0] - a[0], c[1] - a[1])
               for a, c in pairwise(points)) / 1000  # fmt: skip


def _place(a: _Item, b: _Item, shift: Point) -> tuple[str, str] | None:
    """How a thing went from one place to another: the kind of change and its words."""
    was = [(x + shift[0], y + shift[1]) for x, y in a.corner]
    if len(was) == len(b.corner):
        steps = [(q[0] - p[0], q[1] - p[1]) for p, q in zip(was, b.corner, strict=True)]
        if all(hypot(*s) < _SAME_MM for s in steps):
            return None
        if all(hypot(s[0] - steps[0][0], s[1] - steps[0][1]) < _SAME_MM for s in steps):
            by = b.middle[0] - a.middle[0] - shift[0], b.middle[1] - a.middle[1] - shift[1]
            if hypot(*by) < _SAME_MM:  # a rack turned where it stands
                return None
            return "moved", f"{b.called} moves {_way(by)}."
    if "points" in b.record and "points" in a.record:
        ends = [f"{_length_m(i.corner):.1f}" for i in (a, b)]
        how = f"still {ends[1]} m" if ends[0] == ends[1] else f"{ends[1]} m, it was {ends[0]} m"
        return "moved", f"{b.called} takes another way: {how} long."
    return "resized", f"{b.called} covers another area."


def _unit(device: dict[str, Any]) -> str:
    at = device.get("position")
    return "no unit" if at is None else f"U{at:g}"


def _in_rack(a: _Item, b: _Item) -> Iterator[tuple[str, str]]:
    """What came, went and moved in a rack."""

    def named(d: dict[str, Any]) -> str:
        return d.get("name") or f"a {_type(d)}"

    def key(d: dict[str, Any]) -> tuple:
        return (d["name"],) if d.get("name") else (_type(d), d.get("position"), d.get("face"))

    old, new = ({(*key(d), n): d for n, d in _numbered(i.devices, key)} for i in (a, b))
    for k, d in old.items():
        if k not in new:
            yield "removed", f"{b.called}: {named(d)} is removed from {_unit(d)}."
    for k, d in new.items():
        if k not in old:
            yield "added", f"{b.called}: {named(d)} is added at {_unit(d)}."
            continue
        was = old[k]
        if _unit(was) != _unit(d):
            yield "moved", f"{b.called}: {named(d)} moves from {_unit(was)} to {_unit(d)}."
        if _type(was) != _type(d):
            yield "changed", f"{b.called}: {named(d)} becomes a {_type(d)}."
        rest = [{k: v for k, v in x.items() if k not in ("position", "device_type")}
                for x in (was, d)]  # fmt: skip
        if rest[0] != rest[1]:
            yield "changed", f"{b.called}: {named(d)} is different in its details."


def _type(device: dict[str, Any]) -> str:
    return str(device["device_type"])


def _numbered(devices: list[dict[str, Any]], key) -> Iterator[tuple[int, dict[str, Any]]]:
    """Each device with how many of the same name came before it."""
    seen: dict[tuple, int] = {}
    for d in devices:
        n = seen[key(d)] = seen.get(key(d), 0) + 1
        yield n, d


def _told(old: list[_Item], new: list[_Item], shift: Point, skip=()) -> Iterator[LayoutChange]:
    pairs, gone, come = _match(old, new, shift)
    for a in gone:
        yield LayoutChange("removed", a.part, a.name, f"{a.called} is removed.")
    for b in come:
        yield LayoutChange("added", b.part, b.name, f"{b.called} is added.")
    for a, b in pairs:

        def change(kind: str, message: str, b=b) -> LayoutChange:
            return LayoutChange(kind, b.part, b.name, message)

        if a.name != b.name:
            yield change("renamed", f"{a.called} is now named {b.name or 'nothing'}.")
        if place := _place(a, b, shift):
            yield change(*place)
        for message in _fields(a, b, skip):
            yield change("changed", message)
        for kind, message in _in_rack(a, b):
            yield change(kind, message)


# --- the building --------------------------------------------------------------------------------


def _building(before: Layout, after: Layout, old: dict, new: dict, shift: Point,
              ) -> Iterator[LayoutChange]:  # fmt: skip
    """The rooms, walls and doors: what ``reissue`` tells of them, then what it doesn't."""
    changes = reissue.compare(before, after)
    placed, used = set(), set()
    for c in changes:
        yield LayoutChange(c.kind, c.part, c.name, c.message)
        if c.kind in ("moved", "resized", "added"):
            placed.add(c.name)
        if c.message.startswith("The use of "):
            used.add(c.name)

    def items(models, records, part=None) -> list[_Item]:
        return [_Item(r, part or _words(m.kind), m.name, m.source_id,
                      tuple((x, y) for x, y in m.outline), area_and_centroid(m.outline)[1],
                      m) for m, r in zip(models, records, strict=True)]  # fmt: skip

    for a_all, b_all in (
        (items(before.spaces, old.get("spaces", ()), "room"),
         items(after.spaces, new.get("spaces", ()), "room")),
        (items(before.floor.keepouts, old["floor"].get("keepouts", ())),
         items(after.floor.keepouts, new["floor"].get("keepouts", ()))),
    ):  # fmt: skip
        for a, b in _match(a_all, b_all, shift)[0]:
            skip = _TOLD_BY_BUILDING | ({"kind"} if b.name in used else set())
            for message in _fields(a, b, skip):
                yield LayoutChange("changed", b.part, b.name, message)
            if b.name not in placed and _place(a, b, shift):
                message = f"{b.called} is drawn less than {reissue.SAME_MM:.0f} mm differently."
                yield LayoutChange("changed", b.part, b.name, message)


def _shift(before: Layout, after: Layout) -> Point:
    """How far the whole building went, as ``reissue.compare`` finds it."""
    return reissue._common(reissue._match(reissue._parts(before, ()), reissue._parts(after, ()))[0])


def _whole(before: Layout, after: Layout, old: dict, new: dict, shift: Point,
           ) -> Iterator[LayoutChange]:  # fmt: skip
    """The floor itself, and what is said of the layout as a whole."""
    if before.name != after.name:
        yield LayoutChange("renamed", "layout", after.name,
                           f"The layout is now named {after.name or 'nothing'}.")  # fmt: skip
    floors = [_Item({k: v for k, v in d["floor"].items() if k != "keepouts"}, "floor",
                    x.floor.name, corner=tuple((p, q) for p, q in x.floor.outline),
                    defaults=x.floor) for x, d in ((before, old), (after, new))]  # fmt: skip
    a, b = floors
    if a.name != b.name:
        yield LayoutChange("renamed", "floor", b.name, f"{a.called} is now named {b.name}.")
    if a.corner != b.corner and _place(a, b, shift):
        yield LayoutChange("resized", "floor", b.name, f"{b.called} has another outline.")
    for message in _fields(a, b):
        yield LayoutChange("changed", "floor", b.name, message)
    told = {
        *LISTS,
        "spaces",
        "floor",
        "name",
        "perforated",
        "types",
        "format",
        "schema",
        "building",
        "mirrored_from",
        "turned_deg",
        "patch_cables",
        "basis",
    }  # where it was planned is not a change in it
    whole = [_Item({k: v for k, v in d.items() if k not in told}, "layout", "", defaults=x)
             for x, d in ((before, old), (after, new))]  # fmt: skip
    for message in _fields(*whole):
        yield LayoutChange("changed", "layout", after.name,
                           message.replace("Layout with no name", "The layout"))  # fmt: skip
    was = {(x + shift[0], y + shift[1]) for x, y in before.perforated}
    now = {(x, y) for x, y in after.perforated}
    if n := len(now - was):
        yield LayoutChange("added", "tile", "", f"Perforated tiles added: {n}.")
    if n := len(was - now):
        yield LayoutChange("removed", "tile", "", f"Perforated tiles removed: {n}.")


def _types(old: dict, new: dict) -> Iterator[LayoutChange]:
    """The designer's own types that are not as they were. One that came or went is told by what
    uses it."""
    a, b = ({(kind, slug): t for kind, types in d.get("types", {}).items()
             for slug, t in types.items()} for d in (old, new))  # fmt: skip
    for key in b:
        if key in a and a[key] != b[key]:
            part = _words(key[0])
            yield LayoutChange("changed", part, key[1],
                               f"{part.capitalize()} {key[1]} is not as it was.")  # fmt: skip


def compare(before: Layout, after: Layout) -> list[LayoutChange]:
    """What is different in ``after``: the building first, then racks and what is in them,
    pathways, outlets, devices and the rest.

    Parameters
    ----------
    before
        The layout as it was.
    after
        The layout as it is.

    Returns
    -------
    list[LayoutChange]
        The differences; empty when there are none.

    Raises
    ------
    SerializationError
        One of them can't be saved, such as a layout with two spaces of one name.
    """
    from ..serialize import to_dict

    old, new = to_dict(before), to_dict(after)
    if old == new:
        return []
    shift = _shift(before, after)
    out = [*_building(before, after, old, new, shift), *_whole(before, after, old, new, shift),
           *_types(old, new)]  # fmt: skip
    walls = [{k.name for k in x.floor.keepouts} for x in (before, after)]
    for key in LISTS:
        a, b = _items(before, old, key), _items(after, new, key)
        if key == "barriers":  # a wall's own barrier is told with the wall
            told, a, b = _walls(a, b, walls)
            out += [c for pair in told for c in _told([pair[0]], [pair[1]], shift, ("rating_h",))
                    if c.kind == "changed"]  # fmt: skip
        out += _told(a, b, shift)
    was, now = Counter(before.patch_cables), Counter(after.patch_cables)
    out += [LayoutChange("removed", "patch cable", c, f"Patch cable {c} is removed.")
            for c in (was - now).elements()]  # fmt: skip
    out += [LayoutChange("added", "patch cable", c, f"Patch cable {c} is added.")
            for c in (now - was).elements()]  # fmt: skip
    if before.basis != after.basis:
        out.append(LayoutChange("changed", "layout", after.name, "The editions of the codes and "
                                "standards it is held to are different."))  # fmt: skip
    return out


def _walls(a: list[_Item], b: list[_Item], walls: list[set[str]]):
    """The barriers of walls that are in both, in pairs, and the others."""
    both = walls[0] & walls[1]
    by_name = {i.name: i for i in a if i.name in both}
    pairs = [(by_name[i.name], i) for i in b if i.name in by_name]
    mine = [{id(p[n]) for p in pairs} for n in (0, 1)]
    return pairs, [i for i in a if id(i) not in mine[0]], [i for i in b if id(i) not in mine[1]]

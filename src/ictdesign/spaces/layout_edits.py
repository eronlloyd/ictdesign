"""Edits to a layout given as data: an agent, a form or a script says what to add, change, move or
take out, and gets a new layout back.

Each part of a layout is named by its key (``spaces.keys``), as the problems of ``Layout.check``
name it, and not by its place in a list: ``rack:A01``, ``pathway:Ladder A``, ``space:TR-1``. A
part's fields are those of its record (``spaces.layout_record``), so anything a layout file holds
can be edited, and a field that is wrong is refused with its name.

>>> from ictdesign.spaces.floor import Layout
>>> layout = edit(None, [
...     {"op": "start", "name": "Level 2", "width_mm": 6000, "depth_mm": 4800, "code": "2TR"},
...     {"op": "add", "part": "space", "kind": "telecommunications-room", "name": "TR-2",
...      "box_mm": [0, 0, 6000, 4800]},
...     {"op": "add-row", "names": ["A01", "A02"], "rack_type": "generic-4-post-42u",
...      "x_mm": 1200, "y_mm": 1800, "space": "TR-2"},
...     {"op": "add", "part": "device", "rack": "A01", "device_type": "switch-48-1u",
...      "position": 40, "name": "SW-1"},
... ])
>>> [p.rack.name for p in layout.racks], layout.racks[0].rack.devices[0].name
(['A01', 'A02'], 'SW-1')
>>> layout = edit(layout, [{"op": "change", "key": "space:TR-2", "name": "TR-2A"}])
>>> layout.racks[1].space.name
'TR-2A'

The layout given is never changed, and edits given together apply all or none. An edit never
leaves a name that leads nowhere: a part that others name can't be removed until they are changed,
and one given a new name is renamed in what names it. Labels that hold a name inside a longer
identifier, such as a jack's panel port, stay as they are.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, NamedTuple

from ..serialize import SerializationError
from .floor import LayoutError, rect
from .floor_move import ALONG, PLACES, _shifted
from .keys import (
    containment_key,
    device_key,
    item_key,
    keepout_key,
    pathway_key,
    rack_key,
    served_device_key,
    space_key,
    zone_key,
)
from .layout_record import TAG, from_data, to_data

if TYPE_CHECKING:
    from ..geometry.plan import Point
    from .floor import Layout

__all__ = ["EDITS", "PARTS", "add", "add_row", "change", "edit", "find", "move", "records",
           "remove", "start"]  # fmt: skip


class _Part(NamedTuple):
    """Where a part is kept in a layout: the ``field`` with its list, and what its entry says it is
    (``is``) where the list can hold other things."""

    field: str
    tag: str = ""


_PARTS = {
    "space": _Part("spaces"),
    "rack": _Part("racks"),
    "device": _Part("racks"),  # in a rack
    "keepout": _Part("floor"),  # in its keepouts
    "pathway": _Part("pathways"),
    "pathway-system": _Part("systems"),
    "zone": _Part("zones"),
    "containment": _Part("containment"),
    "outlet": _Part("outlets"),
    "consolidation-point": _Part("consolidation_points"),
    "served-device": _Part("devices", "device"),
    "access-point": _Part("devices", "access-point"),
    "access-switch": _Part("switches"),
    "drop": _Part("pathway_items", "drop"),
    "sleeve": _Part("pathway_items", "sleeve"),
    "raceway": _Part("pathway_items", "surface-raceway"),
    "pull-box": _Part("pathway_items", "pull-box"),
    "barrier": _Part("barriers"),
    "busbar": _Part("bonding", "busbar"),
    "bond": _Part("bonding", "bond"),
    "entrance-conduit": _Part("entrance", "entrance-conduit"),
    "entrance-cable": _Part("entrance", "entrance-cable"),
    "protector": _Part("entrance", "protector"),
    "demarc": _Part("entrance", "demarc"),
    "enclosure": _Part("enclosures"),
    "riser": _Part("risers"),
    "plenum": _Part("plenums"),
    "guide-line": _Part("guide_lines"),
    "racking": _Part("racking"),
    "service": _Part("service_runs"),
    "backboard": _Part("backboards"),
}
PARTS = tuple(_PARTS)
"""What ``add`` can put in a layout."""

# The fields of a rack's entry that are the rack's own; the rest say where and how it stands.
_RACK = ("name", "rack_type", "devices", "power_budget_w")
# What of the layout itself can be changed, under the key ``layout``.
_LAYOUT = ("name", "profile", "power_separation_mm", "heights", "perforated",
           "patch_cables", "basis")  # fmt: skip

# Where each kind of part is named by others: the list, then the field in its entries.
_RUNS = (("connections", "run"), ("tap_boxes", "run"), ("service_fittings", "run"))
_NAMED_IN: dict[str, tuple[tuple[str, str], ...]] = {
    "space": (("racks", "space"), ("spaces", "parent"), ("spaces", "served_by"),
              ("zones", "parent"), ("outlets", "space"), ("outlets", "served_from"),
              ("consolidation_points", "served_from"), ("devices", "space"),
              ("bonding", "space"), ("enclosures", "space"), ("enclosures", "served_from")),
    "rack": (("switches", "rack"), ("bonding", "to"), ("connections", "rack"),
             ("tap_boxes", "rack")),
    "pathway": (("systems", "pathways"), ("pathway_items", "pathway"),
                ("guide_lines", "pathways"), ("bonding", "to"), *_RUNS),
    "service": _RUNS,
    "outlet": (("devices", "outlet"), ("pathway_items", "outlets")),
    "consolidation-point": (("outlets", "jacks.cp"),),
    "access-switch": (("devices", "switch"),),
    "barrier": (("pathway_items", "barrier"),),
    "busbar": (("bonding", "busbar"), ("bonding", "to")),
    "entrance-conduit": (("entrance", "conduit"),),
    "protector": (("entrance", "end"),),
    "demarc": (("entrance", "end"),),
}  # fmt: skip


class _Place(NamedTuple):
    """Where a key leads in a layout's record."""

    part: str
    entries: list[dict[str, Any]]
    at: int
    name: str
    rack: int | None = None  # the rack a device is in

    @property
    def entry(self) -> dict[str, Any]:
        found: dict[str, Any] = self.entries[self.at]
        return found


# --- keys ----------------------------------------------------------------------------------------


def _kind(field: str, thing: Any) -> str:
    """What a thing of a layout's list is, as ``PARTS`` names it."""
    from .layout_record import _tag

    tag = _tag(type(thing))
    named = [p for p, where in _PARTS.items() if where.field == field and p != "device"]
    return next((p for p in named if _PARTS[p].tag == tag), named[0])


def _key(layout: Layout, part: str, thing: Any) -> str:
    makers: dict[str, Callable[[Any], str]] = {
        "rack": lambda p: rack_key(layout, p), "space": space_key, "pathway": pathway_key,
        "zone": zone_key, "containment": containment_key, "served-device": served_device_key,
        "access-point": served_device_key,
    }  # fmt: skip
    if part in makers:
        return makers[part](thing)
    if part in ("access-switch", "riser") or not hasattr(thing, "tag"):
        return f"{part}:{_name(thing)}"
    return item_key(thing) if part != "outlet" else f"outlet:{thing.tag}"


def _name(thing: Any) -> str:
    """What other parts call a thing."""
    if hasattr(thing, "rack") and hasattr(thing, "facing"):
        return str(thing.rack.name)
    return str(getattr(thing, "tag", "") or getattr(thing, "name", ""))


_FIELDS = tuple(dict.fromkeys(p.field for p in _PARTS.values() if p.field != "floor"))


def _places(layout: Layout, data: dict[str, Any]) -> list[tuple[str, _Place]]:
    """Every part that can be edited, by key."""
    out = [(keepout_key(k), _Place("keepout", data["floor"]["keepouts"], i, k.name))
           for i, k in enumerate(layout.floor.keepouts)]  # fmt: skip
    for field in _FIELDS:
        for i, thing in enumerate(getattr(layout, field)):
            part = _kind(field, thing)
            key = _key(layout, part, thing)
            out.append((key, _Place(part, data[field], i, _name(thing))))
            if part == "rack":
                devices = data[field][i]["rack"].get("devices", [])
                out += [(device_key(key, d), _Place("device", devices, n, d.name, i))
                        for n, d in enumerate(thing.rack.devices)]  # fmt: skip
    return out


def _find(layout: Layout, data: dict[str, Any], key: Any) -> _Place:
    if not isinstance(key, str):
        raise LayoutError("A key is text, such as rack:A01.")
    found = [place for k, place in _places(layout, data) if k == key]
    if len(found) > 1:
        raise LayoutError(f"{len(found)} parts have the key “{key}”: name them apart first.")
    if not found:
        from difflib import get_close_matches

        near = get_close_matches(key, [k for k, _ in _places(layout, data)], 3, 0.6)
        hint = f" Did you mean {' or '.join(near)}?" if near else ""
        raise LayoutError(f"Nothing in the layout has the key “{key}”.{hint}")
    return found[0]


def find(layout: Layout, key: str) -> dict[str, Any]:
    """A part's record, by its key: the fields ``change`` can set, without those at their default.

    Parameters
    ----------
    layout
        The layout.
    key
        The part's key.

    Returns
    -------
    dict[str, Any]
        Its fields. A rack's are in one record, with its name, its type and where it stands.

    Raises
    ------
    LayoutError
        Nothing in the layout has the key, or more than one part does.
    """
    place = _find(layout, to_data(layout), key)
    if place.part != "rack":
        return {k: v for k, v in place.entry.items() if k != TAG}
    entry = place.entry
    return {**entry["rack"], **{k: v for k, v in entry.items() if k != "rack"}}


def records(layout: Layout) -> dict[str, dict[str, Any]]:
    """Every part's record by its key, as ``find`` gives one, but a rack's is without its devices,
    which have keys of their own.

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    dict[str, dict[str, Any]]
        The records, in the layout's order. Two parts with one key (``keys.duplicates``) give only
        the last.

    Examples
    --------
    >>> hall = start(None, "Hall 1", 12000, 9000)
    >>> hall = add(hall, "pathway", name="Tray 1", points=[[500, 500], [9000, 500]])
    >>> records(hall)
    {'pathway:Tray 1': {'name': 'Tray 1', 'points': [[500, 500], [9000, 500]]}}
    """
    out = {}
    for key, place in _places(layout, to_data(layout)):
        entry = {k: v for k, v in place.entry.items() if k != TAG}
        if place.part == "rack":
            own = {k: v for k, v in entry.pop("rack").items() if k != "devices"}
            entry = {**own, **entry}
        elif place.rack is not None:  # a device: say which rack it is in
            entry["rack"] = rack_key(layout, layout.racks[place.rack])
        out[key] = entry
    return out


# --- reading and writing the record ------------------------------------------------------------


def _plain(value: Any, field: str) -> Any:
    """A value as a record has it: tuples as lists, and no number that isn't finite."""
    if isinstance(value, float) and not math.isfinite(value):
        raise LayoutError(f"{field} must be a finite number.")
    if isinstance(value, dict):
        return {k: _plain(v, field) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v, field) for v in value]
    return value


def _types(data: dict[str, Any], entry: dict[str, Any]) -> None:
    """Moves a type of the designer's own, written out in an entry, to the record's ``types``."""
    for field, kind in (("rack_type", "rack-type"), ("device_type", "device-type")):
        own = entry.get(field)
        if isinstance(own, dict):
            slug = own.get("slug") or own.get("model")
            if not isinstance(slug, str):
                raise LayoutError(f"{field}: a type of your own needs a slug.")
            known = data.setdefault("types", {}).setdefault(kind, {})
            if known.setdefault(slug, own) != own:
                raise LayoutError(f"{field}: there is another {kind.replace('-', ' ')} "
                                  f"“{slug}” already.")  # fmt: skip
            entry[field] = slug


def _fields_of(fields: dict[str, Any]) -> dict[str, Any]:
    """An edit's fields as a record has them. ``box_mm`` is short for a rectangle's ``outline``, and
    a ``group`` given by name for its record."""
    out = {k: _plain(v, k) for k, v in fields.items()}
    if "box_mm" in out:
        box = out.pop("box_mm")
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(isinstance(v, int | float) and not isinstance(v, bool) for v in box)
        ):
            raise LayoutError("box_mm is the left, top, right and bottom of a rectangle.")
        if box[2] <= box[0] or box[3] <= box[1]:
            raise LayoutError("box_mm: the right must be past the left, and the bottom past the "
                              "top.")  # fmt: skip
        x0, y0, x1, y1 = box
        out["outline"] = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    if isinstance(group := out.get("group"), str) and group:
        slug = re.sub(r"[^a-z0-9]+", "-", group.lower()).strip("-")
        out["group"] = {"slug": slug or group, "name": group}
    return out


def _as_rack(fields: dict[str, Any]) -> dict[str, Any]:
    """A rack's fields in one record, as the layout's record nests them."""
    rack = {k: v for k, v in fields.items() if k in _RACK}
    return {"rack": rack, **{k: v for k, v in fields.items() if k not in _RACK}}


def _read(data: dict[str, Any]) -> Layout:
    try:
        made: Layout = from_data(data)
    except SerializationError as e:
        raise LayoutError(str(e)) from None
    return made


def _rack_named(layout: Layout, name: Any) -> int:
    found = [i for i, p in enumerate(layout.racks)
             if name in (p.rack.name, p.facility_id, rack_key(layout, p)) and name]  # fmt: skip
    if len(found) != 1:
        raise LayoutError(f"{'No rack is' if not found else 'More than one rack is'} called "
                          f"“{name}”.")  # fmt: skip
    return found[0]


# --- edits ---------------------------------------------------------------------------------------


def start(layout: Layout | None, name: str, width_mm: float, depth_mm: float, *,
          ceiling_mm: float = 3000.0, code: str = "", tile_mm: float | None = 600.0,
          ) -> Layout:  # fmt: skip
    """A new layout: a rectangular floor with nothing on it. Another shape is a ``change`` of the
    floor's ``outline``.

    Parameters
    ----------
    layout
        None: a layout is started once.
    name
        The floor's name, which is the layout's too.
    width_mm, depth_mm
        Its size from west to east and from north to south.
    ceiling_mm
        The clear height.
    code
        Its TIA-606 floor and space, such as ``2TR``.
    tile_mm
        The pitch of its tile grid; None for no grid.

    Returns
    -------
    Layout
        The layout.

    Raises
    ------
    LayoutError
        There is a layout already, or a size isn't a positive number.
    """
    from .floor import Floor, Grid, Layout

    if layout is not None:
        raise LayoutError("There is a layout already: start makes the first one.")
    for what, size in (("width_mm", width_mm), ("depth_mm", depth_mm), ("ceiling_mm", ceiling_mm)):
        if isinstance(size, bool) or not isinstance(size, int | float) or not size > 0:
            raise LayoutError(f"{what} must be a positive number.")
        _plain(size, what)
    if not isinstance(name, str) or not name.strip():
        raise LayoutError("A floor needs a name.")
    grids = (Grid(pitch_mm=tile_mm),) if tile_mm is not None else ()
    floor = Floor(name, rect(0, 0, width_mm, depth_mm), ceiling_mm=ceiling_mm, grids=grids,
                  code=code)  # fmt: skip
    return _read(to_data(Layout(floor, name=name)))


def add(layout: Layout, part: str, **fields: Any) -> Layout:
    """The layout with one more part.

    Parameters
    ----------
    layout
        The layout.
    part
        What it is: one of ``PARTS``. A ``device`` goes in the ``rack`` named; what stands at an
        outlet is a ``served-device`` or an ``access-point``.
    **fields
        Its fields, as its record has them. A rack takes its ``name`` and ``rack_type`` beside
        where it stands. Anything with an ``outline`` takes ``box_mm`` instead, the left, top,
        right and bottom of a rectangle; a rack's ``group`` can be the row's name alone; and a
        ``rack_type`` or ``device_type`` of your own is its whole record, with a ``slug``.

    Returns
    -------
    Layout
        The new layout.

    Raises
    ------
    LayoutError
        There is no such part, a field is wrong or missing, or its key is taken.

    Examples
    --------
    >>> office = start(None, "Level 2", 12000, 9000)
    >>> office = add(office, "pathway", name="Ladder A", points=[[500, 500], [9000, 500]])
    >>> office.pathways[0].width_mm
    300.0
    """
    if part not in _PARTS:
        raise LayoutError(f"“{part}” is not a part of a layout: use one of {', '.join(PARTS)}.")
    data = to_data(layout)
    made = _fields_of(fields)
    where = _PARTS[part]
    if part == "device":
        if "rack" not in made:
            raise LayoutError("A device needs the rack it goes in.")
        rack = data["racks"][_rack_named(layout, made.pop("rack"))]["rack"]
        made.setdefault("position", None)
        entries = rack.setdefault("devices", [])
    elif part == "keepout":
        entries = data["floor"].setdefault("keepouts", [])
    else:
        entries = data.setdefault(where.field, [])
    _types(data, made)
    if TAG in made:
        raise LayoutError(f"Say what it is in part, not in “{TAG}”.")
    if part == "rack":
        made = _as_rack(made)
    elif where.tag:
        made = {TAG: where.tag, **made}
    entries.append(made)
    return _apart(_read(data), layout)


def _apart(after: Layout, before: Layout) -> Layout:
    """``after``, when no key in it was made to name two things by the edit."""
    from collections import Counter

    now = Counter(k for k, _ in _places(after, to_data(after)))
    was = Counter(k for k, _ in _places(before, to_data(before)))
    if twice := [k for k, n in now.items() if n > 1 and n > was[k]]:
        raise LayoutError(f"Something in the layout has the key “{twice[0]}” already.")
    return after


def add_row(layout: Layout, names: Sequence[str], rack_type: str | dict[str, Any],
            x_mm: float, y_mm: float, *, facing: str = "south", gap_mm: float = 0.0,
            **fields: Any) -> Layout:  # fmt: skip
    """The layout with a row of racks side by side, as ``Layout.row`` puts them.

    Parameters
    ----------
    layout
        The layout.
    names
        The racks' names: eastward in a row facing north or south, southward in one facing east or
        west.
    rack_type
        Their type: its slug, or the record of one of your own.
    x_mm, y_mm
        The north-west corner of the row.
    facing
        The way their fronts face.
    gap_mm
        The gap between two racks.
    **fields
        The other fields each rack takes, such as ``space`` and ``group``.

    Returns
    -------
    Layout
        The new layout.

    Raises
    ------
    LayoutError
        There are no names, or ``add`` refuses a rack.
    """
    if isinstance(names, str) or not names:
        raise LayoutError("names is a list of the racks' names.")
    if isinstance(gap_mm, bool) or not isinstance(gap_mm, int | float) or not gap_mm >= 0:
        raise LayoutError("gap_mm must be a number, zero or more.")
    given = {"rack_type": rack_type, "facing": facing, **fields}
    first = add(layout, "rack", name=names[0], x_mm=x_mm, y_mm=y_mm, **given)
    east = facing in ("north", "south")
    step_mm = first.racks[-1].size_mm[0 if east else 1] + _plain(gap_mm, "gap_mm")
    data = to_data(first)
    like = data["racks"][-1]
    for n, name in enumerate(names[1:], 1):
        at = {"x_mm": x_mm + n * step_mm} if east else {"y_mm": y_mm + n * step_mm}
        data["racks"].append({**like, "rack": {**like["rack"], "name": name}, **at})
    return _apart(_read(data), layout)


def change(layout: Layout, key: str, **fields: Any) -> Layout:
    """The layout with some fields of one part changed.

    Parameters
    ----------
    layout
        The layout.
    key
        The part's key; ``floor`` for the floor, or ``layout`` for the layout's own ``name``,
        ``profile``, ``power_separation_mm``, ``heights``, ``perforated``, ``patch_cables`` and
        ``basis``.
    **fields
        The fields to set, as ``add`` takes them; None puts one back to its default. A device's
        ``rack`` moves it to another rack. A new name is written in everything that names the part.

    Returns
    -------
    Layout
        The new layout.

    Raises
    ------
    LayoutError
        Nothing has the key, a field is wrong, or a new name is taken.

    Examples
    --------
    >>> hall = start(None, "Hall 1", 12000, 9000)
    >>> hall = add(hall, "pathway", name="Tray 1", points=[[500, 500], [9000, 500]])
    >>> hall = change(hall, "pathway:Tray 1", name="Main", width_mm=450)
    >>> hall.pathways[0].name, hall.pathways[0].width_mm
    ('Main', 450)
    """
    data = to_data(layout)
    new = _fields_of(fields)
    if TAG in new:
        raise LayoutError("What a part is can't be changed: remove it and add another.")
    _types(data, new)
    if key == "floor":
        if "keepouts" in new:
            raise LayoutError("Add, change and remove keepouts by their own keys.")
        _set(data["floor"], new)
        return _read(data)
    if key == "layout":
        if strange := sorted(set(new) - set(_LAYOUT)):
            raise LayoutError(f"{strange[0]} can't be changed there; a layout takes "
                              f"{', '.join(_LAYOUT)}.")  # fmt: skip
        _set(data, new)
        return _read(data)
    place = _find(layout, data, key)
    entry = place.entry
    if place.part == "rack":
        _set(entry["rack"], {k: new.pop(k) for k in list(new) if k in _RACK})
    elif place.part == "device" and "rack" in new:
        to = data["racks"][_rack_named(layout, new.pop("rack"))]["rack"]
        del place.entries[place.at]
        to.setdefault("devices", []).append(entry)
    _set(entry, new)
    called = "tag" if "tag" in entry else "name"
    name = fields.get(called)
    if name is not None and name != place.name and place.name:
        _rename(data, place, name)
    return _apart(_read(data), layout)


def _set(entry: dict[str, Any], fields: dict[str, Any]) -> None:
    for name, value in fields.items():
        if value is None and name != "position":  # a device with no position is unracked
            entry.pop(name, None)
        else:
            entry[name] = value


def _patches(name: str) -> re.Pattern[str]:
    """What finds a device by its name at either end of a patch cable's line."""
    word = f'"{re.escape(name)}"' + ("" if re.search(r'[\s,|"#]', name) else f"|{re.escape(name)}")
    return re.compile(rf"(^\s*|\s+to\s+)(?:{word})(?=\s)", re.IGNORECASE)


def _rename(data: dict[str, Any], place: _Place, name: str) -> None:
    if place.part == "device" and data.get("patch_cables"):
        ends = _patches(place.name)
        called = f'"{name}"' if re.search(r'[\s,|"#]', name) else name
        data["patch_cables"] = [ends.sub(lambda m: m[1] + called, line)
                                for line in data["patch_cables"]]  # fmt: skip
    for holder, field in _named(data, place):
        held = holder[field]
        holder[field] = [name if v == place.name else v for v in held] if (
            isinstance(held, list)) else name  # fmt: skip


def _named(data: dict[str, Any], place: _Place) -> list[tuple[dict[str, Any], str]]:
    """The records that name a part, and the field that does."""
    out = []
    for where, path in _NAMED_IN.get(place.part, ()):
        *inside, field = path.split(".")
        for entry in data.get(where, ()):
            for holder in entry.get(inside[0], ()) if inside else (entry,):
                held = holder.get(field)
                if held == place.name or (isinstance(held, list) and place.name in held):
                    out.append((holder, field))
    return out


def move(layout: Layout, key: str, *, by_mm: Point | None = None, to_mm: Point | None = None,
         ) -> Layout:  # fmt: skip
    """The layout with one part moved in plan. What stands in a space stays where it is when the
    space moves.

    Parameters
    ----------
    layout
        The layout.
    key
        The part's key.
    by_mm
        How far: east, then south.
    to_mm
        Where to, instead: the new ``x_mm`` and ``y_mm`` of a part that has them.

    Returns
    -------
    Layout
        The new layout.

    Raises
    ------
    LayoutError
        Nothing has the key, it has no place of its own, or neither or both of ``by_mm`` and
        ``to_mm`` are given.
    """
    if (by_mm is None) == (to_mm is None):
        raise LayoutError("Give by_mm or to_mm, one of them.")
    at = _plain(by_mm if to_mm is None else to_mm, "by_mm" if to_mm is None else "to_mm")
    if (
        not isinstance(at, list)
        or len(at) != 2
        or not all(isinstance(v, int | float) and not isinstance(v, bool) for v in at)
    ):
        raise LayoutError("by_mm and to_mm are two numbers: east, then south.")
    data = to_data(layout)
    entry = _find(layout, data, key).entry
    placed = [(f, axis) for f, axis in ALONG if f in entry]
    shapes = [f for f in PLACES if f in entry]
    if to_mm is not None:
        if {f for f, _ in placed} != {"x_mm", "y_mm"}:
            raise LayoutError(f"{key} has no x_mm and y_mm: move it with by_mm.")
        entry["x_mm"], entry["y_mm"] = at
        return _read(data)
    if not placed and not shapes:
        raise LayoutError(f"{key} has no place of its own to move.")
    for f, axis in placed:
        held = entry[f]
        entry[f] = [v + at[axis] for v in held] if isinstance(held, list) else held + at[axis]
    for f in shapes:
        if f == "box_mm":
            entry[f] = [v + at[n % 2] for n, v in enumerate(entry[f])]
        else:
            entry[f] = [list(p) if isinstance(p, tuple) else p
                        for p in _shifted(entry[f], (at[0], at[1]))]  # fmt: skip
    return _read(_plain(data, "place"))


def remove(layout: Layout, key: str) -> Layout:
    """The layout without one part. A rack goes with the devices in it.

    Parameters
    ----------
    layout
        The layout.
    key
        The part's key.

    Returns
    -------
    Layout
        The new layout.

    Raises
    ------
    LayoutError
        Nothing has the key, or other parts name this one.
    """
    data = to_data(layout)
    place = _find(layout, data, key)
    keys = {id(p.entry): k for k, p in _places(layout, data)}
    inside = {id(j): keys[id(o)] for o in data.get("outlets", ()) for j in o.get("jacks", ())}
    holders = [h for h, _ in _named(data, place) if h is not place.entry] if place.name else []
    users = dict.fromkeys(keys.get(id(h)) or inside.get(id(h)) or "a connection" for h in holders)
    gone = [place.name] if place.part == "device" else []
    if place.part == "rack":
        gone = [d.get("name", "") for d in place.entry["rack"].get("devices", ())]
    for line in data.get("patch_cables", ()):
        if any(n and _patches(n).search(line) for n in gone):
            users[f"the patch cable {line}"] = None
    if users:
        some = ", ".join(list(users)[:5]) + (
            f" and {len(users) - 5} more" if len(users) > 5 else ""
        )
        raise LayoutError(f"{key} is named by {some}: change or remove them first.")
    del place.entries[place.at]
    return _read(data)


EDITS: dict[str, Callable[..., Layout]] = {
    "start": start,
    "add": add,
    "add-row": add_row,
    "change": change,
    "move": move,
    "remove": remove,
}
"""The edits by name."""


def _one(layout: Layout | None, given: Any) -> Layout:
    from inspect import signature

    op = given.get("op") if isinstance(given, dict) else None
    if not isinstance(op, str) or op not in EDITS:
        raise LayoutError(f"An edit is an object with an op, one of {', '.join(EDITS)}.")
    if layout is None and op != "start":
        raise LayoutError("There is no layout yet: the first edit is start.")
    args = {k: v for k, v in given.items() if k != "op"}
    takes = list(signature(EDITS[op]).parameters.values())[1:]
    if missing := [p.name for p in takes
                   if p.default is p.empty and p.kind != p.VAR_KEYWORD
                   and p.name not in args]:  # fmt: skip
        raise LayoutError(f"{op} needs {', '.join(missing)}.")
    open_ = any(p.kind == p.VAR_KEYWORD for p in takes)
    names = [p.name for p in takes if p.kind != p.VAR_KEYWORD]
    if not open_ and (strange := sorted(map(str, set(args) - set(names)))):
        raise LayoutError(f"{op} takes {', '.join(names)}, not {', '.join(strange)}.")
    if "layout" in args:
        raise LayoutError(f"{op} takes no layout: it edits the one given.")
    return EDITS[op](layout, **args)


def edit(layout: Layout | None, edits: Sequence[dict[str, Any]]) -> Layout:
    """Apply edits given as data, in order, all or none.

    Parameters
    ----------
    layout
        The layout, or None to begin with a ``start``.
    edits
        The edits: each has an ``op``, one of ``EDITS``, and the arguments of the function of that
        name.

    Returns
    -------
    Layout
        The new layout.

    Raises
    ------
    LayoutError
        An edit can't be applied. The message begins with its place in the list, ``edits[2]``.
    """
    now = layout
    for i, given in enumerate(edits):
        try:
            now = _one(now, given)
        except ValueError as e:
            raise LayoutError(f"edits[{i}]: {e}") from None
    if now is None:
        raise LayoutError("There is no layout yet: the first edit is start.")
    return now

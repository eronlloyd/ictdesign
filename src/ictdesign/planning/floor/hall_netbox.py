"""A planned hall for NetBox: its pods, rows and cabinets as files NetBox's own import reads
(#980).

``hall_netbox`` takes a hall's layout (``PodPlan.place``, or one that ``ictutils hall-plan`` saved)
and gives what ``spaces.netbox.to_netbox`` makes of it, ready for a site that may hold more than
one hall:

* the hall and each pod and MDA are locations, a pod inside its hall;
* each row is a rack group. NetBox keeps one list of rack groups for all its sites, so a row's
  name starts with its hall's: ``Hall 1 Row 13``;
* each cabinet is a rack of its type, in its pod, row and role. Its place on the plan and the way
  it faces are custom fields, and ``custom_fields`` defines each one that is used;
* each pod, MDA, row and cabinet has its id (``spaces.keys``) in the custom field ``part_id``, the
  one it has on the floor plan (``data-id`` in the SVG), in the IFC model (``ICT_Id``) and in a list
  of parts (``planning.floor.part_list``). Two halls may have a cabinet of one id: its location
  says which hall.

``import_tables`` turns that into the tables to import, in order. Each opens with the names of
NetBox's import columns, and finds other objects by slug (``location.slug``), so two pods with one
name in two halls are never mixed up. The site itself has to be there first.

``left_to_add`` leaves out what an earlier hall already brought, such as the rack type.

NetBox has no object for a cable tray, so the trays are not there, and planned cables have no ports
to end on until the cabinets have devices. Nothing here talks to a NetBox server.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> hall = example()
>>> rules = hall.ruleset()
>>> ask = hall.request(rules)
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
>>> data = hall_netbox(plan.place(ask["room"], ask["rack"]), "hq")
>>> for name, objects in data.items():
...     print(name, len(objects))
custom_fields 8
manufacturers 1
locations 11
rack_roles 3
rack_groups 24
rack_types 1
racks 368
>>> rack = data["racks"][0]
>>> rack["name"], rack["location"], rack["group"], rack["custom_fields"]["facing"]
('MDA-A-01', 'hall-1-mda-a', 'hall-1-row-13', 'south')
>>> rack["custom_fields"]["part_id"]
'rack:MDA-A-01'
>>> for name, rows in import_tables(data).items():
...     print(name, len(rows) - 1)
1-custom-fields.csv 8
2-manufacturers.csv 1
3-locations.csv 11
4-rack-roles.csv 3
5-rack-groups.csv 24
6-rack-types.csv 1
7-racks.csv 368
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from ...errors import ICTDesignError
from ...spaces.floor import Layout, RackGroup
from ...spaces.keys import rack_key, row_key, space_key
from ...spaces.netbox import slugify, to_netbox

__all__ = ["HallNetBoxError", "hall_name", "hall_netbox", "import_tables", "left_to_add"]

# The location status that goes with each rack status: NetBox has two lists.
_LOCATION_STATUS = {"planned": "planned", "reserved": "planned", "available": "active",
                   "active": "active", "deprecated": "retired"}  # fmt: skip
PLAIN = RackGroup("row", "Row").color  # a row's color when nobody chose one


class HallNetBoxError(ICTDesignError):
    """A hall NetBox could not hold as it is."""


# Each custom field ``to_netbox`` writes: its label, NetBox type and meaning.
FIELDS: dict[str, tuple[str, str, str]] = {
    "part_id": ("Part id", "text", "The same id as on the drawings, in the IFC model and in bills"),
    "elevation_mm": ("Elevation (mm)", "decimal", "Height of the floor above the building's zero"),
    "level": ("Level", "text", "The story"),
    "space_kind": ("Kind of space", "text", "What the space is, such as eda or mda"),
    "outline_mm": ("Outline (mm)", "json", "The corners on the floor plan, x east and y south"),
    "floor_mm": ("Floor (mm)", "decimal", "Height of the space's floor above the story's"),
    "ceiling_mm": ("Ceiling (mm)", "decimal", "Height of the ceiling above the floor"),
    "min_area_m2": ("Least area (m²)", "decimal", "The least floor area the space may have"),
    "served_by": ("Cabled from", "text", "The slug of the location its cables come from"),
    "space_use": ("Use", "text", "What the space is used for"),
    "space_tenant": ("Space tenant", "text", "Who has the space"),
    "space_block": ("Kind of block", "text", "The kind of pod, in a hall that mixes several"),
    "source_id": ("Source id", "text", "The object's id in the model it came from"),
    "plan_x_mm": ("Plan x (mm)", "decimal", "West edge of the rack on the floor plan"),
    "plan_y_mm": ("Plan y (mm)", "decimal", "North edge of the rack on the floor plan"),
    "facing": ("Facing", "text", "The way the rack's front faces: north, south, east or west"),
    "grid_location": ("Grid location", "text", "The floor tile the rack stands on"),
    "clearance": ("Clearance", "text", "The clearance kept around the rack"),
}

# What NetBox's import asks of a custom field besides, at NetBox's own defaults.
_FIELD_DEFAULTS: dict[str, str | int] = {"search_weight": 1000, "filter_logic": "loose",
                                        "weight": 100}  # fmt: skip

# Each list as an import table: NetBox's column, and the key it is read from. A name with a dot is
# how NetBox's import is told to find an object by its slug.
TABLES: dict[str, dict[str, str]] = {
    "custom_fields": {"name": "name", "label": "label", "type": "type",
                      "object_types": "object_types", "description": "description",
                      "search_weight": "search_weight", "filter_logic": "filter_logic",
                      "weight": "weight"},
    "manufacturers": {"name": "name", "slug": "slug"},
    "locations": {"site.slug": "site", "parent.slug": "parent", "name": "name", "slug": "slug",
                  "status": "status", "description": "description"},
    "rack_roles": {"name": "name", "slug": "slug", "color": "color"},
    "rack_groups": {"name": "name", "slug": "slug", "description": "description"},
    "rack_types": {k: k for k in ("model", "slug", "form_factor", "width", "u_height",
                                  "starting_unit", "desc_units", "outer_width", "outer_height",
                                  "outer_depth", "outer_unit", "mounting_depth", "weight",
                                  "max_weight", "weight_unit")}
    | {"manufacturer.slug": "manufacturer"},
    "racks": {"site.slug": "site", "location.slug": "location", "group.slug": "group",
              "name": "name", "facility_id": "facility_id", "tenant": "tenant",
              "status": "status", "role.slug": "role", "rack_type.slug": "rack_type",
              "tags": "tags"},
}  # fmt: skip


def hall_name(layout: Layout) -> str:
    """What the hall is called in NetBox: the name of its computer room when it has just one, else
    its floor's.

    Parameters
    ----------
    layout
        The hall's layout.

    Returns
    -------
    str
        The name.
    """
    rooms = [s.name for s in layout.spaces if s.kind == "computer-room"]
    return rooms[0] if len(rooms) == 1 else layout.floor.name


def hall_netbox(layout: Layout, site: str, *, hall: str = "", status: str = "planned"
                ) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """The hall as NetBox objects, by kind, in the order NetBox needs them.
    ``spaces.netbox.from_netbox`` reads them back.

    Parameters
    ----------
    layout
        The hall's layout.
    site
        The slug of the NetBox site it is in.
    hall
        What to start its rows' names with (default: ``hall_name``). Give each hall its own.
    status
        The status of its locations and racks.

    Returns
    -------
    dict[str, list[dict[str, Any]]]
        The objects, as ``to_netbox`` writes them, after the custom fields and manufacturers they
        need.

    Raises
    ------
    HallNetBoxError
        It has no cabinets, or the site is not a slug, NetBox
        has no such status, or two of its spaces would have one slug.
    """
    if not layout.racks:
        raise HallNetBoxError("The layout has no cabinets to export: give one that is planned.")
    if site != slugify(site):
        raise HallNetBoxError(f"Give the site by its slug, such as {slugify(site)}, not {site}.")
    if status not in _LOCATION_STATUS:
        raise HallNetBoxError(f"NetBox has no rack status {status}: use one of "
                              f"{', '.join(_LOCATION_STATUS)}.")  # fmt: skip
    hall = hall or hall_name(layout)
    made = to_netbox(_in_hall(layout, hall), site, status=status)
    slugs = _nested_slugs(made["locations"])
    for x in made["locations"]:
        x["slug"] = slugs[x["slug"]]
        x["status"] = _LOCATION_STATUS[status]
        if x.get("parent"):
            x["parent"] = slugs[x["parent"]]
        cf = x.get("custom_fields", {})
        if cf.get("served_by"):
            cf["served_by"] = slugs[cf["served_by"]]
    for x in made["racks"]:
        x["location"] = slugs[x["location"]]
    for x, s in zip(made["locations"][1:], layout.spaces, strict=True):  # the first is the floor
        x["custom_fields"] = {"part_id": space_key(s), **x["custom_fields"]}
    for x, p in zip(made["racks"], layout.racks, strict=True):
        x["custom_fields"] = {"part_id": rack_key(layout, p), **x["custom_fields"]}
    rows = {slugify(_row_name(p.group, hall)): row_key(p.group.name)
            for p in layout.racks if p.group is not None}  # fmt: skip
    for x in made["rack_groups"]:
        x["custom_fields"] = {"part_id": rows[x["slug"]]}
        del x["site"]  # NetBox's rack groups belong to no site
        if x["description"] == PLAIN:
            x["description"] = ""
    used: dict[str, dict[str, None]] = {}
    for kind, what in (
        ("locations", "dcim.location"),
        ("rack_groups", "dcim.rackgroup"),
        ("racks", "dcim.rack"),
    ):
        for x in made[kind]:
            kept = {k: v for k, v in x.get("custom_fields", {}).items() if v not in (None, "")}
            x["custom_fields"] = kept
            for k in kept:
                used.setdefault(k, {})[what] = None
    fields = [{"name": k, "label": label, "type": kind, "object_types": list(used[k]),
               "description": said, **_FIELD_DEFAULTS}
              for k, (label, kind, said) in FIELDS.items() if k in used]  # fmt: skip
    makers = dict.fromkeys(t["manufacturer"] for t in made["rack_types"])
    if not made["devices"]:
        del made["devices"]
    return {"custom_fields": fields,
            "manufacturers": [{"name": m.capitalize(), "slug": m} for m in makers],
            **made}  # fmt: skip


def _row_name(group: RackGroup, hall: str) -> str:
    return group.name if group.name.startswith(hall) else f"{hall} {group.name}"


def _in_hall(layout: Layout, hall: str) -> Layout:
    """The layout with each row named after its hall."""
    groups: dict[RackGroup, RackGroup] = {}
    racks = []
    for p in layout.racks:
        if p.group is not None:
            name = _row_name(p.group, hall)
            g = groups.setdefault(p.group, RackGroup(slugify(name), name, p.group.color))
            p = replace(p, group=g)
        racks.append(p)
    return replace(layout, racks=racks)


def _nested_slugs(locations: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Each location's slug as ``to_netbox`` gives it, and one that carries its parent's, so pods of
    one name in two halls of a story differ."""
    locations = list(locations)
    every = {x["slug"]: x for x in locations}

    def nested(slug: str) -> str:
        x = every[slug]
        return slugify(f"{nested(x['parent'])} {x['name']}") if x.get("parent") else slug

    out = {slug: nested(slug) for slug in every}
    if len(every) < len(locations) or len(set(out.values())) < len(out):
        raise HallNetBoxError("Two spaces of the layout would have one slug: rename one of them.")
    return out


def left_to_add(data: Mapping[str, list[dict[str, Any]]],
                there: Iterable[Mapping[str, list[dict[str, Any]]]]
                ) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """What is left of a hall to add when ``there`` is already in NetBox: a second hall of the same
    building shares its story, its rack types and its roles with the first.

    Parameters
    ----------
    data
        The hall to add, from ``hall_netbox``.
    there
        The halls imported before it, each from ``hall_netbox``.

    Returns
    -------
    dict[str, list[dict[str, Any]]]
        The hall without the objects that are already there.

    Raises
    ------
    HallNetBoxError
        One of its rows or cabinets is already there, so the two halls need names of their own; or a
        custom field is there for fewer kinds of object than this hall needs.
    """
    out = {k: list(v) for k, v in data.items()}
    for other in there:
        for kind, key in (("custom_fields", "name"), ("manufacturers", "slug"),
                          ("locations", "slug"), ("rack_roles", "slug"),
                          ("rack_types", "slug")):  # fmt: skip
            had = {x[key]: x for x in other.get(kind, [])}
            if kind == "custom_fields":
                _covered(out[kind], had)
            out[kind] = [x for x in out[kind] if x[key] not in had]
        rows = {x["slug"] for x in other.get("rack_groups", [])}
        spots = {(x["location"], x["name"]) for x in other.get("racks", [])}
        taken = [x["name"] for x in out["rack_groups"] if x["slug"] in rows]
        taken += [x["name"] for x in out["racks"] if (x["location"], x["name"]) in spots]
        if taken:
            raise HallNetBoxError(f"{taken[0]} is already there: give each hall a name of its own.")
    return out


def _covered(wanted: Iterable[dict[str, Any]], had: Mapping[str, dict[str, Any]]) -> None:
    for x in wanted:
        old = had.get(x["name"])
        if old and (new := [t for t in x["object_types"] if t not in old["object_types"]]):
            raise HallNetBoxError(f"The custom field {x['name']} is there, but not for "
                                  f"{', '.join(new)}: add that to it in NetBox.")  # fmt: skip


def import_tables(data: Mapping[str, list[dict[str, Any]]]
                  ) -> dict[str, list[tuple[Any, ...]]]:  # fmt: skip
    """The objects as tables for NetBox's bulk import, by file name, in the order to import them.
    The first row of each names the columns. Devices are not among them: they need device types that
    are already in NetBox.

    Parameters
    ----------
    data
        The hall, from ``hall_netbox`` or ``left_to_add``.

    Returns
    -------
    dict[str, list[tuple[Any, ...]]]
        The rows of each file, such as ``7-racks.csv``. A kind with nothing to add has none.
    """
    out: dict[str, list[tuple[Any, ...]]] = {}
    for n, (kind, columns) in enumerate(TABLES.items(), 1):
        objects = data.get(kind, [])
        if not objects:
            continue
        used = {c: k for c, k in columns.items() if any(_cell(x.get(k)) != "" for x in objects)}
        fields = list(dict.fromkeys(k for x in objects for k in x.get("custom_fields", {})))
        rows: list[tuple[Any, ...]] = [(*used, *(f"cf_{k}" for k in fields))]
        for x in objects:
            cf = x.get("custom_fields", {})
            rows.append((*(_cell(x.get(k)) for k in used.values()),
                         *(_cell(cf.get(k), FIELDS[k][1]) for k in fields)))  # fmt: skip
        out[f"{n}-{kind.replace('_', '-')}.csv"] = rows
    return out


def _cell(v: Any, kind: str = "") -> str | int | float:
    """A value as NetBox's import reads it."""
    if v is None:
        return ""
    if kind == "json":
        return json.dumps(v)
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return ",".join(map(str, v)) if isinstance(v, (list, tuple)) else v

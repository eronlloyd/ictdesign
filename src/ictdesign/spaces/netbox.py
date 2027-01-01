"""A layout as NetBox objects, and back.

``to_netbox(layout, site)`` returns plain data, ready for JSON, in the shape of NetBox's REST
API. Objects refer to each other by slug or name, as a bulk import does. The lists are, in
the order they are created:

* ``locations``: the floor (with its ``elevation_mm`` and ``level`` in custom fields when it
  has them), and each space nested in it (or in its parent space), with its
  outline and kind in custom fields ``outline_mm`` and ``space_kind``;
* ``rack_roles`` and ``rack_groups``;
* ``rack_types``: each rack type used, with its NetBox fields;
* ``racks``: name, site, location, group, role, status, tenant, facility ID, tags and rack
  type. Their place on the plan is kept in custom fields ``plan_x_mm``, ``plan_y_mm``,
  ``facing`` and ``grid_location``;
* ``devices``: each device in a rack, with its device type, role, position and face.

Each space, rack group, rack and device has its id in custom field ``part_id``: its key from
``spaces.keys``, the same as its ``data-id`` on the floor plan and its ``ICT_Id`` in an IFC model.

``from_netbox(data, floor)`` rebuilds a ``Layout`` on ``floor`` from that data, finding rack
and device types by slug in the library's data (or in ``rack_types`` and ``device_types``
passed in, or else building rack types from the exported ``rack_types``). A round trip keeps
each space (kind, outline, heights, minimum area, parent and the space it is cabled from) and
each rack (place, facing, group, role, status, tenant, tags, facility ID, its clearance when
the library publishes it, and its devices). A space's or rack's ``source_id`` goes in custom
field ``source_id`` and comes back; an object read from a NetBox server with no such field
keeps its NetBox id as ``netbox:<id>``. Rack names are made unique, as NetBox needs.

The floor's outline, its pathways, perforated tiles, coordination zones and containment are
not NetBox objects and are not carried: keep them with the design, and pass the floor back
in. A floor passed back in with no elevation and no level takes them from its location.

This module only shapes data; it does not talk to a NetBox server. Send the lists with
pynetbox or the REST API, in order.

>>> from ictdesign.spaces.floor import Floor, Grid, Layout, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Data hall 1", rect(0, 0, 6000, 6000), grids=(Grid(),), code="1DC"))
>>> _ = lay.row([Rack(rack_type("generic-cabinet-42u-600x1070"))], (1200, 1330), "south",
...             RackGroup("row-a", "Row A"))
>>> data = to_netbox(lay, "hq")
>>> rack = data["racks"][0]
>>> rack["name"], rack["group"], rack["custom_fields"]["grid_location"]
('1DC.AC04', 'row-a', 'AC04')
>>> back = from_netbox(data, lay.floor)
>>> (back.racks[0].x_mm, back.racks[0].y_mm, back.racks[0].facing)
(1200.0, 1330.0, 'south')
"""

from typing import Any

from .floor import Floor, Layout, PlacedRack, RackGroup, RackRole, Space
from .keys import device_key, rack_key, row_key, space_key
from .racks import (
    Device,
    DeviceType,
    InstalledModule,
    Rack,
    RackType,
    device_types,
    module_types,
    rack_types,
)

PART_ID = "part_id"  # the custom field that holds a part's id
PART_ID_SAYS = "The same id as on the drawings, in the IFC model and in bills"


def slugify(text: str) -> str:
    """A NetBox slug: lower case letters, digits and hyphens.

    Parameters
    ----------
    text
        Any text.

    Returns
    -------
    str
        The slug.
    """
    out = "".join(c if c.isalnum() else "-" for c in text.lower())
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-") or "x"


def _rack_type(rt: RackType) -> dict[str, Any]:
    out: dict[str, Any] = {"model": rt.model, "slug": rt.slug or slugify(rt.model),
           "manufacturer": "generic", "form_factor": rt.form_factor, "width": rt.width,
           "u_height": rt.u_height, "starting_unit": rt.starting_unit,
           "desc_units": rt.desc_units}  # fmt: skip
    fields = {"outer_width": rt.outer_width_mm, "outer_height": rt.outer_height_mm,
              "outer_depth": rt.outer_depth_mm, "mounting_depth": rt.mounting_depth_mm,
              "weight": rt.weight_kg, "max_weight": rt.max_weight_kg}  # fmt: skip
    out.update({k: v for k, v in fields.items() if v is not None})
    if any(k.startswith("outer") for k in out):
        out["outer_unit"] = "mm"
    if "weight" in out or "max_weight" in out:
        out["weight_unit"] = "kg"
    return out


def _from_rack_type(t: dict[str, Any]) -> RackType:
    """A rack type from its exported NetBox fields (lengths in mm, weights in kg)."""
    return RackType(t["model"], t["u_height"], t.get("form_factor", "4-post-cabinet"),
                    t.get("width", 19), t.get("starting_unit", 1), t.get("desc_units", False),
                    t.get("outer_width"), t.get("outer_height"), t.get("outer_depth"),
                    t.get("mounting_depth"), t.get("weight"), t.get("max_weight"),
                    slug=t["slug"])  # fmt: skip


def to_netbox(layout: Layout, site: str, *, status: str | None = None) -> dict[str, list]:
    """The layout as NetBox objects for ``site`` (a slug). ``status`` overrides every rack's
    status (``planned`` for a design not yet built).

    Parameters
    ----------
    layout
        The floor layout.
    site
        The NetBox site's slug.
    status
        A status for every rack, such as ``planned``.

    Returns
    -------
    dict[str, list]
        The objects, by endpoint.
    """
    fl = layout.floor
    floor_slug = slugify(fl.name)
    floor_cf = {k: v for k, v in (("elevation_mm", fl.elevation_mm), ("level", fl.level))
                if v}  # fmt: skip
    locations = [{"name": fl.name, "slug": floor_slug, "site": site,
                  "description": f"{fl.area_m2:g} m²",
                  **({"custom_fields": floor_cf} if floor_cf else {})}]  # fmt: skip

    def location_of(sp: Space) -> str:
        return slugify(f"{fl.name} {sp.name}")

    for sp in layout.spaces:
        parent = location_of(sp.parent) if sp.parent else floor_slug
        cf: dict[str, Any] = {PART_ID: space_key(sp), "space_kind": sp.kind,
                              "outline_mm": [list(pt) for pt in sp.outline],
                              "floor_mm": sp.floor_mm, "ceiling_mm": sp.ceiling_mm,
                              "min_area_m2": sp.min_area_m2}  # fmt: skip
        if sp.served_by is not None:
            cf["served_by"] = location_of(sp.served_by)
        if sp.source_id:
            cf["source_id"] = sp.source_id
        if sp.use:
            cf["space_use"] = sp.use
        if sp.tenant:
            cf["space_tenant"] = sp.tenant
        if sp.block:
            cf["space_block"] = sp.block
        locations.append({"name": sp.name, "slug": location_of(sp), "site": site,
                          "parent": parent,
                          "description": f"{sp.abbreviation}, {sp.area_m2:g} m²",
                          "custom_fields": cf})  # fmt: skip
    roles: dict[str, dict] = {}
    groups: dict[str, dict] = {}
    types: dict[str, dict] = {}
    racks, devices, modules = [], [], []
    used: dict[str, int] = {}
    for p in layout.racks:
        rt = p.rack.rack_type
        t = _rack_type(rt)
        types.setdefault(t["slug"], t)
        if p.role:
            roles.setdefault(p.role.slug, {"name": p.role.name, "slug": p.role.slug,
                                           "color": p.role.color.lstrip("#")})  # fmt: skip
        if p.group:
            groups.setdefault(p.group.slug, {"name": p.group.name, "slug": p.group.slug,
                                             "site": site,
                                             "description": p.group.color,
                                             "custom_fields": {PART_ID: row_key(p.group.name)},
                                             })  # fmt: skip
        key = rack_key(layout, p)
        name = p.rack.name or layout.identifier(p) or layout.label(p)
        used[name] = used.get(name, 0) + 1
        if used[name] > 1:  # NetBox needs rack names unique in their location
            name = f"{name} ({used[name]})"
        racks.append({
            "name": name, "site": site,
            "location": location_of(p.space) if p.space else floor_slug,
            "group": p.group.slug if p.group else None,
            "role": p.role.slug if p.role else None,
            "status": status or p.status, "tenant": p.tenant or None,
            "facility_id": p.facility_id or None, "tags": list(p.tags),
            "rack_type": t["slug"], "u_height": rt.u_height, "width": rt.width,
            "form_factor": rt.form_factor,
            "custom_fields": {PART_ID: key, "plan_x_mm": p.x_mm, "plan_y_mm": p.y_mm,
                              "facing": p.facing,
                              "grid_location": layout.location(p),
                              "clearance": (p.clearance.slug or None) if p.clearance else None,
                              **({"source_id": p.source_id} if p.source_id else {})},
        })  # fmt: skip
        for dev in p.rack.devices:
            dt = dev.device_type
            devices.append({
                "name": dev.name or None, "site": site, "rack": name,
                "device_type": dt.slug or slugify(dt.model),
                "role": dt.role.slug if dt.role else "unknown",
                "position": dev.position, "face": dev.face,
                "status": status or p.status,
                "custom_fields": {PART_ID: device_key(key, dev)},
            })  # fmt: skip
            modules += [{"device": dev.name or None, "module_bay": m.bay,
                         "module_type": m.module_type.model, "status": status or p.status}
                        for m in dev.modules]  # fmt: skip
    out = {"locations": locations, "rack_roles": list(roles.values()),
           "rack_groups": list(groups.values()), "rack_types": list(types.values()),
           "racks": racks, "devices": devices}  # fmt: skip
    if modules:  # installed cassettes and cards, by device name and bay
        out["modules"] = modules
    return out


def _source_id(obj: dict[str, Any], cf: dict[str, Any]) -> str:
    """The id an object keeps: the one it was exported with, else its NetBox id."""
    if cf.get("source_id"):
        return str(cf["source_id"])
    return f"netbox:{obj['id']}" if obj.get("id") is not None else ""


def from_netbox(data: dict[str, list], floor: Floor,
                *, rack_types_: dict[str, RackType] | None = None,
                device_types_: dict[str, DeviceType] | None = None) -> Layout:  # fmt: skip
    """A layout on ``floor`` from ``to_netbox`` data (or the same lists read from NetBox):
    its spaces from the locations under the floor, and its racks placed by their custom
    fields. Racks without them are left out, as they have no place on the plan.

    Parameters
    ----------
    data
        NetBox objects, by endpoint.
    floor
        The floor to place them on.
    rack_types_
        Rack types by slug, beyond the library's.
    device_types_
        Device types by slug, beyond the library's.

    Returns
    -------
    Layout
        The layout.
    """
    rts = {t["slug"]: _from_rack_type(t) for t in data.get("rack_types", [])}
    rts.update(rack_types())
    rts.update(rack_types_ or {})
    dts = {**device_types(), **(device_types_ or {})}
    floor_slug = slugify(floor.name)
    from .floor import SPACE_KINDS, rect

    abbr = {v[0]: k for k, v in SPACE_KINDS.items()}
    spaces: dict[str, Space] = {}
    locs = [loc for loc in data.get("locations", []) if loc["slug"] != floor_slug]
    by_slug = {loc["slug"]: loc for loc in locs}

    def space(slug: str) -> Space:  # parents and sources first
        if slug not in spaces:
            loc = by_slug[slug]
            cf = loc.get("custom_fields") or {}
            code = (loc.get("description") or "").split(",")[0].strip()
            outline = tuple(tuple(pt) for pt in cf.get("outline_mm") or ()) or rect(0, 0, 0, 0)
            parent = loc.get("parent")
            src = cf.get("served_by")
            # the kind itself, as ER is both an entrance room and an equipment room
            kind = cf.get("space_kind") if cf.get("space_kind") in SPACE_KINDS else None
            spaces[slug] = Space(kind or abbr.get(code, "eda"), loc["name"], outline,
                                 floor_mm=cf.get("floor_mm") or 0.0,
                                 ceiling_mm=cf.get("ceiling_mm"),
                                 parent=space(parent) if parent and parent in by_slug else None,
                                 served_by=space(src) if src and src in by_slug else None,
                                 min_area_m2=cf.get("min_area_m2"),
                                 source_id=_source_id(loc, cf), use=cf.get("space_use") or "",
                                 tenant=cf.get("space_tenant") or "",
                                 block=cf.get("space_block") or "")  # fmt: skip
        return spaces[slug]

    for loc in locs:
        space(loc["slug"])
    roles = {r["slug"]: RackRole(r["slug"], r["name"], "#" + r.get("color", "898781"))
             for r in data.get("rack_roles", [])}  # fmt: skip
    groups = {g["slug"]: RackGroup(g["slug"], g["name"], g.get("description") or "#898781")
              for g in data.get("rack_groups", [])}  # fmt: skip
    by_rack: dict[str, list[Device]] = {}
    known = {m.model: m for m in module_types().values()}
    fitted: dict[str, list[InstalledModule]] = {}
    for m in data.get("modules", []):
        if m.get("device") and m.get("module_type") in known:
            fitted.setdefault(m["device"], []).append(
                InstalledModule(m["module_bay"], known[m["module_type"]]))  # fmt: skip
    for d in data.get("devices", []):
        if d["device_type"] in dts:
            by_rack.setdefault(d["rack"], []).append(
                Device(dts[d["device_type"]], d["position"], d.get("face") or "front",
                       d.get("name") or "",
                       modules=tuple(fitted.get(d.get("name") or "", ()))))  # fmt: skip
    from .clearances import clearances

    published = clearances()
    here: dict = next((loc for loc in data.get("locations", []) if loc["slug"] == floor_slug), {})
    fcf = here.get("custom_fields") or {}
    if not floor.elevation_mm and floor.level is None and (fcf.get("elevation_mm")
                                                           or fcf.get("level")):  # fmt: skip
        from dataclasses import replace

        floor = replace(floor, elevation_mm=float(fcf.get("elevation_mm") or 0.0),
                        level=fcf.get("level"))  # fmt: skip
    lay = Layout(floor, list(spaces.values()))
    for r in data.get("racks", []):
        cf = r.get("custom_fields") or {}
        if cf.get("plan_x_mm") is None or r["rack_type"] not in rts:
            continue
        rack = Rack(rts[r["rack_type"]], by_rack.get(r["name"], []), name="")
        placed = PlacedRack(
            rack, float(cf["plan_x_mm"]), float(cf["plan_y_mm"]), cf.get("facing", "south"),
            group=groups.get(r.get("group")), role=roles.get(r.get("role")),
            status=r.get("status") or "planned", tenant=r.get("tenant") or "",
            tags=tuple(r.get("tags") or ()), facility_id=r.get("facility_id") or "",
            space=spaces.get(r.get("location")),
            clearance=published.get(cf.get("clearance") or ""), source_id=_source_id(r, cf),
        )  # fmt: skip
        # a name of its own, not the one its place gives it, stays with the rack
        if r["name"] not in (lay.identifier(placed), lay.location(placed)):
            placed.rack = Rack(rack.rack_type, rack.devices, name=r["name"])
        lay.racks.append(placed)
    return lay


__all__ = ["from_netbox", "slugify", "to_netbox"]

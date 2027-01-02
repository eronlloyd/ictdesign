# Model records

A model record is one of the library's models saved as JSON: a rack, a rack or device type,
a port template, a splice plan, a cable assembly, a cable, a network topology, a planning
graph, a room plan or a PON distribution network. A record written by one program reads back unchanged in another, so tools built on the
library can save designs, send them through an API and exchange them.
[`serialize`](../reference/serialize.md) reads and writes records, and a
[JSON Schema](#json-schemas) for each model lets programs in any language check them.

A design is usually several records, kept together in one `*.ict` file:
[the ictdesign format](format.md) is the standard for the records and the file.

TRACE records ([TRACE records](trace-format.md)) and stored drawings
([`draw.store`](../reference/draw/store.md)) keep formats of their own.

## A record

Every record starts with a header, `format` and `schema`, then the model's fields by their
names in the library. These are NetBox's names wherever NetBox has the concept, and every
quantity carries its unit in its name. A field left at its default is left out.

```pycon
>>> import json
>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
>>> # A rack with one panel, as a plain dictionary
>>> rack = Rack(
...     rack_type("generic-cabinet-42u-600x1070"),
...     [Device(device_type("patch-panel-24-1u"), 42, name="PP-A")],
...     name="AD02",
... )
>>> data = rack.to_dict()
>>> print(json.dumps(data["devices"][0]["device_type"], indent=1))
{
 "model": "Patch panel, 24-port copper, 1U",
 "is_full_depth": false,
 "airflow": "passive",
 "depth_mm": 120.0,
 "weight_kg": 1.2,
 "role": {
  "slug": "patching",
  "name": "Patching",
  "color": "#2a78d6"
 },
 "slug": "patch-panel-24-1u",
 "source": "Generic: typical loaded weight of a 24-port Category 6A panel",
 "front_ports": [
  {
   "type": "8p8c",
   "count": 24
  }
 ],
 "rear_ports": [
  {
   "type": "110-punch",
   "count": 24
  }
 ]
}
>>> # Every record says what it is and which version of the schema it follows
>>> data["format"], data["schema"], data["name"]
('ictdesign.rack', 1, 'AD02')
>>> # Read it back: the result equals the rack
>>> Rack.from_dict(data) == rack
True

```

| Model | `format` | Class |
| --- | --- | --- |
| Rack | `ictdesign.rack` | [`spaces.racks.Rack`](../reference/spaces/racks.md) |
| Rack type | `ictdesign.rack-type` | [`spaces.racks.RackType`](../reference/spaces/racks.md) |
| Device type | `ictdesign.device-type` | [`spaces.racks.DeviceType`](../reference/spaces/racks.md) |
| Port template | `ictdesign.port-template` | [`spaces.racks.PortTemplate`](../reference/spaces/racks.md) |
| Splice plan | `ictdesign.splice-plan` | [`cabling.splices.SplicePlan`](../reference/cabling/splices.md) |
| Cable assembly | `ictdesign.assembly` | [`cabling.assemblies.Assembly`](../reference/cabling/assemblies.md) |
| Cable | `ictdesign.cable` | [`cabling.connections.Cable`](../reference/cabling/connections.md) |
| Network topology | `ictdesign.topology` | [`network.topology.Topology`](../reference/network/topology.md) |
| Planning graph | `ictdesign.graph` | [`planning.graphs.Graph`](../reference/planning/graphs.md) |
| PON distribution network | `ictdesign.odn` | [`network.pon.odn.Odn`](../reference/network/pon/odn.md) |
| Module type | `ictdesign.module-type` | [`spaces.racks.ModuleType`](../reference/spaces/racks.md) |
| Parts of a project | `ictdesign.project-parts` | [`spaces.project_parts.ProjectParts`](../reference/spaces/project_parts.md) |
| Assembly type | `ictdesign.assembly-type` | [`parts.assembly.AssemblyType`](../reference/parts/assembly.md) |
| Outside plant records | `ictdesign.osp-records` | [`cabling.osp_records.OspRecords`](../reference/cabling/osp_records.md) |
| Room plan | `ictdesign.room-plan` | [`spaces.placing.RoomPlan`](../reference/spaces/placing.md) |
| Design | `ictdesign.design` | [`design.Design`](../reference/design.md) |
| Markups on a design | `ictdesign.markups` | [`markups.design.DesignMarkups`](../reference/markups/design.md) |
| Sequence that explains a drawing | `ictdesign.sequence` | [`draw.sequence.Sequence`](../reference/draw/sequence.md) |
| Tracked items of a design | `ictdesign.tracker` | [`tracking.Tracker`](../reference/tracking.md) |
| Version of a design | `ictdesign.version` | [`versions.Version`](../reference/versions.md) |
| Tray study | `ictdesign.tray-study` | [`routing.tray_records.TrayRecords`](../reference/routing/tray_records.md) |
| Layout of a whole floor | `ictdesign.layout` | [`spaces.floor.Layout`](../reference/spaces/floor.md) |
| Module of repeatable infrastructure | `ictdesign.module` | [`modules.stamps.Module`](../reference/modules/stamps.md) |

## Saving and loading

`to_dict()` and `from_dict()` work on each model; `serialize`'s `save`, `load`, `dumps` and
`loads` work on any of them, reading the model from the record's `format`:

```python
from ictdesign import serialize
from ictdesign.cabling.splices import FiberCable, SplicePlan, Splitter

# One cable in, one out, and a splitter between them
feeder, drop, splitter = FiberCable("F1", 48), FiberCable("D1", 12), Splitter("S1", 8)
plan = SplicePlan([feeder, splitter], [drop], name="Closure 7")
plan.join(feeder, 1, drop, 1, count=4)
plan.join(splitter, splitter.output(1), drop, 5, count=4)

# Save it, load it, and compare
serialize.save(plan, "closure-7.json")
assert serialize.load("closure-7.json") == plan
```

The files are UTF-8 JSON, indented two spaces, with a newline at the end, so they review well
in a diff. Data without a header reads as the current schema when you name the model, so a
hand-written record can start with just the fields:

```pycon
>>> from ictdesign.spaces.racks import RackType
>>> # Fields you leave out get their usual values
>>> RackType.from_dict({"model": "Open frame, 45U", "u_height": 45, "form_factor": "2-post-frame"})
RackType(model='Open frame, 45U', u_height=45, form_factor='2-post-frame', width=19, starting_unit=1, desc_units=False, outer_width_mm=None, outer_height_mm=None, outer_depth_mm=None, mounting_depth_mm=None, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=())

```

## A whole floor

A [`Layout`](../reference/spaces/floor.md) is a record too, `ictdesign.layout`: a data hall, a
telecommunications room or an office, with everything placed on it. A space is written once and
named everywhere else, rack and device types from the catalog by slug (one of your own once, in
`types`), and an entry of a list that holds more than one kind of thing says what it is in `is`
([the ictdesign format, 5.4](format.md#54-a-whole-floor-layout)):

```pycon
>>> from ictdesign import serialize
>>> from ictdesign.network.wireless.wifi import AccessPoint
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> # A layout holds rooms, racks and devices that refer to one another
>>> tr = Space("telecommunications-room", "TR-2", rect(30000, 14000, 6000, 6000))
>>> office = Space("work-area", "Open office", rect(0, 0, 24000, 14000), served_by=tr)
>>> level2 = Layout(Floor("Level 2", rect(0, 0, 36000, 20000)), spaces=[tr, office])
>>> a01 = level2.place(
...     Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 33000, 15500, space=tr
... )
>>> level2.devices.append(AccessPoint("AP-1", 6000, 7600, type="wifi6e-tri-band"))
>>> record = serialize.to_dict(level2)
>>> # The rack's room is written as a reference, not as a copy
>>> record["racks"][0]
{'rack': {'rack_type': 'generic-cabinet-42u-600x1070', 'name': 'A01'}, 'x_mm': 33000, 'y_mm': 15500, 'space': 'TR-2'}
>>> record["devices"][0]["is"]
'access-point'
>>> # Read back, the rack points at the same room object again
>>> again = serialize.from_dict(record)
>>> again == level2, again.racks[0].space is again.spaces[0]
(True, True)

```

A [module](../reference/modules/stamps.md) of repeatable infrastructure, such as a pod of racks,
is written the same way, `ictdesign.module`, with its sub-modules by slug.

A script or an agent can edit a saved layout without the Python model:
[`spaces.layout_edits`](../reference/spaces/layout_edits.md) adds, changes, moves and removes its parts
by key, as the guide to [designing with an agent](../howto/mcp-server.md#lay-out-a-floor) shows.

An `ictdesign.design` is a short view of a layout: `design.from_layout` writes its racks, their
devices, its `patch_cables` and the editions in its `basis`, and `design.into_layout` puts an edited
one back. The layout keeps what a design has no place for, such as where a rack stands.

## Errors that name the field

Reading checks every value against its field's type and runs the model's own checks. A bad
value raises `SerializationError`, a `ValueError` whose message starts with the field's path:

```pycon
>>> from ictdesign.serialize import SerializationError
>>> # A wrong value names its place in the record
>>> bad = {**data, "devices": [{"device_type": {"model": "Server", "u_height": "2U"}, "position": 10}]}
>>> try:
...     Rack.from_dict(bad)
... except SerializationError as exc:
...     print(exc)
devices[0].device_type.u_height: expected a number, got '2U'.
>>> try:
...     Rack.from_dict({**data, "devices": [{**data["devices"][0], "face": "top"}]})
... except SerializationError as exc:
...     print(exc)
devices[0].face: expected one of 'front', 'rear', got 'top'.

```

Unknown fields are refused rather than dropped, so a record never loses data passing through
a program that doesn't know a field.

## Versions

`schema` is the version of a model's layout, counted per model. A new optional field keeps
the number; renaming or removing a field raises it. Reading migrates a record of an older
schema one version at a time, and refuses one of a newer schema, naming the newest this
version of the library reads:

```pycon
>>> # A record from a newer version is refused, not half read
>>> try:
...     Rack.from_dict({**data, "schema": 2})
... except SerializationError as exc:
...     print(exc)
schema: this rack is in schema 2; this version of ictdesign reads up to 1.

```

## JSON Schemas

Each model's [JSON Schema](https://json-schema.org/) (draft 2020-12) is made from the same
dataclasses that read the records, so the two cannot disagree. Nested models are `$defs`,
unknown fields are refused, and text fields with a closed set of values (a face, a NetBox
cable type, a polarity) are enums. The schemas ship in the package, where `schema_file` finds
them, and are published here. A schema describes a record as `to_dict` writes it, header
included; a hand-written record without a header reads in the library but does not meet the
schema until its `format` and `schema` are added.

[rack](../schemas/rack-1.schema.json) ·
[rack type](../schemas/rack-type-1.schema.json) ·
[device type](../schemas/device-type-1.schema.json) ·
[port template](../schemas/port-template-1.schema.json) ·
[splice plan](../schemas/splice-plan-1.schema.json) ·
[assembly](../schemas/assembly-1.schema.json) ·
[assembly type](../schemas/assembly-type-1.schema.json) ·
[hybrid](../schemas/hybrid-1.schema.json) ·
[cable](../schemas/cable-1.schema.json) ·
[topology](../schemas/topology-1.schema.json) ·
[graph](../schemas/graph-1.schema.json) ·
[odn](../schemas/odn-1.schema.json) ·
[design](../schemas/design-1.schema.json) ·
[module type](../schemas/module-type-1.schema.json) ·
[project parts](../schemas/project-parts-1.schema.json) ·
[osp records](../schemas/osp-records-1.schema.json) ·
[tray study](../schemas/tray-study-1.schema.json) ·
[room plan](../schemas/room-plan-1.schema.json) ·
[markups](../schemas/markups-1.schema.json) ·
[version](../schemas/version-1.schema.json) ·
[layout](../schemas/layout-1.schema.json) ·
[module](../schemas/module-1.schema.json) ·
[sequence](../schemas/sequence-1.schema.json)
[sequence](../schemas/sequence-1.schema.json) ·
[tracker](../schemas/tracker-1.schema.json)

```pycon
>>> from ictdesign.serialize import json_schema, schema_file
>>> # The schema for one kind of record
>>> s = json_schema("cable")
>>> s["$id"]
'https://ictdesign.dev/schemas/cable-1.schema.json'
>>> s["$defs"]["Termination"]["properties"]["side"]
{'type': 'string', 'enum': ['front', 'rear', 'interface']}
>>> schema_file("cable").name
'cable-1.schema.json'

```

## NetBox payloads

Device types, port templates and cables also give the request bodies of NetBox's REST API
(NetBox 4.5 and later), with no NetBox client. Objects refer to each other by slug or name, as
a bulk import does, and a loader swaps those for NetBox's ids as it creates them, in the order
the lists come. [`spaces.netbox`](../reference/spaces/netbox.md) does the same for a whole
layout.

```pycon
>>> from ictdesign.cabling.assemblies import assembly
>>> from ictdesign.cabling.connections import Cable, Termination
>>> # The panel in NetBox's own field names
>>> panel = device_type("fiber-enclosure-1u").to_netbox()
>>> list(panel)
['manufacturers', 'device_types', 'rear_port_templates', 'front_port_templates']
>>> panel["front_port_templates"][12]
{'device_type': 'fiber-enclosure-1u', 'name': '13', 'type': 'lc', 'positions': 1, 'rear_ports': [{'position': 1, 'rear_port': 'MPO 2', 'rear_port_position': 1}]}
>>> trunk = Cable(
...     (Termination("PP-A", "rear", "MPO 1"),),
...     (Termination("PP-B", "rear", "MPO 1"),),
...     assembly("mpo12-trunk-om4-15m"),
...     status="planned",
... )
>>> trunk.to_netbox()
{'a_terminations': [{'object_type': 'dcim.rearport', 'device': 'PP-A', 'name': 'MPO 1'}], 'b_terminations': [{'object_type': 'dcim.rearport', 'device': 'PP-B', 'name': 'MPO 1'}], 'status': 'planned', 'type': 'mmf-om4', 'profile': 'single-1c12p', 'length': 15, 'length_unit': 'm', 'custom_fields': {'ictdesign_assembly': 'MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 15 m, type B, name "MPO-12 trunk OM4, 15 m"'}}

```

NetBox's cable has no field for a plug's polish or pins, so a cable with an assembly keeps its
line, from [`cabling.build`](../reference/cabling/build.md), in the custom field
`ictdesign_assembly`. Create it in NetBox once, as a text field on `dcim.cable`, before you
load cables. It is the same string a [TRACE record's](trace-format.md) connection takes for its
`assembly`, so `build.resolve` reads the full assembly back from either:

```pycon
>>> from ictdesign.cabling.build import NETBOX_FIELD, resolve
>>> # What NetBox has no field for is kept in a custom field
>>> line = trunk.to_netbox()["custom_fields"][NETBOX_FIELD]
>>> resolve(line).part_number
'MPO12PF-MPO12PF-OM4-15M-B'

```

A cable's `profile` is sent only when NetBox has that profile: NetBox has no single profile
over 16 positions and no breakout of an MPO-12, and `Profile.netbox` gives `None` for those.

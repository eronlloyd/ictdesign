# How the library maps to IFC

A layout in the library is a plan: a floor, its rooms, racks in rows, pathways drawn as lines,
and the cords that join the panels. An IFC file is a building model: a spatial tree of
project, site, building and story, with typed elements placed in it, each with a GlobalId,
property sets and ports. This guide explains how the [`ifc`](../reference/ifc/index.md)
package carries one into the other, and why it is built the way it is. For the steps, see
[Model a telecom room in IFC](../howto/ifc.md).

## Plain data first

The export is two steps. [`ifc_model`](../reference/ifc/model.md) makes every decision as
plain data, with no dependency: which IFC class each part becomes, its predefined type, where
it sits, its shape, its property sets and its ports. [`ifc.write`](../reference/ifc/write.md)
then hands that model to IfcOpenShell and writes the file. Reading runs the other way:
[`ifc.read`](../reference/ifc/read.md) turns a file into the same plain model.

Splitting it this way keeps the mapping testable without IfcOpenShell, and keeps the choices
in one place. A design question such as "is a cable manager a carrier or an appliance?" is
answered once, in `ifc_model`, and the writer, the reader, the viewer
([`ifc.view`](../reference/ifc/view.md)) and the floor plan all follow it.

Here is the room from the how-to: a telecom room with a column, two cabinets with patch panels
and a cable manager, a cable runway and a power conduit.

```pycon
>>> from ictdesign.cabling.connections import Plant
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
>>> from ictdesign.spaces.rackbuild import parse
>>> # A telecom room with a column in one corner
>>> lay = Layout(
...     Floor(
...         "TR 1.01",
...         rect(0, 0, 6000, 4500),
...         ceiling_mm=3200,
...         code="1TR",
...         keepouts=[Keepout("Column C3", rect(5500, 0, 500, 500), "column")],
...     ),
...     name="Telecom room",
... )
>>> tr = Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4500))
>>> lay.spaces.append(tr)
>>> # Two racks written as text, placed side by side
>>> a = parse(
...     "rack A01, generic-cabinet-42u-600x1070\n"
...     "U42 PP-A01-1, patch-panel-24-1u\nU41 CM-A01-1, cable-manager-1u"
... )
>>> b = parse("rack A02, generic-cabinet-42u-600x1070\nU42 PP-A02-1, patch-panel-24-1u")
>>> placed = lay.row([a, b], (1500, 1500), facing="south", space=tr)
>>> # A runway over the racks, and a power conduit along the wall
>>> lay.pathways += [
...     Pathway(
...         "Runway A", ((800, 2035), (4500, 2035)), product="generic:runway-12", elevation_mm=2450
...     ),
...     Pathway(
...         "Feed",
...         ((200, 300), (200, 4200)),
...         product="conduit:emt-27",
...         elevation_mm=2900,
...         service="power",
...     ),
... ]
>>> # Join the two panels, so the cord is in the model too
>>> plant = Plant.from_racks([p.rack for p in lay.racks])
>>> cord = plant.connect(
...     [("PP-A01-1", "front", "1")], [("PP-A02-1", "front", "1")], type="cat6a", label="PC-01"
... )
>>> # Build the model: nothing is written to disk yet
>>> m = ifc_model(lay, plant)
```

## The spatial tree

A layout is one story. Its `name` becomes the project, the floor's name the building story,
and each `Space` an `IfcSpace` on that story, with its kind and code in
`ICT_Space` and its height and floor area as base quantities. The floor's code and ceiling go
on the story as `ICT_Floor`.

```pycon
>>> # Where it all sits, from the project down to the story
>>> m.project, m.site, m.building, m.story
('Telecom room', 'Site', 'Building', 'TR 1.01')
>>> s = m.spaces[0]
>>> s.ifc_class, s.name, s.description
('IfcSpace', 'TR-1', 'Telecommunications room')
>>> dict(m.story_psets)["ICT_Floor"]
(('Code', ('IfcLabel', '1TR')), ('Ceiling', ('IfcPositiveLengthMeasure', 3200)))
```

Every element is contained in the space it stands in, or aggregated under the element it is part
of: a patch panel under its cabinet, a strut under its support.

```pycon
>>> # Each part's key, and the part or room it belongs to
>>> [(e.key, e.parent or e.space) for e in m.elements if e.key.startswith(("rack", "device"))]
[('rack:A01', 'space:TR-1'), ('device:PP-A01-1', 'rack:A01'), ('device:CM-A01-1', 'rack:A01'), ('rack:A02', 'space:TR-1'), ('device:PP-A02-1', 'rack:A02')]
```

## What each part becomes

Each part of a layout becomes one IFC class, with a predefined type where the schema has one
that fits. Where it doesn't, the element is `USERDEFINED` and its `ObjectType` names what it
is, in capitals like the schema's own values:

```pycon
>>> # One example of each class the model uses
>>> seen = {}
>>> for e in m.elements:
...     _ = seen.setdefault((e.key.split(":")[0], e.ifc_class, e.predefined, e.object_type), e.name)
>>> for (kind, cls, predefined, object_type), name in seen.items():
...     print(f"{kind:9} {cls:27} {predefined:19} {object_type:12} {name}")
pathway   IfcCableCarrierSegment      CABLELADDERSEGMENT  RUNWAY       Runway A, run 1, section 1
pathway   IfcDiscreteAccessory        USERDEFINED         SPLICEKIT    Runway butt splice kit
pathway   IfcElementAssembly          SUPPORTINGASSEMBLY               Trapeze support, Runway A
pathway   IfcMember                   MEMBER                           Strut channel
pathway   IfcCableCarrierSegment      CONDUITSEGMENT                   Feed, run 1, section 1
pathway   IfcDiscreteAccessory        USERDEFINED         BOXCONNECTOR EMT box connector, conduit:emt-27
pathway   IfcDiscreteAccessory        USERDEFINED         BUSHING      Insulating conduit bushing, conduit:emt-27
pathway   IfcDiscreteAccessory        USERDEFINED         COUPLING     EMT coupling, conduit:emt-27
pathway   IfcDiscreteAccessory        USERDEFINED         CONDUITCLAMP Conduit strut clamp, conduit:emt-27
waterfall IfcCableCarrierFitting      TRANSITION          WATERFALL    Waterfall over A01
keepout   IfcBuildingElementProxy     USERDEFINED         KEEPOUT      Column C3
rack      IfcFurniture                TECHNICALCABINET                 A01
device    IfcCommunicationsAppliance  USERDEFINED         PATCHPANEL   PP-A01-1
device    IfcCableCarrierSegment      USERDEFINED         CABLEMANAGER CM-A01-1
cable     IfcCableSegment             CABLESEGMENT                     PC-01
```

A few of these are choices rather than the only reading of the schema:

- **Cabinets are furniture.** IFC4.3 gives `IfcFurniture` the predefined type
  TECHNICALCABINET, which is what a rack is to a BIM coordinator: a box that takes floor space
  and clearance. What is mounted in it is a set of separate elements aggregated under it.
- **A cable manager carries cables.** It holds cords and adds nothing to the network, so it is a
  USERDEFINED `IfcCableCarrierSegment`, like the runway, rather than an appliance.
- **A pathway on the plan is many elements.** [`pathways.components`](../reference/pathways/components.md)
  cuts each run at its fittings and into stock-length sections, adds a support at most one
  support span apart and a waterfall over each cabinet the run feeds. Each support is an
  `IfcElementAssembly` of rods and a strut, so a coordinator sees what hangs from the slab.
- **A raised floor is an assembly.** Its panels are `IfcCovering`s (FLOORING), as a floor finish
  is, and carry their ratings on their type. Its pedestals (POST) and stringers (MEMBER) are
  `IfcMember`s; STRINGER is not used, since IFC means a stair's. The bonding grid is a second
  assembly. See [Fit a cage onto an existing raised floor](../howto/raised-floor-retrofit.md).
- **A pod is a zone.** On a hall planned in the architect's model, a pod or an MDA is an
  `IfcSpatialZone`: the room is their `IfcSpace`, and one floor belongs to one space. That file
  holds only your parts, with GlobalIds made for that room. See
  [Give a hall's layout back to the architect](../howto/hall-ifc.md).
- **A keepout is a proxy.** A column or a no-go zone in a layout is only an outline and a
  height; an architect's model has the real column. `IfcBuildingElementProxy` says that
  without claiming to be structure.

## Two schemas

The library writes IFC4X3_ADD2 by default and IFC4 on request. IFC4.3 has the predefined
types a telecom room needs (TECHNICALCABINET, SUPPORTINGASSEMBLY, cable fittings named
TRANSITION); IFC4 lacks some of them. [`ifc.mapping.resolve`](../reference/ifc/mapping.md)
keeps the IFC4.3 value where the schema has it and otherwise writes `USERDEFINED` with the
IFC4.3 name in `ObjectType`, so the same model reads the same in either schema:

```pycon
>>> from ictdesign.ifc.mapping import resolve
>>> # How a class is written in each version of IFC
>>> resolve("IFC4", "IfcFurniture", "TECHNICALCABINET")
('USERDEFINED', 'TECHNICALCABINET')
>>> resolve("IFC4", "IfcCableCarrierFitting", "TRANSITION", object_type="WATERFALL")
('USERDEFINED', 'WATERFALL')
>>> resolve("IFC4X3_ADD2", "IfcFurniture", "TECHNICALCABINET")
('TECHNICALCABINET', '')
```

The enumerations `resolve` checks against are the schemas' own, and the tests compare them
with IfcOpenShell's copies of the schemas.

## Types and occurrences

Every cabinet of the same model, every panel of the same part and every section of the same
runway product shares one element type (`IfcFurnitureType`, `IfcCommunicationsApplianceType`,
`IfcCableCarrierSegmentType`, and so on). The type holds the shape and the catalog's
property sets once; each occurrence places it and adds what is its own, such as its rack
position. That is how a BIM schedule counts "12 of this cabinet" instead of 12 unrelated boxes.

```pycon
>>> # Types are shared: two racks of one model have one type
>>> [t.ifc_class for t in m.types]
['IfcCableCarrierSegmentType', 'IfcCableCarrierSegmentType', 'IfcCableCarrierFittingType', 'IfcFurnitureType', 'IfcCommunicationsApplianceType', 'IfcCableCarrierSegmentType']
>>> next(e for e in m.elements if e.key == "rack:A01").type_key
'type:rack:generic-cabinet-42u-600x1070'
```

## Property sets

The library writes the standard property sets where IFC has one for the class
(`Pset_FurnitureTypeCommon`, `Pset_CableSegmentTypeCommon`, the cable carrier segment sets),
and its own sets, named `ICT_`, for what the standard sets don't hold:

| Property set | On | What it holds |
| --- | --- | --- |
| `ICT_Id` | every part and group | Its key, the id it has [in every other output](../howto/hall-netbox.md#find-a-part-in-every-output) |
| `ICT_Space` | spaces | Kind and code |
| `ICT_Rack` | cabinets | Status, facing and weight |
| `ICT_RackType` | cabinet types | Rack units, form factor, rail width, maximum weight and source |
| `ICT_Device` | mounted devices | Rack position and face |
| `ICT_DeviceType` | device types | Rack units, role, weight, source and catalog slug |
| `ICT_Pathway` | carrier segments | Carrier, pathway, service and size as built |
| `ICT_PathwayDesign` | carrier segments | The run as designed: route, size, kind, service and product |
| `ICT_PathwayProduct` | carrier types | Carrier, size, support span and source |
| `ICT_PathwayFill` | segments that carry cables | Cable count, fill against its limit and basis, cable load against working load at the support span |
| `ICT_PathwayFitting` | fittings | Carrier, pathway, service and width |
| `ICT_Support` | supports | Mount, pathway, what it holds and the support span |
| `ICT_Assembly`, `ICT_Part`, `ICT_Hardware` | pathway parts | The bill of material each piece stands for ([`pathways.assemblies`](../reference/pathways/assemblies.md)) |
| `ICT_Keepout` | keepouts | Kind |
| `ICT_Cable` | cords and cables | Type, status, label and the carriers it runs in |

The `ICT_` sets are what lets [`ifc.read`](../reference/ifc/read.md) rebuild the layout and the
plant from a file the library wrote, so that writing them again gives the same file. A file
from another tool has none of them, and [`ifc.site`](../reference/ifc/site.md) reads it as a
site to plan on instead: its spaces, its columns as keepouts, and its existing trays as
pathways.

## Keys and GlobalIds

Every element has a stable key made from what it is in the design, not where it is in the
file: `rack:A01`, `device:PP-A01-1`, `pathway:Runway A:1:s2` for the second section of the
runway's first run, `cable:PC-01`. [`spaces.keys`](../reference/spaces/keys.md) makes the keys
and `global_id` turns each one into a GlobalId, so the same design gets the same GlobalIds on
every run.

```pycon
>>> from ictdesign.ifc.model import global_id
>>> # The same key always gives the same id, so a new export updates the old one
>>> next(e for e in m.elements if e.key == "rack:A01").global_id == global_id("rack:A01")
True
```

That matters in three places. A coordinator who reloads a revised file sees a moved cabinet as
the same cabinet, moved. The [floor plan](../howto/floor-plan.md) carries the same GlobalId as
`data-ifc-guid` on each rack, space and pathway run, so a plan and a model point at the same
thing. And [`draw.diff`](../reference/draw/diff.md) groups a revision's changes by key.
A rack elevation and a cross-connect drawing use the same keys as `data-id` for their racks,
devices, ports and cables: `device:PP-A01-1` is one panel in the model and in both drawings.

A key is only as stable as what it is made of. A rack with no facility ID or name is keyed by
its grid location, so it gets a new GlobalId when it moves: give it a facility ID to keep one.
An element read from another tool's file keeps that tool's GlobalId as an `ifc:` key, so the
library never renames what it didn't make.

## The frame

The library's plans run in millimeters with y down the sheet, which is south. IFC's story
frame has y running north. So a point 2035 mm down the plan is at y = −2035 in the model, and
each element carries its plan direction as its x axis:

```pycon
>>> # Where a part starts, and the direction it runs in
>>> seg = m.elements[0]
>>> seg.origin, seg.x_axis
((800.0, -2035.0, 2450.0), (1.0, 0.0))
```

Elevations are above the story's floor: the runway's 2450 mm is the underside of the runway.
The file's length unit is the millimeter, and the reader converts a file in other units.

## Systems, ports and connections

Every cord and every device port is in a distribution system, `Telecommunications`, and the
power conduit is in `Electrical`. Each port is an `IfcDistributionPort` with its kind (CABLE
for a panel port, CABLECARRIER for the end of a carrier segment) and its point on the
element. A connection joins two ports: a cord's end to a panel's front port, or one runway
section to the next.

```pycon
>>> # Systems group the parts, and connections join their ports
>>> [s.name for s in m.systems]
['Telecommunications', 'Electrical']
>>> m.connections[:3]
[('pathway:Runway A:1:s1:port:2', 'pathway:Runway A:1:s2:port:1'), ('pathway:Feed:1:s1:port:2', 'pathway:Feed:1:s2:port:1'), ('port:PP-A01-1:front:1', 'cable:PC-01:port:a1')]
```

So a BIM tool can follow PC-01 from one panel to the other, and a cord's route through the
pathway is the swept shape of its `IfcCableSegment`.

## What the file is for

The shapes are triangle meshes and swept disks, which the IFC4.3 Reference View allows. The
file is for coordination: clash checks, schedules, a shared view of the room. It is not for
editing the shapes in a BIM tool and bringing them back; the layout is the source, and a
change is made there and written again. The library writes one story per file.

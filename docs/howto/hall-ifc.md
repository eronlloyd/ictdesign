---
index: 151
group: "Spaces and data halls"
summary: "a planned hall as an IFC file that lies exactly on the architect's model, with nothing in it twice, GlobalIds that last from one issue to the next, and a list of what changed between two layouts."
---

# Give a hall's layout back to the architect

You read a hall out of the architect's model and planned it. The building team now wants to see your
cabinets, trays and pods in their own viewer. This recipe writes the layout as an IFC file of its own that
they open together with theirs, and tells them what changed when the layout does. For a team that wants one
file, it also writes [the whole model with the layout in it](#or-write-it-into-the-model). The architect's
file is only read. It is in [`ifc.beside`](../reference/ifc/beside.md) and
[`ifc.into`](../reference/ifc/into.md), which need the `ifc` extra:

```sh
pip install "ictdesign[ifc]"
```

## A building to start from

Use your architect's file here. This one is drawn with plain IfcOpenShell so that the page runs without one:
a hall of 30 by 17 m beside a corridor, in meters, turned 20° from the axes and 85 m up on its site.

```pycon
>>> import ifcopenshell
>>> import ifcopenshell.api
>>> import ifcopenshell.guid
>>> import numpy as np
>>> # A small made-up building to work with
>>> a = ifcopenshell.file(schema="IFC4")
>>> def run(command, **kw):
...     return ifcopenshell.api.run(command, a, **kw)
>>> above = run("root.create_entity", ifc_class="IfcProject", name="Campus A")
>>> meter = a.create_entity("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")
>>> _ = run("unit.assign_unit", units=[meter])
>>> whole = run("context.add_context", context_type="Model")
>>> body = run(
...     "context.add_context",
...     context_type="Model",
...     context_identifier="Body",
...     target_view="MODEL_VIEW",
...     parent=whole,
... )
>>> # The building is turned, and away from the origin
>>> turn = np.eye(4)
>>> turn[:2, :2] = [[0.940, -0.342], [0.342, 0.940]]
>>> turn[:3, 3] = 120, 45, 85
>>> # Site, building and floor
>>> for ifc_class, name in (
...     ("IfcSite", "North site"),
...     ("IfcBuilding", "Building A"),
...     ("IfcBuildingStorey", "Level 1"),
... ):
...     e = run("root.create_entity", ifc_class=ifc_class, name=name)
...     _ = run("aggregate.assign_object", products=[e], relating_object=above)
...     _ = run("geometry.edit_object_placement", product=e, matrix=turn)
...     above = e
>>> level = above
>>> def box(ifc_class, name, x, y, wide, deep, high):
...     """A box from its northwest corner, with y running south as on a plan."""
...     e = run("root.create_entity", ifc_class=ifc_class, name=name)
...     at = np.eye(4)
...     at[:3, 3] = x, -y - deep, 0
...     _ = run("geometry.edit_object_placement", product=e, matrix=turn @ at)
...     ring = [(0.0, 0.0), (wide, 0.0), (wide, deep), (0.0, deep)]
...     points = [a.create_entity("IfcCartesianPoint", p) for p in ring]
...     line = a.create_entity("IfcPolyline", points + points[:1])
...     profile = a.create_entity("IfcArbitraryClosedProfileDef", "AREA", None, line)
...     shape = run("geometry.add_profile_representation", context=body, profile=profile, depth=high)
...     _ = run("geometry.assign_representation", product=e, representation=shape)
...     if ifc_class == "IfcSpace":
...         _ = run("aggregate.assign_object", products=[e], relating_object=level)
...     else:
...         _ = run("spatial.assign_container", products=[e], relating_structure=level)
>>> # The rooms, a wall, two columns and two doors
>>> box("IfcSpace", "Data hall 1", 0.0, 0.0, 30.0, 17.0, 4.0)
>>> box("IfcSpace", "Corridor", 30.2, 0.0, 3.0, 17.0, 3.0)
>>> box("IfcWall", "Wall", 30.0, 0.0, 0.2, 17.0, 4.0)
>>> for n, x in enumerate((9.8, 19.8), 1):
...     box("IfcColumn", f"B{n}", x, 8.3, 0.4, 0.4, 4.0)
>>> box("IfcDoor", "1-1", 30.0, 0.8, 0.2, 1.8, 2.4)
>>> box("IfcDoor", "1-2", -0.2, 14.8, 0.2, 1.2, 2.4)
>>> for n, e in enumerate(a.by_type("IfcRoot")):  # fixed GlobalIds, as a saved file has
...     e.GlobalId = ifcopenshell.guid.compress(f"{n + 1:032x}")
>>> # Save it, as the architect would
>>> _ = a.write("building.ifc")
```

## Plan the hall

[Read the hall](one-hall.md) out of the file, [say what its doors are for](hall-doors.md) and
[deal a pod onto its rows](pods-and-trays.md):

```pycon
>>> from ictdesign.ifc.site import site_from_ifc
>>> from ictdesign.planning.floor.doors import DoorUse, with_uses
>>> from ictdesign.planning.floor.pods import PodRacks, pod_plans
>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Read one room from the architect's file
>>> hall = site_from_ifc("building.ifc", space="Data hall 1")
>>> # Say what its doors are for
>>> hall = with_uses(hall, [DoorUse("1-1", ("check-in", "equipment")), DoorUse("1-2", ("emergency",))])
>>> # Plan the rows and the pods, then place the racks
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(6, 26))
>>> rows = row_plans(Room.of(hall), sizes, pairs=True)[0]
>>> racks = PodRacks(su=("NET", "GPU1", "GPU2", "GPU3"), sus=4, network=(("SPINE", 2),), mda=4, mdas=1)
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> layout = pod_plans(rows, racks)[0].place(hall, cabinet)
>>> len(layout.racks), [s.name for s in layout.spaces]
(58, ['Data hall 1', 'MDA A', 'Pod 1', 'Pod 2', 'Pod 3'])
```

## Write it beside the building

[`write_ifc_beside`](../reference/ifc/beside.md) takes the layout, the file to write and the building:

```pycon
>>> from ictdesign.ifc.beside import write_ifc_beside
>>> # Write our own file, to lie beside theirs
>>> host = write_ifc_beside(layout, "hall-1.ifc", "building.ifc", issued="2026-12-28")
>>> host.site.name, host.building.name, host.story.name, host.space
('North site', 'Building A', 'Level 1', 'Data hall 1')
```

Only what you added is in the new file. The room, the wall, the columns and the doors stay in the
architect's, so nothing is there twice when both are open. The two share three objects and no others: the
site, the building and the story, which are the same ones:

```pycon
>>> # Only the site, building and floor are the same in both
>>> f, b = ifcopenshell.open("hall-1.ifc"), ifcopenshell.open("building.ifc")
>>> ids = {e.GlobalId for e in f.by_type("IfcRoot")} & {e.GlobalId for e in b.by_type("IfcRoot")}
>>> sorted(b.by_guid(i).is_a() for i in ids)
['IfcBuilding', 'IfcBuildingStorey', 'IfcSite']
```

Opened together, they are one building:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.ifc.read import from_ifc
>>> from ictdesign.ifc.view import model_view
>>> # Look at both together
>>> theirs, ours = from_ifc(b), from_ifc(f)
>>> both = replace(
...     theirs,
...     spaces=[],
...     types=ours.types,
...     elements=[*theirs.elements, *ours.elements],
...     zones=[],
... )
>>> d = model_view(both, labels=False)
```

<!-- output: d as hall-ifc.svg -->
![The hall seen from above and to one side: the architect's wall, two columns and a door, with the rows of cabinets and the trays over them from the second file in their places between the columns](images/hall-ifc.svg)

What makes that work:

| What | How it is written |
|---|---|
| Place | The architect's placements for the site, building and story, and their map conversion, true north, latitude and longitude. The files may be in different units: ours is in millimeters |
| Cabinets, trays, supports, racking | As in [any model of a room](ifc.md#the-ifc-model) |
| Pods and MDAs | `IfcSpatialZone`. The architect has an `IfcSpace` there, and a second would count its floor twice |
| Doors with a use | An `IfcAnnotation` on the floor in the door, with what it is for and who may use it |
| The room | `ICT_HostModel` on the story names the building's file, the room and its GlobalId. `ICT_HostRef` on a pod or a note has the GlobalId of the architect's room or door |

```pycon
>>> import ifcopenshell.util.element
>>> # Each door's use, as a note beside it
>>> note = f.by_type("IfcAnnotation")[0]
>>> note.Name, note.Description
('Door 1-1: check-in, equipment', 'Check-in, equipment. Access: restricted.')
>>> # The note knows which of the architect's doors it is about
>>> door = ifcopenshell.util.element.get_psets(note)["ICT_HostRef"]["Door"]
>>> b.by_guid(door).Name
'1-1'
```

The schema is the building's own, IFC4 here. Pass `schema="IFC4X3_ADD2"` for another. Beside a file in an
older schema than IFC4 it is IFC4.

## GlobalIds that last

A clash report, a comment and a saved selection all hold on to GlobalIds. A part's is made from the
GlobalId of the architect's room and the part's name. So it stays the same when the layout is written again,
when the cabinet moves, when the room is renamed and when the architect issues the building again. A second
hall's cabinet of the same name gets another, so that both halls' files can be open at once.

```pycon
>>> from ictdesign.ifc.beside import beside_id
>>> # A rack's id comes from its name, so it stays the same
>>> name = layout.racks[0].rack.name
>>> beside_id(f"rack:{name}", host.scope) == next(
...     e.GlobalId for e in f.by_type("IfcFurniture") if e.Name == name
... )
True
```

- **Rename a cabinet and it is another cabinet**, with another GlobalId. Keep the names of what is issued.
- **Two options for one hall share GlobalIds** where their names are the same. They are versions of one
  design, to open one at a time.
- **Two designs in one room**, such as the cabling and the security, are opened together. Give the second a
  `scope` of its own: any GlobalId that you keep for it.
- A [floor plan](ifc.md#the-same-ids-on-the-floor-plan) has a part's GlobalId in a file that `write_ifc`
  writes. `beside_id` gives the one in a file beside a building.

## Say what changed

Suppose that the second issue slides the last row 300 mm along and gives up a cabinet:

```pycon
>>> # Move the last row, and take out the first rack
>>> last = layout.racks[-1].group
>>> moved = [replace(r, x_mm=r.x_mm + 300) if r.group == last else r for r in layout.racks]
>>> revised = replace(layout, racks=moved[1:])
```

[`part_changes`](../reference/ifc/beside.md) finds every difference and gives the GlobalId to select the
part by. A part that was removed has the one it had in the earlier file:

```pycon
>>> from ictdesign.ifc.beside import change_counts, part_changes
>>> # What changed between the two
>>> changes = part_changes(layout, revised)
>>> change_counts(changes)
{('rack', 'moved'): 17, ('rack', 'removed'): 1}
>>> for c in changes[:3]:
...     print(c.kind, "|", c.message, "|", c.global_id)
removed | Rack MDA-A-01 is removed. | 0PApbNC79Qhwk1Vocqb0Bq
moved | Rack P03-SPINE2 moves 300 mm east. | 1MJEQsxrTQg99hXvy9Dnbh
moved | Rack P03-SU01-NET moves 300 mm east. | 1$iOQCp_rNfBUua25uBdYy
```

`since` puts the same on the parts in the model, as `ICT_Change`, so that a viewer can color what is new:

```pycon
>>> # Write the next file, with the changes noted in it
>>> _ = write_ifc_beside(revised, "hall-1b.ifc", "building.ifc", since=layout, issued="2026-12-29")
>>> g = ifcopenshell.open("hall-1b.ifc")
>>> last_one = g.by_guid(changes[-1].global_id)
>>> ifcopenshell.util.element.get_psets(last_one)["ICT_Change"]["Description"]
'Rack P03-SU04-GPU3 moves 300 mm east.'
```

The words come from [`spaces.layout_changes`](../reference/spaces/layout_changes.md). They name whole
cabinets, trays and pods, not each section and rod.

## Or write it into the model

Some tools take one file. [`write_ifc_into`](../reference/ifc/into.md) writes the architect's whole model to a
new file with your parts in it:

```pycon
>>> from ictdesign.ifc.into import write_ifc_into
>>> # Write the building again, with the hall in it
>>> done = write_ifc_into(layout, "building-with-hall.ifc", "building.ifc", issued="2026-12-28")
>>> whole = ifcopenshell.open("building-with-hall.ifc")
>>> len(whole.by_type("IfcFurniture")), done.updated, done.removed
(58, 0, 0)
>>> # Every line of the architect's file is still there, as it was
>>> all(str(whole.by_id(e.id())) == str(e) for e in ifcopenshell.open("building.ifc"))
True
```

The file is added to and never written anew, so the openings in the walls, the other stories and what stands
on the site all stay. Your parts are in the building's own schema and units, with the same GlobalIds as in
the file beside it. A measure that the building's project has no unit for, such as a weight, names its own.

Give it the later layout and the file it wrote before, and it brings your parts up to date:

```pycon
>>> # The cabinet that you gave up is gone, and the rest are where they are now
>>> done = write_ifc_into(
...     revised, "building-with-hall-2.ifc", "building-with-hall.ifc", issued="2026-12-29"
... )
>>> whole = ifcopenshell.open("building-with-hall-2.ifc")
>>> len(whole.by_type("IfcFurniture")), done.added
(57, 0)
```

Properties that someone else put on a cabinet stay on it. A name or a place that they changed goes back to the
layout's. It knows your parts by their `IfcOwnerHistory`, which another program may drop when it saves the
file. Your parts are then still updated by GlobalId, but the ones you gave up stay in. Start again from the
architect's own file in that case.

`add_to_ifc` does the same to a model that you have open in IfcOpenShell. A building in IFC2X3 has to have
its layout beside it.

## With one command

`ictutils hall-plan` keeps [each layout it finds](plan-a-hall.md) as JSON, and `ictutils hall-ifc` writes
one beside the building. Save the two layouts of this page the same way:

```pycon
>>> from pathlib import Path
>>> from ictdesign.serialize import dumps
>>> # Save both layouts
>>> _ = Path("layout-1.json").write_text(dumps(layout), encoding="utf-8")
>>> _ = Path("layout-2.json").write_text(dumps(revised), encoding="utf-8")
```

`--since` names the layout that the team has, and `--changes` writes the list for the transmittal, a CSV with
every line. Without them the command only writes the model:

```console
$ ictutils hall-ifc layout-2.json --building building.ifc --since layout-1.json --changes changes.csv -o hall-1.ifc
57 cabinets and 9 pathways on Level 1, Data hall 1 of building.ifc
Since layout-1.json: rack, moved: 17; rack, removed: 1
Change   What changed                           GlobalId
-------  -------------------------------------  ----------------------
removed  Rack MDA-A-01 is removed.              0PApbNC79Qhwk1Vocqb0Bq
moved    Rack P03-SPINE2 moves 300 mm east.     1MJEQsxrTQg99hXvy9Dnbh
moved    Rack P03-SU01-NET moves 300 mm east.   1$iOQCp_rNfBUua25uBdYy
moved    Rack P03-SU01-GPU1 moves 300 mm east.  3W1qcBIqXJJfUo6V7LEGct
moved    Rack P03-SU01-GPU2 moves 300 mm east.  2QYNwu9jTGRf$0R6EUUYHt
moved    Rack P03-SU01-GPU3 moves 300 mm east.  1hTnlpkE5Hzwu_6uVWJNbP
moved    Rack P03-SU02-NET moves 300 mm east.   3iKnUxsenIt8iwr3dC232y
moved    Rack P03-SU02-GPU1 moves 300 mm east.  114$VtaADT1hVVC2RsgW6u
moved    Rack P03-SU02-GPU2 moves 300 mm east.  3fxfg0A9rJeeTzWjbukoxm
moved    Rack P03-SU02-GPU3 moves 300 mm east.  0LgLRuVlvNwOoXGxIgoHpy
8 more lines: --changes writes them all
Written: hall-1.ifc, changes.csv
```

`--whole` writes the building's whole model with the layout in it:

```console
$ ictutils hall-ifc layout-2.json --building building.ifc --whole -o building-with-hall.ifc
57 cabinets and 9 pathways on Level 1, Data hall 1 of building.ifc
In the building's whole model: 975 objects added, 0 updated, 0 removed
Written: building-with-hall.ifc
```

## When the building changes too

Read the hall again from the new file and plan on that. If you only write the old layout beside the new
file, its rooms are looked up by GlobalId, and a room that is gone stops it:

```pycon
>>> # What if the architect's next file has lost the room?
>>> _ = b.remove(b.by_type("IfcSpace")[0])
>>> _ = b.write("building-2.ifc")
>>> write_ifc_beside(layout, "hall-1.ifc", "building-2.ifc")
Traceback (most recent call last):
...
ictdesign.ifc.read.IfcReadError: building-2.ifc doesn't have the room Data hall 1 that this layout was planned in. Read the hall from this file again, or give the file it was read from.
```

A column or a door that moved doesn't stop it, so
[check the layout in the newer model](building-changes.md) first.

## What it doesn't do

- It never changes the architect's own file. Both ways write a new one.
- It has been tested on made-up buildings only, against IfcOpenShell's validator. Open the result in the
  building team's own software before you rely on it.

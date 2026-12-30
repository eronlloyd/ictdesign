---
index: 325
group: "Spaces and data halls"
summary: "a building drawn in IngeTrazo, its racks and trays designed in Python, and both back in one IngeTrazo model for renderings and IFC, updated in place when the design changes."
---

# Fit out a building drawn in IngeTrazo

[IngeTrazo](https://ingetrazo.com) is good at the building: walls, a roof, doors and the picture you
show a client. ictdesign is good at what goes in it: racks, trays and the rules they must meet. This
recipe takes a building from one to the other and back:

1. IngeTrazo exports the building as IFC.
2. You design the fit-out in Python, in the rooms of that file.
3. The fit-out goes back into the same IngeTrazo model, beside the building.

Nothing is drawn twice, and when the design changes, only the fit-out does. For parts to place by
hand, see [Build an IngeTrazo component library](ingetrazo-library.md).

## Export the building

In IngeTrazo, give each object its BIM class: the walls `IfcWall`, the slab `IfcSlab`, the doors
`IfcDoor`. Draw each room as a solid of class `IfcSpace` and name it. Then export the model as IFC.

Do this before the fit-out is in the model, or IngeTrazo exports the fit-out too. This page uses a
small made-up building, [equipment-shelter.ifc](../blog/files/equipment-shelter.ifc), that
IngeTrazo 0.6.6 exported.

## Read it

[`site_from_ifc`](../reference/ifc/site.md) reads the floor, its rooms, and the walls, doors and
lights to stay clear of. IngeTrazo writes a room's name but not what it is for, so say that with
`kinds`:

```pycon
>>> from ictdesign.ifc import site_from_ifc
>>> # Read the building, and say what the room is for
>>> site = site_from_ifc("equipment-shelter.ifc", kinds={"Equipment room": "equipment-room"})
>>> [(room.name, room.kind) for room in site.spaces]
[('Equipment room', 'equipment-room')]
>>> # What is in the way
>>> [k.name for k in site.floor.keepouts]
['Wall south', 'Wall north', 'Wall west', 'Wall east', 'Door D1', 'Light L1']
```

## Design the fit-out

Give the design a name of its own, which tells it from another design for the same floor, and name
the floor, which IngeTrazo doesn't. Three cabinets and a runway go in, and the layout checks itself
against the building:

```pycon
>>> from ictdesign.spaces.floor import Pathway, floor_plan
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Fill it with three racks and a runway
>>> site.name = "Shelter fit-out"
>>> site.floor.name = "Ground floor"
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> def place(name, x_mm):
...     site.place(Rack(cabinet, name=name), x_mm, -2600, facing="south", space=site.spaces[0])
>>> for name, x_mm in (("R1", 1800), ("R2", 2400), ("R3", 3000)):
...     place(name, x_mm)
>>> runway = ((300, -2065), (5700, -2065))
>>> site.pathways.append(Pathway("Runway", runway, elevation_mm=2300, product="generic:runway-12"))
>>> # An empty list: nothing is in the way
>>> site.check()
[]
>>> d = floor_plan(site, title="Equipment shelter")
```

<!-- output: d as ingetrazo-shelter-plan.svg -->
![Plan of the shelter: its walls, door D1 at the southwest, three cabinets R1 to R3 in a row facing south, and the runway over them from wall to wall](images/ingetrazo-shelter-plan.svg)

The plan's y runs south from the building's own origin, so a place inside the building has a
negative y.

## Write only what you added

The walls are already in the IngeTrazo model. [`added_parts`](../reference/ifc/model.md) leaves out
everything that was read from the building's file and keeps the rest at its place:

```pycon
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.igz import write_igz
>>> from ictdesign.ifc.model import added_parts
>>> from ictdesign.ifc.view import model_view
>>> # Keep only what we added
>>> whole = ifc_model(site)
>>> fit_out = added_parts(whole)
>>> [e.name for e in whole.elements if e not in fit_out.elements]
['Wall south', 'Wall north', 'Wall west', 'Wall east', 'Door D1', 'Light L1']
>>> # Send that back
>>> write_igz(fit_out, "shelter-fit-out.igz")
>>> d = model_view(fit_out)
```

<!-- output: d as ingetrazo-shelter-fit-out.svg -->
![The fit-out alone in 3D: three cabinets under a ladder runway on its supports, with no building around them](images/ingetrazo-shelter-fit-out.svg)

## Bring it into IngeTrazo

Open the building in IngeTrazo and choose **File ▸ Import**, then *shelter-fit-out.igz*. The fit-out
comes in as one component, held by its own origin. Click the model's origin to put it where it was
designed. Racks and trays are groups in it, and each object has its IFC class.

Now render it, or export the model as IFC: the file has the building and the fit-out. The building's
objects keep the GlobalIds they had; the fit-out's objects get new ones each time it is imported or
reloaded. IngeTrazo writes a class that it doesn't know, such as a tray
fitting, as an `IfcBuildingElementProxy` with the class in its *ObjectType*.

## Change the design

Add a cabinet and write the same file again:

```pycon
>>> # Add a rack later, and send the new file
>>> place("R4", 3600)
>>> site.check()
[]
>>> write_igz(added_parts(ifc_model(site)), "shelter-fit-out.igz")
```

In IngeTrazo, right click the fit-out and choose *Reload*. It stays where you placed it.

If the building changes, export it again without the fit-out, and run the same Python on the new
file. A wall that moved into a cabinet's way then shows up in `site.check()`.

## An IFC building in IngeTrazo

IngeTrazo 0.6.6 can't import IFC. To bring an architect's file in, read it with the geometry kernel,
which cuts the doors and other openings out of the walls, and write that:

```pycon
>>> from ictdesign.ifc.read import read_ifc
>>> # The whole building as an IngeTrazo file
>>> building = read_ifc("equipment-shelter.ifc", kernel=True)
>>> write_igz(building, "equipment-shelter.igz")
>>> len(building.elements), len(building.spaces)
(8, 1)
```

This reads one story, the file's first unless you name another with `story`. Its objects become plain shapes: a wall
has its holes, but is no longer a wall you can stretch.

## Learn more

- [Export a layout to IFC](ifc.md)
- [One hall of a building](one-hall.md)
- [Build a rack from its parts](fitted-racks.md)

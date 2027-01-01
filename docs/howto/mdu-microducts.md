---
index: 167
group: "Pathways"
summary: "microducts through an apartment building: riser tube cables opened on each floor, a tube through the open framing to every home, the holes in the studs checked, and one home's fiber replaced after the walls are closed"
---

# Put a microduct in every home of an apartment building

The best time to give every home a path is while its walls are open. An empty microduct costs little then. Fiber
is blown in when someone moves in, and when it is damaged or too small it comes out the same way and new fiber
goes in. Nobody opens a wall.

[`pathways.mdu`](../reference/pathways/mdu.md) lays out a sample building of this kind, a multi-dwelling unit
(MDU), from a few numbers. This one has four floors of eight homes along a corridor:

```pycon
>>> from ictdesign.ifc.mdu import mdu_elements
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.draw.styles import builtin_style
>>> from ictdesign.pathways.mdu import Mdu, check
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> # Four floors of eight homes
>>> building = Mdu(floors=4, homes=8)
>>> check(building)
[]
>>> # A 3D view of some of the parts
>>> def view(parts, **options):
...     model = ifc_model(Layout(Floor("Building", rect(0, 0, 1000, 1000))))
...     model.spaces, model.elements = [], parts
...     return model_view(model, labels=False, **options)
>>> whole = view(
...     mdu_elements(building, lines_mm=40),
...     azimuth_deg=-30,
...     elevation_deg=12,
...     style=builtin_style("ifc"),
... )
```

<!-- output: whole as mdu-building.svg -->
![Four see-through floors with a riser at one end, tubes along each corridor and a framed partition in every home](images/mdu-building.svg)

The fiber enters at a hub on the first floor. Two riser tube cables climb the closet wall, and each serves two
floors. From the closet a microduct for each home runs over the corridor ceiling, through the corridor wall and
down a framed partition to its outlet. The tubes are drawn as thick orange lines here, to show at this size.

## Open the riser on each floor

A riser tube cable is not cut where it passes a floor. In a box on the wall its oversheath comes off, the
microducts for that floor turn out to couplers, and the rest go by whole:

```pycon
>>> # The risers, and the tubes that leave each on every floor
>>> for riser in building.risers:
...     print(riser.name, riser.product.label, [len(o.tubes) for o in riser.openings])
R1 Riser tube cable, 19-way 8.5/6 mm [8, 8]
R2 Riser tube cable, 19-way 8.5/6 mm [8, 8]
>>> # One floor, with only the parts at the box
>>> one_floor = mdu_elements(Mdu(floors=1), homes=(), slabs=False)
>>> box = view(
...     [p for p in one_floor if p.key != "mdu:hub" and not p.key.startswith("tube:D-")],
...     azimuth_deg=60,
...     elevation_deg=15,
... )
```

<!-- output: box as mdu-box.svg -->
![An open box on a wall: a riser enters from below, eight tubes turn out of it and up into couplers](images/mdu-box.svg)

Every tube turns round at least the radius its maker gives. In this layout that lets a box join 12 microducts, so
`Mdu` refuses more homes on a floor.

## Bore the studs before the drywall

The partition in each home needs a hole wherever its microduct crosses a plate or a stud.
[`spaces.framing`](../reference/spaces/framing.md) finds them:

```pycon
>>> # The holes in one home's wall
>>> wall, holes = building.walls["102"]
>>> for hole in holes:
...     print(f"{hole.member}: {hole.dia_mm:.1f} mm")
stud 3: 25.4 mm
stud 4: 25.4 mm
top plate: 25.4 mm
>>> # The parts of one home
>>> def home(number, boards=""):
...     parts = mdu_elements(building, homes=(number,), slabs=False, boards=boards)
...     drop = f"tube:D-{number}"
...     return [p for p in parts if p.key.startswith("framing") or p.key == drop]
>>> open_wall = view(home("102"), azimuth_deg=60, elevation_deg=15)
```

<!-- output: open_wall as mdu-wall-open.svg -->
![A framed partition without its boards: a microduct comes in over it, down through the top plate and across two studs to an outlet box](images/mdu-wall-open.svg)

A 1 in hole through the middle of a 2x4 leaves 1-1/4 in of wood on each side, which is just enough for a drywall
screw to miss the tube. Off the middle, the check asks for a steel plate, or for another hole:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.spaces.framing import check as check_holes
>>> # A hole too near the edge of a stud
>>> for off_mm in (6, 20):
...     moved = replace(holes[0], off_mm=off_mm)
...     print(check_holes(wall, [moved])[0].message)
Partition 102, stud 3: the hole for D-102 is 25.7 mm from the edge, under 31.8 mm. Put a steel plate over it before the board goes on.
Partition 102, stud 3: the hole for D-102 is 11.7 mm from the edge, under 15.9 mm. Bore it nearer the middle.
```

Then the boards go on, and only the outlet shows:

```pycon
>>> # The same wall, closed
>>> closed_wall = view(home("102", boards="both"), azimuth_deg=60, elevation_deg=15)
```

<!-- output: closed_wall as mdu-wall-closed.svg -->
![The same partition with its boards on: only the opening of the outlet box is left](images/mdu-wall-closed.svg)

## Blow the fiber in, and replace it later

`network` is the building as a [blown fiber network](blown-fiber.md), with a cable to each home. The schedule is
what the crew labels:

```pycon
>>> from ictdesign.pathways.blown_fiber import schedule, spares
>>> # Each home's way from the hub
>>> net = building.network
>>> for label, start, end, length_m, _, cable, fibers in schedule(net)[8:11]:
...     print(f"{label}: {start} to {end}, {length_m} m, {cable}, {fibers} fibers")
R1:9 > D-201:1: Hub to Home 201, 16.7 m, F-201, 4 fibers
R1:10 > D-202:1: Hub to Home 202, 16.7 m, F-202, 4 fibers
R1:11 > D-203:1: Hub to Home 203, 25.7 m, F-203, 4 fibers
>>> # Tubes left for later
>>> len(spares(net))
6
```

A year later home 203 needs 12 fibers. The old cable is blown out and a new one in. Only that line of the
schedule changes. The tubes, the couplers and the wall stay as they are:

```pycon
>>> from ictdesign.pathways import blown_fiber
>>> # Give one home a larger cable
>>> cables = tuple(replace(c, fibers=12, od_mm=4.2) if c.name == "F-203" else c for c in net.cables)
>>> after = replace(net, cables=cables)
>>> blown_fiber.check(after)
[]
>>> # Only that home changes
>>> [new[2] for old, new in zip(schedule(net), schedule(after)) if new != old]
['Home 203']
```

## Order the parts

```pycon
>>> from ictdesign.pathways.mdu import bom
>>> # What to order
>>> for quantity, unit, _, name, _ in bom(building):
...     print(f"{quantity:>6g} {unit:<5}{name}")
    14 m    Riser tube cable, 19-way 8.5/6 mm
 842.5 m    Riser microduct 8.5/6 mm
1013.1 m    Micro cable, 4 fibers, 3.9 mm
    32 each Straight coupler, 8.5/6 mm
    12 each End cap, 8.5/6 mm
     6 each Enclosure connector, 19-way, 8.5/6 mm
    32 each Enclosure connector, single, 8.5/6 mm
    64 each Divisible duct seal, 8.5/6 mm, cable 3.9 mm
     4 each Distribution box, 20 x 20 x 7 in
```

The lengths follow the lines as drawn, with no slack. Add what your crew leaves in each box and behind each
outlet. Every tube cable goes into a box through an *enclosure connector*, and one that carries on to the floor above
takes a second. Each cable has a *duct seal* at both ends, which keeps dust and water out of its microduct.

## What this leaves out

- The building is a sample: straight corridor, equal homes, no plan of the rooms.
- Every hole through a rated floor or wall needs a listed firestop system. See
  [Take cables through a wall](cable-sleeves.md).
- The rules for holes are for wood studs, and need validation by a person, as every figure from a maker does.

# A sample project: an apartment building

A wall is open for a few weeks and closed for fifty years. A microduct put in during those weeks is a path that lasts as long
as the wall. The fiber in it can be pulled out and replaced as often as anyone likes, and nobody cuts drywall.

This page works one such project through: four floors, eight homes on each, along a corridor. Builders call it a multi-dwelling
unit, or MDU. [`pathways.mdu`](../../../../reference/pathways/mdu.md) lays it out from those numbers.

## Decide the paths

1. **One tube to every home**, from a closet on its floor to an outlet in its living room.
2. **Risers.** A tube cable from the hub on the first floor up through the closets, with a tube for every home and some to spare.
3. **A box on each floor**, where that floor's tubes leave the riser and join the tubes to the homes.

```pycon
>>> from ictdesign.pathways.mdu import Mdu, check
>>> # Four floors of eight homes, with the usual sizes
>>> building = Mdu(floors=4, homes=8)
>>> check(building)
[]
>>> # Each riser, and how many tubes leave it on each of its floors
>>> for riser in building.risers:
...     print(riser.name, riser.product.label, [len(o.tubes) for o in riser.openings])
R1 Riser tube cable, 19-way 8.5/6 mm [8, 8]
R2 Riser tube cable, 19-way 8.5/6 mm [8, 8]
```

Two 19-ways, each for two floors. A fault in one leaves half the building on.

```pycon
>>> from ictdesign.draw.styles import builtin_style
>>> from ictdesign.ifc.mdu import mdu_elements
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> # A 3D view, without the room itself or labels
>>> def look(parts, **options):
...     # Start from an empty model, and put only the building's parts in it
...     model = ifc_model(Layout(Floor("Building", rect(0, 0, 1000, 1000))))
...     model.spaces, model.elements = [], parts
...     return model_view(model, labels=False, **options)
>>> parts = mdu_elements(building, lines_mm=40)
>>> view = look(parts, azimuth_deg=-30, elevation_deg=12, style=builtin_style("ifc"))
```

<!-- output: view as apartments.svg -->
![Four see-through floors with a riser at one end, tubes along each corridor and a framed partition in every home](images/apartments.svg)

## Open the riser on each floor

The jacket comes off in the box. Eight tubes turn out of the riser into couplers, and the others go on up without a joint. Every
turn keeps the radius the maker gives, and that is what sets the size of the box:

```pycon
>>> # One floor without its homes, to see the box where tubes leave the riser
>>> floor = mdu_elements(Mdu(floors=1), homes=(), slabs=False)
>>> box = [p for p in floor if p.key != "mdu:hub" and not p.key.startswith("tube:D-")]
>>> view = look(box, azimuth_deg=60, elevation_deg=15)
```

<!-- output: view as apartments-box.svg -->
![An open box on a wall: a riser enters from below, eight tubes turn out of it and up into couplers](images/apartments-box.svg)

## Go through the framing

Now the wall. The tube comes over the ceiling, down through the top plate and across the studs to the outlet box:

```pycon
>>> # The holes drilled in the framing of one home's wall
>>> wall, holes = building.walls["102"]
>>> for hole in holes:
...     print(f"{hole.member}: {hole.dia_mm:.1f} mm")
stud 3: 25.4 mm
stud 4: 25.4 mm
top plate: 25.4 mm
>>> # One home's wall and its tube, with or without the boards
>>> def home(boards=""):
...     parts = mdu_elements(building, homes=("102",), slabs=False, boards=boards)
...     return [p for p in parts if p.key.startswith("framing") or p.key == "tube:D-102"]
>>> view = look(home(), azimuth_deg=60, elevation_deg=15)
```

<!-- output: view as apartments-wall-open.svg -->
![A framed partition without its boards: a microduct comes in over it, down through the top plate and across two studs to an outlet box](images/apartments-wall-open.svg)

- **Bore in the middle of the stud.** A drywall screw reaches about an inch and a quarter in. Where less wood than that is
  left, put a steel plate over the hole.
- **Ask for the framing model early.** A set for coordination often shows walls as layers, with no studs in it. The studs are in the
  structural engineer's model or the framing contractor's, and by the time the boards go on it is too late to find out.
- **Keep the holes small.** A bearing stud may lose less than a partition's. The framer has the last word.
- **Turn wide.** The tube bends round its own radius between the plate and the stud, never against an edge.
- **Work before the insulation**, and after the plumber and the electrician, who take the straight ways.

```pycon
>>> from dataclasses import replace
>>> from ictdesign.spaces.framing import check as check_holes
>>> # Move one hole off center, and the check says what is wrong
>>> print(check_holes(wall, [replace(holes[0], off_mm=6)])[0].message)
Partition 102, stud 3: the hole for D-102 is 25.7 mm from the edge, under 31.8 mm. Put a steel plate over it before the board goes on.
```

## Test it, then close the wall

Blow a sponge and then a ball through every tube, hold it at pressure, cap both ends and write its number on both. Take a
picture of the open wall with a tape in it. A crushed tube found today takes ten minutes. Found next year, it takes a wall.

```pycon
>>> view = look(home("both"), azimuth_deg=60, elevation_deg=15)
```

<!-- output: view as apartments-wall-closed.svg -->
![The same partition with its boards on: only the opening of the outlet box is left](images/apartments-wall-closed.svg)

## Blow the fiber in, and change it later

A family moves into home 203, and four fibers go in from the hub. Some years later the home needs twelve. The old cable is
blown out and the new one in, through the same tube:

```pycon
>>> from ictdesign.pathways.blown_fiber import check as check_fiber, schedule
>>> # Swap one home's 4-fiber cable for a 12-fiber one, in the same tube
>>> before = building.network
>>> cables = [replace(c, fibers=12, od_mm=4.2) if c.name == "F-203" else c for c in before.cables]
>>> after = replace(before, cables=tuple(cables))
>>> check_fiber(after)
[]
>>> # Print only the paths that changed
>>> for old, new in zip(schedule(before), schedule(after)):
...     if new != old:
...         print(f"{new[0]}: {new[2]}, {old[-1]} fibers, then {new[-1]}")
R1:11 > D-203:1: Home 203, 4 fibers, then 12
```

One line of the schedule changes. The wall, the box and the neighbors' fiber stay as they are.

The parts to order are in [Put a microduct in every home of an apartment building](../../../../howto/mdu-microducts.md).

## What the drawing still has to say

- The listed firestop system for every floor and rated wall, tested with this tube cable.
- Which walls bear load, and what may be bored in them.
- Who owns the tubes, the hub and the fiber, and who may open the boxes.

---

The building is made up. Sources: [`data/framing.toml`](../../../../reference/data/framing.md) for holes in studs and
[`data/microducts.toml`](../../../../reference/data/microducts.md) for the tubes.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

# A full route, with fiber from outside

The building is the one from the other parts: from the end of an equipment room, over a duct, round a column, round two
corners, through a two hour wall and up through the slab. The [tray](../tray/full-route.md) is already there. Now fiber has to
come from another building, 240 m away, to two cabinets on the floor above, with room to grow.

## Two routes

1. **The tubes' route** is the tray's. It is 26.9 m long, and it turns a good deal.
2. **The fiber's route** is one path from the other building to the cabinet, through three tubes.

## Measure the tubes' route

| Move | Turns |
| --- | --- |
| Over the duct | Four of 45° |
| Round the column | Four of 45° |
| Two corners | Two of 90° |
| Up the riser and away | Two of 90° |

```pycon
>>> # The duct, the column, two corners and the riser
>>> turns_deg = 4 * 45 + 4 * 45 + 2 * 90 + 2 * 90
>>> turns_deg
720
```

That is four times what one pull through conduit may have. A tube cable is laid in the tray from the side, so it doesn't
mind. The fiber is blown round them all, and the path is short enough for that.

## Choose the tube cable

The tray's fittings turn on a 12 in radius. Start with a 7-way:

```pycon
>>> from ictdesign.pathways.blown_fiber import Network, Tube, check
>>> from ictdesign.pathways.microducts import Product
>>> from ictdesign.units import in_to_mm
>>> # The tube cable from the entrance to the room above, by its number of ways
>>> def inside(name, ways, jacket="riser"):
...     return Tube(
...         name,
...         # "fp" is a cable of several tubes; 8.5-6 is a tube's outside and inside diameter in mm
...         Product.make("fp", ways, microduct="8.5-6", jacket=jacket),
...         "Entrance",
...         "TR-2",
...         26.9,
...         space="riser",
...         turns_deg=turns_deg,
...         # The tightest turn on the route: the tray's 12 in fittings
...         tightest_mm=in_to_mm(12),
...     )
>>> for problem in check(Network((inside("T1", 7),))):
...     print(problem.message)
T1 turns round 304.8 mm, tighter than the 406.4 mm it may be held to: use wider fittings, or fewer microducts in each tube cable.
```

Either the tray gets wider fittings, or the tube cable gets smaller. The tray is there already, so two 4-ways go in:

```pycon
>>> # Two smaller cables bend tightly enough
>>> check(Network((inside("T1", 4), inside("T2", 4))))
[]
```

That is eight paths, and a fault in one cable leaves four.

## Join the paths

Outside, a 4-way in the ground. At the entrance, gas blocks. On the floor above, single plenum tubes to the cabinets:

```pycon
>>> from ictdesign.pathways.blown_fiber import Blown, Join
>>> # A 4-way in the ground, and single tubes ("md") to the cabinets
>>> yard = Product.make("fp", 4, microduct="8.5-6")
>>> single = Product.make("md", microduct="8.5-6", jacket="plenum")
>>> net = Network(
...     tubes=(
...         Tube("OSP", yard, "Building B", "Entrance", 240, space="outdoor"),
...         inside("T1", 4),
...         inside("T2", 4),
...         Tube("D1", single, "TR-2", "A01", 18, space="plenum"),
...         Tube("D2", single, "TR-2", "A02", 21, space="plenum"),
...     ),
...     joins=(
...         # ("OSP", 1) is tube 1 of cable OSP; a gas block seals the joint
...         Join("Entrance", ("OSP", 1), ("T1", 1), "gas-block"),
...         Join("Entrance", ("OSP", 2), ("T2", 1), "gas-block"),
...         Join("TR-2", ("T1", 1), ("D1", 1)),
...         Join("TR-2", ("T2", 1), ("D2", 1)),
...     ),
...     cables=(
...         # A 24-fiber cable, 3.9 mm across, blown in from the first tube of its path
...         Blown("F-01", 3.9, "Building B", "A01", ("OSP", 1), fibers=24),
...         Blown("F-02", 3.9, "Building B", "A02", ("OSP", 2), fibers=24),
...     ),
... )
>>> check(net)
[]
>>> from ictdesign.pathways.blown_fiber_views import diagram
>>> lines = diagram(net)
```

<!-- output: lines as full-route-paths.svg -->
![Two paths with fiber from Building B to cabinets A01 and A02, and the spare paths outside and inside](images/full-route-paths.svg)

The two cables run in different tube cables inside, one in each. Outside they share one, so a digger still takes both. If the two
have to fail apart, give them two trenches.

## Add it to the tray

```pycon
>>> from ictdesign.pathways.tray import calculate
>>> # Both 4-ways in the tray, with a cable of 0.012 kg/m in every tube
>>> tubes = net.tubes[1].product.line(2, cable_kg_per_m=4 * 0.012)
>>> held = calculate("nec", "ladder", 304.8, 101.6, [tubes])
>>> print(f"{held.fill_pct:.0f}% of the 12 in ladder")
3% of the 12 in ladder
```

## Count it

```pycon
>>> from ictdesign.pathways.blown_fiber import bom, spares
>>> for quantity, unit, part, name, sort in bom(net):
...     print(f"{quantity:g} {unit} {name}")
240 m FuturePath 4-way 8.5/6 mm
53.8 m Riser tube cable, 4-way 8.5/6 mm
39 m Plenum microduct 8.5/6 mm
572.8 m Micro cable, 24 fibers, 3.9 mm
2 each Gas block connector, 8.5/6 mm
2 each Straight coupler, 8.5/6 mm
16 each End cap, 8.5/6 mm
>>> # Paths with no cable in them yet
>>> print(len(spares(net)), "paths to spare")
8 paths to spare
```

## The schedule

The crew labels from this, and the owner keeps it. An empty tube nobody can find is no use:

```pycon
>>> from ictdesign.pathways.blown_fiber import schedule
>>> for path, a, b, length_m, turns, cable, fibers in schedule(net):
...     print(f"{path}: {a} to {b}, {length_m:g} m, {cable}")
OSP:1 > T1:1 > D1:1: Building B to A01, 284.9 m, F-01
OSP:2 > T2:1 > D2:1: Building B to A02, 287.9 m, F-02
OSP:3: Building B to Entrance, 240 m, spare
OSP:4: Building B to Entrance, 240 m, spare
T1:2: Entrance to TR-2, 26.9 m, spare
T1:3: Entrance to TR-2, 26.9 m, spare
T1:4: Entrance to TR-2, 26.9 m, spare
T2:2: Entrance to TR-2, 26.9 m, spare
T2:3: Entrance to TR-2, 26.9 m, spare
T2:4: Entrance to TR-2, 26.9 m, spare
```

## What the drawing still has to say

- The listed firestop system at the wall and at the slab, and that it was tested with tube cable.
- Where the couplers are, and how a person reaches them.
- The micro cable by maker and part number, since its diameter was checked and another's was not.
- The tests before handover: each path blown clear, a ball or a sponge passed through, and pressure held.

---

The building, the distances and the cable are made up.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

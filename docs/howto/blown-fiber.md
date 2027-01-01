---
index: 164
group: "Pathways"
summary: "blown fiber through microducts: a tube cable chosen by the space it runs in, laid in a tray like any cable, paths followed through couplers from end to end, each cable checked in its tube, and the spares and parts counted."
---

# Plan blown fiber through microducts

A microduct is a small smooth tube. It goes in empty, and fiber is blown through it later with compressed
air. A tube cable holds several in one jacket, so a pathway built today carries fiber nobody has ordered
yet. [`pathways.microducts`](../reference/pathways/microducts.md) has the tubes, and
[`pathways.blown_fiber`](../reference/pathways/blown_fiber.md) the paths through them.

## Choose the tube cable

The space decides the jacket: riser between floors, plenum above a ceiling that carries air, HDPE only
outdoors. Here is a seven-way tube cable for a plenum, with a 3.9 mm cable in one of its tubes:

```pycon
>>> from ictdesign.pathways.blown_fiber_views import section
>>> from ictdesign.pathways.microducts import Product, check_jetting
>>> # Seven tubes in one cable; 8.5-6 is a tube's outside and inside diameter in mm
>>> seven = Product.make("fp", 7, microduct="8.5-6", jacket="plenum")
>>> # Draw it with a 3.9 mm cable in tube 2
>>> cut = section(seven, cables={2: 3.9})
```

<!-- output: cut as blown-fiber-section.svg -->
![A tube cable cut across: one microduct in the middle and six around it in a rounded hexagon, with a cable in one of them](images/blown-fiber-section.svg)

A tube cable isn't round. Its oversheath follows the tubes, so a seven-way is a rounded hexagon and a two-way
an oval. The dashed circle is the diameter its maker gives, the one that counts in a tray or a conduit. Indoor
tubes come in one color, so they are told apart by number. Outdoors they follow the fiber
color code:

```pycon
>>> from ictdesign.pathways.blown_fiber_views import sections
>>> shapes = sections(
...     [Product.make("fp", ways, microduct="8.5-6") for ways in (2, 3, 4, 7, 12, 24)], columns=3
... )
```

<!-- output: shapes as blown-fiber-shapes.svg -->
![Six tube cables at one scale: an oval, a rounded triangle, a rounded square and three larger bundles, their tubes in the fiber color code](images/blown-fiber-shapes.svg)

A cable is matched to its tube by diameter. Too large, and the air can't carry it; too small, and it
buckles. The usual range is 50 to 75%:

```pycon
>>> # A cable needs room for the air, but not too much
>>> for od_mm in (2.5, 3.9, 5.0):
...     found = check_jetting(od_mm, "8.5-6")
...     print(f"{od_mm} mm: {found.ratio:.0%}, {found.status}")
2.5 mm: 42%, low
3.9 mm: 65%, ok
5.0 mm: 83%, high
```

## Lay it in a tray

A tube cable fills and loads a tray as any cable does. `Product.line` gives it as one, with the weight of
the fiber that will be blown in:

```pycon
>>> from ictdesign.pathways.tray import calculate
>>> # Six of these cables in a tray, allowing for the fiber to come
>>> tubes = seven.line(6, cable_kg_per_m=7 * 0.012)
>>> print(f"{tubes.od_mm:.1f} mm across, {tubes.weight_kg_per_m:.2f} kg/m each")
26.9 mm across, 0.42 kg/m each
>>> tray = calculate("nec", "ladder", 304.8, 101.6, [tubes])
>>> print(f"{tray.fill_pct:.0f}% full")
11% full
>>> print(f"Pull it round no less than {tubes.min_bend_radius_mm:.0f} mm")
Pull it round no less than 610 mm
```

That bend radius is the one to watch. It is several times a patch cord's, and more than many tray fittings
have. Check it before you choose the turns.

## Lead some of the tubes elsewhere

A tube cable can be opened anywhere along its way. Slit the oversheath back, cut the microducts that leave and
lead them off. The others go by in one piece. `peel` does that to a run, and refuses a turn tighter than the
microduct allows:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.tubes import tube_elements
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.tube_runs import TubeRun, peel
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> # Open the cable 300 mm along, and turn tubes 2 and 3 down out of it
>>> outdoor = Product.make("fp", 7, microduct="8.5-6")
>>> run = TubeRun("T1", outdoor, ((0, 0, 2700), (1200, 0, 2700)))
>>> run, out = peel(run, 300, (2, 3), ((560, 0, 2700), (560, 0, 2200)))
>>> [tube.name for tube in out]
['T1:2', 'T1:3']
>>> # Start from an empty model, and put only the tubes in it
>>> model = ifc_model(Layout(Floor("Run", rect(0, 0, 1200, 500))))
>>> model.spaces, model.elements = [], tube_elements([run, *out])
>>> opened = model_view(model, elevation_deg=30, labels=False)
```

<!-- output: opened as blown-fiber-opened.svg -->
![An orange tube cable opened in the middle: two tubes turn down out of it and five go on](images/blown-fiber-opened.svg)

[Put a microduct in every home of an apartment building](mdu-microducts.md) uses this on every floor.

## Join the path

This network runs from another building to two cabinets. At the entrance the outdoor tube cable meets the
riser one through a gas block, which keeps gas and water out of the building. At the telecommunications room
two microducts go on to the cabinets.

```pycon
>>> from ictdesign.pathways.blown_fiber import Blown, Join, Network, Tube, check, path
>>> # Outdoors to the entrance, up to the room, then one tube to each cabinet
>>> yard = Tube(
...     "OSP", Product.make("fp", 4, microduct="8.5-6"), "Building A", "Entrance", 240, space="outdoor"
... )
>>> trunk = Tube(
...     "T1",
...     Product.make("fp", 7, microduct="8.5-6", jacket="riser"),
...     "Entrance",
...     "TR-1",
...     60,
...     space="riser",
... )
>>> single = Product.make("md", microduct="8.5-6", jacket="riser")
>>> net = Network(
...     tubes=(
...         yard,
...         trunk,
...         Tube("T2", single, "TR-1", "A01", 25),
...         Tube("T3", single, "TR-1", "A02", 27),
...     ),
...     joins=(
...         Join("Entrance", ("OSP", 1), ("T1", 1), "gas-block"),
...         Join("TR-1", ("T1", 1), ("T2", 1)),
...         Join("TR-1", ("T1", 2), ("T3", 1)),
...     ),
...     cables=(
...         Blown("F-01", 3.9, "Building A", "A01", ("OSP", 1), fibers=24),
...         Blown("F-02", 3.9, "Entrance", "A02", ("T1", 2), fibers=12),
...     ),
... )
>>> # From one end of a path to the other, through every joint
>>> way = path(net, ("T2", 1))
>>> print(way.label, way.length_m)
OSP:1 > T1:1 > T2:1 325.0
>>> # An empty list: every path is whole and every cable fits
>>> check(net)
[]
```

The fiber in that path is one piece, 325 m long, with no splice where the tubes meet.

```pycon
>>> from ictdesign.pathways.blown_fiber_views import diagram
>>> lines = diagram(net)
```

<!-- output: lines as blown-fiber-paths.svg -->
![Each path from end to end: two with a cable, in color, and eight spares, dashed](images/blown-fiber-paths.svg)

Leave out the gas block, or blow in a cable that is too large, and the check says so:

```pycon
>>> from dataclasses import replace
>>> # Leave out the gas block, and blow in too thick a cable
>>> wrong = replace(
...     net,
...     joins=(Join("Entrance", ("OSP", 1), ("T1", 1)), *net.joins[1:]),
...     cables=(replace(net.cables[0], od_mm=5.0), net.cables[1]),
... )
>>> for problem in check(wrong):
...     print(problem.message)
OSP, microduct 1 and T1, microduct 1 meet at Entrance, where the path comes in from outdoors: use a gas block there, not a straight coupler.
F-01 takes 83.3 % of the diameter of its 8.5/6 mm microduct, too large for the air to carry it: use a larger microduct or a smaller cable.
```

## Count the spares and the parts

The empty paths are the growth you have already paid to install. Each is capped at both ends:

```pycon
>>> from ictdesign.pathways.blown_fiber import bom, spares
>>> # Paths with no cable in them yet
>>> print(len(spares(net)), "spare paths")
8 spare paths
>>> for quantity, unit, _, name, _ in bom(net):
...     print(f"{quantity:>5g} {unit:<5}{name}")
  240 m    FuturePath 4-way 8.5/6 mm
   60 m    Riser tube cable, 7-way 8.5/6 mm
   52 m    Riser microduct 8.5/6 mm
  325 m    Micro cable, 24 fibers, 3.9 mm
   87 m    Micro cable, 12 fibers, 3.9 mm
    1 each Gas block connector, 8.5/6 mm
    2 each Straight coupler, 8.5/6 mm
   16 each End cap, 8.5/6 mm
```

`hardware` counts what holds and seals the tubes. Here the microducts meet in a distribution box at TR-1, and a seal
closes each end of every cable:

```pycon
>>> from ictdesign.pathways.blown_fiber import hardware
>>> for quantity, unit, _, name, _ in hardware(net, boxes=["TR-1"]):
...     print(f"{quantity:>5g} {unit:<5}{name}")
    1 each Enclosure connector, 7-way, 8.5/6 mm
    2 each Enclosure connector, single, 8.5/6 mm
    4 each Divisible duct seal, 8.5/6 mm, cable 3.9 mm
```

Give it `panels` for the places where microducts end in a panel, and `brackets` for those where they end in rows on a
wall.

`schedule` gives the same network as rows for the crew that labels the tubes. For a tube cable that follows a
route through trays, `Tube.along` takes its length and turns from the route: see
[Route cables through tray, conduit and J-hooks](guide-lines.md).

Every figure for a tube comes from one maker's documents and needs validation. Only the 8.5/6 mm size has
indoor jackets on file.

# Turns, joints, walls and floors

## Turns

A tube cable is stiff, and it has two bend radii: a larger one while it is being pulled, and a smaller one once it lies held
in place. Set against the fittings a tray is sold with, it is often the tube that decides:

```pycon
>>> from ictdesign.pathways.microducts import Product
>>> from ictdesign.units import in_to_mm
>>> # How tightly each cable may turn, and the tray fitting that respects it
>>> for ways in (1, 4, 7, 12, 24):
...     tube = Product.make("md" if ways == 1 else "fp", ways, microduct="8.5-6", jacket="riser")
...     held, pulled = tube.spec.bend_supported_mm, tube.spec.bend_unsupported_mm
...     # The smallest fitting that is wide enough
...     made = next(r for r in (12, 24, 36, 48) if in_to_mm(r) >= held - 0.1)
...     print(f"{ways}-way: {held:.0f} mm held, {pulled:.0f} mm while pulled, so a {made} in fitting")
1-way: 76 mm held, 178 mm while pulled, so a 12 in fitting
4-way: 305 mm held, 508 mm while pulled, so a 12 in fitting
7-way: 406 mm held, 660 mm while pulled, so a 24 in fitting
12-way: 508 mm held, 838 mm while pulled, so a 24 in fitting
24-way: 813 mm held, 1346 mm while pulled, so a 36 in fitting
```

- **Lay it in from the side**, and it needs the smaller radius. Pull it round the corner, and it needs the larger.
- **Two small tube cables turn tighter than one large one.** Two 4-ways follow a 12 in fitting that a 7-way can't.
- **The fiber feels every turn.** The tube cable may be laid, but the cable inside is blown round all of them. Use fewer and wider
  turns than the tray would need for ordinary cable.
- **No sharp offsets** at boxes and ends. A kinked tube is a blocked one.

## Up, over and under

The same fittings that take the tray over a duct take the tube cable with it: [Elevation](../tray/elevations.md). At a riser, clamp
the tube cable at each floor with a cushioned clamp, not a tight one. Squeeze a tube and its bore goes out of round.

## Joints and branches

A path can cross any number of tube cables, because a coupler carries it from one to the next. So a branch is made by joining,
not by splicing. This network has a 7-way from the entrance to a telecommunications room, and there two tubes go on:

```pycon
>>> from ictdesign.pathways.blown_fiber import Join, Network, Tube, check, paths
>>> # One 7-way riser, and a single tube to each of two rooms
>>> trunk = Product.make("fp", 7, microduct="8.5-6", jacket="riser")
>>> one = Product.make("md", microduct="8.5-6", jacket="plenum")
>>> net = Network(
...     tubes=(
...         Tube("T1", trunk, "Entrance", "TR-1", 60, space="riser"),
...         Tube("T2", one, "TR-1", "Room 12", 25, space="plenum"),
...         Tube("T3", one, "TR-1", "Room 14", 31, space="plenum"),
...     ),
...     # Join tubes 1 and 2 of the riser to the rooms' tubes
...     joins=(Join("TR-1", ("T1", 1), ("T2", 1)), Join("TR-1", ("T1", 2), ("T3", 1))),
... )
>>> check(net)
[]
>>> # The first three paths, end to end
>>> for way in paths(net)[:3]:
...     print(way.label, way.length_m)
T1:1 > T2:1 85.0
T1:2 > T3:1 91.0
T1:3 60.0
```

Not every tube has to end in the room. A tube cable can be opened anywhere on its way: slit the jacket back, cut only the
tubes that leave, and lead them off. The others go by whole, with no joint in them. `peel` opens a run like that, and
refuses a turn tighter than the tube allows:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.tubes import tube_elements
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.tube_runs import TubeRun, peel
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> # Open the cable 300 mm along, and turn tubes 2 and 3 down out of it
>>> run = TubeRun("T1", Product.make("fp", 7, microduct="8.5-6"), ((0, 0, 2700), (1200, 0, 2700)))
>>> run, out = peel(run, 300, (2, 3), ((560, 0, 2700), (560, 0, 2200)))
>>> model = ifc_model(Layout(Floor("Run", rect(0, 0, 1200, 500))))
>>> model.spaces, model.elements = [], tube_elements([run, *out])
>>> view = model_view(model, elevation_deg=30, labels=False)
```

<!-- output: view as opened.svg -->
![A tube cable opened in the middle: two tubes turn down out of it, and five go on](images/opened.svg)

- **Say which tubes leave, by number,** on the drawing and at both ends. The rest of a cut tube, past the opening, is empty
  for good: cap it, or use it for another path.
- **Put the opening in a box**, or cover it. The tubes have no jacket there.
- **Put couplers where a person can reach them**, in a box or a tray, never above a closed ceiling.
- **Join like to like.** The bores have to match, or the cable's tip catches on the step.
- **Cut square and clean inside.** Then test the path with air before any fiber is ordered.

## At the building entrance

An outdoor jacket may not run on into the building, and what is in the ground may bring gas and water. Both end at the
entrance: change to an indoor tube cable, through a gas block. The code allows a short length of outdoor cable inside in some
spaces, which the check leaves to you.

```pycon
>>> # Outdoor cable used in a riser, on purpose
>>> yard = Product.make("fp", 4, microduct="8.5-6")
>>> wrong = Network(
...     tubes=(
...         Tube("OSP", yard, "Hand hole 3", "Entrance", 180, space="outdoor"),
...         Tube("T1", yard, "Entrance", "TR-1", 60, space="riser"),
...     ),
...     joins=(Join("Entrance", ("OSP", 1), ("T1", 1)),),
... )
>>> for problem in check(wrong):
...     print(problem.message)
T1 runs through a riser, and its jacket is HDPE: use riser or plenum.
OSP, microduct 1 and T1, microduct 1 meet at Entrance, where the path comes in from outdoors: use a gas block there, not a straight coupler.
```

An unused tube is an open pipe into the building, so cap it at both ends on the day it goes in.

## Through a rated wall or floor

- Take the tube cable through in **a sleeve or a firestop device** as any cable: [Penetrations](../tray/penetrations.md).
- It is plastic, and it is hollow. The listed system has to name **this tube cable**, or innerduct, and not only solid cables.
- An empty tube is a path for smoke. The end caps matter here too.

## Bonding

Most tube cables have no metal in them, so there is nothing to bond. An **armored** one has: bond its armor at the entrance, as
for any armored cable.

---

Sources: Dura-Line, *Enterprise* brochure (7.2023), for couplers and gas blocks; NFPA 70, 300.21 and Article 770; ANSI/TIA-607;
[`data/duraline.toml`](../../../../reference/data/duraline.md) and [`pathways.blown_fiber`](../../../../reference/pathways/blown_fiber.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

# Design guides

A design guide takes one system from its first ideas to a finished design, over several pages. It
explains the concepts and the vocabulary, works through each decision with its reasons, and draws
the result. Every number and drawing is made by code on the page that you can run and change.

## The guides

### [Designing an NVIDIA H100 cluster](h100-cluster/index.md)

A scalable unit of 31 DGX H100 systems and 248 GPUs, from the fundamentals to the last fiber cord,
then grown to four units and 1,016 GPUs.

[![One DGX H100 scalable unit: 31 nodes in eight racks, eight leaves and four
spines](h100-cluster/images/scalable-unit.svg)](h100-cluster/index.md)

- [Cluster fundamentals](h100-cluster/fundamentals.md): what a cluster is, [what each key component
  does](h100-cluster/components.md) and [the scalable unit](h100-cluster/scalable-unit.md).
- [The compute fabric](h100-cluster/compute-fabric.md) and [the other three
  networks](h100-cluster/other-networks.md).
- [Racks, power and cooling](h100-cluster/racks.md), [the hall and its cable
  routes](h100-cluster/hall.md), and [optics and cabling](h100-cluster/cabling.md).
- [The cable assembly catalog](h100-cluster/cable-catalog.md), with a specification sheet for each
  part number and a PDF to download.
- [From one SU to four](h100-cluster/scaling.md).

### [Designing a GB300 NVL72 cluster](gb300-cluster/index.md)

A scalable unit of eight liquid-cooled racks and 576 GPUs, where the whole rack is the computer:
its weight, power, water and fiber, then grown to sixteen units and 9,216 GPUs.

[![How a rack-scale cluster is nested: a tray, a rack of 72 GPUs, a scalable unit of eight racks and
a cluster of sixteen units](gb300-cluster/images/cluster-levels.svg)](gb300-cluster/index.md)

- [Cluster fundamentals](gb300-cluster/fundamentals.md): scale-up, scale-out and why the rack became
  the computer, [what each key component does](gb300-cluster/components.md) and [the scalable
  unit](gb300-cluster/scalable-unit.md).
- [The compute fabric](gb300-cluster/compute-fabric.md) and [the other
  networks](gb300-cluster/other-networks.md).
- [The rack and its power](gb300-cluster/rack.md), [liquid cooling](gb300-cluster/cooling.md), and
  [the hall, its pipes and its cable routes](gb300-cluster/hall.md).
- [Optics, cords and their catalog](gb300-cluster/cabling.md), with a PDF to download.
- [From one SU to sixteen](gb300-cluster/scaling.md).

### [Designing a telecommunications room](telecom-room/index.md)

The room that connects an office floor of 84 outlets: its cables, trays, rack, power and addresses,
then repeated up a building of five levels.

[![How the cabling is nested: a desk with two jacks, a row of nine desks, a floor of 84 outlets on
one room, and a building of four such floors](telecom-room/images/building-levels.svg)](telecom-room/index.md)

- [Telecommunications room fundamentals](telecom-room/fundamentals.md): why every floor has a room,
  [what each key component does](telecom-room/components.md) and [the floor as a building
  block](telecom-room/building-block.md).
- [The floor and its outlets](telecom-room/floor.md), [pathways and
  firestop](telecom-room/pathways.md) and [the room](telecom-room/room.md).
- [The rack and its power](telecom-room/rack.md), [the switches and the
  addresses](telecom-room/network.md) and [testing](telecom-room/testing.md).
- [Cables, cords and their catalog](telecom-room/cabling.md), with a PDF to download.
- [From one floor to a building](telecom-room/scaling.md).

### [Designing a PON for a neighborhood](pon-neighborhood/index.md)

A passive optical network for a town of 500 homes and businesses, from the central office to the
front door: splitters, light, streets, poles or ducts, addresses and tests.

[![How the network is nested: a terminal, a splitter, a serving area and a neighborhood of four
hubs](pon-neighborhood/images/network-levels.svg)](pon-neighborhood/index.md)

- [PON fundamentals](pon-neighborhood/fundamentals.md): how homes share one fiber, [what each key
  component does](pon-neighborhood/components.md) and [the serving
  area](pon-neighborhood/serving-area.md).
- [The network on the streets](pon-neighborhood/network.md), [the loss
  budget](pon-neighborhood/loss-budget.md) and [the hub and the splices](pon-neighborhood/hub.md).
- [Poles or ducts](pon-neighborhood/outside-plant.md), [speeds and
  addresses](pon-neighborhood/addresses.md) and [testing](pon-neighborhood/testing.md).
- [Cables, cords and their catalog](pon-neighborhood/cabling.md), with a PDF to download.
- [From one neighborhood to a town](pon-neighborhood/scaling.md).

### [Designing cable pathways](cable-pathways/index.md)

Tray, conduit, J-hooks, fiber raceway and microducts, taught the same way: the same questions, the same obstacles and the same route, and how to
change from one to another.

[![A ladder and a line of J-hooks that change to conduits over a closed ceiling and back
again](cable-pathways/images/closed-ceiling.svg)](cable-pathways/index.md)

- [Choosing between them](cable-pathways/choosing.md), [common obstacles, worked through](cable-pathways/obstacles.md), and
  [transitions](cable-pathways/transitions.md): how many conduits carry a tray's cables across a closed ceiling.
- [Cable tray](cable-pathways/tray/index.md): ladder, basket and solid, [every fitting](cable-pathways/tray/fittings.md),
  [weight limits](cable-pathways/tray/strength.md) and [bonding](cable-pathways/tray/splicing.md), and [one floor with
  three trays](cable-pathways/tray/worked-design.md).
- [Conduit](cable-pathways/conduit/index.md): [every part](cable-pathways/conduit/parts.md), [arrays that turn
  together](cable-pathways/conduit/turns.md), [pull boxes](cable-pathways/conduit/branches.md) and
  [supports](cable-pathways/conduit/supports.md).
- [J-hooks](cable-pathways/j-hooks/index.md): [every hook](cable-pathways/j-hooks/parts.md), [count and
  load](cable-pathways/j-hooks/sizing.md), [fasteners](cable-pathways/j-hooks/supports.md) and [why they can't climb a
  wall](cable-pathways/j-hooks/elevations.md).
- [Fiber raceway](cable-pathways/raceway/index.md): [every part](cable-pathways/raceway/parts.md) of the two common kits, the
  sizes, and the turns that are made.
- [Microducts for blown fiber](cable-pathways/microducts/index.md): tubes laid once, and fiber blown through them later.
- [What holds it all up](cable-pathways/ceilings.md): the structure, grids of strut and the ceilings makers sell.
- One route four times: in [tray](cable-pathways/tray/full-route.md), [conduit](cable-pathways/conduit/full-route.md),
  [J-hooks](cable-pathways/j-hooks/full-route.md) and [raceway](cable-pathways/raceway/full-route.md).

### [Power and cooling for a dense hall](power-cooling/index.md)

A hall of liquid-cooled racks, from its load to a layout that can be powered and cooled, and what the
cooling units cost, counted in pods.

[![One rack's energy: power in through a busway, heat out by liquid and by
air](power-cooling/images/energy-path.svg)](power-cooling/index.md)

- [Power and cooling fundamentals](power-cooling/fundamentals.md) and [the load](power-cooling/load.md).
- [Busways over a row](power-cooling/busways.md) and [how many cooling
  units](power-cooling/cooling-units.md).
- [The price of cooling, in pods](power-cooling/price-in-pods.md): eight pods fit, and five or six can be
  cooled.

### [Designing an animation](animation/index.md)

One finished drawing, a new link in an equipment room, made into an animation that explains it: what moves, for how
long, and where people look.

[![Animated: a cable draws itself through a tray between two cabinets, light runs along it and both link lights turn
green](animation/images/finished.svg)](animation/index.md)

- [What motion is for](animation/fundamentals.md), [the story](animation/story.md) and [the drawing it ends
  on](animation/drawing.md).
- [The workbench's timeline](animation/workbench-timeline.md), where a part moves because you drag it, and its
  [Animation page](animation/workbench.md), where you draw on the design: [the
  marks](animation/workbench-marks.md), [steps and time](animation/workbench-steps.md) and [your
  agent](animation/workbench-agent.md).
- [Choosing the motion](animation/motions.md), [the pace](animation/pace.md) and [leading the
  eye](animation/attention.md).
- [The steps kept as data](animation/steps.md), [motion that everyone can follow](animation/everyone.md) and [where it
  plays](animation/outputs.md).
- [A first draft put right](animation/review.md), [the finished animation](animation/finished.md) and a [quick
  reference](animation/quick-reference.md).

## Which page do you need?

| You want to | Read |
| --- | --- |
| Learn a topic and design a whole system | A design guide |
| Do one task with the library | A [how-to guide](../../howto/index.md) |
| Look up a value or a rule at your desk or on site | A [reference sheet](../reference-sheets.md) |
| Know what a function takes and returns | The [API reference](../../reference/index.md) |

---

© 2026 ictdesign.dev · CC BY 4.0

# From one SU to four

A bigger cluster is the same scalable unit again, up to a point. This page grows the design to four
SUs and 1,016 GPUs, shows what repeats and what doesn't, checks that the cords still reach, and
lists the decisions to make before the first rack is bolted down.

## What the numbers do

```pycon
>>> from ictdesign.network.rail import by_su, fabric_counts, superpod
>>> print("SUs  nodes   GPUs  leaves  spines  links  transceivers")
SUs  nodes   GPUs  leaves  spines  links  transceivers
>>> # Count the fabric at each size
>>> for sus in (1, 2, 3, 4):
...     c = fabric_counts(superpod("dgx-h100", sus))
...     links = c.node_links + c.spine_links
...     print(
...         f"{sus:3} {c.nodes:6} {c.nodes * 8:6,} {c.leaves:7} {c.spines:7} {links:6,} {c.modules:13,}"
...     )
  1     31    248       8       4    508           508
  2     63    504      16       8  1,020         1,020
  3     95    760      24      16  1,532         1,532
  4    127  1,016      32      16  2,044         2,044
```

The leaves grow with the SUs, eight at a time. The spines don't: 4, 8, 16, 16. An even spread of
each leaf's 32 uplinks needs a number of spines that divides 32, so three SUs take 16 spines where
12 would have had enough ports.

The node count is one short of a multiple of 32 each time, because one fabric manager serves the
whole cluster.

## The fabric at four SUs

```pycon
>>> from ictdesign.network.topology import group
>>> from ictdesign.schematic.models import from_topology
>>> # Four units, drawn one box per group
>>> d = from_topology(group(superpod("dgx-h100", 4), by_su))
```

<!-- output: d as fabric-four-sus.svg -->
![The compute fabric of four scalable units: 16 spines over the eight leaves of each SU, 32 nodes under each of the first three and 31 with the fabric manager under the fourth, with links and fibers between switch tiers](images/fabric-four-sus.svg)

Between any leaf and any spine there are now 2 links instead of 8. That is the catch in growing:
**going from 4 spines to 16 moves cords that are already in service**. Each leaf still has 32
uplinks, but three quarters of them have to end at a new spine.

## The hall at four SUs

Four copies of [the hall's](hall.md) twelve racks stand in a square, with the 16 spines in two racks
of their own in the center. Trays join everything:

```pycon
>>> from ictdesign.spaces.clearances import clearance
>>> from ictdesign.spaces.floor import (
...     Floor,
...     Grid,
...     Layout,
...     Pathway,
...     RackGroup,
...     RackRole,
...     Structure,
...     rect,
... )
>>> from ictdesign.spaces.hall import Containment
>>> from ictdesign.spaces.racks import Rack, RackType
>>> cabinet = RackType(
...     "Cabinet, 48U, 800 × 1200 mm",
...     48,
...     outer_width_mm=800,
...     outer_height_mm=2286,
...     outer_depth_mm=1200,
... )
>>> roles = {
...     "CR": RackRole("compute", "Compute", "#6250d6"),
...     "NR": RackRole("network", "Leaves", "#1baf7a"),
...     "MR": RackRole("management", "Management", "#2a78d6"),
...     "SR": RackRole("storage", "Storage", "#eda100"),
...     "SP": RackRole("spines", "Spines", "#0b6e4f"),
... }
>>> outline = rect(0, 0, 19200, 15600)
>>> hall = Layout(Floor("Hall 1", outline, ceiling_mm=4500, grids=(Grid(),), structure=Structure(12.0)))
>>> # Place one cabinet by name, with its role and the space it needs
>>> def place(name, x, y, facing, group=None):
...     return hall.place(
...         Rack(cabinet, name=name),
...         x,
...         y,
...         facing=facing,
...         group=group,
...         role=roles[name[:2]],
...         clearance=clearance("generic-cold-aisle"),
...     )
>>> # {0} becomes the number of the scalable unit
>>> row_a = "CR-{0}1 CR-{0}2 NR-{0}1 MR-{0}1 CR-{0}3 CR-{0}4"
>>> row_b = "CR-{0}5 CR-{0}6 NR-{0}2 SR-{0}1 CR-{0}7 CR-{0}8"
>>> # The corner where each of the four units starts
>>> corners = ((2400, 2400), (12000, 2400), (2400, 9600), (12000, 9600))
>>> for su, (x0, y0) in enumerate(corners, 1):
...     for row, names, y, facing in (("A", row_a, y0, "north"), ("B", row_b, y0 + 2400, "south")):
...         group = RackGroup(f"su{su}-{row}", f"SU{su}-{row}")
...         for i, name in enumerate(names.format(su).split()):
...             _ = place(name, x0 + 800 * i, y, facing, group)
...     hall.containment.append(Containment(f"su{su}-A", f"su{su}-B", "hot"))
>>> spines = RackGroup("spines", "Spines")
>>> # The spines stand in the middle, between the units
>>> _ = place("SP-01", 8800, 7200, "south", spines), place("SP-02", 9600, 7200, "south", spines)
>>> # A tray over each row, and a backbone across them all
>>> hall.pathways += [
...     Pathway(f"Row {n}", ((2400, y), (16800, y)), 600)
...     for n, y in enumerate((3000, 5400, 10200, 12600), 1)
... ]
>>> hall.pathways += [
...     Pathway("Backbone", ((9600, 3000), (9600, 12600)), 600),
... ]
>>> len(hall.racks), hall.check()
(50, [])
```

NVIDIA's reference architecture puts four SUs in fewer racks, 38, by gathering the leaves, storage
switches and management of all four. This arrangement keeps each SU whole, so any one can be built,
tested and handed over by itself.

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> from ictdesign.spaces.walls import WallOpening, plan_shapes, walls
>>> # Take the trays off the plan while it is drawn, then put them back
>>> trays, hall.pathways = hall.pathways, []
>>> d = floor_plan(hall, title="Hall 1: four H100 scalable units", clearances=False)
>>> door = WallOpening(4, 2400, 2700, name="Door 1", leaves=2, hinge="start", swing="out")
>>> _ = d.add(*plan_shapes(walls(hall.floor.outline), [door]))
>>> hall.pathways = trays
```

<!-- output: d as hall-four-sus.svg -->
![Floor plan of a hall with four scalable units, each two rows of six cabinets over its own hot aisle, and two spine racks in the center](images/hall-four-sus.svg)

## Does it still reach?

Every leaf has a link to every spine, so the longest leaf-to-spine cord is the one that decides
whether multimode optics still work:

```pycon
>>> from ictdesign.spaces.routes import route
>>> at = {placed.rack.name: placed for placed in hall.racks}
>>> # The route from every leaf rack to each spine rack, with 3 m of slack
>>> lengths = {
...     (leaf, spine): route(hall, at[leaf], at[spine], slack_m=3).length_m
...     for leaf in at
...     for spine in ("SP-01", "SP-02")
...     if leaf.startswith("NR")
... }
>>> (leaf, spine), longest_m = max(lengths.items(), key=lambda item: item[1])
>>> leaf, spine, longest_m
('NR-11', 'SP-01', 17.026)
```

It does, with room to spare, because the spines stand in the middle. Put them in a corner or in
another room and the longest path would grow by the length of the hall.

## Power

```pycon
>>> from ictdesign.spaces.racks import device_type
>>> # 127 nodes, at the most each one draws
>>> nodes_kw = 127 * device_type("nvidia-dgx-h100").maximum_draw / 1000
>>> f"{nodes_kw:,.1f} kW for the nodes alone"
'1,295.4 kW for the nodes alone'
```

Network, storage and management come on top, then cooling and losses. At this size the building's
supply, generators and heat rejection are the longest lead items, and they are the reason a second
SU so often waits. Use [Plan a data center](../../../howto/planning.md) for the whole facility,
which starts from a system and a number of SUs as this guide does.

## Decide on day one

| Decision | Why it can't wait |
| --- | --- |
| **How many SUs, at most?** | It sets the number of spines, and the size of everything shared |
| **Where will all the spines stand?** | Reserve the racks in the middle now, even if they stay empty |
| **Install the final spines at once?** | 16 from the start cost more now, and spare every later move of a cord |
| **Patch panels or direct cords to the spines?** | Panels let you move a cord at the panel rather than through the trays |
| **Tray width for all the SUs** | A tray over working racks is hard to replace |
| **Power and cooling: built, or room left?** | Empty space for a switchboard is cheap; adding one later without it isn't |

## Past four

Four SUs fill this design. Each of the 16 spines has 64 ports, and four SUs use all 1,024. NVIDIA's
tables go on to 8 SUs with more spines, then to 16 with a third layer of *core* switches above them.
Every switch layer adds cords, delay and transceivers, so it is worth asking then whether one larger
cluster is better than two.

The generations after this one put 72 GPUs in a rack and cool them with water. [Designing a GB300
NVL72 cluster](../gb300-cluster/index.md) takes one through the same steps.

## Sources

NVIDIA's DGX H100 [network
fabrics](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/network-fabrics.html)
page, for the counts at each size. The hall is this guide's own.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.

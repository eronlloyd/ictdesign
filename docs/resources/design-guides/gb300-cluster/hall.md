# The hall, its pipes and its cable routes

Sixteen places hold one scalable unit: eight NVL72 racks, two cooling units and six racks for
everything else. This page places them so that the pipes, the power and the fiber don't fight for
the same space, then routes every fiber cord through the trays.

## The room and the rows

The hall is this guide's own. Two rows stand back to back over a contained hot aisle, which is 1.8 m
wide here because the coolant hoses, manifolds and busbar are all at the rear of the racks. Each row
starts with its cooling unit and has four NVL72 racks around the network racks they use:

```pycon
>>> from ictdesign.spaces.clearances import clearance
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, RackRole, Structure, rect
>>> from ictdesign.spaces.hall import Containment
>>> from ictdesign.spaces.racks import Rack, RackType
>>> # Every cabinet is 48U and 1,200 mm deep; the width and weight vary
>>> def cabinet(model, width_mm, weight_kg):
...     return RackType(
...         model,
...         48,
...         outer_width_mm=width_mm,
...         outer_height_mm=2495,
...         outer_depth_mm=1200,
...         mounting_depth_mm=1000,
...         weight_kg=weight_kg,
...     )
>>> # A role (its color on the plan) and a cabinet for each name's prefix
>>> kinds = {
...     "CR": (RackRole("compute", "NVL72", "#6250d6"), cabinet("NVL72 rack", 600, 1497)),
...     "CD": (RackRole("cooling", "Cooling unit", "#5b9bd5"), cabinet("In-row CDU", 900, 1500)),
...     "NR": (RackRole("network", "InfiniBand", "#1baf7a"), cabinet("Cabinet", 800, 700)),
...     "ER": (RackRole("ethernet", "Ethernet", "#0b6e4f"), cabinet("Cabinet", 800, 700)),
...     "MR": (RackRole("management", "Management", "#2a78d6"), cabinet("Cabinet", 800, 700)),
...     "SR": (RackRole("storage", "Storage", "#eda100"), cabinet("Cabinet", 800, 1000)),
... }
>>> rows = (
...     ("A", "CD-01 CR-01 CR-02 NR-01 ER-01 CR-03 CR-04 SR-01", 2400, "north"),
...     ("B", "CD-02 CR-05 CR-06 NR-02 MR-01 CR-07 CR-08 SR-02", 5400, "south"),
... )
>>> # Lay out the hall for a given floor rating, in kN/m²
>>> def lay_out(floor_kn_m2):
...     outline = rect(0, 0, 10200, 9000)
...     floor = Floor("SU-1", outline, ceiling_mm=5000, structure=Structure(floor_kn_m2))
...     hall = Layout(floor, name="SU-1")
...     for row, names, y, facing in rows:
...         group, x = RackGroup(f"row-{row.lower()}", row), 2100
...         for name in names.split():
...             # The first two letters of the name choose the cabinet
...             role, kind = kinds[name[:2]]
...             hall.place(
...                 Rack(kind, name=name),
...                 x,
...                 y,
...                 facing=facing,
...                 group=group,
...                 role=role,
...                 clearance=clearance("generic-cold-aisle"),
...             )
...             x += kind.outer_width_mm
...     # Close the aisle between the two rows as a hot aisle
...     hall.containment = [Containment("row-a", "row-b", "hot")]
...     return hall
>>> # Try a floor rated 12 kN/m² first
>>> weak = lay_out(12).check()
>>> len(weak), weak[1].message
(10, "CR-01: 20.4 kN/m² over its footprint is more than the floor's 12 kN/m².")
```

The floor that carried the [H100 racks](../h100-cluster/hall.md) doesn't carry these. Ten places are
too heavy for it: the eight NVL72 racks and the two cooling units. A structural engineer may spread
the load with steel plates or frames, but the plain answer is a stronger floor. A concrete slab on
the ground does it easily, and this guide asks for 25 kN/m²:

```pycon
>>> # A floor rated 25 kN/m² holds the racks
>>> hall = lay_out(25)
>>> hall.check()
[]
```

## The plan

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> from ictdesign.spaces.walls import WallOpening, plan_shapes, walls
>>> # Draw the plan, then add the walls with a double door
>>> d = floor_plan(hall, dimensions=True, title="SU-1: one GB300 NVL72 scalable unit")
>>> door = WallOpening(
...     4, width_mm=2400, height_mm=3000, name="Door 1", leaves=2, swing="out", hinge="start"
... )
>>> _ = d.add(*plan_shapes(walls(hall.floor.outline), [door]))
```

<!-- output: d as hall-plan.svg -->
![Floor plan of the hall: two rows of a cooling unit, four NVL72 racks and three other racks each, over a contained hot aisle 1.8 m wide, with cold aisles outside them, double doors in the west wall and every dimension](images/hall-plan.svg)

The doors are 2.4 m wide and 3 m high because an NVL72 rack arrives upright, 2.5 m tall and with 1.5
tonnes on its wheels. Doors, lifts and corridors all the way from the dock have to be as large.

## Who gets which height

Above the racks, three trades want the same space. Settle the levels before anyone hangs anything:

| Height of the underside | What runs there | Why there |
| --- | --- | --- |
| 2.7 m, over the front of each row | Fiber trays | Cords drop at the front of the racks, where the ports are |
| 3.1 m, over the back of each row | Busways | Power comes down at the rear, clear of the trays that cross below |
| 3.6 m, over the hot aisle | Coolant pipes | Hoses join at the rear, and nothing electrical is underneath |

If the building has a raised floor, the pipes go under it and this becomes much easier. If not, keep
them over the hot aisle, never over a busway, with a drip tray below every joint.

## Every fiber cord

[The compute fabric](compute-fabric.md) showed that the first leaf of each rail serves racks 1 to 4,
which are row A here. So the four first leaves stand in NR-01, in the middle of row A, and the four
second ones in NR-02. Each network rack also has two of the four spines:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, fill_plan, route_cables
>>> # Every bundle between racks: network, from, to and cords
>>> links = []
>>> for n in range(1, 9):
...     links.append(("compute", f"CR-0{n}", "NR-01" if n <= 4 else "NR-02", 18 * 4))
...     links.append(("ethernet", f"CR-0{n}", "ER-01", 18 * 2))
>>> links.append(("compute", "NR-01", "NR-02", 2 * 4 * 2 * 18))  # leaves to the other rack's spines
>>> links += [("ethernet", storage, "ER-01", 64) for storage in ("SR-01", "SR-02")]
>>> links.append(("ethernet", "MR-01", "ER-01", 2 * 24))
>>> in_rack = {"compute": 2 * 4 * 2 * 18, "ethernet": 272}  # leaf to spine in the same rack
>>> # The cords of each network, between racks and inside them
>>> {net: sum(c for name, _, _, c in links if name == net) + within for net, within in in_rack.items()}
{'compute': 1152, 'ethernet': 736}
```

Those are the totals of the two fabrics, 1,152 links in the compute fabric and 736 in the Ethernet.
The cord is 3 mm thick, and 3 m of slack is allowed for its two ends:

```pycon
>>> # A tray over each row, and one that joins them
>>> hall.pathways = [
...     Pathway("Tray A", ((2100, 2600), (9900, 2600)), 300),
...     Pathway("Tray B", ((2100, 6400), (9900, 6400)), 300),
...     Pathway("Cross", ((4700, 6400), (4700, 2600)), 300),
... ]
>>> cables = [
...     Cable(f"{net} {a} to {b}", a, b, CableLine("MPO cord", 3.0, count, 0.009), slack_m=3)
...     for net, a, b, count in links
... ]
>>> # Route the cords, and find the longest
>>> plan = route_cables(hall, cables)
>>> longest = max(plan.cables, key=lambda c: c.length_m)
>>> longest.cable.name, round(longest.length_m, 1)
('ethernet SR-02 to ER-01', 13.5)
>>> # How full each stretch of tray is
>>> for s in plan.segments:
...     print(f"{s.key}: {s.count} cords, {s.fill_pct:.1f} %, {s.status}")
pathway:Tray A:1:1: 216 cords, 5.1 %, ok
pathway:Tray A:1:2: 472 cords, 11.1 %, ok
pathway:Tray B:1:1: 216 cords, 5.1 %, ok
pathway:Tray B:1:2: 328 cords, 7.7 %, ok
pathway:Cross:1: 544 cords, 12.8 %, ok
>>> d = fill_plan(hall, plan, title="SU-1: tray fill, both fiber fabrics")
```

<!-- output: d as tray-fill.svg -->
![The hall with its trays shaded by fill: a tray over the front of each row and a cross tray between the network racks, with the count of cords in each stretch](images/tray-fill.svg)

A tray is usually filled to no more than a quarter when it is new, and the fullest here is about half
of that. The trays are 300 mm wide for a second reason. A wider tray needs a wider tee where it
meets another, and the cross tray's tees are right over the network racks. With 600 mm trays, a tee
would cover the place where the cords have to leave the tray, and no route would join NR-01 to
NR-02.

## The section

The busways and pipes go in at their heights, and the check is run again with them:

```pycon
>>> from ictdesign.spaces.floor import Keepout
>>> from ictdesign.spaces.hall import SectionLine, section
>>> # Busways higher up, over the back of each row
>>> hall.pathways += [
...     Pathway(f"Busway {row}", ((2100, y), (9900, y)), 250, 3100, service="power", depth_mm=200)
...     for row, y in (("A", 3300), ("B", 5700))
... ]
>>> hall.floor.keepouts.append(
...     Keepout("Coolant pipes", rect(2100, 4200, 5700, 600), "plumbing", 3600, 3900)
... )
>>> # An empty list: nothing collides
>>> hall.check()
[]
>>> # Cut the hall across both rows
>>> d = section(hall, SectionLine("A", (3300, 1200), (3300, 7800)))
```

<!-- output: d as hall-section.svg -->
![Section across the two rows: racks 2,495 mm high either side of the contained hot aisle, a tray over the front of each row, a busway over the back of each, the coolant pipes over the aisle and the ceiling at 5,000 mm](images/hall-section.svg)

## Sources

The rack's size and weight are from HPE's
[QuickSpecs](https://www.hpe.com/us/en/collaterals/collateral.a50009244enw.html), with the depth of
1,200 mm from Lenovo's [product
guide](https://lenovopress.lenovo.com/lp2357-lenovo-nvidia-gb300-nvl72-rack-scale-ai), which lists
an extension frame. The weights of the other cabinets and the size of the cooling unit are
allowances. The tray fill is TIA-569 and BICSI practice, pending validation in the library.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.

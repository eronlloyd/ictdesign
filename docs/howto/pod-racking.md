---
index: 123
group: "Pathways"
summary: "racking that stands on the floor over a pod, holds every tray at its full rated load and frames the aisle containment: its checks, the load under each post, a drawing, and its parts."
---

# Carry a pod's trays on racking

Trays most often hang from the building. Where the structure above can't take them, or nobody may drill
into it, they can stand on the floor instead, on **racking** like a warehouse's: steel posts beside the
cabinets, joined by beams both ways at each tray tier. The same frame can carry the roof and doors of a
[contained aisle](close-the-aisles.md).

[`supports.racking`](../reference/supports/racking.md) models the racking and checks its steel.
[`pathways.racking`](../reference/pathways/racking.md) puts it up in a layout.

## Start with the pod

This one has two rows of eight cabinets that face each other across a cold aisle, each with a tray over it.
Halfway along each row a gap of 120 mm between cabinets leaves room for a post:

```pycon
>>> from ictdesign.spaces.containment import close_aisles
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Two rows of eight cabinets, with an aisle between
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> racks = []
>>> for name, y, facing in (("Row 1", 2000, "south"), ("Row 2", 4270, "north")):
...     row = RackGroup(name.lower().replace(" ", "-"), name)
...     for i in range(8):
...         x = 2000 + 600 * i + (120 if i > 3 else 0)
...         rack = Rack(cabinet, name=f"R{name[-1]}-{i + 1:02d}")
...         racks.append(PlacedRack(rack, x, y, facing, row))
>>> room = Layout(Floor("Hall", rect(0, 0, 9000, 7500), ceiling_mm=4000), racks=racks)
>>> # Close the aisle, and put a tray over each row
>>> room = close_aisles(room, "cold")
>>> for name, y in (("Row 1 tray", 2535), ("Row 2 tray", 4805)):
...     room.pathways.append(
...         Pathway(name, ((1800, y), (7050, y)), product="generic:ladder-24x4", elevation_mm=2600)
...     )
```

## Put up the racking

A `Racking` is a grid: posts where the lines `xs_mm` and `ys_mm` cross, and the height of the top of the
beams at each level. Here a line of posts stands at the front and the back of each row, at its ends and in
its gap. The trays rest on the first level. The second is for trays to come. `plate_mm` is the size of the
plate under each post, along the row and then across it, narrow enough here to fit between the cabinets:

```pycon
>>> from ictdesign.pathways.racking import check_racking, put_up
>>> from ictdesign.supports.racking import Racking
>>> # A frame round both rows: where its posts and beams stand
>>> frame = Racking(
...     "Pod 1",
...     xs_mm=(1940, 4460, 6980),
...     ys_mm=(2050.8, 3019.2, 4320.8, 5289.2),
...     levels_mm=(2600, 3000),
...     post="hss-4x4x1/4",
...     beam="hss-3x3x3/16",
...     plate_mm=(101.6, 250),
... )
>>> # Stand it in the room
>>> pod = put_up(room, frame)
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> d = floor_plan(pod)
```

<!-- output: d as pod-racking-plan.svg -->
![Two rows of cabinets facing a contained cold aisle, with dark square posts at the rows' ends and in the gap halfway along each, and dashed beams between them overhead](images/pod-racking-plan.svg)

Each post is now a keepout on the floor, so [walks](pods-and-trays.md) and
[equipment routes](equipment-routes.md) go round it, and the trays rest on the beams in place of
[trapezes](pathway-assemblies.md).

## Check it at the trays' full rated load

`check_racking` loads every tray to its full rating at its support span, whatever cables are planned, and
adds the trays, the steel, and the containment's roof and doors. A beam between two others takes more than
half the tray on either side of it, because the tray runs on over it, and it is checked for that:

```pycon
>>> # Is it strong enough?
>>> [(steel, result)] = check_racking(pod)
>>> result.problems
()
>>> # Each check against its limit
>>> for c in result.checks:
...     print(f"{c.kind:<8}{c.value:>7g} of {c.limit:g} {c.unit}")
bending   470.1 of 6131 N·m
sag        0.22 of 4.03 mm
post        1.9 of 100 %
sway        0.6 of 15 mm
joint     347.5 of 4329 N·m
```

The joint's limit is lower than the beam's own. A beam welded to the side of a hollow post bends the post's
thin wall before it bends itself, and by how much depends on both tubes (ANSI/AISC 360, chapter K).

There are no diagonal braces, because they would shut the aisles. The frame stands by its rigid joints, so
it is also checked against swaying. Each line of posts is pushed sideways with 2 % of the load it carries,
and the sway includes what the load itself adds once the frame leans. That 2 % and the
sway and sag limits are our own choices, in [`data/racking.toml`](../reference/data/racking.md) with the
other factors and their sources. They all need validation.

A tray counts at the rating typical of its kind, and `result.ratings` says which. The maker of the trays
you buy may rate them higher, above all with supports this close together. Give that figure instead:

```pycon
>>> [(r.pathway, r.kg_per_m, r.given) for r in result.ratings]
[('Row 1 tray', 74.4, False), ('Row 2 tray', 74.4, False)]
>>> # The maker's own rating, twice as high here
>>> [(_, stronger)] = check_racking(pod, rated_kg_per_m={"Row 1 tray": 148.8, "Row 2 tray": 148.8})
>>> stronger.problems, [c.value for c in stronger.checks if c.kind == "joint"]
((), [605.9])
```

The result has the load under each post, for the slab or the raised floor:

```pycon
>>> # The post that carries the most
>>> heaviest = max(result.posts, key=lambda p: p.down_kg)
>>> heaviest.x_mm, heaviest.y_mm, heaviest.down_kg
(4460, 3019.2, 302.6)
```

```pycon
>>> from ictdesign.pathways.racking import loads_on
>>> from ictdesign.supports.racking_views import drawing
>>> # Draw it with its loads
>>> loads, _ = loads_on(pod, steel)
>>> d = drawing(steel, result, carried=loads)
```

<!-- output: d as pod-racking.svg -->
![The racking in plan with the kilograms under each post, the contained aisle and the trays shaded, and an elevation along each direction with the two beam levels](images/pod-racking.svg)

## See what it is in the way of

The same check says what the steel runs into. Without the gaps in the rows, the posts in the middle would
stand in cabinets. Beams set too low would stop a cabinet from rolling in. It also warns of a base plate
that would lie under a cabinet, and of one with no room for its anchors:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways.racking import in_the_way
>>> # A post in the wrong place, and beams too low
>>> wrong = replace(frame, xs_mm=(1940, 4200, 6980), levels_mm=(2050, 3000))
>>> found = in_the_way(room, wrong)
>>> # Both are caught
>>> for kind in dict.fromkeys(p.kind for p in found):
...     print(next(p.message for p in found if p.kind == kind))
R1-01 is 2000 mm tall and does not roll in under the beams of Pod 1, 1973.8 mm clear.
Pod 1 post 2-1 stands in R1-04.
```

## Find the lightest steel

`lightest` tries every listed tube for the posts and beams and keeps the lightest racking that passes:

```pycon
>>> from ictdesign.supports.racking import lightest
>>> # The lightest steel that will do
>>> best, _ = lightest(frame, loads)
>>> best.post, best.beam, f"{best.weight_kg:.0f} kg, from {frame.weight_kg:.0f} kg"
('hss-3x3x3/16', 'hss-3x3x3/16', '952 kg, from 1230 kg')
```

## Count the parts

[The bill of materials](pathway-assemblies.md) has the racking with the trays, and `cut_list` has the
lengths to cut:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # The parts to order
>>> for quantity, unit, part, name, level in bom(pod):
...     if "acking" in name or "tube" in name:
...         print(f"{quantity:g} {unit} {name}")
36 m Square steel tube, 4 x 4 x 1/4 in, post
56.296 m Square steel tube, 3 x 3 x 3/16 in, beam
12 each Base plate for a racking post, 101.6 x 250 mm
>>> # What to cut
>>> for quantity, part, length_mm in frame.cut_list():
...     print(quantity, part, length_mm)
12 Square steel tube, 4 x 4 x 1/4 in, post 3000
16 Square steel tube, 3 x 3 x 3/16 in, beam 2418
6 Square steel tube, 3 x 3 x 3/16 in, beam 1200
12 Square steel tube, 3 x 3 x 3/16 in, beam 867
```

[The IFC file](ifc.md) has it as an assembly of columns and beams.

## What is left to the engineer

The result lists what no check here covers:

```pycon
>>> # What the numbers above leave out
>>> for left in result.unchecked:
...     print("-", left)
- earthquakes
- the design of the joints between beams and posts, which are taken as fully rigid
- base plates and floor anchors
- the slab or raised floor under the posts
- a person standing on a beam, or a knock on a post
```

This is a design aid. The structural engineer decides which code applies to racking that carries cable
trays, such as ANSI MH16.1 for storage racks, and designs it for earthquakes, with its joints, base
plates and anchors. `result.joint_moment_n_m` is the moment each joint has to take. The parts list
counts four anchors for each base plate, which is typical but not designed.

Busways, busbars and coolant pipes can lie on it too: see
[bring power, coolant and data to every cabinet](services-over-a-row.md).

[Stand a whole hall's trays on racking](hall-racking.md) lays out the posts and beams for every pod of a
hall plan.

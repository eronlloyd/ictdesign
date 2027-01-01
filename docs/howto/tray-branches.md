---
index: 101
group: "Pathways"
summary: "how full each tray is as cable assemblies branch out from one rack on the routes you give them, over the plan and as a Sankey diagram, and what another tray tier or a moved quantity does to the congestion."
---

# Follow cables from one rack through every tray branch

A tray leaving the MDA is fullest at its start and empties as cables turn off it. Which branch
runs out of room first, which assembly fills it, and what would another tray tier do? This
recipe puts cable assemblies on given A-to-B routes with
[`routing.tray_study`](../reference/routing/tray_study.md), follows them outward with
[`routing.branches`](../reference/routing/branches.md), and draws each tray's fill where every
branch begins with [`routing.branch_views`](../reference/routing/branch_views.md). To have the
engine find the routes instead, start with
[routing cables through a data hall's trays](tray-routing.md).

## The hall and its tray nodes

Three rows of six cabinets stand under 24 in trays, one to an aisle, that tee into two 30 in trays
over the avenues, and the MDA joins the west one by a short feed. No tray changes width along its
way, so there is no reducer. Rows A and B face each other across a cold aisle, and rows B and
C stand back to back. Each cabinet's front lines up with the edge of the tray over it on the side
its row faces, so the cables spill over a waterfall onto the patching side:

```pycon
>>> from ictdesign.pathways.components import WATERFALL_LIP_MM, check_waterfalls
>>> from ictdesign.routing import build
>>> from ictdesign.routing.branch_views import tray_node_plan
>>> from ictdesign.routing.tray_study import tray_nodes
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # An empty hall
>>> lay = Layout(Floor("Hall 1", rect(0, 0, 13600, 12600), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> # Which way each row faces, and where its tray runs
>>> facing = {"A": "south", "B": "north", "C": "south"}
>>> tray_y = {"A": 1935, "B": 5935, "C": 9935}
>>> def put(name, x_mm, row):  # its front at the lip of the tray's waterfall
...     out = 609.6 / 2 + WATERFALL_LIP_MM
...     south = facing[row] == "south"
...     y_mm = tray_y[row] + (out - cab.outer_depth_mm if south else -out)
...     lay.place(Rack(cab, name=name), x_mm, y_mm, facing=facing[row]).facility_id = name
>>> # The two cabinets that everything goes to
>>> put("HDA", 1900, "A")
>>> put("MDA", 1900, "B")
>>> # Six more in each row
>>> names = [f"{row}{k}" for row in "ABC" for k in range(1, 7)]
>>> for n in names:
...     put(n, 3600 + int(n[1]) * 1000, n[0])
>>> # Row trays are 24 in wide, cross trays 30 in
>>> aisle, avenue = "generic:ladder-24x4", "generic:ladder-30x4"
>>> lay.pathways += [
...     Pathway("MDA feed", ((1500, 5935), (3400, 5935)), 609.6, product=aisle),
...     Pathway("West avenue", ((3400, 1935), (3400, 10900)), 762, product=avenue),
...     Pathway("East avenue", ((11700, 1000), (11700, 10900)), 762, product=avenue),
...     Pathway("Row A", ((1500, 1935), (11700, 1935)), 609.6, product=aisle),
...     Pathway("Row B", ((3400, 5935), (11700, 5935)), 609.6, product=aisle),
...     Pathway("Row C", ((3400, 9935), (11700, 9935)), 609.6, product=aisle),
... ]
>>> # An empty list: none are off
>>> check_waterfalls(lay)  # every waterfall's lip meets its cabinet's face
[]
>>> # Find every place where trays meet
>>> graph = build(lay)
>>> nodes = tray_nodes(graph)
>>> nodes[13].id
'fitting:MDA feed:v1+Row B:v0+West avenue:r1/west'
```

A node is the centerpoint of each end of a tray section or fitting, or a waterfall over a
cabinet, where its cables leave the tray. `tray_node_plan` numbers them, the waterfalls last, so
a route can be written down as the nodes it passes:

```pycon
>>> # Draw them with their numbers
>>> d = tray_node_plan(lay, nodes)
```

<!-- output: d as tray-branches-nodes.svg -->
![The hall in plan with a numbered dot at each end of every tray section and fitting, 1 to 27, and a numbered blue square at the waterfall on the front edge of the tray over each cabinet, 28 to 47](images/tray-branches-nodes.svg)

## The assemblies

Three pre-connectorized assemblies, each written in the
[assembly builder](../reference/cabling/build.md)'s line. A fiber assembly's line gives its
jacket's diameter (`od`), and one that is pulled in its
[pulling head](text.md#the-pulling-head): 50.8 mm is what one maker publishes for a 144-fiber
MPO trunk of 10.7 mm:

```pycon
>>> from ictdesign.cabling.build import parse
>>> from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, compare, tray_study
>>> # Three kinds of cable
>>> cat = parse("8P8C → 8P8C, Cat6A, 20 m")
>>> mpo = parse("MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 20 m, od 3 mm")
>>> ends = "12 × MPO-12/APC/unpinned → 12 × MPO-12/APC/unpinned"
>>> fan = parse(f"{ends}, OS2, 20 m, od 10.7 mm, head A 50.8 mm")
>>> # Give them short names
>>> assemblies = [
...     TrayAssembly.of(cat, name="Cat 6A cord"),
...     TrayAssembly.of(mpo, name="MPO-12 cord"),
...     TrayAssembly.of(fan, name="144F trunk"),
... ]
```

## Routes and quantities

Every cabinet has a route from the MDA by way of the nodes given, A6 a second one round by the
east avenue, and Row A copper of its own from the HDA. With no nodes a route takes the shortest
way:

```pycon
>>> # The way to each row, by those numbers
>>> way = {"A": (13, 10, 5), "B": (13, 14), "C": (13, 17, 21)}
>>> # One route for each cabinet
>>> routes = [TrayRoute(n, "MDA", n, way[n[0]]) for n in names]
>>> # A second way to A6
>>> routes += [TrayRoute("A6 by the east", "MDA", "A6", (14, 11, 7))]
>>> routes += [TrayRoute(f"HDA {n}", "HDA", n) for n in names if n[0] == "A"]
>>> # How many cables each route carries
>>> loads = [Load("Cat 6A cord", n, 18) for n in names]
>>> loads += [Load("MPO-12 cord", n, 24) for n in names]
>>> loads += [Load("144F trunk", n, 2) for n in ("A6", "B6", "C6")]
>>> loads += [Load("Cat 6A cord", f"HDA {n}", 18) for n in names if n[0] == "A"]
>>> # Put it all together
>>> study = tray_study(lay, assemblies, routes, loads, slack_mm=1500, graph=graph)
>>> # The shortest spare length, in meters
>>> min(x["spare_m"] for x in study.lengths())
4.03
```

Every 20 m assembly reaches, with at least 4 m over to store. Follow them from the MDA:

```pycon
>>> from ictdesign.routing.branches import worst
>>> # Follow the cables from the MDA
>>> tree = study.branches("MDA")
>>> # Each branch, with its cables, fill and state
>>> for b in tree.branches:
...     s = b.steps[0]
...     print(b.number, b.pathway, b.heading, b.count, s.others, f"{s.fill_pct:.1f}%", worst(b))
1 MDA feed east 762 0 30.1% over
2 West avenue north 254 0 8.0% ok
3 West avenue south 254 0 8.0% ok
4 Row B east 254 0 10.0% ok
5 Row A east 254 108 18.1% over
6 Row C east 254 0 10.0% ok
```

Nothing is over the standard's 50%, yet two trays are over. The trunks' connectors must be
pulled through over the cables already there, and their grip needs 68 mm of a 100 mm tray,
which leaves room for 16.1% fill:

```pycon
>>> # The second problem it found
>>> print(study.problems()[1])
Row A, tray tier 1: 362 cables fill 18.1% and stack 30 mm deep; the limit is 16.1%, so the grip on 144F trunk can pass.
```

That limit is a model from makers' grips and ducts, not a rule in a standard, and it takes the
trunks as pulled last. Leave `head` out of the line for an assembly laid in from above.

Each assembly is a flow with its own count, cross-section and share of the fill:

```pycon
>>> # One branch
>>> row_a = next(b for b in tree.branches if b.pathway == "Row A")
>>> # What is in it, by kind of cable
>>> for x in row_a.shares:
...     print(f"{x.flow}: {x.count} cables, {x.area_mm2:.0f} mm², {x.fill_pct:.1f}%")
Cat 6A cord: 108 cables, 4925 mm², 8.1%
MPO-12 cord: 144 cables, 1018 mm², 1.7%
144F trunk: 2 cables, 180 mm², 0.3%
```

## Over the floor plan

`branch_plan` draws the flows along their trays. A tray's width stands for its fill limit, so
the bare tray beside the ribbons is the room left. Where trays meet, the cross, tee or bend is
drawn whole, each opening as wide as the tray that joins it. Every branch point is cut and
numbered, and its cross-section is laid over the plan in the nearest clear place, with the fill
[`pathways.tray`](../reference/pathways/tray.md) works out against the 25% target and 50%
limit (these need validation against the standards, pending):

```pycon
>>> from ictdesign.routing.branch_views import branch_plan
>>> # Draw the fill on the plan
>>> d = branch_plan(lay, tree)
```

<!-- output: d as tray-branches-plan.svg -->
![The hall in plan with blue copper, pink cord and green trunk ribbons leaving the MDA, splitting at the west avenue and narrowing along each row, six numbered cuts, and beside each a card with the tray's cross-section, its fill by assembly and a red mark at the grip's limit](images/tray-branches-plan.svg)

Each flow is on a layer of its own, and `flows=` colors only those named and draws the rest
gray:

```pycon
>>> # Only the MPO cords
>>> d = branch_plan(lay, tree, flows="MPO-12 cord", sections=False, title="Hall 1: MPO-12 cords")
```

<!-- output: d as tray-branches-one-flow.svg -->
![The same plan with only the MPO-12 cords in color, the other flows gray](images/tray-branches-one-flow.svg)

## Unrolled by distance

`branch_diagram` lays the same branches out by their distance from the MDA, as a Sankey
diagram. A channel is as tall as its tray's fill limit and the cables lie in it to the same
scale, so the space over them is the room left, and the fill of every step is written below:

```pycon
>>> from ictdesign.routing.branch_views import branch_diagram
>>> # The same branches as a diagram
>>> d = branch_diagram(tree)
```

<!-- output: d as tray-branches-diagram.svg -->
![A Sankey diagram from the MDA: the feed splits into two avenue branches and Row B, which carry on to Rows A and C, each a channel with its cables in it, drops to the cabinets rising from the top, the fill of every step below, and six cross-sections in a row underneath](images/tray-branches-diagram.svg)

## Add a tray tier and move quantities

A study never changes: each edit gives a new one. Stack a second tray tier along every route from
the MDA, and move the trunks up to it:

```pycon
>>> # Add a second tray above
>>> two = study.add_tier(*names)
>>> # Move the trunks to it
>>> for n in ("A6", "B6", "C6"):
...     two = two.move("144F trunk", 2, route=n, to_tier=2)
>>> # An empty list: that solved it
>>> two.problems()
[]
>>> # Before and after, tray by tray
>>> for x in compare(study, two):
...     if x["pathway"] in ("MDA feed", "Row A"):
...         print(x["pathway"], x["tray_tier"], x["before_pct"], x["after_pct"], x["after_status"])
MDA feed 1 30.13 29.25 dense
MDA feed 2 None 0.89 ok
Row A 1 18.12 17.83 ok
Row A 2 None 0.3 ok
```

The fill of tray tier 1 barely moves, but nothing has to be pulled over it any more. The sections
show both:

```pycon
>>> # Draw the new plan
>>> d = branch_plan(lay, two.branches("MDA"), title="Hall 1: trunks on a second tray tier")
```

<!-- output: d as tray-branches-two-tiers.svg -->
![The plan again with two stacked trays in each cross-section, the trunks alone in the upper one and the cords below, all of them green or amber](images/tray-branches-two-tiers.svg)

Each tray tier's flows and fill sections are on layers of their own, so in a PDF you can turn one
tier off and read the other:

```pycon
>>> from ictdesign.draw.pdf import pdf_file
>>> # Save it as a PDF
>>> sheet = pdf_file(d, page=(1224.0, 792.0))  # 17 x 11 in
>>> # The names of its tray layers
>>> for top in d.layer_tree():
...     for n in top.walk():
...         if n.label.startswith("Tray tier"):
...             print(n.name)
branches/flows/tray tier 1
branches/flows/tray tier 2
branches/sections/tray tier 1
branches/sections/tray tier 2
```

Now move half of the copper up as well, add cords, or send some of A6's copper round by the
east avenue:

```pycon
>>> # Move half the copper up as well
>>> even = two
>>> for n in names:
...     even = even.move("Cat 6A cord", 9, route=n, to_tier=2)
>>> # Then double the fiber cords
>>> more = even
>>> for n in names:
...     more = more.put("MPO-12 cord", n, 48)
>>> # Or send A6's copper the other way
>>> round_east = two.move("Cat 6A cord", 18, route="A6", to_route="A6 by the east")
>>> # The fill of Row A in one case
>>> def row_a_fill(case):
...     return [x.fill_pct for x in case.fills() if x.pathway == "Row A"]
>>> # All four cases side by side
>>> [row_a_fill(case) for case in (two, even, more, round_east)]
[[17.83, 0.3], [13.79, 4.33], [15.46, 4.33], [16.48, 0.3]]
```

`put` sets a quantity, `move` keeps the total, `spread` shares each assembly evenly among the
tray tiers, and `remove_tier` takes the top one away and drops its cables into the one below,
which brings the trunks back over the copper:

```pycon
>>> # Take the second tray away: the problems come back
>>> len(two.remove_tier(*names).problems())
2
```

A tray tier adds no length to its routes: allow for the longer drop in `slack_mm`.

## Rack to rack along a row

The cabling between the cabinets of a row shares the tray with what comes from the MDA, and it
piles up beside the cabinet it leaves. Here B1 holds the row's switches, with 96 cords to each of
the others. `densities=True` adds a band beside each tray with its fill from one rack to the next:

```pycon
>>> # Now add cables within row B
>>> rest = [n for n in names if n[0] == "B" and n != "B1"]
>>> in_row = [TrayRoute(f"B1 {n}", "B1", n) for n in rest]
>>> # Study the hall with them
>>> busy = tray_study(
...     lay,
...     assemblies,
...     routes + in_row,
...     loads + [Load("Cat 6A cord", f"B1 {n}", 96) for n in rest],
...     slack_mm=1500,
...     graph=graph,
... )
>>> # Row B, step by step
>>> row_b = next(b for b in busy.branches("MDA").branches if b.pathway == "Row B")
>>> [round(s.fill_pct, 1) for s in row_b.steps]
[10.0, 8.4, 44.3, 35.5, 26.7, 17.9, 9.1]
>>> # Draw it
>>> d = branch_plan(lay, busy.branches("MDA"), densities=True, title="Hall 1: rack to rack")
```

<!-- output: d as tray-branches-rack-to-rack.svg -->
![The plan with a colored band beside every tray giving its fill between each pair of racks: Row B is green where it leaves the avenue, red from B1 to B5 and green again before B6](images/tray-branches-rack-to-rack.svg)

Row B's tray is 10% full where it leaves the avenue and 44% just past B1: under the 50% limit, but far
over the 16.1% that lets the trunks' grip through on the way to B6.

## Start from several racks, or from a point on a tray

B1's cords to the rest of the row are gray above: they are in the tray but don't come from the MDA.
Name both cabinets to follow the cables of both, each in color:

```pycon
>>> # Start from both cabinets
>>> both = busy.branches(["MDA", "B1"])
>>> for b in both.branches:
...     if b.pathway == "Row B":
...         print(b.number, b.heading, b.count, b.steps[0].others)
2 east 480 212
5 east 254 0
>>> # Draw them together
>>> d = branch_plan(lay, both, sections=False, title="Hall 1: from the MDA and B1")
```

<!-- output: d as tray-branches-two-starts.svg -->
![The plan with the cables of both cabinets in color: from the MDA along every row, and B1's thick copper beside them along Row B, narrowing at each cabinet](images/tray-branches-two-starts.svg)

Where several of the racks drop onto one tray and their cables run the same way, they make one
branch, measured from the first rack, and its `joins` say where each of the others comes on.

Or ask who is in a tray at one point. `TrayPoint` follows every cable that passes it, both ways:

```pycon
>>> from ictdesign.routing.branches import TrayPoint
>>> # What passes the west avenue between rows A and B?
>>> passing = study.branches(TrayPoint("West avenue", 3400, 4000))
>>> for b in passing.branches:
...     print(b.number, b.pathway, b.heading, b.count, [passing.name(x.to) for x in b.exits])
1 West avenue south 254 ['MDA feed']
2 West avenue north 254 ['Row A']
3 MDA feed west 254 ['MDA']
4 Row A east 254 ['A1', 'A2', 'A3', 'A4', 'A5', 'A6']
>>> # Draw it by distance from the point
>>> d = branch_diagram(passing, sections=False)
```

<!-- output: d as tray-branches-point.svg -->
![A Sankey diagram from a point on the west avenue: one way through the feed to the MDA, the other to Row A and a drop at each of its six cabinets](images/tray-branches-point.svg)

## Build it in phases

Cabinets arrive over months. Give each load the `phase` it goes in with, here two cabinets of
every row at a time, and `by_phase` gives each tray as that phase leaves it. The last rows, with
no phase, are the worst case: everything in, and any trunk pulled in last.

```pycon
>>> from dataclasses import replace
>>> # Say which cables go in first
>>> phased = tray_study(
...     lay,
...     assemblies,
...     routes + in_row,
...     [replace(x, phase=(int(x.route[-1]) + 1) // 2) for x in busy.loads],
...     slack_mm=1500,
...     graph=graph,
... )
>>> # Row B after each phase
>>> for x in phased.by_phase():
...     if x["pathway"] == "Row B":
...         print(x["phase"], x["cables"], x["fill_pct"], x["limit_pct"], x["status"])
1 138 8.81 50.0 ok
2 414 26.42 50.0 dense
3 692 44.33 16.13 over
None 692 44.33 16.13 over
```

The trunks go in with phase 3, over everything phases 1 and 2 left in the tray, and they are the
only cables that need the grip's room. Move them to phase 1 and the rows never lack it:

```pycon
>>> # Pull the trunks in the first phase instead
>>> early = phased
>>> for n in ("A6", "B6", "C6"):
...     early = early.move("144F trunk", 2, route=n, phase=3, to_phase=1)
>>> # Trays that are over in any phase, before and after
>>> for case in (phased, early):
...     print([f.pathway for p in case.phases for f in case.fills(phase=p) if f.status == "over"])
['MDA feed', 'Row A', 'Row B']
[]
```

`branches` takes a phase too, so any phase can be drawn:

```pycon
>>> # Draw phase 1 only
>>> d = branch_plan(lay, phased.branches("MDA", phase=1), densities=True, title="Hall 1: phase 1")
```

<!-- output: d as tray-branches-phase-1.svg -->
![The same plan with only the first two cabinets of each row cabled, every tray nearly empty](images/tray-branches-phase-1.svg)

## Slack coiled in a tray

A fixed length leaves slack, and the slack is often coiled in the tray.
[`routing.tray_coils`](../reference/routing/tray_coils.md) counts it. Every turn crosses a cut
through the coil twice, and coils left at one point lie on each other. Here 50 m OS2 cords run to
B6, a route of under 10 m, and 40 m of each is coiled in Row B 3.2 m from the MDA:

```pycon
>>> from ictdesign.routing.tray_coils import CoilSpot, coil_piles, coil_views
>>> # A long cord with slack to store
>>> os2 = parse("2 × LC/UPC → 2 × LC/UPC, OS2, 50 m, od 3 mm")
>>> cord = TrayAssembly.of(os2, name="OS2 cord", min_bend_radius_mm=50)
>>> piles = []
>>> # Try one, two and five of them
>>> for n in (1, 2, 5):
...     more = [*loads, Load("OS2 cord", "B6", n)]
...     case = tray_study(lay, [*assemblies, cord], routes, more, graph=graph)
...     # Where the coil lies
...     spot = CoilSpot("OS2 cord", "B6", at_m=3.2, quantity=n, length_m=40)
...     piles += coil_piles(case, [spot])
>>> # How full the tray gets, and how high the pile is
>>> for p in piles:
...     print(p.count, f"{p.before_pct:.1f}% to {p.fill_pct:.1f}%, {p.height_mm:.0f} mm", p.problems)
1 10.1% to 10.6%, 35 mm []
2 10.1% to 11.1%, 53 mm ['It leaves 47 mm, too little for a 50.8 mm pulling grip to pass.']
5 10.1% to 12.7%, 108 mm ["The pile is 108 mm high, OVER the 100 mm tray's sides."]
```

A coil is as wide as its tray unless `outside_mm` says otherwise, and `problems` says so when
that bends the cable too tightly. The fill hardly moves, but the height does: two coils block the
trunk's grip, and five stand out of the tray. `coil_views` draws the first pile from above and a section through each:

```pycon
>>> # Draw the piles
>>> d = coil_views(*piles, title="40 m of 3 mm OS2 slack, coiled in Row B")
```

<!-- output: d as tray-branches-coil.svg -->
![A coil of 22 turns as wide as the 610 mm tray, lying over the cords in plan, and sections with one, two and five such coils piled up, the last higher than the tray's sides](images/tray-branches-coil.svg)

Leave `length_m` out and the coil holds all the assembly has to spare. Coils nearer each other than
their diameter count as one pile. The turns are taken to fill 60% of a round bundle, a design
default; a coil tied flat is wider and lower.

A coil left before the other cords were laid ends up `under` them. It takes the same room, but
it is much harder to get out when its cord is retired. `obstacles` says why:

```pycon
>>> # One coil on top of the cables, one under them
>>> more = [*loads, Load("OS2 cord", "B6", 1)]
>>> case = tray_study(lay, [*assemblies, cord], routes, more, graph=graph)
>>> over, under = (
...     coil_piles(case, [CoilSpot("OS2 cord", "B6", at_m=3.2, length_m=40, under=low)])[0]
...     for low in (False, True)
... )
>>> # What makes the buried one hard to reach
>>> for line in under.obstacles:
...     print(line)
All 254 cables passing lie over it: lift them, in service, or leave the coil.
Its ends run on both ways in the same tray, so freeing the coil does not free the cable.
Cut through once, the coil would come out as 22 pieces of about 1.9 m, but the cut is made beside live cables.
The cables hide it from above: trace and prove the cable dead before cutting it.
Until the coil can come out, 0.5% of fill and 18 mm of height stay taken.
```

Draw both to compare them. The buried coil is dashed in plan, and each obstacle is numbered
where it is:

```pycon
>>> # Draw both
>>> d = coil_views(over, under, title="40 m of 3 mm OS2 slack in Row B: on top, then buried")
```

<!-- output: d as tray-branches-coil-under.svg -->
![The same coil twice, in plan and section: lying on the cords, then on the tray's floor with all 254 cables over it and five numbered obstacles to taking it out](images/tray-branches-coil-under.svg)

`lifted` counts the cables over the coil as they are drawn, side by side by type. A crew finds
them mixed, so take it as a guide.

## Flows from a network

With a network to start from, the cables need not be written out.
[`routing.demand`](../reference/routing/demand.md) gathers its links into bundles, picks the part each
takes, and routes them, and its plan has `branches` of its own. Here four servers each have two
links to a leaf switch in B1, which has eight up to a spine in the MDA. `by="tier"` makes each layer
of the network a flow; it can be `"optic"` or `"plane"` too, or a function of the link:

```pycon
>>> from ictdesign.network.topology import Device, NetLink, Topology
>>> from ictdesign.routing.demand import demand, plan
>>> # Where each device stands
>>> devices = [Device("spine1", "spine", location="MDA"), Device("leaf1", "leaf", location="B1")]
>>> devices += [Device(f"server{k}", "server", location=f"B{k}") for k in range(2, 6)]
>>> # What links them
>>> links = [NetLink("leaf1", "spine1", 400, count=8, optic="ndr-400g-sr4")]
>>> links += [NetLink(f"server{k}", "leaf1", 400, count=2, optic="ndr-400g-sr4") for k in range(2, 6)]
>>> fabric = Topology("Row B", devices=devices, links=links)
>>> # Route it, and follow it out from the leaf
>>> laid = plan(graph, lay, demand(fabric, by="tier"), slack_mm=1500)
>>> net = laid.branches(lay, "B1")
>>> for b in net.branches:
...     print(b.pathway, b.heading, [(s.flow, s.count) for s in b.shares])
Row B west [('leaf to spine', 8)]
Row B east [('server to leaf', 8)]
MDA feed west [('leaf to spine', 8)]
>>> # Draw it
>>> d = branch_plan(lay, net, sections=False, title="Row B's network")
```

<!-- output: d as tray-branches-network.svg -->
![The plan with two flows from B1: its links to the servers running east along Row B, and its uplinks running west to the MDA](images/tray-branches-network.svg)

## One cross-section

`branch_section` draws a single branch's card, for a detail sheet:

```pycon
>>> from ictdesign.routing.branch_views import branch_section
>>> # Cut through one branch
>>> d = branch_section(even.branches("MDA"), row_a.number)
```

<!-- output: d as tray-branches-section.svg -->
![Row A's two trays in cross-section: cords and copper below at 13.8%, copper and two trunks above at 4.3%, and the fill of the fuller one against its limit](images/tray-branches-section.svg)

The cables are packed flow by flow from the left, to show how many there are and how deep they
stack. For the side of the tray each one should lie on,
use [`routing.dressing`](../reference/routing/dressing.md).

## Learn more

- [Report on cable trays from one JSON file](tray-study-file.md): the data a study needs, and a PDF
  report from the command line.
- [`routing.assign`](../reference/routing/assign.md): have the engine give cables trays with
  room, and pass its answer to `branches` the same way.
- [Route cables through a data hall's trays](tray-routing.md): the fill of every stretch, bend
  radius and supports.
- [Plan cable tray per MW for a GPU cluster](tray-capacity.md): size the trays before there is
  a layout.

---
index: 101
summary: "how full each tray is as cable assemblies branch out from one rack on the routes you give them, over the plan and as a Sankey diagram, and what another level of tray or a moved quantity does to the congestion."
---

# Follow cables from one rack through every tray branch

A tray leaving the MDA is fullest at its start and empties as cables turn off it. Which branch
runs out of room first, which assembly fills it, and what would another level of tray do? This
recipe puts cable assemblies on given A-to-B routes with
[`routing.tray_study`](../reference/routing/tray_study.md), follows them outward with
[`routing.branches`](../reference/routing/branches.md), and draws each tray's fill where every
branch begins with [`routing.branch_views`](../reference/routing/branch_views.md). To have the
engine find the routes instead, start with
[routing cables through a data hall's trays](tray-routing.md).

## The hall and its tray nodes

Three rows of six cabinets stand under trays between two 18 in spines, and the MDA joins the
west one by a short 24 in feed. Rows A and B face each other across a cold aisle, and rows B and
C stand back to back. Each cabinet's front lines up with the edge of the tray over it on the side
its row faces, so the cables spill over a waterfall onto the patching side:

```pycon
>>> from ictdesign.pathways.components import WATERFALL_LIP_MM, check_waterfalls
>>> from ictdesign.routing import build
>>> from ictdesign.routing.branch_views import tray_node_plan
>>> from ictdesign.routing.tray_study import tray_nodes
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Hall 1", rect(0, 0, 13600, 12600), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> facing = {"A": "south", "B": "north", "C": "south"}
>>> tray_y = {"A": 1935, "B": 5935, "C": 9935}
>>> def put(name, x_mm, row, tray_mm=304.8):  # its front at the lip of the tray's waterfall
...     out = tray_mm / 2 + WATERFALL_LIP_MM
...     south = facing[row] == "south"
...     y_mm = tray_y[row] + (out - cab.outer_depth_mm if south else -out)
...     lay.place(Rack(cab, name=name), x_mm, y_mm, facing=facing[row]).facility_id = name
>>> put("HDA", 1900, "A")
>>> put("MDA", 1900, "B", 609.6)
>>> names = [f"{row}{k}" for row in "ABC" for k in range(1, 7)]
>>> for n in names:
...     put(n, 3600 + int(n[1]) * 1000, n[0])
>>> wide, spine, row = "generic:ladder-24x4", "generic:ladder-18x4", "generic:ladder-12x4"
>>> lay.pathways += [
...     Pathway("MDA feed", ((1500, 5935), (3400, 5935)), 609.6, product=wide),
...     Pathway("West spine", ((3400, 1935), (3400, 9935)), 457.2, product=spine),
...     Pathway("East spine", ((11700, 1935), (11700, 9935)), 457.2, product=spine),
...     Pathway("Row A", ((1500, 1935), (11700, 1935)), 304.8, product=row),
...     Pathway("Row B", ((3400, 5935), (11700, 5935)), 304.8, product=row),
...     Pathway("Row C", ((3400, 9935), (11700, 9935)), 304.8, product=row),
... ]
>>> check_waterfalls(lay)  # every waterfall's lip meets its cabinet's face
[]
>>> graph = build(lay)
>>> nodes = tray_nodes(graph)
>>> nodes[12].id
'fitting:MDA feed:v1+Row B:v0+West spine:r1/west'
```

A node is the centerpoint of each end of a tray section or fitting, or a waterfall over a
cabinet, where its cables leave the tray. `tray_node_plan` numbers them, the waterfalls last, so
a route can be written down as the nodes it passes:

```pycon
>>> d = tray_node_plan(lay, nodes)
```

<!-- output: d as tray-branches-nodes.svg -->
![The hall in plan with a numbered dot at each end of every tray section and fitting, 1 to 25, and a numbered blue square at the waterfall on the front edge of the tray over each cabinet, 26 to 45](images/tray-branches-nodes.svg)

## The assemblies

Three pre-connectorized assemblies, each written in the
[assembly builder](../reference/cabling/build.md)'s line. A fiber assembly's line gives its
jacket's diameter (`od`), and one that is pulled in its
[pulling head](text.md#the-pulling-head): 50.8 mm is what one maker publishes for a 144-fiber
MPO trunk of 10.7 mm:

```pycon
>>> from ictdesign.cabling.build import parse
>>> from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, compare, tray_study
>>> cat = parse("8P8C → 8P8C, Cat6A, 20 m")
>>> mpo = parse("MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 20 m, od 3 mm")
>>> ends = "12 × MPO-12/APC/unpinned → 12 × MPO-12/APC/unpinned"
>>> fan = parse(f"{ends}, OS2, 20 m, od 10.7 mm, head A 50.8 mm")
>>> assemblies = [
...     TrayAssembly.of(cat, name="Cat 6A cord"),
...     TrayAssembly.of(mpo, name="MPO-12 cord"),
...     TrayAssembly.of(fan, name="144F trunk"),
... ]
```

## Routes and quantities

Every cabinet has a route from the MDA by way of the nodes given, A6 a second one round by the
east spine, and Row A copper of its own from the HDA. With no nodes a route takes the shortest
way:

```pycon
>>> way = {"A": (12, 9, 3), "B": (12, 13), "C": (12, 17, 22)}
>>> routes = [TrayRoute(n, "MDA", n, way[n[0]]) for n in names]
>>> routes += [TrayRoute("A6 by the east", "MDA", "A6", (13, 10, 5))]
>>> routes += [TrayRoute(f"HDA {n}", "HDA", n) for n in names if n[0] == "A"]
>>> loads = [Load("Cat 6A cord", n, 18) for n in names]
>>> loads += [Load("MPO-12 cord", n, 24) for n in names]
>>> loads += [Load("144F trunk", n, 2) for n in ("A6", "B6", "C6")]
>>> loads += [Load("Cat 6A cord", f"HDA {n}", 18) for n in names if n[0] == "A"]
>>> study = tray_study(lay, assemblies, routes, loads, slack_mm=1500, graph=graph)
>>> min(x["spare_m"] for x in study.lengths())
3.98
```

Every 20 m assembly reaches, with at least 4 m over to store. Follow them from the MDA:

```pycon
>>> from ictdesign.routing.branches import worst
>>> tree = study.branches("MDA")
>>> for b in tree.branches:
...     s = b.steps[0]
...     print(b.number, b.pathway, b.heading, b.count, s.others, f"{s.fill_pct:.1f}%", worst(b))
1 MDA feed east 762 0 30.1% over
2 West spine north 254 0 13.4% ok
3 West spine south 254 0 13.4% ok
4 Row B east 254 0 20.1% over
5 Row C east 254 0 20.1% over
6 Row A east 254 108 36.2% over
```

Nothing is over the standard's 50%, yet four trays are over. The trunks' connectors must be
pulled through over the cables already there, and their grip needs 68 mm of a 100 mm tray,
which leaves room for 16.1% fill:

```pycon
>>> print(study.problems()[1])
Row A, level 1: 362 cables fill 36.2% and stack 60 mm deep; the limit is 16.1%, so the grip on 144F trunk can pass.
```

That limit is a model from makers' grips and ducts, not a rule in a standard, and it takes the
trunks as pulled last. Leave `head` out of the line for an assembly laid in from above.

Each assembly is a flow with its own count, cross-section and share of the fill:

```pycon
>>> row_a = next(b for b in tree.branches if b.pathway == "Row A")
>>> for x in row_a.shares:
...     print(f"{x.flow}: {x.count} cables, {x.area_mm2:.0f} mm², {x.fill_pct:.1f}%")
Cat 6A cord: 108 cables, 4925 mm², 16.2%
MPO-12 cord: 144 cables, 1018 mm², 3.3%
144F trunk: 2 cables, 180 mm², 0.6%
```

## Over the floor plan

`branch_plan` draws the flows along their trays. A tray's width stands for its fill limit, so
the bare tray beside the ribbons is the room left. Every branch point is cut and numbered, and
its cross-section is laid over the plan in the nearest clear place, with the fill
[`pathways.tray`](../reference/pathways/tray.md) works out against the 25% target and 50%
limit (these need validation against the standards, pending):

```pycon
>>> from ictdesign.routing.branch_views import branch_plan
>>> d = branch_plan(lay, tree)
```

<!-- output: d as tray-branches-plan.svg -->
![The hall in plan with blue copper, pink cord and green trunk ribbons leaving the MDA, splitting at the west spine and narrowing along each row, six numbered cuts, and beside each a card with the tray's cross-section, its fill by assembly and a red mark at the grip's limit](images/tray-branches-plan.svg)

Each flow is on a layer of its own, and `flows=` colors only those named and draws the rest
gray:

```pycon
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
>>> d = branch_diagram(tree)
```

<!-- output: d as tray-branches-diagram.svg -->
![A Sankey diagram from the MDA: the feed splits into two spine branches and Row B, which carry on to Rows A and C, each a channel with its cables in it, drops to the cabinets rising from the top, the fill of every step below, and six cross-sections in a row underneath](images/tray-branches-diagram.svg)

## Add a level of tray and move quantities

A study never changes: each edit gives a new one. Stack a second level along every route from
the MDA, and move the trunks up to it:

```pycon
>>> two = study.add_level(*names)
>>> for n in ("A6", "B6", "C6"):
...     two = two.move("144F trunk", 2, route=n, to_level=2)
>>> two.problems()
[]
>>> for x in compare(study, two):
...     if x["pathway"] in ("MDA feed", "Row A"):
...         print(x["pathway"], x["level"], x["before_pct"], x["after_pct"], x["after_status"])
MDA feed 1 30.13 29.25 dense
MDA feed 2 None 0.89 ok
Row A 1 36.25 35.66 dense
Row A 2 None 0.59 ok
```

The fill of level 1 barely moves, but nothing has to be pulled over it any more. The sections
show both levels:

```pycon
>>> d = branch_plan(lay, two.branches("MDA"), title="Hall 1: trunks on a second level")
```

<!-- output: d as tray-branches-two-levels.svg -->
![The plan again with two stacked trays in each cross-section, the trunks alone in the upper one and the cords below, all of them green or amber](images/tray-branches-two-levels.svg)

Now move half of the copper up as well, add cords, or send some of A6's copper round by the
east spine:

```pycon
>>> even = two
>>> for n in names:
...     even = even.move("Cat 6A cord", 9, route=n, to_level=2)
>>> more = even
>>> for n in names:
...     more = more.put("MPO-12 cord", n, 48)
>>> round_east = two.move("Cat 6A cord", 18, route="A6", to_route="A6 by the east")
>>> def row_a_fill(case):
...     return [x.fill_pct for x in case.fills() if x.pathway == "Row A"]
>>> [row_a_fill(case) for case in (two, even, more, round_east)]
[[35.66, 0.59], [27.58, 8.67], [30.92, 8.67], [32.96, 0.59]]
```

`put` sets a quantity, `move` keeps the total, `spread` shares each assembly evenly among the
levels, and `remove_level` takes the top level away and drops its cables into the one below,
which brings the trunks back over the copper:

```pycon
>>> len(two.remove_level(*names).problems())
4
```

A level adds no length to its routes: allow for the longer drop in `slack_mm`.

## One cross-section

`branch_section` draws a single branch's card, for a detail sheet:

```pycon
>>> from ictdesign.routing.branch_views import branch_section
>>> d = branch_section(even.branches("MDA"), row_a.number)
```

<!-- output: d as tray-branches-section.svg -->
![Row A's two trays in cross-section: cords and copper below at 27.6%, copper and two trunks above at 8.7%, and the fill of the fuller one against its limit](images/tray-branches-section.svg)

The cables are packed flow by flow from the left, to show how many there are and how deep they
stack. For the side of the tray each one should lie on,
use [`routing.dressing`](../reference/routing/dressing.md).

## Learn more

- [`routing.assign`](../reference/routing/assign.md): have the engine give cables trays with
  room, and pass its answer to `branches` the same way.
- [Route cables through a data hall's trays](tray-routing.md): the fill of every stretch, bend
  radius and supports.
- [Plan cable tray per MW for a GPU cluster](tray-capacity.md): size the trays before there is
  a layout.

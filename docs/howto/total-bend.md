---
index: 166
group: "Pathways"
summary: "the total bend of a conduit run between two points: every bend on the plan and up or down, listed, added up, numbered on the plan and in 3D, put in a table, and flagged where it is over the limit. The same for one cable."
---

# Add up the bends of a conduit run

How many degrees does this conduit turn through, from one end to the other? The answer decides whether a cable can
be pulled, and it is tedious to get from a drawing. The run is made of several pieces, some of its bends are
climbs that a plan doesn't show, and the count starts again at every pull box.

A [pathway system](pathway-systems.md) answers it in one call. To color and label every run by its bends, see
[color and label a layout by rules](style-rules.md).

## A run to measure

This 2 in conduit goes over a duct and then turns a corner. [`go_over`](../reference/pathways/moves.md) makes three
pathways of it, one for each level:

```pycon
>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.moves import go_over
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A duct in the way
>>> duct = Keepout("Duct", rect(3000, 0, 700, 3000), "duct", 2550, 2900)
>>> # A hall with that duct in it
>>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=3900, keepouts=[duct]))
>>> # A conduit that turns a corner
>>> line = Pathway(
...     "C-3", ((500, 1500), (8000, 1500), (8000, 5500)), 55.8, 2700, product="conduit:emt-53"
... )
>>> # Take it over the duct
>>> hall.pathways += go_over(line, duct)
>>> # Everything joined to it is one system
>>> run = systems.create(hall, "Backbone 3", connected_to="C-3")
>>> # Its three parts
>>> run.pathway_names
('C-3', 'C-3 over Duct', 'C-3 after Duct')
```

## The total, and each bend

```pycon
>>> # All the bends added up
>>> run.total_bend_deg()
270.0
>>> # Each bend, and the total so far
>>> for bend in run.bends():
...     print(f"{bend.number}: {bend.turn_deg:g} {bend.way}, {bend.total_deg:g} so far")
1: 45 up, 45 so far
2: 45 level, 90 so far
3: 45 down, 135 so far
4: 45 level, 180 so far
5: 90 right, 270 so far
```

Each [`Bend`](../reference/pathways/bends.md) also says where it is (`at`), which pathway it is on, whether it is on
the plan or in elevation, and how far along the run it stands (`along_mm`). A turn left and a turn right both make the
pull harder, so they add up and never cancel.

## Between two points

Telecom conduit is commonly held to 180 degrees between pull points, so 270 is too many. Put a pull box before the
corner, and ask for each side of it. A point is a pull box's tag, or a place on the plan:

```pycon
>>> from ictdesign.pathways.drops import PullBox, check
>>> # Add a pull box
>>> hall.pathway_items.append(PullBox("PB-1", 6500, 1500, "C-3 after Duct"))
>>> # The bends up to the box, and from the box on
>>> run.total_bend_deg(end="PB-1"), run.total_bend_deg(start="PB-1")
(180.0, 90.0)
>>> # Or between any two points
>>> run.total_bend_deg((1000, 1500), (3300, 1500))
90.0
>>> # An empty list: no problems
>>> check(hall)
[]
```

A run is read from the end of its first pathway. `reverse` turns the whole system round, so it starts at the other end.
Nothing moves in the room, and the total stays the same:

```pycon
>>> # Turn the run around: the total stays the same
>>> run.reverse().bends()[0].way, run.total_bend_deg()
('left', 270.0)
>>> # Turn it back
>>> run.reverse().bends()[0].way
'up'
```

A [pathway](../reference/spaces/floor.md) and a [cable](../reference/pathways/routing.md) have `reversed()`, which gives a
copy that goes the other way.

[`check`](../reference/pathways/drops.md) holds every conduit of the layout to that limit, and to 30 m, on its own.

## See them

`mark` numbers the bends on a drawing, here on the plan:

```pycon
>>> from ictdesign.pathways.bends import mark
>>> from ictdesign.pathways.detail import pathway_plan
>>> # Number the bends on the plan
>>> plan = mark(pathway_plan(hall, radii=False), run.bends())
```

<!-- output: plan as total-bend-plan.svg -->
![A plan of the conduit with its five bends numbered, each with its angle](images/total-bend-plan.svg)

In 3D the climbs show too. Give `mark` the projection of the view:

```pycon
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view, projection
>>> # Make a 3D model
>>> model = ifc_model(hall, detail="fine")
>>> # Leave the room's shape out, to see inside
>>> model.spaces = []
>>> view = model_view(model, azimuth_deg=30, elevation_deg=30, labels=False)
>>> # Number the bends in 3D too
>>> view = mark(view, run.bends(), project=projection(30, 30, plan=True))
```

<!-- output: view as total-bend-3d.svg -->
![The conduit in 3D: four bends of 45 degrees over the duct, a pull box and one of 90 at the corner, each numbered](images/total-bend-3d.svg)

`label` puts one label on the whole system, with its total. Give it your own text to say more. It fills in `{name}`,
`{service}`, `{length_m}`, `{total_bend_deg}` and `{bends}`, how many there are:

```pycon
>>> # Write the total beside the run
>>> labeled = model_view(model, azimuth_deg=30, elevation_deg=30, labels=False)
>>> labeled = run.label(
...     labeled,
...     "{name}: {total_bend_deg:g}° in {bends} bends, {length_m:.1f} m",
...     project=projection(30, 30, plan=True),
... )
```

<!-- output: labeled as total-bend-label.svg -->
![The conduit in 3D with one label beside its longest straight: Backbone 3, 270 degrees in 5 bends, 11.5 m](images/total-bend-label.svg)

The label is blue while every section between pull points is within its limits, as here with the pull box, and red when one
is over. A routed cable has `label` too, red when one of its bends is too tight.

And as a table for the sheet:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.pathways.bends import bend_table
>>> # The bends as a table
>>> table = bend_table(run.bends())
>>> # Put the table on a sheet
>>> sheet = Drawing(view=(0, 0, table.width, table.height()), units="mm", stroke=0.25, font=2.0)
>>> sheet = sheet.add(*table.draw(0, 0))
```

<!-- output: sheet as total-bend-table.svg -->
![The five bends in a table, with the total growing to 270](images/total-bend-table.svg)

## Flag the sections over the limit

`pulls` gives each section between pull points a `status`: `ok`, `too-many-bends` or `too-long`:

```pycon
>>> # Each pull between boxes, and whether it is within the limit
>>> for pull in run.pulls():
...     print(
...         f"{pull.start} to {pull.end}: {pull.bends_deg:g} degrees, {pull.length_m:g} m, {pull.status}"
...     )
C-3 start to PB-1: 180 degrees, 6.248 m, ok
PB-1 to C-3 after Duct end: 90 degrees, 5.5 m, ok
```

Every piece of the conduit carries the figures of its section, on the plan and in the model: `pull_status`,
`pull_bends_deg` and `pull_length_m`. A [style file](style-files.md) can pick by any of them.
[`pull_style`](../reference/pathways/pull_status.md) makes one. As it comes, it flags what is over the limit. Give it a
number of degrees to flag what is over that. Here it is 90:

```pycon
>>> from ictdesign.pathways.pull_status import pull_style
>>> # Show pulls over 90° in another color
>>> flagged = model_view(
...     model, azimuth_deg=30, elevation_deg=30, labels=False, style=pull_style(over_deg=90)
... )
>>> flagged = mark(flagged, run.bends(), project=projection(30, 30, plan=True))
```

<!-- output: flagged as total-bend-flagged.svg -->
![The conduit in 3D with the section before the pull box in red, over 90 degrees, and the section after it in its own gray](images/total-bend-flagged.svg)

The same style works on a plan. Without the pull box, the whole run is one section of 270 degrees, over the limit:

```pycon
>>> from ictdesign.draw.styles import apply_style
>>> # Take the box out to see what happens
>>> box = hall.pathway_items.pop()
>>> without = apply_style(pathway_plan(hall, radii=False), pull_style())
>>> # Put it back
>>> hall.pathway_items.append(box)
```

<!-- output: without as total-bend-flagged-plan.svg -->
![The plan without the pull box: the whole conduit in red](images/total-bend-flagged-plan.svg)

The rule is one line of text, so you can write your own, with your own color:

```pycon
>>> # The rule behind that color
>>> [rule.when for rule in pull_style(over_deg=90).renderers[0].rules]
['pull_bends_deg > 90']
```

## Work out the pulling tension

The bends decide how hard the cable is pulled. `pull_tensions` takes the cables and works out the tension of each section
from its real lengths, climbs and bends, pulled from either end, with
[`pathways.pull`](../reference/pathways/pull.md):

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> # Without the box, it is all one pull
>>> hall.pathway_items.remove(box)
>>> cables = [CableLine.of("cat6a", 6)]
>>> # How hard do six cables pull?
>>> (one_pull,) = run.pull_tensions(cables)
>>> # From one end, then from the other, in newtons
>>> round(one_pull.result.forward_tension_n), round(one_pull.result.backward_tension_n)
(34, 47)
>>> # The better end to feed from, and does it pass
>>> one_pull.feed_from, one_pull.result.passes_all
('C-3 start', True)
```

Those are newtons, first fed in at the start of the section, then fed in at its end. The direction matters: a bend
multiplies the tension the cable already has, so it is easier to feed the cable from the end where the bends are, and
pull from the other. With the box back, each section is its own pull:

```pycon
>>> # With the box it is two easier pulls
>>> hall.pathway_items.append(box)
>>> for tension in run.pull_tensions(cables):
...     print(f"{tension.section.start} to {tension.section.end}: {tension.result.tension_n:.0f} N")
C-3 start to PB-1: 15 N
PB-1 to C-3 after Duct end: 8 N
```

## When it branches

A system with a branch has more than one way through it, so no one total. The error says where the branch is:

```pycon
>>> # Now a tray with a branch
>>> ladder = "generic:ladder-12x4"
>>> hall.pathways += [
...     Pathway("Main", ((500, 4000), (6500, 4000)), 304.8, 2400, product=ladder),
...     Pathway("Row A", ((3000, 4000), (3000, 5500)), 304.8, 2400, product=ladder),
... ]
>>> # Group them as one system
>>> trays = systems.create(hall, "T-1", connected_to="Main")
>>> # A system with branches has no single total
>>> try:
...     trays.total_bend_deg()
... except ValueError as problem:
...     print(problem)
T-1 branches at (3000 mm, 4000 mm), where Main and Row A meet, so there is no one way from end to end. Name the pathways of one way through.
```

Name the pathways of one way through it instead. `bends` and `total_bend_deg` in
[`pathways.bends`](../reference/pathways/bends.md) take a layout and a pathway, or several in a list:

```pycon
>>> from ictdesign.pathways.bends import total_bend_deg
>>> # Ask for one part of it instead
>>> total_bend_deg(hall, "Main")
0.0
```

## The bends of one cable

A routed cable has one path, whatever the trays around it do, so it can always be asked. `total_bend_deg` adds up its
bends from rack to rack, and `bend_points` lists them, with the inside radius of each:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A room with two cabinets and a tray
>>> room = Layout(Floor("Room", rect(0, 0, 9000, 6000), ceiling_mm=3600))
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> a1 = room.place(Rack(cabinet, name="A1"), 1800, 1330)
>>> b1 = room.place(Rack(cabinet, name="B1"), 7200, 4800)
>>> room.pathways.append(
...     Pathway("Tray", ((1200, 1865), (7000, 1865), (7000, 5600)), 304.8, product=ladder)
... )
>>> # Route a cable through it
>>> plan = route_cables(room, [Cable("A1-B1", "A1", "B1", CableLine.of("cat6a", 1))])
>>> cable = plan.cable("A1-B1")
>>> # Cables have bends too
>>> cable.total_bend_deg()
450
>>> # Each one, and whether it is too tight
>>> for bend in cable.bend_points():
...     print(f"{bend.name}: {bend.turn_deg} {bend.plane}, radius {bend.radius_mm} mm, {bend.risk}")
B1: 90 vertical, radius 101 mm, ok
B2: 90 plan, radius 152 mm, ok
B3: 90 plan, radius 304 mm, ok
B4: 90 plan, radius 152 mm, ok
B5: 90 vertical, radius 101 mm, ok
>>> # Or only between two points
>>> cable.total_bend_deg((3000, 1865), (7000, 4000))
90
```

A bend is `tight` when its inside radius is under the cable's least. That least is a multiple of the cable's outside
diameter for its type, 4 for this one, or the radius given with the cable. Set your own with `od_multiple`:

```pycon
>>> # A thicker cable, with no bend limit given
>>> osp = CableLine.custom(14.0, 1)
>>> routed = route_cables(room, [Cable("OSP", "A1", "B1", osp)])
>>> thick = routed.cable("OSP")
>>> # So the library can't judge its bends
>>> [bend.risk for bend in thick.bend_points()]
['unknown', 'unknown', 'unknown', 'unknown', 'unknown']
>>> # Give it a rule: 10 times the cable's diameter
>>> [bend.risk for bend in thick.bend_points(od_multiple=10)]
['tight', 'near', 'ok', 'near', 'tight']
```

`mark` numbers these too, with the tight ones in red:

```pycon
>>> from ictdesign.pathways.routing import fill_plan
>>> # Mark the tight ones on the plan
>>> tight = mark(fill_plan(room, routed), thick.bend_points(od_multiple=10), text_mm=170)
```

<!-- output: tight as total-bend-cable.svg -->
![The route's five bends numbered on the plan, the ones too tight for the cable in red](images/total-bend-cable.svg)

This cable came with no least radius, so its bends are `unknown` until you give a multiple. Give the cable itself one
(`min_bend_radius_mm`), and [`route_cables`](../reference/pathways/routing.md) reports every bend that is too tight for it
as a problem.

The total takes in the turn off the tray and the one over its waterfall at each rack. A cable laid in open tray isn't
pulled round all of them at once, so no limit is set on it here. [Route cables through tray](tray-routing.md) checks
the radius of each bend instead.

[Hold up conduit](conduit-supports.md) comes next.

A conduit that comes up from the floor (`foot_mm`, as in
[Bring cables up the wall of a telecom room](telecom-room-riser.md)) counts the length of its riser and the bend
at the top of it.

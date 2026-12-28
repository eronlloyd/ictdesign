---
index: 166
group: "Pathways"
summary: "the total bend of a conduit run between two points: every bend on the plan and up or down, listed, added up, numbered on the plan and in 3D, and put in a table."
---

# Add up the bends of a conduit run

How many degrees does this conduit turn through, from one end to the other? The answer decides whether a cable can
be pulled, and it is tedious to get from a drawing. The run is made of several pieces, some of its bends are
climbs that a plan doesn't show, and the count starts again at every pull box.

A [pathway system](pathway-systems.md) answers it in one call.

## A run to measure

This 2 in conduit goes over a duct and then turns a corner. [`go_over`](../reference/pathways/moves.md) makes three
pathways of it, one for each level:

```pycon
>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.moves import go_over
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> duct = Keepout("Duct", rect(3000, 0, 700, 3000), "duct", 2550, 2900)
>>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=3900, keepouts=[duct]))
>>> line = Pathway(
...     "C-3", ((500, 1500), (8000, 1500), (8000, 5500)), 55.8, 2700, product="conduit:emt-53"
... )
>>> hall.pathways += go_over(line, duct)
>>> run = systems.create(hall, "Backbone 3", connected_to="C-3")
>>> run.pathway_names
('C-3', 'C-3 over Duct', 'C-3 after Duct')
```

## The total, and each bend

```pycon
>>> run.total_bend_deg()
270.0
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
>>> hall.pathway_items.append(PullBox("PB-1", 6500, 1500, "C-3 after Duct"))
>>> run.total_bend_deg(end="PB-1"), run.total_bend_deg(start="PB-1")
(180.0, 90.0)
>>> run.total_bend_deg((1000, 1500), (3300, 1500))
90.0
>>> check(hall)
[]
```

[`check`](../reference/pathways/drops.md) holds every conduit of the layout to that limit, and to 30 m, on its own.

## See them

`mark` numbers the bends on a drawing, here on the plan:

```pycon
>>> from ictdesign.pathways.bends import mark
>>> from ictdesign.pathways.detail import pathway_plan
>>> plan = mark(pathway_plan(hall, radii=False), run.bends())
```

<!-- output: plan as total-bend-plan.svg -->
![A plan of the conduit with its five bends numbered, each with its angle](images/total-bend-plan.svg)

In 3D the climbs show too. Give `mark` the projection of the view:

```pycon
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view, projection
>>> model = ifc_model(hall, detail="fine")
>>> model.spaces = []
>>> view = model_view(model, azimuth_deg=30, elevation_deg=30, labels=False)
>>> view = mark(view, run.bends(), project=projection(30, 30, plan=True))
```

<!-- output: view as total-bend-3d.svg -->
![The conduit in 3D: four bends of 45 degrees over the duct, a pull box and one of 90 at the corner, each numbered](images/total-bend-3d.svg)

And as a table for the sheet:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.pathways.bends import bend_table
>>> table = bend_table(run.bends())
>>> sheet = Drawing(view=(0, 0, table.width, table.height()), units="mm", stroke=0.25, font=2.0)
>>> sheet = sheet.add(*table.draw(0, 0))
```

<!-- output: sheet as total-bend-table.svg -->
![The five bends in a table, with the total growing to 270](images/total-bend-table.svg)

## When it branches

A system with a branch has more than one way through it, so no one total. The error says where the branch is:

```pycon
>>> ladder = "generic:ladder-12x4"
>>> hall.pathways += [
...     Pathway("Main", ((500, 4000), (6500, 4000)), 304.8, 2400, product=ladder),
...     Pathway("Row A", ((3000, 4000), (3000, 5500)), 304.8, 2400, product=ladder),
... ]
>>> trays = systems.create(hall, "T-1", connected_to="Main")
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
>>> total_bend_deg(hall, "Main")
0.0
```

[Hold up conduit](conduit-supports.md) comes next.

A conduit that comes up from the floor (`foot_mm`, as in
[Bring cables up the wall of a telecom room](telecom-room-riser.md)) counts the length of its riser and the bend
at the top of it.

# Build a system

A system starts as lines. Each pathway is a list of points, a width, a height above the floor and a product.

## Draw the pathways

The room has a main ladder with two branches. One conduit is drawn, and `conduit_array` makes three of it, 120 mm apart, that turn
their corner side by side:

```pycon
>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.arrays import conduit_array
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # One duct across the room, with its underside at 2,950 mm
>>> duct = Keepout("Supply duct", rect(5000, 0, 700, 5000), "duct", 2950, 3350)
>>> room = Floor("North end", rect(0, 0, 12000, 5000), ceiling_mm=3900, keepouts=[duct])
>>> hall = Layout(room)
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> # Place a cabinet at each end of the routes: name, x, y
>>> for name, x, y in (("MDA", 700, 182), ("A1", 2700, 3700), ("B1", 7700, 3700)):
...     _ = hall.place(Rack(cabinet, name=name), x, y)
>>> # Two helpers, so each run is one line: a name and its points
>>> def tray(name, *points):
...     return Pathway(name, points, 304.8, 2700, product="generic:ladder-12x4")
>>> def conduit(name, *points):
...     return Pathway(name, points, 55.8, 3100, product="conduit:emt-53")
>>> # A main tray with two branches
>>> hall.pathways += [
...     tray("Main", (500, 1000), (11500, 1000)),
...     tray("Tray 12", (8000, 1000), (8000, 4500)),
...     tray("Tray 9", (3000, 1000), (3000, 4500)),
... ]
>>> # Draw one conduit, then copy it into a row of three
>>> first = conduit("C", (500, 1700), (10500, 1700), (10500, 4500))
>>> hall.pathways += conduit_array(first, columns=3, rows=1, spacing_mm=120)
>>> [pathway.name for pathway in hall.pathways]
['Main', 'Tray 12', 'Tray 9', 'C-A1', 'C-A2', 'C-A3']
```

The tray names are what a drawing import often gives. They say nothing about what feeds what.

## Make systems of them

`connected_to` follows the joints, so the branches come along with the main:

```pycon
>>> # Take in every tray joined to Main, or name the pathways yourself
>>> trays = systems.create(hall, "Trays", connected_to="Main")
>>> trays.pathway_names
('Main', 'Tray 12', 'Tray 9')
>>> backbone = systems.create(hall, "Backbone", ["C-A1", "C-A2", "C-A3"])
>>> print(f"{trays.length_mm / 1000:.1f} m of tray, {backbone.length_mm / 1000:.1f} m of conduit")
18.0 m of tray, 37.7 m of conduit
```

Fittings and supports are worked out from the lines. You never place an elbow or a hanger, and none is left behind when
a line moves:

```pycon
>>> from collections import Counter
>>> # Count the parts the system is made of
>>> sorted(Counter(part.kind for part in trays.components()).items())
[('segment', 6), ('support', 10), ('tee', 2), ('waterfall', 3)]
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, **options):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=30, elevation_deg=35, labels=False, **options)
>>> built = look(hall)
```

<!-- output: built as build-room.svg -->
![The room in 3D: a main ladder with two branches to cabinets, and three conduits beside it that turn a corner together](images/build-room.svg)

## Name the branches

`branch_names` suggests a name for each branch after the pathway it leaves, in the order they leave it. Change any you like,
then rename them. Pull boxes, drops and systems follow:

```pycon
>>> # Suggest names that follow the branches, then apply them
>>> names = trays.branch_names()
>>> names
{'Tray 9': 'Main-B1', 'Tray 12': 'Main-B2'}
>>> trays.rename_pathways(names).pathway_names
('Main', 'Main-B2', 'Main-B1')
```

A branch of `Main-B1` would be `Main-B1-B1`.

## Direction

A pathway runs from its first point to its last. The order matters where something is counted along it: branch numbers, the
numbers of the bends, and which end a pull starts from. `reverse` turns a system round without moving anything:

```pycon
>>> # Reversing turns the run's points round, in place
>>> backbone.pathways[0].points[0]
(500, 1700)
>>> backbone.reverse().pathways[0].points[0]
(10260.0, 4500.0)
>>> # Turn it back, for the pages that follow
>>> _ = backbone.reverse()
```

When a system has branches, `reverse()` turns every one of them. `reverse("Main")` turns only the main, and then the branches are
counted from its other end.

[Analyze it](analyze.md) comes next. More on systems: [name pathway systems and edit them](../../../../howto/pathway-systems.md).

---

Sources: [`pathways.systems`](../../../../reference/pathways/systems.md), [`pathways.arrays`](../../../../reference/pathways/arrays.md). The example is made up. Its limits are defaults
and still to be validated: check them against the code and the standard your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

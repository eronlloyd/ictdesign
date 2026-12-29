# Turns and obstacles

## Turning a corner

A tray has a bend. A hook run has only hooks, so the corner is made by the ones on each side of it. Put a hook close to
the corner on each side, and let the bundle sweep between them. Where the angle is sharp, take it in two steps:

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A line of J-hooks by size: 1, 2 or 4 in
>>> def hooks(name, size_in, points, z=2700):
...     return Pathway(name, points, size_in * 25.4, z, product=f"generic:jhook-{size_in}")
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=40, elevation_deg=20):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> # The same corner, turned square and in two steps
>>> corner = Layout(Floor("Corner", rect(0, 0, 8000, 5000), ceiling_mm=3300))
>>> corner.pathways += [
...     hooks("Square", 4, ((500, 1000), (3500, 1000), (3500, 4500))),
...     hooks("Two steps", 4, ((4500, 1000), (6400, 1000), (7300, 1900), (7300, 4500))),
... ]
>>> plan = pathway_plan(corner)
```

<!-- output: plan as corner.svg -->
![Two runs of J-hooks in plan: one that turns a square corner, and one that turns in two steps of 45 degrees](images/corner.svg)

The bundle's bend is the inside cable's bend. Keep it at the cable's own limit or more, and never pull a bundle round a
hook as if it were a pulley: lift it in instead.

## Around an obstacle

[`moves`](../../../../reference/pathways/moves.md) routes a hook run around, over or under an obstacle, as it does a tray:

```pycon
>>> from ictdesign.pathways.moves import go_around
>>> # A column in the way, from the floor to the ceiling
>>> column = Keepout("Column C-4", rect(3700, 1700, 600, 600), "column", 0, None)
>>> room = Layout(Floor("Room", rect(0, 0, 8000, 4000), ceiling_mm=3300, keepouts=[column]))
>>> # Draw the line straight, then let the library take it round
>>> straight = hooks("H-1", 4, ((500, 2000), (7500, 2000)))
>>> room.pathways.append(go_around(straight, column))
>>> around = pathway_plan(room)
```

<!-- output: around as around.svg -->
![A run of J-hooks that steps aside round a column and returns to its line](images/around.svg)

[Common obstacles](../obstacles.md) works through the rest. Keep off the ceiling grid, its wires, sprinkler pipes and ducts:
hooks need a support of their own.

## Watch for

- **The first and last hook of the turn.** They carry the bundle's side pull as well as its weight.
- **Two bundles in one corner.** The inside one gets crushed. Turn them on hooks of their own.
- **A diagonal shortcut** across a ceiling. It is less cable, but the next person can't follow it. Run square to the building.

---

Sources: ANSI/TIA-569; [`pathways.moves`](../../../../reference/pathways/moves.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

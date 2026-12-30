# Changing elevation, and risers

This is where hooks are at their best and their worst. A change of level costs nothing. A riser can't be done at all.

## Over an obstacle

Each hook hangs at its own height, so the next one is simply higher:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A line of J-hooks by size: 1, 2 or 4 in
>>> def hooks(name, size_in, points, z=2700):
...     return Pathway(name, points, size_in * 25.4, z, product=f"generic:jhook-{size_in}")
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=40, elevation_deg=20):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.components import components
>>> from ictdesign.pathways.moves import go_over, go_under
>>> from ictdesign.pathways.review import route
>>> # The duct fills the height from 2,500 to 2,900 mm
>>> duct = Keepout("Duct", rect(4000, 0, 600, 3000), "duct", 2500, 2900)
>>> over = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3800, keepouts=[duct]))
>>> over.pathways += go_over(hooks("H-1", 4, ((500, 1500), (8500, 1500))), duct)
>>> # The height of each hook, in order along the line
>>> [round(part.points[0][2]) for part in sorted(components(over), key=lambda part: part.points[0][0])]
[2700, 2700, 2700, 3000, 3000, 2700, 2700, 2700]
>>> route(over, [way.name for way in over.pathways]).review()
[]
>>> view = look(over, 30, 30)
```

<!-- output: view as over.svg -->
![A line of J-hooks that steps up over a duct and down again](images/over.svg)

There are no fittings and no bends to count. The two hooks beside the duct hold the bundle clear of its edges.

## Up and over with two 90s

There is no such move with hooks. The bundle climbs at a slope, from one hook to the next. If the climb is taller than the
distance between them, it is a riser.

## Under

```pycon
>>> # The beam reaches the ceiling, so the hooks go under it
>>> beam = Keepout("Beam", rect(4000, 0, 300, 3000), "beam", 2650, 3300)
>>> below = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3300, keepouts=[beam]))
>>> below.pathways += go_under(hooks("H-1", 4, ((500, 1500), (8500, 1500))), beam)
>>> view = look(below, 30, -15)
```

<!-- output: view as under-beam.svg -->
![A line of J-hooks that dips under a beam, seen from underneath](images/under-beam.svg)

A hook at a low point holds the bundle only from below. A tight bundle lifts out of it, so leave slack, and close the hook.

## Up a wall

A hook can't hold a cable that hangs past it. Ask for a riser, and the review says so:

```pycon
>>> # Two lines that meet on two levels: hooks can't do the climb between them
>>> tall = Layout(Floor("Riser", rect(0, 0, 8000, 3000), ceiling_mm=7600))
>>> tall.pathways += [
...     hooks("H-1", 4, ((500, 1500), (4000, 1500))),
...     hooks("H-2", 4, ((4000, 1500), (7500, 1500)), 6800),
... ]
>>> for issue in route(tall, ["H-1", "H-2"]).review():
...     print(issue.problem)
error (climb): H-1 to H-2 goes straight up 4100 mm: a hook holds cable from below, not cable that hangs past it. Take the cables up in a conduit or a tray.
```

What holds cable in a vertical run is friction and grip, and there are three ways to get it:

| Way | Use it for |
| --- | --- |
| **A conduit** up the wall, with the hooks ending at its mouth | Most risers from hooks |
| **A ladder or a basket** on the wall, with the cables tied to it | Many cables, or a shaft |
| **A cable grip** at the top, that carries the cable's weight | A single heavy cable |

The first one, drawn, with 60 cables in two 3 in conduits:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.components import product
>>> from ictdesign.pathways.transitions import conduits_for
>>> # How many 3 in conduits would 60 cables need?
>>> len(conduits_for([CableLine.of("cat6a", 60)], "emt-78"))
2
>>> # So conduits do the climb, with hooks at each end
>>> wall = Keepout("Wall", rect(4300, 0, 150, 3000), "wall", 0, 6500)
>>> riser = Layout(Floor("Riser", rect(0, 0, 8000, 3000), ceiling_mm=7600, keepouts=[wall]))
>>> riser.pathways.append(hooks("H-1", 4, ((400, 1500), (2400, 1500))))
>>> for n, y in enumerate((1430, 1570), 1):
...     for name, z, points in (
...         ("up", 2700, ((2500, y), (4000, y))),
...         ("over", 6800, ((4000, y), (5400, y))),
...     ):
...         od_mm = product("conduit:emt-78").outer_mm
...         riser.pathways.append(Pathway(f"C-{n} {name}", points, od_mm, z, product="conduit:emt-78"))
>>> riser.pathways.append(hooks("H-2", 4, ((5500, 1500), (7500, 1500)), 6800))
>>> view = look(riser, 335, 15)
```

<!-- output: view as riser.svg -->
![J-hooks that end at two conduits, which rise up a wall to more J-hooks above](images/riser.svg)

## Between floors

The same, through a sleeve in the slab. [Walls, floors and bonding](penetrations.md) has the seal.

## Watch for

- **A hook high above its neighbors.** The bundle hangs from it, and it carries more than its share.
- **A long drop to an outlet** straight off the last hook. Bring the cables down in a conduit or a wall, not in the air.

---

Sources: ANSI/TIA-569; NFPA 70, 800.24 (cables supported so that they aren't damaged); [`pathways.jhooks`](../../../../reference/pathways/jhooks.md) and [`pathways.moves`](../../../../reference/pathways/moves.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

# Turns, level changes and branches

A tray can be cut and bent. A raceway cannot, so the route has to use the elbows and tees that are made. Here are all of
them, for each size:

```pycon
>>> from ictdesign.pathways.raceway_parts import fittings
>>> from ictdesign.pathways.raceways import sizes
>>> # The fittings made for each size
>>> for size in sizes():
...     print(f"{size.slug}: {', '.join(fittings(size.slug))}")
2x2: bend-45, bend-90, up-45, up-90, down-45, down-90, tee, cross
6x2: bend-45, bend-90, up-45, down-45, down-90, tee, cross
4x4: bend-45, bend-90, up-45, up-90, down-45, down-90, tee, cross
6x4: bend-45, bend-90, up-45, up-90, down-45, down-90, tee, cross
12x4: bend-45, bend-90, up-45, down-45, down-90, tee, cross, tee-6x4, cross-6x4
24x4: bend-45, up-45, down-45, tee, tee-12x4, cross, cross-12x4
```

`bend` is a flat elbow, `up` and `down` one that changes level, and `tee-6x4` a tee with a 6 x 4 in branch.

## Turning

Where a 90° elbow is not made, use two of 45° with a straight between them. `check` says so:

```pycon
>>> from ictdesign.pathways.raceways import check
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A room with any number of runs, each a name, a size, its points and a height
>>> def room(*runs):
...     layout = Layout(Floor("Room", rect(0, 0, 9000, 5000), ceiling_mm=3600))
...     for name, size, points, up_mm in runs:
...         wide_mm = int(size.partition("x")[0]) * 25.4
...         layout.pathways.append(
...             Pathway(name, points, wide_mm, up_mm, product=f"generic:raceway-{size}")
...         )
...     return layout
>>> # A square corner in 24 in raceway
>>> square = room(("FR-1", "24x4", ((500, 1000), (6000, 1000), (6000, 4500)), 2500))
>>> print(check(square)[0].message)
FR-1 needs a 90 degree flat elbow, which is not made for generic:raceway-24x4: turn in two 45 degree elbows.
>>> # The same corner in two turns of 45 degrees
>>> eased = room(("FR-1", "24x4", ((500, 1000), (5000, 1000), (6000, 2000), (6000, 4500)), 2500))
>>> check(eased)
[]
```

## Changing level

Two elbows and a riser take a run up or down. Between two sizes the elbows are in the smaller one, with an
adapter on the wider run, unless only the larger size has both elbows:

```pycon
>>> from ictdesign.pathways.components import components
>>> from ictdesign.pathways.raceway_parts import piece
>>> # Two runs of different sizes, meeting on two levels
>>> climb = room(
...     ("High", "12x4", ((500, 2500), (4000, 2500)), 3000),
...     ("Low", "4x4", ((4000, 2500), (8500, 2500)), 2200),
... )
>>> check(climb)
[]
>>> # The fittings that join them
>>> for part in components(climb):
...     if part.kind not in ("segment", "support", "riser-support"):
...         print(part.product.slug, piece(part))
raceway-4x4 riser
raceway-4x4 vertical-outside-bend-90
raceway-4x4 vertical-inside-bend-90
raceway-6x4 reducer-4x4
raceway-12x4 reducer-6x4
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> climbing = model_view(ifc_model(climb), azimuth_deg=25, elevation_deg=20, labels=False)
```

<!-- output: climbing as raceway-level.svg -->
![A wide yellow raceway that narrows through two adapters, turns down, and goes on lower at the smaller size](images/raceway-level.svg)

## Branching and narrowing

Narrow the run after its branches have taken their cords. A tee is made in the run's own size and with one or two
smaller branches, and an adapter does the rest. `adapters` gives the way between two sizes:

```pycon
>>> from ictdesign.pathways.raceway_parts import adapters
>>> # The adapters that take one size to another, in order
>>> for big, small in (("6x4", "4x4"), ("12x4", "6x4"), ("12x4", "4x4"), ("24x4", "4x4")):
...     print(" to ".join(adapters(big, small)))
6x4 to 4x4
12x4 to 6x4
12x4 to 6x4 to 4x4
24x4 to 12x4 to 6x4 to 4x4
```

Each adapter takes length: 167 to 279 mm where the maker gives one. Leave that much straight run at a branch, or the next
fitting will not fit. `check_fittings` finds a run that is too short.

---

Sources: [`data/raceway_parts.toml`](../../../../reference/data/raceway_parts.md);
[`pathways.raceway_parts`](../../../../reference/pathways/raceway_parts.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. FiberGuide is a trademark of CommScope, and FiberRunner of Panduit.

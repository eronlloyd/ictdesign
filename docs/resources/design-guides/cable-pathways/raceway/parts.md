# Every part

Two makers' kits, CommScope FiberGuide and Panduit FiberRunner, are in the library with their part numbers.
Designs name no maker. The number comes in when the parts are ordered.

## The gallery

![Twenty-six pieces of yellow fiber raceway: a straight section, a cover, a divider, a junction, elbows, tees, crosses, adapters, flares, an end cap, side exits, downspouts and an island tee](images/fittings-raceway.svg)

## The parts on a layout

A design places the pieces by itself. Here are most of them on one layout, each where it would be used, with a count
of each:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.components import components
>>> from ictdesign.pathways.raceway_parts import piece
>>> from ictdesign.pathways.raceways import size_of
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> gallery = Layout(Floor("Gallery", rect(0, 0, 12000, 7000), ceiling_mm=4000))
>>> # Add a run by its size, with the parts chosen for it
>>> def add(name, size, points, *fitted, up_mm=2500):
...     made = size_of(f"generic:raceway-{size}")
...     gallery.pathways.append(
...         Pathway(name, points, made.width_mm, up_mm, product=made.product, fitted=fitted)
...     )
>>> # Branches, a cross and a split of the main run
>>> add("Main", "12x4", ((500, 1500), (7000, 1500)), "trumpet-flare")
>>> add("Tee", "6x4", ((2000, 1500), (2000, 3500)), "end-elbow")
>>> add("Cut in", "4x4", ((3500, 1500), (3500, 3500)), "cut-in-tee", "trumpet-flare")
>>> add("Cross", "6x4", ((5500, 300), (5500, 3500)), "blind-end")
>>> add("Left", "6x4", ((7000, 1365), (11500, 1365)), "blind-end")
>>> add("Right", "6x4", ((7000, 1635), (8500, 1635), (8500, 3000)), "blind-end")
>>> # Then runs that change size, direction and level
>>> add("Tapers", "6x4", ((500, 5500), (3500, 5500)))
>>> add("Thin", "4x4", ((3500, 5500), (6000, 5500), (7000, 4500), (8500, 4500)))
>>> add("Low", "4x4", ((8500, 4500), (11500, 4500)), "end-elbow", up_mm=1700)
>>> # Count every fitting the library drew
>>> kinds = {}
>>> for part in components(gallery):
...     if part.kind not in ("segment", "support", "riser"):
...         kinds[piece(part)] = kinds.get(piece(part), 0) + 1
>>> for name in sorted(kinds):
...     print(kinds[name], name)
2 bend-45
1 bend-90
4 blind-end
1 cross-6x4
1 cut-in-tee-4x4
2 end-elbow
1 reducer-4x4
1 reducer-6x4-dual
1 tee-6x4
2 trumpet-flare
1 vertical-inside-bend-90
1 vertical-outside-bend-90
>>> gallery_view = model_view(ifc_model(gallery), azimuth_deg=25, elevation_deg=40, labels=False)
```

<!-- output: gallery_view as raceway-gallery.svg -->
![Yellow raceway in three sizes with a flare, a tee, a cut-in tee, a cross, a dual adapter, elbows, an adapter in line, a change of level and elbows down at two ends](images/raceway-gallery.svg)

## What each one is for

| Piece | Use it to | Watch for |
| --- | --- | --- |
| Straight section | Run | Sold in 6 ft or 10 ft, by maker |
| Elbow, 45° or 90° | Turn on one level | No 90° in 24 x 4 in |
| Up or down elbow | Change level | No 90° up in 6 x 2 or 12 x 4 in, and no 90° at all in 24 x 4 in |
| Tee and cross | Branch, or let two runs meet | The branch sizes that are made |
| Adapter | Change size in line | Not every pair is made: some take two |
| Left or right adapter | Change size and keep one side straight | Which side: it is named as seen from the wider end |
| Dual adapter | Split one run into two | 12 x 4 to two 6 x 4 in only |
| Cut-in tee | Branch off a raceway already in place | One maker only, and the branch no wider than the run |
| Island tee | Send cords down in the middle of a run, round a spool | 12 in wide exits only |
| Expandable section | Close a short gap with no cutting | How short and long it goes |
| Side exit | Let one rack's cords out over the wall | Cords it takes, by size |
| Downspout | Let cords out through the floor | It is a section of its own, with two junctions |
| Slack section | Take up the extra length of the cords, round spools | Made in 6 x 4 and 12 x 4 in |
| Exit tube | Lead cords from an exit to the top of a rack | One on a 2 in exit, two on a 4 in one |
| Support bracket | Hold the run on one rod, a ladder rack or a pedestal | No load is published: ask the maker |
| Trumpet flare | Finish an open end | Never leave a sawn edge |
| End cap | Close an end nothing leaves by | |
| Cover | Keep dust and hands out | One on each fitting too |
| Junction kit | Join any two pieces | One for every joint |

The two makers do not sell the same list. `check` says what one of them lacks:

```pycon
>>> from ictdesign.pathways.raceways import check
>>> # Check it against one maker's range, to see what it doesn't make
>>> for problem in check(gallery, maker="fiberrunner"):
...     print(problem.message)
Cut in takes a cut-in tee with a 4 x 4 in branch, which is not made by Panduit FiberRunner for generic:raceway-12x4: use a tee.
```

---

Sources: [`data/raceway_parts.toml`](../../../../reference/data/raceway_parts.md), with the document and page of every part.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. FiberGuide is a trademark of CommScope, and FiberRunner of Panduit.

# Size and supports

## Fill

Fill a new raceway to a **quarter** of its section and never past half. Cords cannot be pulled through a full one, and
the ones at the bottom are the ones someone will need to take out.

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.raceways import fill_pct, size_for, sizes
>>> # The smallest raceway for each number of 2 mm cords
>>> for cords in (100, 300, 1000, 2000, 4000):
...     line = [CableLine.custom(2.0, cords, label="Cord")]
...     size = size_for(line)
...     print(f"{cords} cords of 2 mm: {size.slug}, {fill_pct(size.name, line):.0f} %")
100 cords of 2 mm: raceway-2x2, 12 %
300 cords of 2 mm: raceway-6x2, 12 %
1000 cords of 2 mm: raceway-6x4, 20 %
2000 cords of 2 mm: raceway-12x4, 20 %
4000 cords of 2 mm: raceway-24x4, 20 %
```

Count the cords the raceway will hold when every rack is full, not the ones on the first day.

## Exits

An exit is often the tightest place on the route. Each takes so many cords of a size:

```pycon
>>> from ictdesign.pathways.raceways import exit_for
>>> # How many exits bring the cords down, and of which size
>>> for cords in (144, 288, 576):
...     slug, count = exit_for(
...         [CableLine.custom(2.0, cords, label="Cord")], product="generic:raceway-12x4"
...     )
...     print(f"{cords} cords: {count} x {slug}")
144 cords: 1 x side-exit-2
288 cords: 1 x side-exit-2
576 cords: 1 x side-exit-4
```

Put one over each rack, at the side where its cords go down, and keep the drop short.

## Load and supports

The raceway is held every 5 ft (1.5 m), and on each side of a fitting. The load is small, and is worth a check when the
cords are thick or the raceway is wide. Three sizes have a published load, at a 5 ft span:

```pycon
>>> # Not every size has a published load
>>> for size in sizes():
...     load = size.load_kg_per_m
...     print(size.slug, f"{load:.1f} kg/m" if load else "no load published")
2x2 no load published
6x2 no load published
4x4 7.1 kg/m
6x4 10.6 kg/m
12x4 21.1 kg/m
24x4 no load published
```

For the rest, the library works one out in proportion to the section, and says so.

The supports are ordinary ones: a trapeze, or a bracket on a rod, a ladder rack or a strut. The library draws and
checks the trapeze.

- Hang the raceway **below** the trays, where hands reach it. Cords change more often than trunks.
- Leave 6 in (150 mm) or more over it, so a cover can open.
- Line the hangers up with the junctions' neighbors, not on the junctions: the kit needs room round it.

---

Sources: Panduit, *Pathways and Cable Bundling* (2019); CommScope, FiberGuide data sheet (CO-115136.3-EN);
[`data/raceways.toml`](../../../../reference/data/raceways.md). The room to leave over it is ours.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. FiberGuide is a trademark of CommScope, and FiberRunner of Panduit.

# Size, fill and distance

There are two fills here: the cable in its tube, and the tube cable in its tray or conduit. They have different rules.

## The cable in the tube

Fill by **diameter**, not by area. Air drags the cable along, so the cable has to leave room for the air, and must be stiff
and snug enough not to buckle:

```pycon
>>> from ictdesign.pathways.microducts import MICRO_CABLES, check_jetting
>>> # Try three cables in four sizes of tube
>>> for slug in ("ofs-midia-gx-72", "afl-microcore-144", "afl-microcore-288"):
...     cable = MICRO_CABLES[slug]
...     for tube in ("8.5-6", "10-8", "12.7-10", "18-14"):
...         found = check_jetting(cable.od_mm, tube)
...         print(
...             f"{cable.fibers} fibers, {cable.od_mm} mm, in {tube}: {found.ratio:.0%}, {found.status}"
...         )
72 fibers, 5.2 mm, in 8.5-6: 87%, high
72 fibers, 5.2 mm, in 10-8: 65%, ok
72 fibers, 5.2 mm, in 12.7-10: 52%, ok
72 fibers, 5.2 mm, in 18-14: 37%, low
144 fibers, 6.3 mm, in 8.5-6: 105%, high
144 fibers, 6.3 mm, in 10-8: 79%, high
144 fibers, 6.3 mm, in 12.7-10: 63%, ok
144 fibers, 6.3 mm, in 18-14: 45%, low
288 fibers, 8.1 mm, in 8.5-6: 135%, high
288 fibers, 8.1 mm, in 10-8: 101%, high
288 fibers, 8.1 mm, in 12.7-10: 81%, high
288 fibers, 8.1 mm, in 18-14: 58%, ok
```

The range used here, one maker's, is 50 to 75 % of the inside diameter. So **choose the cable first**. A building full of 8.5/6 mm
tubes will never take a 144-fiber cable of 6.3 mm.

## How many tubes

Count the pairs of places, then the growth:

| | Tubes |
| --- | --- |
| Paths needed on the first day | One each |
| A second cable on the same path later | One each. Don't plan to blow a second cable into a used tube |
| Growth | At least as many again |
| A damaged tube | One in each tube cable |

A tube costs little and the labor to install it is the same. Four paths today is a 7-way or a 12-way.

## The tube cable in a tray or a conduit

Here it is a cable like any other, filled by area. `Product.line` gives it as one:

```pycon
>>> from ictdesign.pathways.microducts import Product
>>> from ictdesign.pathways.transitions import tray_holds
>>> # How many of each tube cable a tray holds, and how many paths that makes
>>> for ways in (4, 7, 12, 24):
...     tube = Product.make("fp", ways, microduct="8.5-6", jacket="riser")
...     tray = tray_holds("generic:ladder-12x4", tube.line())
...     print(f"{ways}-way: a 12 in ladder holds {tray}, or {tray * ways} paths")
4-way: a 12 in ladder holds 35, or 140 paths
7-way: a 12 in ladder holds 23, or 161 paths
12-way: a 12 in ladder holds 13, or 156 paths
24-way: a 12 in ladder holds 6, or 144 paths
```

The middle sizes carry the most paths in the same tray. The largest is hard to
turn. Add the weight of the cables that will be blown in later. The tray has to carry them too:

```pycon
>>> # Allow for the cables still to come: one of 0.012 kg/m in every tube
>>> tube = Product.make("fp", 7, microduct="8.5-6", jacket="riser")
>>> empty, full = tube.line(), tube.line(cable_kg_per_m=7 * 0.012)
>>> print(
...     f"{empty.weight_kg_per_m:.2f} kg/m empty, {full.weight_kg_per_m:.2f} kg/m with every tube used"
... )
0.37 kg/m empty, 0.46 kg/m with every tube used
```

## How far

One maker gives 3,000 ft (914 m) as a typical distance to blow in one go. Bends, dirt, wet tubes, a loose coupler or a tight
fill all shorten it. For anything longer, blow from a point in the middle both ways, or set a second machine there.

That is much farther than a cable can be pulled through conduit. A blown cable is never under much tension, because the air
carries it along its whole length.

---

Sources: Dura-Line, jetting and *Enterprise* documents, cited in [`data/duraline.toml`](../../../../reference/data/duraline.md);
AFL and OFS cable sheets, cited in [`data/micro_cables.toml`](../../../../reference/data/micro_cables.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

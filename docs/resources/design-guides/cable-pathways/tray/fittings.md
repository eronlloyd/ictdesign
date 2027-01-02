# Every fitting, and what can be made on site

Everything a tray does along its route comes from a short list of pieces. Here is each one the library draws, for
ladder, basket and solid tray. All are generated from the same data that counts them, so a kind that is added to the
library but not to this gallery fails its tests.

![Fourteen ladder pieces: bends at four angles, a tee, a cross, a splice, a reducer, offsets, an up and over, a vertical tee and a waterfall](images/fittings-ladder.svg)

![The same fourteen pieces in basket tray](images/fittings-basket.svg)

![The same fourteen pieces in solid tray](images/fittings-solid.svg)

## What each one is for

| Piece | Use it to | Watch for |
| --- | --- | --- |
| Bend, 30° to 90° | Change direction on one level | The radius, and the angles that are made |
| Tee | Send a branch off to one side | Small cables sagging across its rungs |
| Wye | Send a branch off at 45° | Its length, and its hand: cables turn easily one way only |
| Cross | Let two routes meet | Cables of both piling up in the middle |
| Splice | Join two lengths | Where in the span it falls, and its bond |
| Reducer | Narrow after a branch | Which side stays straight |
| Offset | Change level a little | Two sloped bends need length |
| Up and over | Change level a lot in little floor | Two 90s need height |
| Vertical tee | Drop or raise a branch from a run | Cables crossing the run to reach it |
| Waterfall | Let cables leave without a sharp edge | Its lip must line up with the cabinet |

The list, with a source for each row, is in
[`data/tray_fittings.toml`](../../../../reference/data/tray_fittings.md):

```pycon
>>> from ictdesign.pathways.components import fitting_kinds
>>> # The fittings made for basket tray, with their angles
>>> for slug, row in fitting_kinds().items():
...     if "basket" in row["carriers"]:
...         print(f"{slug}: {row['label']}, {', '.join(f'{a}°' for a in row['angles_deg'])}")
bend: Horizontal bend, 30°, 45°, 60°, 90°
tee: Horizontal tee, 90°
cross: Horizontal cross, 90°
connector: Splice connector, 0°
reducer: Reducer, 0°
vertical-outside-bend: Vertical outside bend, 30°, 45°, 60°, 90°
vertical-inside-bend: Vertical inside bend, 30°, 45°, 60°, 90°
vertical-tee: Vertical tee, 90°
riser: Riser (vertical straight section), 90°
waterfall: Waterfall (drop-out), 90°
```

## Shaped on site or made in a factory

| Tray | How it turns | Freedom |
| --- | --- | --- |
| Ladder, solid, ventilated | Made fittings, bolted in | Least. Cuts are square, and holes are drilled for splices |
| Basket | Cut wires, bend, clamp | Great, in steps of a wire |
| Bendable tray | By hand, with no cuts | Greatest, in small sizes |
| Cable runway | Clamps at any angle, square junctions | Good on one level |

### Basket

An installer cuts the side wires and some of the bottom ones, then folds the tray. The number of cuts sets the radius:
one fold gives a square corner, several give a sweep. Every fold is closed with splices. One maker's guide uses 3 splices
for a square 90° in 12 in tray and 6 or 7 for one with a radius. A vertical bend needs only the side wires cut. So
three things belong on the drawing: **"sweep, with a radius of ..."**, the number of splices, and the supports on each
side.

### Bendable tray

Snake Tray's 101 series is the best known. It bends by hand with no cuts and no fittings, in widths of about 3 to 18 in
and lengths of about 8 ft. It is anchored about every 4 to 5 ft, under raised floors or flat against a wall as a riser.
Its 201 series hangs from the center, and has tees and drop-outs. That makes it the easiest answer to a crowded
underfloor or a short, twisting route. Its sheet gives no load rating, so ask for one before you use it for a heavy or
long run.

### Two relatives

- **Cable runway** (ladder rack) is light tubular ladder with open sides. It crosses above racks in telecommunications
  rooms, and its junctions are square, so cables need spools or curved guides at them.
- **Fiber raceway**, such as CommScope's FiberGuide or Panduit's FiberRunner, is a closed plastic trough with its own
  fittings, all made to keep fiber's bend radius. It is a system of its own:
  see [Designing with fiber raceway](../raceway/index.md).

---

Sources: ABB Thomas & Betts, [wire basket configuration
methods](https://tnb.ca.abb.com/en/pdf-catalogues/cable-tray-systems/steel-wire-basket-tray/configuration-methods.pdf),
pp. C40 to C46; Snake Tray, [101
series](https://www.snaketray.com/wp-content/uploads/2025/10/snake-tray-101-series.pdf) and [201
series](https://www.snaketray.com/product-catalog/snake-tray/201-series-snake-tray/);
[CommScope raceways](https://commscope.com/product-type/cable-management/raceways);
[Panduit FiberRunner](https://www.panduit.com/en/products/featured-products/fiberrunner-cable-routing-system.html).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

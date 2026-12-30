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

- Hang the raceway **below** the trays, where hands reach it. Cords change more often than trunks.
- Leave 6 in (150 mm) or more over it, so a cover can open.
- Line the hangers up with the junctions' neighbors, not on the junctions: the kit needs room round it.

### What holds it

A trapeze holds any size. The makers also sell brackets of their own, and `held_by` names the one to use:

| Holder | `held_by` | Use it when |
| --- | --- | --- |
| Trapeze | leave it out | The raceway is wide, or shares its hangers with a tray |
| Bracket beside one rod | `rod-bracket` | One rod per support is enough, and the exits are all on the other side |
| C-shaped bracket under one rod | `c-bracket` | Cords leave on both sides |
| The lower C-shaped bracket | `c-bracket-low` | The same, with less room under the ceiling |
| Bracket on a ladder rack | `ladder-rack-bracket` | A ladder rack already runs right under the raceway |
| Arm on a pedestal | `post-bracket` | The raceway is under a raised floor |

Here is a raceway over four cabinets, on brackets with the rod beside them, and a wider one beside it in C-shaped
brackets:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways import tray_supports
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> room = Layout(Floor("Fiber room", rect(0, 0, 7000, 3600), ceiling_mm=3200))
>>> for i in range(4):
...     room.racks.append(PlacedRack(Rack(cabinet, name=f"C{i + 1}"), 1000 + 800 * i, 900))
>>> # One rod beside each bracket, and a slack section 5 m along
>>> row = Pathway(
...     "Row",
...     ((500, 800), (6500, 800)),
...     152.4,
...     2500,
...     product="generic:raceway-6x4",
...     held_by="rod-bracket",
...     slack_at=((5200, 800),),
... )
>>> # One rod over each bracket
>>> main = Pathway(
...     "Main",
...     ((500, 2800), (6500, 2800)),
...     304.8,
...     2500,
...     product="generic:raceway-12x4",
...     held_by="c-bracket-low",
... )
>>> room.pathways += [row, main]
>>> held = model_view(ifc_model(room), azimuth_deg=25, elevation_deg=20, labels=False)
```

<!-- output: held as raceway-held.svg -->
![Two yellow raceways over a room: a narrow one on brackets with a rod beside each, tubes going down from its exits to four cabinets and five spools near its end, and a wider one in C-shaped brackets under one rod each](images/raceway-held.svg)

The library puts the rod on the side away from the exits. No maker publishes a load for these brackets, so work out what
each has to carry and ask:

```pycon
>>> for problem in tray_supports.check(room):
...     print(problem.message)
Each support of Row carries up to 21.3 kg, and no load is published for a rod-bracket: ask its maker.
Each support of Main carries up to 42.6 kg, and no load is published for a c-bracket-low: ask its maker.
```

[Hold it, store slack and reach the racks](../../../../howto/fiber-raceway.md#hold-it-store-slack-and-reach-the-racks)
in the how-to guide shows the ladder rack bracket and the arm under a raised floor.

## Slack

Cords come in set lengths, so most are too long. Left in the run, the extra fills it. A **slack section** is a straight
piece with spools in it, made in 6 x 4 and 12 x 4 in, where a cord goes round once and comes back. `slack_at` puts one
at a point of the run, as at the end of the row above. The longest loop, round all five spools, takes up this much:

```pycon
>>> from ictdesign.pathways.raceways import slack_loop_m
>>> slack_loop_m(5)
2.72
```

Put it where someone can stand under it, and count the loops in the fill there. More slack than that is a sign that the
cords were ordered too long.

## Down to the rack

A flexible **exit tube** leads the cords from an exit to the top of the rack, so none hangs loose. A 2 in exit takes one
tube and a 4 in exit takes two. The parts list takes the shortest length sold that reaches:

```pycon
>>> from ictdesign.pathways.raceway_parts import order_list
>>> # The brackets, the slack section and the tubes in one maker's list
>>> for line in order_list(room, "fiberguide"):
...     if any(word in line.slug for word in ("bracket", "slack", "tube")):
...         print(line.quantity, line.number or "(no number)", line.name)
4 FGS-MIDY-5F Flexible tube, 2 in, 5 ft long
4 FGS-MEX1-C-0F Adapter from a 2 x 2 in opening to a 2 in tube
5 FGS-HNTR-1/2 Bracket on one rod beside the raceway, 6 x 4 in
1 FGS-MSHS-STOR-B Slack section
5 FGS-HNTS-F-1/2-LP Low C-bracket on one rod over the raceway, 12 x 4 in
```

---

Sources: Panduit, *Pathways and Cable Bundling* (2019); CommScope, FiberGuide data sheet (CO-115136.3-EN);
[`data/raceways.toml`](../../../../reference/data/raceways.md). The room to leave over it is ours.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. FiberGuide is a trademark of CommScope, and FiberRunner of Panduit.

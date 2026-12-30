# Tutorial: splice outside plant fiber

In this tutorial you'll plan the splices in an outside plant splice closure. You'll place a
fiber cable across a small campus, let the reel break in a hand hole, and splice it through. Then
you'll branch a drop to a third building and feed it through a PON splitter, check the plan, and
draw the splice diagram the splicer works from.

Each code block is a Python session you can follow along in, and each one is run as a test, so
the output shown here is what you'll see. It starts from scratch. It assumes only the basics of
the [quick start tutorial](../tutorial01.md). The recipe
[Plan a campus's outside plant](../../howto/outside-plant.md) covers each piece of the site in
more depth.

## What we're building

The East campus has three buildings:

- **HQ**, where the fiber starts in the main cross-connect;
- the **Shop**, 300 m east;
- the **Annex**, north of the halfway point, which needs a few fibers from a PON splitter.

A hand hole, HH-1, sits where the Annex's duct leaves the main route. A 72-fiber cable runs from
HQ to the Shop through HH-1. It comes on 200 m reels, so it breaks at HH-1, and a splice closure
there joins the two reels and branches the Annex's drop.

## The site

A [`Site`](../../reference/spaces/site.md) holds everything outside the buildings, on a grid in
mm with x east and y south. Each building has a footprint and a floor whose entrance conduit is
where its cable comes in:

```pycon
>>> from ictdesign.spaces.entrance import EntranceConduit
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> # A building with one floor, and a conduit where the cable comes in
>>> def building(name, x, y, width, depth, conduit):
...     floor = Layout(Floor("Level 1", rect(0, 0, width, depth)))
...     floor.entrance.append(EntranceConduit("EC-1", conduit))
...     return SiteBuilding(name, rect(x, y, width, depth), origin_mm=(x, y), layouts=[floor])
>>> site = Site("East campus", boundary=rect(-10000, -120000, 380000, 160000))
>>> site.buildings += [
...     building("HQ", 0, -10000, 30000, 20000, ((30000, 10000), (27000, 10000))),
...     building("Shop", 330000, -5000, 15000, 10000, ((0, 5000), (3000, 5000))),
...     building("Annex", 170000, -100000, 20000, 15000, ((10000, 15000), (10000, 12000))),
... ]
```

The hand hole is a [structure](../../reference/pathways/structures.md), and each duct route
runs from one structure or building to the next:

```pycon
>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> # A hand hole in the middle, with a duct to each building
>>> site.structures.append(Structure("HH-1", 180000, 0, "handhole-30x48x36-t22"))
>>> site.pathways += [
...     DuctRoute("D-1", ((30000, 0), (180000, 0)), a="HQ", b="HH-1", ducts=2, elevation_mm=-760),
...     DuctRoute("D-2", ((180000, 0), (330000, 0)), a="HH-1", b="Shop", ducts=2, elevation_mm=-760),
...     DuctRoute("D-3", ((180000, 0), (180000, -85000)), a="HH-1", b="Annex", elevation_mm=-610),
... ]
>>> from ictdesign.spaces.site_plan import site_plan
>>> d = site_plan(site)
```

<!-- output: d as splicing-site.svg -->
![The East campus: HQ at the west end, the Shop at the east end, the Annex to the north, and hand hole HH-1 where duct D-3 to the Annex leaves the route of D-1 and D-2](images/splicing-site.svg)

## Place the cable

[`placement`](../../reference/routing/site.md) routes a cable through the site and gives its
[`Placement`](../../reference/cabling/osp.md). The cable is a 72-fiber loose tube from
[`osp_cables.toml`](../../reference/data/osp_cables.md):

```pycon
>>> from ictdesign.routing.site import placement
>>> # Take the cable through the ducts from HQ to the shop
>>> f1 = placement(site, "F-1", "loose-tube-72", "HQ", "Shop")
>>> f1.path
('D-1', 'D-2')
```

A reel holds 200 m, and the route with slack is longer than that. Give the placement its
`reel_m`, store 15 m of slack at HH-1 for the splicer, and put a splice closure there. The cable
breaks at the last closure before its reel runs out:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.cabling import osp
>>> from ictdesign.cabling.osp import Closure, Slack
>>> # Store 15 m at the hand hole for the closure, and buy the cable on 200 m reels
>>> f1 = replace(f1, slack=(Slack("HH-1", 15, "closure"),), reel_m=200)
>>> site.cables.append(f1)
>>> sc1 = Closure("SC-1", "HH-1", "inline-closure-96")
>>> site.closures.append(sc1)
>>> # Two reels, so the cable has to be joined where they meet
>>> for reel in osp.reels(site, f1):
...     print(reel.index, reel.a, reel.b, reel.length_m)
1 HQ HH-1 165.0
2 HH-1 Shop 150.0
>>> # 72 splices to make there, and no problems
>>> osp.splices(site, sc1), osp.check(site)
(72, [])
```

Every fiber of the cable meets its other reel in SC-1, so the closure holds 72 splices. The
in-line closure holds 96, and [`osp.check`](../../reference/cabling/osp.md) finds nothing wrong.

## The closure's splice plan

[`osp.splice_plan`](../../reference/cabling/osp.md) gives the closure's
[`SplicePlan`](../../reference/cabling/splices.md) as the site has it. The reel that arrives is
on the A side, the one that leaves is on the B side, and they are spliced straight through,
fiber for fiber, filling the closure's 24-fiber trays in order:

```pycon
>>> # Plan the splices in the closure: cables on side A and side B
>>> plan = osp.splice_plan(site, sc1)
>>> [c.name for c in plan.a], [c.name for c in plan.b]
(['F-1 reel 1'], ['F-1 reel 2'])
>>> len(plan.splices), plan.splices[-1]
(72, Splice(a_cable='F-1 reel 1', a_fiber=72, b_cable='F-1 reel 2', b_fiber=72, tray=3, slot=24, kind='fusion'))
```

Each fiber has its place in the TIA-598 color code: fiber 61 is the first fiber of the sixth
tube, blue in a white tube. [`strand`](../../reference/cabling/splices.md) gives it:

```pycon
>>> from ictdesign.cabling.splices import strand
>>> # Fiber 61, by its buffer tube and color
>>> s = strand(plan.cable("F-1 reel 1"), 61)
>>> s.tube, s.tube_color, s.color
(6, 'White', 'Blue')
```

## Branch a drop to the Annex

The Annex gets a 12-fiber drop, F-2, placed from HH-1. A cable that starts at the closure comes
into the plan on the B side, with no splices yet:

```pycon
>>> # A second cable, to the annex, enters the same closure
>>> f2 = placement(site, "F-2", "drop-flat-12", "HH-1", "Annex")
>>> site.cables.append(f2)
>>> plan = osp.splice_plan(site, sc1)
>>> [c.name for c in plan.a], [c.name for c in plan.b]
(['F-1 reel 1'], ['F-1 reel 2', 'F-2'])
```

The Shop needs only the first five tubes, fibers 1 to 60. Keep those splices, and leave the
sixth tube of each reel unspliced in the closure:

```pycon
>>> # Keep fibers 1 to 60 straight through, and free the rest
>>> plan.splices = [s for s in plan.splices if s.a_fiber <= 60]
>>> len(plan.splices)
60
```

## Feed it through a splitter

The Annex is served by PON: one fiber from HQ feeds a 1×8 splitter in the closure, and the
splitter's eight outputs go out on the drop. A [`Splitter`](../../reference/cabling/splices.md)
sits in the plan like a cable, and `input()` and `output()` number its ports:

```pycon
>>> from ictdesign.cabling.splices import Splitter, check
>>> # A 1:8 splitter: fiber 61 in, eight fibers of F-2 out
>>> sp1 = Splitter("SP-1", 8)
>>> plan.b.append(sp1)
>>> plan.join("F-1 reel 1", 61, sp1, sp1.input())
>>> plan.join(sp1, sp1.output(1), "F-2", 1, count=8)
>>> for p in check(plan):
...     print(p.message)
SP-1 is on the B side but spliced as an A-side fiber.
```

[`check`](../../reference/cabling/splices.md) catches the mistake. Every splice in a plan joins
an A-side fiber to a B-side fiber, so the splitter has to sit on the side opposite both its
feeder and the cable its outputs serve. The sides are the two sides of the splice tray, not
the two directions along the route. Move the drop to the A side and splice it to the outputs
from there:

```pycon
>>> # A splitter's outputs belong on the other side, so move F-2 across
>>> f2_fibers = plan.cable("F-2")
>>> plan.b.remove(f2_fibers)
>>> plan.a.append(f2_fibers)
>>> plan.splices = [s for s in plan.splices if s.b_cable != "F-2"]
>>> plan.join("F-2", 1, sp1, sp1.output(1), count=8)
>>> check(plan), len(plan.splices)
([], 69)
```

The closure now holds 69 splices: 60 through to the Shop, one into the splitter and eight out
of it. The other four fibers of the drop are spare at the Annex. The splitter's loss is what
ITU-T G.671 allows a 1×8 at most, for the PON's budget:

```pycon
>>> # The loss the splitter adds
>>> sp1.loss_db
10.6
```

## The schedule and the diagram

The splice schedule lists each splice by tray and slot, with the tube and fiber colors on both
sides. [`schedule_csv`](../../reference/cabling/splices.md) writes the same rows as CSV for the
splicer:

```pycon
>>> from ictdesign.cabling.splices import SCHEDULE_HEADER, schedule
>>> # The rows round the splitter
>>> SCHEDULE_HEADER
('Tray', 'Slot', 'A cable', 'A tube', 'A fiber', 'A color', 'B cable', 'B tube', 'B fiber', 'B color', 'Type')
>>> for row in schedule(plan)[59:63]:
...     print(row)
(3, 12, 'F-1 reel 1', '5 Slate', 60, 'Aqua', 'F-1 reel 2', '5 Slate', 60, 'Aqua', 'fusion')
(3, 13, 'F-1 reel 1', '6 White', 61, 'Blue', 'SP-1', '', 'IN', 'Blue', 'fusion')
(3, 14, 'F-2', '1 Blue', 1, 'Blue', 'SP-1', '', 'OUT 1', 'Blue', 'fusion')
(3, 15, 'F-2', '1 Blue', 2, 'Orange', 'SP-1', '', 'OUT 2', 'Orange', 'fusion')
```

[`splice_diagram`](../../reference/cabling/splices.md) draws the plan the way a splicer reads
it. The A-side cables are on the left and the B side on the right, each fiber in its colors,
and every splice is a line across with its tray and slot:

```pycon
>>> from ictdesign.cabling.splices import splice_diagram
>>> # Draw the closure, then the whole cable from end to end
>>> d = splice_diagram(plan)
```

<!-- output: d as splicing-sc1.svg -->
![SC-1's splice diagram: F-1 reel 1 and the drop F-2 on the A side, F-1 reel 2 and splitter SP-1 on the B side, fibers 1 to 60 spliced through, fiber 61 into the splitter and its eight outputs to the drop](images/splicing-sc1.svg)

The cable's straight-line diagram shows where the closure sits on its way, with the slack
stored for it:

```pycon
>>> from ictdesign.spaces.site_plan import straight_line
>>> d = straight_line(site, "F-1")
```

<!-- output: d as splicing-straight-line.svg -->
![F-1's straight-line diagram from HQ through HH-1 to the Shop, with the length of each duct route, the closure slack and splice closure SC-1 at HH-1](images/splicing-straight-line.svg)

## What's next

- See every option of [`cabling.splices`](../../reference/cabling/splices.md) and
  [`cabling.osp`](../../reference/cabling/osp.md).
- Write a splice plan as text, as it is worked, with
  [`cabling.splicing`](../../reference/cabling/splicing.md).
- Design the rest of the plant, from the strand to the prints, in
  [Plan a campus's outside plant](../../howto/outside-plant.md).

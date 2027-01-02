---
index: 100
group: "Pathways"
summary: "each cable's route through the trays, the fill of every stretch, dense and overfilled trays found, the plan shaded by fill and a cable schedule."
---

# Route cables through a data hall's trays

A tray sized for its average load can still be full in one place: where every trunk in a row
has joined it, just before it turns toward the MDA. This recipe routes each cable of a small
data hall through its trays with [`pathways.routing`](../reference/pathways/routing.md), finds
the fill of every stretch of tray, and draws the plan shaded by fill. It builds on
[Lay out a data hall](floor-plan.md), which places the racks and pathways, and on
[`pathways.components`](../reference/pathways/components.md), which cuts the pathways into the
segments and fittings a contractor installs.

This is the first part of the [cable routing plan](https://github.com/eronlloyd/ictdesign/issues/464). Slack coils and cable managers
follow.

## The hall

Two rows of six cabinets, each under a 12 in ladder tray, joined by an 18 in spine that passes
over the MDA:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A hall with two rows and the trays you ask for
>>> def hall(row_tray="generic:ladder-12x4", row_width_mm=304.8):
...     lay = Layout(Floor("Hall 1", rect(0, 0, 12000, 8000), ceiling_mm=3600))
...     cab = rack_type("generic-cabinet-42u-600x1070")
...     for row, y in (("A", 1330), ("B", 5330)):
...         for i in range(6):
...             lay.place(Rack(cab, name=f"{row}{i + 1}"), 1800 + i * 600, y)
...     lay.place(Rack(cab, name="MDA"), 10700, 3330)
...     lay.pathways += [
...         Pathway("Row A", ((1200, 1865), (10500, 1865)), row_width_mm, product=row_tray),
...         Pathway("Row B", ((1200, 5865), (10500, 5865)), row_width_mm, product=row_tray),
...         Pathway("Spine", ((10500, 1865), (10500, 5865)), 457.2, product="generic:ladder-18x4"),
...     ]
...     return lay
>>> lay = hall()
>>> # The cabinets and the trays
>>> len(lay.racks), [w.name for w in lay.pathways]
(13, ['Row A', 'Row B', 'Spine'])
```

A pathway's `product` is one of [`products()`](../reference/pathways/components.md), named by its
catalog, carrier and size in inches, and its width is that product's. These are the ladders:

```pycon
>>> from ictdesign.pathways.components import products
>>> # The ladder trays a pathway can be
>>> for name, p in products().items():
...     if p.carrier == "ladder":
...         print(name, p.width_mm)
generic:ladder-6x4 152.4
generic:ladder-12x4 304.8
generic:ladder-18x4 457.2
generic:ladder-24x4 609.6
generic:ladder-30x4 762.0
generic:ladder-36x6 914.4
```

The hall's ceiling is 3600 mm because a pathway hangs at 2700 mm unless you give its
`elevation_mm`, and the layout's check wants 304.8 mm clear above a tray. Under a floor's default
ceiling, 3000 mm, lower the trays too.

## Route the cables

A [`Cable`](../reference/pathways/routing.md) names its two ends (a rack's index, the rack, or
its name, grid location or identifier) and what it is: a
[`CableLine`](../reference/cabling/cables.md), one cable or a bundle of them. Here every
cabinet sends a bundle of 48 Category 6A cables to the MDA, with 3 m of slack at each end:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> # 48 cables from every cabinet to the MDA
>>> cables = [
...     Cable(f"{p.rack.name}-MDA", p.rack.name, "MDA", CableLine.of("cat6a", 48), slack_m=3)
...     for p in lay.racks
...     if p.rack.name != "MDA"
... ]
>>> # Find a way for each
>>> plan = route_cables(lay, cables)
>>> a1 = plan.cable("A1-MDA")
>>> # The trays and fittings the first one uses
>>> a1.segments, a1.fittings
(('pathway:Row A:1', 'pathway:Spine:1'), ('fitting:Row A:v1+Spine:v0', 'fitting:Row A:v1+Spine:v0:reducer'))
>>> # How it leaves and enters the trays, and its length
>>> a1.waterfalls, a1.length_m
(('waterfall:A1:Row A', 'waterfall:MDA:Spine'), 17.938)
```

Each cable takes the shortest route through the trays, as
[`spaces.routes`](../reference/spaces/routes.md) finds it, and lists the segments, fittings
and waterfalls it passes by their keys. The same keys name those parts in the components
list, the IFC model and NetBox. Where the 12 in row meets the 18 in spine, the turn is a 12 in bend and
a reducer on the spine (`...:reducer`), as NEMA BI 50015 (formerly VE 1) makes no reducing
elbow, so each fitting's rails meet the runs on either side of it.

## The fill of every stretch

Cables join a row tray at each cabinet's drop-out, so a segment is cut into stretches that
the same cables run along. Each stretch's fill comes from
[`pathways.tray`](../reference/pathways/tray.md), and a segment reports its fullest one:

```pycon
>>> # One tray
>>> row = plan.segment("pathway:Row A:1")
>>> # The cables add up along it
>>> [t.count for t in row.stretches]
[0, 48, 96, 144, 192, 240, 288]
>>> # How full each tray is
>>> for s in plan.segments:
...     print(s.key, s.count, f"{s.fill_pct:.1f}%", s.status)
pathway:Row A:1 288 42.4% dense
pathway:Row B:1 288 42.4% dense
pathway:Spine:1 288 28.3% dense
>>> # What to look at
>>> for p in plan.problems:
...     print(p)
warning (dense-fill): Row A (pathway:Row A:1) is 42.4 % full from 3.9 to 8.84 m along it, over the 25 % kept for the initial installation (TIA-569 / BICSI practice): route some of its 288 cables another way or use a wider tray.
warning (dense-fill): Row B (pathway:Row B:1) is 42.4 % full from 3.9 to 8.84 m along it, over the 25 % kept for the initial installation (TIA-569 / BICSI practice): route some of its 288 cables another way or use a wider tray.
warning (dense-fill): Spine (pathway:Spine:1) is 28.3 % full from 0 to 1.09 m along it, over the 25 % kept for the initial installation (TIA-569 / BICSI practice): route some of its 288 cables another way or use a wider tray.
```

A stretch over its fill limit is a `fill` error. One over the share kept for the initial
installation is a `dense-fill` warning: the cables fit today, but the next ones won't. The
spine carries each row's cables only as far as the MDA's drop-out, so it holds 288 cables at
most, not 576. With `standard="nec"` the limits are those of NEC 392.22(A), which sets no
target; give `dense_pct` to hold the trays to a share of your own. The limits and targets need
validation against the standards (pending).

## Draw the plan

`fill_plan` draws the floor plan with every stretch shaded by its fill and each segment's
fullest stretch tagged with its fill in percent:

```pycon
>>> from ictdesign.pathways.routing import fill_plan
>>> # Draw the fill on the plan
>>> d = fill_plan(lay, plan)
```

<!-- output: d as tray-fill-plan.svg -->
![The hall with its trays shaded by fill: each row tray turns from green to amber as cabinets join it, the spine amber, each segment tagged with its fullest stretch's fill](images/tray-fill-plan.svg)

`save` writes any drawing, in the format its name ends with:

```pycon
>>> d.save("fill.svg")  # doctest: +SKIP
```

## Fix it

Wider row trays bring the rows back under the target. The spine still carries a full row's
cables over its first stretch:

```pycon
>>> # Try trays twice as wide
>>> wide = hall("generic:ladder-24x4", 609.6)
>>> plan = route_cables(wide, cables)
>>> # The rows are fine now
>>> [(s.key, f"{s.fill_pct:.1f}%", s.status) for s in plan.segments]
[('pathway:Row A:1', '21.2%', 'ok'), ('pathway:Row B:1', '21.2%', 'ok'), ('pathway:Spine:1', '28.3%', 'dense')]
>>> # Draw it
>>> d = fill_plan(wide, plan, title="Hall 1: 24 in row trays")
```

<!-- output: d as tray-fill-plan-wide.svg -->
![The same hall with 24 in row trays, the rows green and the spine still amber](images/tray-fill-plan-wide.svg)

## Lanes

A tray can be divided into lanes, as in a [tray fill](../reference/pathways/tray.md)
calculation: each [`Lane`](../reference/pathways/routing.md) has a name, a width (or the width
the others leave) and the cable types that go in it. A cable takes the lane it names, else the
lane for its type, else the one lane that takes any cable. Here the row trays keep 150 mm for
fiber, and every cabinet adds two outside plant fiber cables:

```pycon
>>> from ictdesign.pathways.routing import Lane
>>> # Add two fiber cables for each cabinet
>>> fiber = [
...     Cable(f"{p.rack.name}-MDA-F", p.rack.name, "MDA", CableLine.of("fiber-osp", 2))
...     for p in wide.racks
...     if p.rack.name != "MDA"
... ]
>>> # Keep 150 mm of each row's tray for fiber
>>> lanes = {row: (Lane("fiber", 150, ("fiber-osp",)), Lane("copper")) for row in ("Row A", "Row B")}
>>> # Route both, each in its lane
>>> plan = route_cables(wide, cables + fiber, lanes=lanes)
>>> # The fullest place in the first tray
>>> full = plan.segment("pathway:Row A:1").stretches[-1]
>>> # The fill of each lane
>>> [(ln.name, round(ln.width_mm, 1), ln.count, f"{ln.fill_pct:.1f}%", ln.status) for ln in full.lanes]
[('fiber', 150, 12, '6.8%', 'ok'), ('copper', 459.6, 288, '28.1%', 'dense')]
>>> # What it warns about
>>> print(plan.problems[0])
warning (dense-fill): Row A (pathway:Row A:1), lane copper, is 28.1 % full from 3.9 to 8.16 m along it, over the 25 % kept for the initial installation (TIA-569 / BICSI practice): route some of its 288 cables another way or use a wider lane.
>>> # Draw it
>>> d = fill_plan(wide, plan, title="Hall 1: fiber and copper lanes")
```

<!-- output: d as tray-fill-lanes.svg -->
![The hall's row trays split into a narrow fiber lane, shaded green, and a copper lane, amber past the fourth cabinet, each row tagged "copper 28%"](images/tray-fill-lanes.svg)

Each lane is checked on its own, so a full copper lane is found even when the tray as a whole
has room. The plan shades the trays lane by lane, with dashed dividers and the lanes' names.

## Draw the trays as installed

[`pathways.detail`](../reference/pathways/detail.md) draws the pathways as a contractor
installs them: ladder as rails and rungs, a wire basket as its mesh, every fitting, a trapeze
and its two hanger rods at each support (a stand under a raised floor), and a waterfall on the
tray's edge over each rack that drops out of it. Each carrier takes its material's color, from
its product or the carrier's usual finish.

As in Revit, every bend, tee and cross sweeps round an inside radius, and the straight runs
stop where the sweep begins. The radius is the pathway's own `bend_radius_mm`, else its
product's, else the carrier's usual one in
[`bend_radius.toml`](https://github.com/eronlloyd/ictdesign/blob/main/src/ictdesign/data/bend_radius.toml)
(12 in for tray, square for cable runway), else a centerline radius of one tray width, as
Revit's default bend radius multiplier draws it. Straight runs come in stock-length sections
(12 ft for ladder, 3 m for wire basket, from
[`tray_sections.toml`](https://github.com/eronlloyd/ictdesign/blob/main/src/ictdesign/data/tray_sections.toml);
a pathway's `section_mm` overrides it), with a splice where two meet. All of these values need
validation (pending). Supports go within 2 ft of each fitting and at most a span apart between:

```pycon
>>> from ictdesign.pathways.detail import counts, pathway_plan
>>> # Draw every part of the trays
>>> d = pathway_plan(wide)
>>> # Count the parts
>>> sorted(counts(d).items())
[('bend', 2), ('reducer', 2), ('rung', 65), ('splice', 4), ('support', 10), ('waterfall', 13)]
```

<!-- output: d as tray-pathways-detail.svg -->
![The hall's trays drawn as ladder with rails and rungs, trapeze supports with hanger rods, and a waterfall over each cabinet, with a legend of materials](images/tray-pathways-detail.svg)

`add_pathways(d, layout)` adds the same pieces to a drawing of your own, such as the fill plan.
`components.check_fittings` warns of a straight run too short for the sweeps at its ends.

Two trays join where their centerlines meet. One drawn only to the other's side looks joined on a plan, but it
gets no tee and no cable can pass. `components.check_ends` finds it and says where to bring it:

```pycon
>>> from ictdesign.pathways.components import check_ends
>>> near = Layout(Floor("Near miss", rect(0, 0, 9000, 9000)))
>>> # Row A starts at the main tray's side, 300 mm from its centerline
>>> near.pathways += [
...     Pathway("Main", ((1000, 1000), (1000, 8000)), 600),
...     Pathway("Row A", ((1300, 4000), (8000, 4000)), 300),
... ]
>>> for p in check_ends(near):
...     print(p.message)
Row A stops 300 mm short of Main's centerline, so the two trays don't join: bring Row A to (1000, 4000).
```

`look="revit"` draws the trays as Revit's default cable tray types do in plan at fine detail:
thin black lines on white, a ladder's rails as double lines with its rungs, a solid bottom's
sides, a wire basket's mesh. Here Row B is solid bottom tray and the spine wire basket:

```pycon
>>> from dataclasses import replace
>>> # Three kinds of tray in one hall
>>> mixed = replace(
...     wide,
...     pathways=[
...         wide.pathways[0],
...         replace(wide.pathways[1], product="generic:solid-24x4"),
...         replace(wide.pathways[2], product="generic:basket-18x4"),
...     ],
... )
>>> # Draw it in another style
>>> d = pathway_plan(mixed, look="revit", title="Hall 1: Revit look")
```

<!-- output: d as tray-revit-look.svg -->
![The hall's trays in thin black lines: Row A as ladder with double-line rails and rungs, Row B as solid bottom tray, the spine as wire basket mesh, every turn swept round its radius](images/tray-revit-look.svg)

## Bend radius and radius kits

Every turn a cable takes at a fitting, and every drop-out, is checked against the cable's least
bend radius installed with no pulling load. `bend_radius` takes it as a multiple of the cable's
diameter for its type, from
[`bend_radius.toml`](https://github.com/eronlloyd/ictdesign/blob/main/src/ictdesign/data/bend_radius.toml),
which cites ANSI/TIA-568.2-D and ANSI/TIA-568.3-D (these values need validation, pending):

```pycon
>>> from ictdesign.pathways.routing import bend_radius
>>> # The tightest bend this cable may make, and where that comes from
>>> r, source = bend_radius(CableLine.of("cat6a", 1))
>>> round(r, 1)
30.5
```

A fitting's inside radius is its product's, else the carrier's usual one: 12 in for tray, and
a square junction for cable runway. A large cable that needs a 600 mm radius is too stiff for
the 12 in bend where Row A turns onto the spine, and a bend radius kit fixes it:

```pycon
>>> # A stiff cable that needs a wide bend
>>> big = Cable("Feeder", "A1", "MDA", CableLine.custom(40, 1, min_bend_radius_mm=600))
>>> plan = route_cables(wide, [big])
>>> # The corner is too tight for it
>>> print(plan.problems[0])
error (bend-radius): Feeder turns at fitting:Row A:v1+Spine:v0 over a 304.8 mm inside radius (usual for ladder), tighter than the 600 mm Feeder needs: fit a bend radius kit or a fitting of a larger radius.
>>> # Fit a wider corner piece
>>> kits = {"fitting:Row A:v1+Spine:v0": 610}
>>> left = route_cables(wide, [big], radius_kits=kits).problems
>>> # The corner is fixed; the drops are still too tight
>>> [p.refs[0] for p in left if p.kind == "bend-radius"]
['rack:MDA', 'rack:A1', 'rack:A1']
>>> # Draw the wider corner
>>> d = pathway_plan(wide, radius_kits=kits, title="Hall 1: bend radius kit at Row A")
```

<!-- output: d as tray-radius-kit.svg -->
![The hall's trays with a bend radius kit drawn in blue at the corner where Row A turns onto the spine, and the 12 in radius at Row B's corner](images/tray-radius-kit.svg)

Or sweep the tray itself wide enough: `fit_bends` raises each pathway's `bend_radius_mm` to
the largest bend radius among the cables that turn in its fittings, as a conduit run is bent
to suit its cables:

```pycon
>>> from ictdesign.pathways.routing import fit_bends
>>> # Or let the library size the corners
>>> fitted = fit_bends(wide, [big])
>>> # The radius of each tray's corners
>>> [(w.name, w.bend_radius_mm) for w in fitted.pathways]
[('Row A', 600.0), ('Row B', None), ('Spine', 600.0)]
>>> # The drops still need another way down
>>> [p.refs[0] for p in route_cables(fitted, [big]).problems]
['rack:MDA', 'rack:A1', 'rack:A1']
>>> # Draw it
>>> d = pathway_plan(fitted, title="Hall 1: swept to the feeder's 600 mm radius")
```

<!-- output: d as tray-fit-bends.svg -->
![The hall's trays with both corners onto the spine swept round a 600 mm inside radius, the radius the feeder needs](images/tray-fit-bends.svg)

No fitting is too tight any more. What is left is at the racks, where a cable this stiff can't leave the tray over an
ordinary waterfall. Bring it in on a conduit, or change to a lighter cable at the end of the tray.

A drop-out from an open overhead tray with no waterfall is a `drop` warning, so cables are not
left bending over the tray's edge.

## Cable dams

Where cables drop out of a tray across a bundle that runs on past them, they pile up over it
and crush the cables below: a cable dam. At each drop-out, `route_cables` spreads the
cross-section of the cables running past over the width they lie in (in a tray with lanes, the
lanes between the dropping cables' lane and the drop's side), and warns where that bundle is
deeper than `dam_pct`, by default half the tray's depth. This is a design heuristic, not a
standard's rule. With 72 cables from every cabinet, the last cabinet in each 12 in row drops
its cables across the 360 from the five before it:

```pycon
>>> # 72 cables a cabinet, in the narrow trays
>>> plan = route_cables(
...     lay,
...     [
...         Cable(f"{p.rack.name}-MDA", p.rack.name, "MDA", CableLine.of("cat6a", 72), slack_m=3)
...         for p in lay.racks
...         if p.rack.name != "MDA"
...     ],
... )
>>> # Cables that leave would block the ones behind them
>>> print(next(p for p in plan.problems if p.kind == "cable-dam"))
warning (cable-dam): 72 cables drop out of Row A (pathway:Row A:1) to A6 across 360 cables running on past them, a bundle about 53.9 mm deep, over 50 % of the 101.6 mm tray: the dropping cables pile up over it (a cable dam). Give them a lane on the drop's side, or route the cables running past in another tray.
```

The fill plan marks each problem found at one place, such as a cable dam, a bend tighter than
its cables or a drop with no waterfall, with a numbered circle (red for an error, amber for a
warning, its message as the tooltip) and lists them under the legend; `markers=False` leaves
them off:

```pycon
>>> # Where that happens
>>> [(p.kind, p.at_mm) for p in plan.problems if p.at_mm]
[('cable-dam', (5100.0, 1865.0)), ('cable-dam', (5100.0, 5865.0))]
>>> # Draw it
>>> d = fill_plan(lay, plan, title="Hall 1: 72 cables a cabinet")
```

<!-- output: d as tray-fill-markers.svg -->
![The hall's trays shaded by fill, over the limit in red along both rows, with an amber circle numbered 1 on Row A and 2 on Row B where the last cabinet's cables drop across the bundle, listed as cable dams under the legend](images/tray-fill-markers.svg)

## Supports

[`pathways.components`](../reference/pathways/components.md) places supports under each
straight run by the rules in
[`support_rules.toml`](https://github.com/eronlloyd/ictdesign/blob/main/src/ictdesign/data/support_rules.toml),
each with its source (NEC 392.30(A), NEC 358.30(A) and NEMA BI 50016 (formerly VE 2); all
need validation, pending): one at each end, within 2 ft of a fitting or of a free end of tray (3 ft of a
conduit's end), the rest at most one support span apart, and every splice within a quarter
span of a support, moving the nearest support onto the splice where the spans allow. A run
short enough for one support within reach of both its ends gets one hanger, not two. Over
the floor each support is a trapeze and its two hanger rods; under a raised floor, a stand.
`check_supports` finds those that need a second look: a hanger rod that runs through a
light, a sprinkler head, a duct, a beam or another tray above, a fitting with no support
within 2 ft on one of its runs, a gap over a span, a free end left out of reach and a splice
too far from a support. The plans ring them in red. Here a light fixture sits where one of Row A's rods comes down:

```pycon
>>> from ictdesign.pathways.components import check_supports
>>> from ictdesign.spaces.floor import Keepout
>>> # Put a light where a hanger rod goes
>>> wide.floor.keepouts.append(Keepout("Light 1", rect(6400, 1400, 600, 150), "lighting", 3000, 3100))
>>> # It finds the clash
>>> for p in check_supports(wide):
...     print(p)
warning (support-clash): A hanger rod of pathway:Row A:1:support:3 runs through Light 1 (lighting): move the support along the tray or hang it from a bridge across.
>>> # Draw it
>>> d = pathway_plan(wide, title="Hall 1: supports to check")
```

<!-- output: d as tray-supports.svg -->
![The hall's trays with a light fixture over Row A and the hanger rod through it ringed in red](images/tray-supports.svg)

`support_loads` adds up what the routed cables weigh on each support: the tray from halfway
to the support before it to halfway to the next, times the weight per meter of the cables in
each stretch of it. It compares that with the tray's working load at its support span and warns
of a support over it. The rating is a NEMA load class for most trays, and a maker's own table for
channel, which carries far less than a ladder
([`channel_loads.toml`](../reference/data/channel_loads.md)); both need validation (pending). The
tray's own weight is not in the product data, so add it from the maker's. For the 72-cable plan above:

```pycon
>>> from ictdesign.pathways.components import support_loads
>>> # The weight on each hanger
>>> loads, over = support_loads(lay, plan)
>>> # The one that carries most
>>> worst = max(loads, key=lambda r: r.cable_kg)
>>> # Where it is, and how much of its rating it uses
>>> worst.key, worst.tributary_m, worst.cable_kg, worst.rated_kg, round(worst.load_pct)
('pathway:Row A:1:support:3', 2.071, 53.24, 272.2, 20)
>>> # An empty list: none are over
>>> over
[]
```

Under a raised floor the supports are stands, and `check_supports` also warns of a stand
that lands under a rack or on a perforated tile (`support-stand`), where it can't be set.

## Waterfalls at the cabinet front

Cables are patched at the front of a cabinet, so a row's tray runs over its cabinets with a
waterfall on its front edge. The waterfall is a curved lip that reaches 100 mm past the
tray's edge (`WATERFALL_LIP_MM`), and the cables spill over it, so the tray sits where that
lip meets the cabinet face. `check_waterfalls` warns of a lip more than 25 mm behind the
face or out over the aisle (`FRONT_TOLERANCE_MM`), with how far to move the tray. The hall's
24 in row trays run over the middle of their cabinets:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways.components import check_waterfalls
>>> # Do the drops line up with the cabinets?
>>> wide = hall("generic:ladder-24x4", 609.6)
>>> found = check_waterfalls(wide)
>>> len(found)
12
>>> # This one is too far back
>>> print(found[0])
warning (waterfall-front): waterfall:A1:Row A: the waterfall's lip is 130.2 mm behind the front of A1: move the tray 130.2 mm forward, so the waterfall's lip meets the cabinet face.
```

The cabinets face south with their faces at 2400 and 6400 mm, so each row's centerline goes
half a tray width (304.8 mm) plus the lip (100 mm) north of that, and the spine with them:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways.components import check_waterfalls
>>> from ictdesign.pathways.detail import pathway_plan
>>> # Move the trays forward
>>> y_a, y_b = 2400 - 304.8 - 100, 6400 - 304.8 - 100
>>> front = replace(
...     wide,
...     pathways=[
...         replace(wide.pathways[0], points=((1200, y_a), (10500, y_a))),
...         replace(wide.pathways[1], points=((1200, y_b), (10500, y_b))),
...         replace(wide.pathways[2], points=((10500, y_a), (10500, y_b))),
...     ],
... )
>>> # An empty list: they line up
>>> check_waterfalls(front)
[]
>>> # Draw it
>>> d = pathway_plan(front, title="Hall 1: waterfall lips on the cabinet faces")
```

<!-- output: d as tray-waterfalls-front.svg -->
![The hall's row trays moved over the cabinets so each waterfall's curved lip meets the cabinet face](images/tray-waterfalls-front.svg)

A tray that stops at a cabinet, such as a feed to an MDA or an entrance room, drops its
cables off its end instead: `drops` finds a pathway ending up to 150 mm short of a rack
(`spaces.routes.END_REACH_MM`), and the waterfall goes across the tray's end. Center the
cabinet on the tray's centerline and end the tray one lip short of its face;
`check_waterfalls` says how far to extend or shorten the tray, and how far the cabinet is
off the centerline.

With vertical cable managers between the cabinets, the waterfalls will land over the managers
and the cables run across into each cabinet.
[On into the cabinets](#on-into-the-cabinets) follows them down the managers.

## Change levels

Where a pathway ends over (or under) another of the same kind at a different elevation,
[`pathways.components`](../reference/pathways/components.md) joins them with a riser: a
vertical outside bend turning down at the upper level, a riser (a vertical straight section)
and a vertical inside bend at the lower level, or a vertical tee where the riser lands part
way along the other run. They sweep round the same inside radius as the horizontal fittings,
90 degrees, and every fitting kind is a row of
[`tray_fittings.toml`](https://github.com/eronlloyd/ictdesign/blob/main/src/ictdesign/data/tray_fittings.toml)
with its source (needs validation, pending). Here the spine runs higher, at 3.3 m, over rows
at 2.4 m:

```pycon
>>> from ictdesign.pathways.components import components
>>> # Raise the cross tray above the rows
>>> stacked = replace(
...     hall(),
...     pathways=[
...         replace(w, elevation_mm=3300 if w.name == "Spine" else 2400) for w in hall().pathways
...     ],
... )
>>> # What joins the two heights
>>> for c in components(stacked):
...     if c.kind == "riser" or c.vertical:
...         print(c.kind, c.key, round(c.length_mm))
riser riser:Row A:v1+Spine:v0 189
vertical-outside-bend fitting:Row A:v1+Spine:v0:top 0
vertical-inside-bend fitting:Row A:v1+Spine:v0:bottom 0
riser riser:Row B:v1+Spine:v1 189
vertical-outside-bend fitting:Row B:v1+Spine:v1:top 0
vertical-inside-bend fitting:Row B:v1+Spine:v1:bottom 0
>>> # A cable's bends going up
>>> rc = route_cables(stacked, cables).cable("A1-MDA")
>>> rc.bends
('fitting:Row A:v1+Spine:v0:bottom', 'fitting:Row A:v1+Spine:v0:top')
```

In plan, each vertical bend shows its footprint, a ladder's rungs closing up as it turns away,
and the riser its box, crossed. Here, closer up, a tray at 3 m drops to one at 2 m, and a
branch at 1.5 m rises to meet the upper tray part way along, through a vertical tee:

```pycon
>>> # Trays that meet at different heights
>>> room = Layout(Floor("Riser room", rect(0, 0, 8000, 4000), ceiling_mm=3500))
>>> room.pathways += [
...     Pathway("Upper", ((500, 1000), (4500, 1000)), 304.8, 3000),
...     Pathway("Lower", ((4500, 1000), (7500, 1000), (7500, 3500)), 304.8, 2000),
...     Pathway("Branch", ((1000, 3500), (1000, 1000)), 304.8, 1500),
... ]
>>> # Which bends point up, and which down
>>> sorted((c.kind, c.vertical) for c in components(room) if c.vertical)
[('vertical-inside-bend', 'up'), ('vertical-inside-bend', 'up'), ('vertical-outside-bend', 'down'), ('vertical-tee', 'down')]
>>> # Draw it
>>> d = pathway_plan(room, title="Riser room: vertical bends and risers")
```

<!-- output: d as tray-vertical.svg -->
![A small room in plan: an upper ladder tray drops through a vertical outside bend, a riser drawn as a crossed box and a vertical inside bend to a lower tray, and a branch rises to the upper tray through a vertical tee](images/tray-vertical.svg)

A riser taller than the tray's support span gets supports of its own, struts across its back
hung from the ceiling; a shorter one is held by the supports beside its two bends.

Two trays that run on in line at levels too close for a pair of 90 degree bends are joined by
an offset instead: two 60, 45 or 30 degree bends, the steepest that fits, and a sloping riser
between them. A ladder tray at a 12 in (305 mm) inside radius needs 710 mm of height for 90
degree bends. Here the change is 500 mm, 300 mm and 150 mm:

```pycon
>>> from ictdesign.pathways.components import check_fittings
>>> # Three small steps down
>>> steps = Layout(Floor("Offsets", rect(0, 0, 6000, 4600), ceiling_mm=3500))
>>> for name, y, lower in (("A", 900, 2500), ("B", 2300, 2700), ("C", 3700, 2850)):
...     steps.pathways += [
...         Pathway(f"{name} high", ((500, y), (3000, y)), 304.8, 3000),
...         Pathway(f"{name} low", ((3000, y), (5500, y)), 304.8, lower),
...     ]
>>> # The angle and length of each
>>> for c in components(steps):
...     if c.kind == "riser":
...         print(c.key, f"{c.angle_deg:g} degrees, {c.length_mm:.0f} mm")
riser:A high:v1+A low:v0 60 degrees, 168 mm
riser:B high:v1+B low:v0 45 degrees, 130 mm
riser:C high:v1+C low:v0 30 degrees, 110 mm
>>> # An empty list: every fitting has room
>>> check_fittings(steps)
[]
>>> # Draw it from above
>>> d = pathway_plan(steps, title="Offsets: the steepest bends that fit each change of level")
```

<!-- output: d as tray-offsets.svg -->
![Three pairs of ladder trays in plan, each stepping down in the middle through two vertical bends tagged with their radius and angle: 60, 45 and 30 degrees](images/tray-offsets.svg)

[`ifc.view.model_view`](../reference/ifc/view.md) shows the same trays in 3D:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # and in 3D
>>> d = model_view(ifc_model(steps), title="Offsets of 60, 45 and 30 degrees")
```

<!-- output: d as tray-offsets-3d.svg -->
![The three ladder trays in an isometric view, each hung on trapezes and stepping down through a sweeping offset, steepest at the back](images/tray-offsets-3d.svg)

Trays that meet at a corner or a tee are not in line, so they need the height for 90 degree
bends: `check_fittings` reports one that is short of it.

The cable's route counts both vertical bends, so `route_cables` checks the cables' bend radius
at them as at any turn, and `fit_bends` widens them too. Levels too close even for 30
degree bends give no riser: `check_fittings` warns of them. In IFC
([`ifc`](ifc.md)) the bends and the riser are cable carrier fittings and a segment,
joined port to port.

## Leave slack before a riser

Slack left at the top of a riser lets the cable below it be replaced or moved without
pulling a new one. [`routing.slack`](../reference/routing/slack.md) puts each loop in a
**store**: a cabinet's spools, or a coil zone on a tray. Here the MDA's cable drops from the
high Feed tray to the row, and the only coil zone is on the Loop, a longer way at the same
height:

```pycon
>>> from ictdesign.routing import Request, build
>>> from ictdesign.routing.slack import Ask, Store, assign_with_slack
>>> # Two high trays from the MDA to a lower spine
>>> slack_hall = Layout(Floor("Slack before a riser", rect(0, 0, 13000, 8500), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for i in range(4):
...     _ = slack_hall.place(Rack(cab, name=f"A{i + 1}"), 1600 + 600 * i, 1000)
>>> _ = slack_hall.place(Rack(cab, name="MDA"), 11000, 3700, facing="west")
>>> ladder = "generic:ladder-12x4"
>>> slack_hall.pathways += [
...     Pathway("Row A", ((1300, 1818), (4300, 1818)), 304.8, 2400, product=ladder),
...     Pathway("Spine", ((4300, 1818), (4300, 6900)), 304.8, 2400, product=ladder),
...     Pathway("Feed", ((11500, 4000), (4300, 4000)), 304.8, 3300, product=ladder),
...     Pathway("Loop", ((10000, 4000), (10000, 6000), (4300, 6000)), 304.8, 3300, product=ladder),
... ]
>>> # Room for one 5 m loop on the longer way
>>> zone = Store("Loop coil zone", "pathway:Loop", 300, 5000, kind="coil-zone")
>>> mda = "rack:MDA"
>>> trunks = [Request(f"T{i}", mda, f"rack:A{i}", CableLine.of("cat6a", 1)) for i in (1, 2)]
>>> asks = [Ask(t.name, 5000, "before-riser") for t in trunks]
>>> graph = build(slack_hall)
>>> routed, slack = assign_with_slack(graph, slack_hall, trunks, [zone], asks)
>>> # Each cable's trays, and its length in mm with its slack
>>> for p in routed.placed:
...     trays = dict.fromkeys(e.pathway for e in p.route.edges if e.kind == "run")
...     print(p.request.name, *trays, slack.length_mm(p.request.name))
T1 Feed Loop Spine Row A 22882
T2 Feed Spine Row A 13674
>>> # And the one the coil zone had no room for, after T1's loop
>>> print(slack.problems[0].message)
T2: no store for 5000 mm of slack before its riser: no store there. No other way with room passes one that can take it.
>>> # Draw the routes and their slack
>>> from ictdesign.routing import slack_plan
>>> d = slack_plan(slack_hall, graph, routed, slack, [zone])
```

<!-- output: d as tray-slack-before-riser.svg -->
![Two cables from the MDA in plan: T1 goes round by the Loop, where a ring marks the coil zone holding its 5 m loop, and T2 takes the Feed straight to the spine; a red note says no store can take T2's slack](images/tray-slack-before-riser.svg)

`routing.slack.place` puts loops on the routes as they are and never moves a cable.
`assign_with_slack` moves one only when its own way has a riser with no store before it, and
only through trays that still have room, so the other cables stay where they were.

## One cable's route in elevation

A plan shows where a cable goes, not how it rises and falls.
[`pathways.elevation`](../reference/pathways/elevation.md) unrolls one cable's route: its
straight legs end to end on one line, at true heights, with a fold line at each turn. Here is
cabinet A1's bundle to B2 in the hall with the raised spine, up through one pair of bends and
down through another:

```pycon
>>> from ictdesign.pathways.elevation import route_elevation, route_legs
>>> # Route cables from one row to the other
>>> across = route_cables(stacked, [Cable("A1-B2", "A1", "B2", CableLine.of("cat6a", 48), slack_m=3)])
>>> # Each part of the way, and the turn after it
>>> for leg in route_legs(stacked, across, "A1-B2"):
...     print(leg.pathway, leg.length_mm, leg.elevation_mm, leg.turn or "end")
Row A 8400.0 2400 90° right
Spine 4000.0 3300 90° right
Row B 7800.0 2400 end
>>> # Draw the way from the side
>>> d = route_elevation(stacked, across, "A1-B2")
```

<!-- output: d as tray-route-elevation.svg -->
![Cabinet A1's cable in elevation: up into the row A tray, along it, up through two bends to the spine near the ceiling, back down to the row B tray and into cabinet B2, over a table of the three legs](images/tray-route-elevation.svg)

The racks stand where the cable drops to them, the hangers are the ones `components` places,
and the table gives each leg's size, height, length and fullest stretch. The total is the
length the cable schedule orders by.

### On into the cabinets

The cable still has to get from the top of the cabinet to its port. Say which rack unit each end
plugs in at, and [`pathways.rack_paths`](../reference/pathways/rack_paths.md) takes it down a
vertical cable manager and through the horizontal one beside its port. It shares the cables out
between the vertical managers, and works out how full each manager gets at its fullest section:

```pycon
>>> from ictdesign.pathways.rack_paths import Landing, rack_paths
>>> from ictdesign.routing.tray_coils import SlackCoil
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type, with_managers
>>> # Cabinets with a 100 x 150 mm manager on each side, and a 1U manager at U39
>>> cabinet = with_managers(rack_type("generic-cabinet-45u-800x1200"), 100, 150)
>>> pair = Layout(Floor("Room", rect(0, 0, 9000, 4000), ceiling_mm=3600))
>>> for name, x in (("C1", 1000), ("C2", 5000)):
...     manager = Device(device_type("cable-manager-1u"), 39, name="U39 manager")
...     _ = pair.place(Rack(cabinet, [manager], name=name), x, 1000)
>>> pair.pathways.append(Pathway("Row C", ((500, 2300), (7000, 2300)), 304.8, 2700))
>>> # Three bundles of 24, from U40 in one cabinet to U20 in the other
>>> bundles = [
...     Cable(f"Bundle {n}", "C1", "C2", CableLine.of("cat6a", 24), slack_m=3) for n in (1, 2, 3)
... ]
>>> plan = route_cables(pair, bundles)
>>> landings = [Landing(c.name, end, u) for c in bundles for end, u in (("a", 40), ("b", 20))]
>>> inside = rack_paths(pair, plan, landings)
>>> for m in inside.managers:
...     print(f"{m.rack} {m.manager}: {m.count} cables, {m.fill_pct:.0f} % full, {m.status}")
C1 front left manager: 48 cables, 15 % full, ok
C1 front right manager: 24 cables, 7 % full, ok
C1 U39 manager: 48 cables, 49 % full, over
C2 front left manager: 48 cables, 15 % full, ok
C2 front right manager: 24 cables, 7 % full, ok
>>> # Draw it, with 40 m left over from each of four fiber cords coiled in the tray, 2 m along
>>> coil = SlackCoil(CableLine.custom(3.0, 4, label="OS2 cords"), 40, 400)
>>> d = route_elevation(pair, plan, "Bundle 1", paths=inside, coils=[(2, coil)])
```

<!-- output: d as tray-route-managers.svg -->
![A bundle's route from cabinet C1 to C2 in elevation: along the tray past a slack coil, down the left cable manager of each cabinet and across to its port, with C1's horizontal manager in red for being over its fill limit](images/tray-route-managers.svg)

Two bundles come in from the left of cabinet C1's horizontal manager, which is more than the 30 %
it is held to, so it is drawn in red. The limit is a maker's published fill
([`pathways.managers`](../reference/pathways/managers.md)), since no standard sets one; pass
`fill_fraction` for your own. For a maker's managers in place of these plain ones, see
[Stand a maker's cable managers beside it](rack-products.md#stand-a-makers-cable-managers-beside-it).
The way inside the cabinets comes out of the slack, so check that
it covers both ends.

## Place a breakout

A breakout runs as one cable to the point where it fans out, then as separate legs.
[`pathways.breakouts`](../reference/pathways/breakouts.md) routes it to every rack it serves
and lays its fan-out body on a straight run of tray, as far along the way the routes share as
the trunk reaches. Then it compares each leg with the way it has left. Here a 10 m
[assembly](../reference/cabling/assemblies.md) with 3 m legs serves four cabinets from the MDA, two LC legs to each:

```pycon
>>> from ictdesign.cabling.assemblies import Legs, assembly
>>> from ictdesign.pathways.breakouts import breakout_plan, place_breakout
>>> # A cord that breaks out into four legs
>>> fan = replace(assembly("mpo8-lc-breakout-os2-5m"), name="Breakout 1", length=10, legs=Legs(3))
>>> # Where should it split?
>>> placed = place_breakout(lay, "MDA", ["A6", "A5", "A4", "A3"], fan, slack_m=0.5)
>>> # What each leg needs, and what is left over
>>> [(leg.name, leg.needs_m, leg.spare_m) for leg in placed.legs]
[('A6', 2.438, 0.562), ('A5', 3.038, -0.038), ('A4', 3.638, -0.638), ('A3', 4.238, -1.238)]
>>> # Three are too short
>>> print(placed.problems[0].message)
Breakout 1's legs don't reach A5 (0.04 m short), A4 (0.64 m short), A3 (1.24 m short) from the fan-out in Row A: order legs 1.24 m longer, or serve racks nearer the fan-out.
>>> # Draw it
>>> d = breakout_plan(lay, placed)
```

<!-- output: d as tray-breakout.svg -->
![The hall in plan with a breakout's trunk running from the MDA to a fan-out in the row A tray and four colored legs on to cabinets A6 to A3, over a table that shows the last three legs short](images/tray-breakout.svg)

An assembly's length is overall, so 10 m with 3 m legs is a 7 m trunk. Legs 1.4 m longer, on an
assembly as much longer, reach all four:

```pycon
>>> # Try longer legs
>>> longer = replace(fan, length=11.4, legs=Legs(4.4))
>>> placed = place_breakout(lay, "MDA", ["A6", "A5", "A4", "A3"], longer, slack_m=0.5)
>>> # No problems, and a little to spare
>>> placed.problems, min(leg.spare_m for leg in placed.legs)
((), 0.162)
```

## A cable schedule

`schedule()` gives one row a cable, ready for a table or a spreadsheet:

```pycon
>>> # Back to the 48 cables
>>> plan = route_cables(wide, cables)
>>> # One row of the cable list
>>> plan.schedule()[0]
{'cable': 'A1-MDA', 'from': 'A1', 'to': 'MDA', 'count': 48, 'pathways': 'Row A, Spine', 'length_m': 17.992, 'fullest_segment': 'pathway:Spine:1', 'fullest_pct': 28.3}
```

## Cables from a TRACE record

A [TRACE record](../standards/trace-format.md) already lists every connection between the
racks, so `cables_from_trace` turns its connections between two racks into cables to route,
each named by its TRACE identifier. Racks are matched by their TIA-606 identifiers, here set
as each cabinet's facility ID. What each cable is comes from its media: copper is Category 6A
unless `lines` says otherwise, and fiber needs its cable given, as the library has no
premises fiber type to assume:

```pycon
>>> import json
>>> from ictdesign.cabling.trace import loads
>>> from ictdesign.pathways.routing import cables_from_trace
>>> # Give the cabinets their real names
>>> for i, p in enumerate(wide.racks):
...     p.facility_id = f"AA{i + 1:02d}"
>>> # A cabling record from another program
>>> doc = loads(
...     json.dumps(
...         {
...             "trace": "0.1",
...             "racks": [
...                 {
...                     "id": p.facility_id,
...                     "rack_type": "generic-cabinet-42u-600x1070",
...                     "devices": [
...                         {
...                             "name": f"FE-{p.rack.name}",
...                             "device_type": "fiber-enclosure-1u",
...                             "position": 42,
...                         }
...                     ],
...                 }
...                 for p in wide.racks
...             ],
...             "connections": [
...                 {
...                     "a": [f"FE-{p.rack.name} rear MPO 1"],
...                     "b": [f"FE-MDA rear MPO {i + 1}"],
...                     "assembly": "mpo12-trunk-om4-15m",
...                 }
...                 for i, p in enumerate(wide.racks[:3])
...             ],
...         }
...     )
... )
>>> # The trunk used in that record
>>> trunk = CableLine.custom(8.0, 1, label="OM4 trunk, 12F")
>>> # Turn the record into cables
>>> found = cables_from_trace(doc, wide, lines={"multimode": trunk}, slack_m=3)
>>> [c.name for c in found]
['AA01-42:MPO1 / AA13-42:MPO1', 'AA02-42:MPO1 / AA13-42:MPO2', 'AA03-42:MPO1 / AA13-42:MPO3']
>>> # Route them like any other
>>> route_cables(wide, found).cable(found[0].name).segments
('pathway:Row A:1', 'pathway:Spine:1')
```

## Write the routes back on the rack sheet

[`pathways.trace_routes`](../reference/pathways/trace_routes.md) matches the routed cables to
the record's connections by their identifiers. Each gets its pathways, its length with slack,
and what its assembly has to spare. The 15 m trunks are all too short once 3 m of slack is left
at each end:

```pycon
>>> from ictdesign.pathways.trace_routes import check_lengths, trace_routes
>>> # Route the record's cables and match them to its connections
>>> routes = trace_routes(doc, route_cables(wide, found))
>>> for name, r in routes.items():
...     print(name, "|", r, "|", r.spare_m)
AA01-42:MPO1 / AA13-42:MPO1 | via Row A, Spine · 18 m | -2.99
AA02-42:MPO1 / AA13-42:MPO2 | via Row A, Spine · 17.4 m | -2.39
AA03-42:MPO1 / AA13-42:MPO3 | via Row A, Spine · 16.8 m | -1.79
>>> # The first trunk that is too short for its way
>>> print(check_lengths(routes)[0].message)
AA01-42:MPO1 / AA13-42:MPO1 is 2.99 m too short for its way through Row A, Spine, which takes 17.99 m with its slack.
```

Add a breakout to the record: an MPO-12 trunk from the MDA whose twelve LC legs serve cabinets A6,
A5 and A4. `breakouts_from_trace` places every breakout that leaves its rack, and its trunk and legs
become rows of their own in the cable schedule:

```pycon
>>> from ictdesign.pathways.trace_routes import breakout_schedule, breakouts_from_trace
>>> # The same record with a breakout
>>> record = doc.to_dict()
>>> record["connections"].append(
...     {
...         "label": "B1",
...         "a": ["FE-MDA rear MPO 4"],
...         "b": [f"FE-{rack} front {n}" for rack in ("A6", "A5", "A4") for n in range(1, 5)],
...         "assembly": "MPO-12/APC/pinned → 12 × LC/UPC, OS2, 13 m, type A, legs 5 m",
...     }
... )
>>> doc = loads(json.dumps(record))
>>> # Find where it fans out
>>> fans = breakouts_from_trace(doc, wide, slack_m=0.5)
>>> for row in breakout_schedule(wide, fans):
...     print(*(row[k] for k in ("part", "from", "to", "connectors", "needs_m", "spare_m")), sep=" | ")
trunk | MDA | fan-out in Row A | 1 | 8.0 | 0.0
leg 1 | fan-out in Row A | A6 | 4 | 1.492 | 3.508
leg 2 | fan-out in Row A | A5 | 4 | 2.092 | 2.908
leg 3 | fan-out in Row A | A4 | 4 | 2.692 | 2.308
```

`rack_sheet` takes the routes, and writes each one on its cable's badge or flag and in the
sheet's schedule:

```pycon
>>> from ictdesign.cabling.racksheet import rack_sheet
>>> # Route everything in the record, the breakout too
>>> cord = CableLine.custom(3.0, 1, label="OS2 breakout")
>>> found = cables_from_trace(doc, wide, lines={"multimode": trunk, "single-mode": cord}, slack_m=3)
>>> routes = trace_routes(doc, route_cables(wide, found), breakouts=fans)
>>> # The MDA's rear, with every route
>>> sheet = rack_sheet(doc, "AA13", faces=("rear",), pitch_mm=1, routes=routes)
>>> sheet.rows[-1]["route"]
'via Spine, Row A · 10.7 m · fans out at 8 m'
>>> d = sheet.drawing
```

<!-- output: d as tray-trace-routes.svg -->
![The MDA cabinet's rear elevation with its top enclosure's four cables run out to flags on the left: three trunks to cabinets AA01 to AA03 via Row A and Spine, and breakout B1 via Spine and Row A, which fans out at 8 m](images/tray-trace-routes.svg)

The gutters beside the cabinet are where its vertical cable managers stand.
[`pathways.trace_managers`](../reference/pathways/trace_managers.md) reads from the record which
rack unit each cable plugs in at, so nothing has to be typed again, and the sheet then shows every
manager at its real width with its fill. Here are the two cabinets with managers from
[On into the cabinets](#on-into-the-cabinets), with a panel in each:

```pycon
>>> from ictdesign.pathways.trace_managers import landings_from_trace, sheet_managers
>>> # Three bundles of 24 cables from U40 in one cabinet to U20 in the other
>>> doc = loads(
...     json.dumps(
...         {
...             "trace": "0.1",
...             "racks": [
...                 {
...                     "id": rack,
...                     "rack_type": "generic-cabinet-45u-800x1200",
...                     "devices": [
...                         {"name": f"PP-{rack}", "device_type": "patch-panel-24-1u", "position": u},
...                         {"name": f"HCM-{rack}", "device_type": "cable-manager-1u", "position": 39},
...                     ],
...                 }
...                 for rack, u in (("C1", 40), ("C2", 20))
...             ],
...             "connections": [
...                 {
...                     "label": f"Bundle {n}",
...                     "a": [f"PP-C1 front {n}"],
...                     "b": [f"PP-C2 front {n}"],
...                     "type": "cat6a",
...                 }
...                 for n in (1, 2, 3)
...             ],
...         }
...     )
... )
>>> # Route the record's cables, each standing for a bundle
>>> bundle = {"copper": CableLine.of("cat6a", 24)}
>>> plan = route_cables(pair, cables_from_trace(doc, pair, lines=bundle, slack_m=3))
>>> # Where each plugs in comes from the record
>>> inside = rack_paths(pair, plan, landings_from_trace(doc, pair, plan))
>>> # The sheet with its managers and routes
>>> sheet = rack_sheet(
...     doc,
...     faces=("front",),
...     pitch_mm=1,
...     managers=sheet_managers(doc, pair, inside),
...     routes=trace_routes(doc, plan),
... )
>>> d = sheet.drawing
```

<!-- output: d as tray-trace-managers.svg -->
![The front of cabinets C1 and C2 with a green vertical cable manager on each side, three cables running from panel to panel through them, and C1's horizontal manager marked 49 % full, over](images/tray-trace-managers.svg)

These are the fills that the route elevation shows, since both come from the same `rack_paths`. Each
bundle is drawn in the gutter of the manager it comes down.

`route_schedule_csv(doc, routes)` gives the whole patching schedule with the routes, for a
spreadsheet.

Give `route_cables` the breakouts too, so that the tray fill counts the trunk as far as the
fan-out and each leg from there to its own cabinet. Without them, a breakout counts as one cable to
its first leg's rack, and the trays beyond miss its other legs. `leg_od_mm` is a leg's diameter:

```pycon
>>> # The same cables, with the breakout's legs in the fill
>>> plan = route_cables(wide, found, breakouts=fans, leg_od_mm=2.0)
>>> # Where the breakout lies in the row's tray, piece by piece from its left end
>>> for s in plan.segments:
...     for piece in s.stretches if s.pathway == "Row A" else ():
...         if b1 := [n for n in piece.cables if n.startswith("B1")]:
...             print(f"{piece.start_mm / 1000:.2f} to {piece.end_mm / 1000:.2f} m:", ", ".join(b1))
2.70 to 3.30 m: B1 leg 3
3.30 to 3.90 m: B1 leg 2, B1 leg 3
3.90 to 3.96 m: B1 leg 1, B1 leg 2, B1 leg 3
3.96 to 8.16 m: B1
```

## Learn more

- [`pathways.routing`](../reference/pathways/routing.md): the reference for this recipe.
- [`pathways.components`](../reference/pathways/components.md): the segments, fittings,
  supports and waterfalls a layout's pathways are built from.
- [`pathways.elevation`](../reference/pathways/elevation.md): one cable's route in elevation.
- [`pathways.breakouts`](../reference/pathways/breakouts.md): a breakout's fan-out and legs.
- [`pathways.trace_routes`](../reference/pathways/trace_routes.md): routes back in a TRACE record.
- [`pathways.trace_managers`](../reference/pathways/trace_managers.md): cable managers on the
  record's rack sheets.
- [`pathways.tray`](../reference/pathways/tray.md): tray fill and load for one tray.
- [Cable tray sizes](../resources/reference-sheets.md#cable-tray-sizes-widths-depths-cross-section-and-volume):
  the reference sheet of common tray widths and depths in inches and millimeters, with each
  size's cross-section, volume and the cable area its fill limit allows.
- [Follow cables from one rack through every tray branch](tray-branches.md): put assemblies on
  routes you choose, see the fill where each branch begins, and try more tray tiers.
- [Coordinate a data hall in height](hall-views.md): the trays' heights, tiers and
  clearances.
- [Work with a pathway system](pathway-systems.md): name the trays as systems, color them and
  keep routes inside one.

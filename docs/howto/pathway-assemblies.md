---
index: 113
group: "Pathways"
summary: "every straight section, fitting and support as an assembly of its parts, conduit runs and pull boxes too, field-made or prefabricated turns, and one bill of materials drawn as a schedule."
---

# Count what a room's trays are made of

A tray layout is more than its straight sections and fittings: every joint takes a splice kit
and its bolts, every trapeze a strut, two hanger rods, anchors, nuts and hold-down clips. This
recipe counts all of it for a small telecom room with
[`pathways.assemblies`](../reference/pathways/assemblies.md), which treats each piece that
[`pathways.components`](../reference/pathways/components.md) cuts a pathway into as an
assembly of parts ([`parts.assembly`](../reference/parts/assembly.md)), and gives one bill of
materials. It builds on [Lay out a data hall](floor-plan.md) for the layout.

This is phase 2 of the [assembly framework plan](https://github.com/eronlloyd/ictdesign/issues/519).
Every count comes from [`tray_assemblies.toml`](../reference/data/tray_assemblies.md), or for a
trapeze's strut, rods and anchors from its frame, and is a typical value that needs validation
against the product a project buys.

## The room

A 12 in wire basket tray along one wall turns down the next, with a branch off it, at 2.4 m
under a 3 m ceiling:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A basket with a branch from it
>>> lay = Layout(Floor("TR 1", rect(0, 0, 8000, 6000), ceiling_mm=3000))
>>> lay.pathways += [
...     Pathway(
...         "Basket",
...         ((500, 500), (7500, 500), (7500, 5500)),
...         product="generic:basket-12x4",
...         elevation_mm=2400,
...     ),
...     Pathway(
...         "Branch", ((3000, 500), (3000, 4000)), product="generic:basket-12x4", elevation_mm=2400
...     ),
... ]
```

## One piece and its parts

Each piece is an occurrence under its own key. The tee where the branch leaves the main run is
cut from a straight section in the field, as wire basket usually is, closed with bolted
clamps, and joined to each of its three runs with four splice kits, one on each side and two
along the bottom. Both counts grow with the tray's width:

```pycon
>>> from ictdesign.parts.assembly import explode
>>> from ictdesign.pathways.assemblies import occurrences
>>> # The tee where they meet, and the parts it is made of
>>> tee = next(o for o in occurrences(lay) if o.key == "fitting:Basket:r1+Branch:v0")
>>> tee.type.name
'Horizontal tee, generic:basket-12x4, made in the field'
>>> for o in explode(tee)[1:]:
...     print(o.key, o.quantity)
fitting:Basket:r1+Branch:v0/tee:1 1
fitting:Basket:r1+Branch:v0/bend-kit:1 4
fitting:Basket:r1+Branch:v0/splice-kit:1 1
fitting:Basket:r1+Branch:v0/splice-kit:2 1
fitting:Basket:r1+Branch:v0/splice-kit:3 1
fitting:Basket:r1+Branch:v0/splice-kit:4 1
fitting:Basket:r1+Branch:v0/splice-kit:5 1
fitting:Basket:r1+Branch:v0/splice-kit:6 1
fitting:Basket:r1+Branch:v0/splice-kit:7 1
fitting:Basket:r1+Branch:v0/splice-kit:8 1
fitting:Basket:r1+Branch:v0/splice-kit:9 1
fitting:Basket:r1+Branch:v0/splice-kit:10 1
fitting:Basket:r1+Branch:v0/splice-kit:11 1
fitting:Basket:r1+Branch:v0/splice-kit:12 1
```

## The bill of materials

`bom` totals every part of every piece: the pieces first, then the accessories, then the
hardware. A trapeze's strut and rods are counted by length: the strut reaches past the tray on each
side, and each rod runs from the ceiling to just under the strut:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # Everything to order
>>> for q, unit, slug, name, level in bom(lay):
...     print(f"{q:>5.4g} {unit:<4} {slug}")
    9 each generic:basket-12x4-straight
8.382 m    generic:strut-41x41-12ga-slotted
20.74 m    generic:rod-3-8
   30 each generic:hold-down-clip
   32 each generic:basket-splice-kit
   30 each generic:beam-clamp-3-8
   60 each generic:hex-nut-3-8
   60 each generic:square-washer-3-8
   10 each generic:basket-field-bend-kit
```

Bought as prefabricated radius kits instead, the turns no longer use up straight sections:

```pycon
>>> # Bends made from kits, not cut in the field
>>> for q, unit, slug, name, level in bom(lay, field_turns=()):
...     if slug.startswith(("generic:basket-12x4", "generic:basket-r")):
...         print(f"{q:>5.4g} {unit:<4} {slug}")
    7 each generic:basket-12x4-straight
    2 each generic:basket-radius-kit
```

## Order it in whole packs

The bill counts nuts one by one and rod by the meter, and a shop sells boxes and lengths. A
[`PartProduct`](../reference/parts/products.md) names the part it is, by the slug on the bill, and
the packs you can buy, with your own part numbers and prices. The library ships none of either, so
these are made up:

```pycon
>>> from ictdesign.parts.products import Pack, PartProduct, buy
>>> # What you can buy, and at what price
>>> products = [
...     PartProduct(
...         "Hex nut 3/8",
...         "generic:hex-nut-3-8",
...         packs=(
...             Pack(50, vendor_part="N-50", price=9, priced_on="2026-12-01"),
...             Pack(1, vendor_part="N-1", price=0.4, priced_on="2026-12-01"),
...         ),
...     ),
...     PartProduct(
...         "Threaded rod 3/8",
...         "generic:rod-3-8",
...         unit="m",
...         packs=(Pack(3, vendor_part="R-3M", price=11.5, priced_on="2026-12-01"),),
...     ),
... ]
>>> order = buy(bom(lay), products)
>>> for x in order.lines:
...     print(x.packs, "x", x.pack.vendor_part, f"for {x.quantity:.4g}", x.product.unit)
7 x R-3M for 20.74 m
2 x N-50 for 60 each
>>> # The total leaves out what has no product yet
>>> order.priced.totals, len(order.unmatched)
({'USD': Decimal('98.50')}, 7)
```

`buy` takes the cheapest pack when each has a price, two boxes of 50 here rather than 60 single
nuts. Rod is taken end to end, so buy more where the offcuts are too short to use.

An assembly that comes built is a product too. [`needs`](../reference/parts/products.md) counts the
same pieces but keeps such an assembly whole, so you can compare it with its parts. Cable
assemblies have [products of their own](cable-bom.md#compare-products-you-can-buy), because the length is
part of what they are.

## The schedule

`bom_drawing` draws the same list as a schedule for a sheet, and `bom_table(lay).csv()` writes
it for a spreadsheet:

```pycon
>>> from ictdesign.pathways.assemblies import bom_drawing
>>> d = bom_drawing(lay, title="TR 1 pathway bill of materials")
```

<!-- output: d as pathway-bom.svg -->
![The pathway bill of materials for TR 1: pieces, accessories and hardware](images/pathway-bom.svg)

## Trays that share a trapeze

Trays side by side, or one above another, can hang from one trapeze.
[`pathways.trapezes`](../reference/pathways/trapezes.md) finds the supports that line up, and
`share=True` counts them that way. Two ladder trays, one over the other, need half the beam clamps:

```pycon
>>> from ictdesign.pathways.trapezes import TrapezeParts, check_trapezes, trapezes
>>> # Two trays, one above the other
>>> hall = Layout(Floor("Hall", rect(0, 0, 10000, 6000), ceiling_mm=4000))
>>> for name, elevation_mm in (("Data", 3400), ("Power", 3000)):
...     hall.pathways.append(
...         Pathway(
...             name,
...             ((500, 2000), (8500, 2000)),
...             product="generic:ladder-12x4",
...             elevation_mm=elevation_mm,
...         )
...     )
>>> # Hung separately, then on the same rods
>>> for share in (False, True):
...     clamps = next(q for q, _, slug, *_ in bom(hall, share=share) if "clamp" in slug)
...     print(len(trapezes(hall, share=share)), "trapezes,", clamps, "beam clamps")
8 trapezes, 16 beam clamps
4 trapezes, 8 beam clamps
```

Where only the lower tray has a support, a rod could still go up through whatever runs beside it. With
`share=True` the strut reaches past that pathway, on that side only, so the rod passes outside it. A
[busway over a row's tray](overhead-section.md#check-what-runs-into-what) is the usual case.

Fewer anchors each hold more. `check_trapezes` loads every tray to its full rating, the most
anyone may put in it, adds the weight of the tray, and checks each strut, rod and anchor
([`supports.checks`](../reference/supports/checks.md)). The clamps here are too light, and a 1/2 in
rod in a channel cast into the slab holds:

```pycon
>>> # Together they are too heavy for one clamp
>>> print(check_trapezes(hall, share=True)[1][1].problems[0])
error (anchor-load): rod-1: the beam clamp holds 222.5 kg, over its 149.7 kg rating.
>>> # Thicker rods and stronger anchors
>>> stronger = TrapezeParts(size="1/2", anchor="channel-insert")
>>> [p for _, r in check_trapezes(hall, share=True, made_of=stronger) for p in r.problems]
[]
```

`fit_trapezes` picks the lightest rods, clamps and struts that hold each trapeze's load. `bom` counts 3/8 in
rods unless you give it the trapezes as `hung=`:

```pycon
>>> from ictdesign.pathways.trapezes import fit_trapezes
>>> # Or let the library choose for each trapeze
>>> held = [trapeze for trapeze, _ in fit_trapezes(hall, share=True)]
>>> [(q, slug) for q, _, slug, *_ in bom(hall, hung=held) if "clamp" in slug]
[(4, 'generic:beam-clamp-3-8'), (4, 'generic:beam-clamp-3-4')]
```

`plan=` takes a cable plan and loads the trapezes with the cables it routes instead. The trays' own
weight is taken as 25 kg for each square meter of tray: give your maker's with `kg_per_m`. `rated_kg_per_m` is for their
rating, where the maker's is higher than the typical one. The ratings need validation, and the
building's structure and any seismic bracing stay with the structural engineer.

[A ceiling grid](ceiling-grid.md) carries trays, lights and equipment together, and a bridge between two
beams holds a trapeze where there is no structure overhead. When nothing may hang from the building, [racking that stands on the floor](pod-racking.md) holds the
trays instead.

## A conduit run

A conduit is counted the same way: 10 ft lengths, an elbow at each turn, a coupling at each
joint, a strap at each support, and a connector and bushing at each end. Its elbow is picked by
[`pathways.conduit_parts`](../reference/pathways/conduit_parts.md): telecom conduit over 2 in
bends at 10 times its inside diameter or more, so 4 in EMT takes a 48 in elbow, not the
standard 16 in one. A [`PullBox`](../reference/pathways/drops.md) with no size of its own is 8 times
the conduit's trade size, rounded up to a stock box:

```pycon
>>> from ictdesign.pathways.drops import PullBox, check
>>> # A conduit with one bend and a pull box
>>> feed = Layout(Floor("Corridor", rect(0, 0, 16000, 9000), ceiling_mm=3000))
>>> feed.pathways.append(
...     Pathway(
...         "C-1",
...         ((1000, 1500), (14500, 1500), (14500, 8000)),
...         product="conduit:emt-103",
...         elevation_mm=2500,
...     )
... )
>>> feed.pathway_items.append(PullBox("PB-1", 7000, 1500, "C-1"))
>>> # An empty list: no problems
>>> check(feed)
[]
>>> for q, unit, slug, name, level in bom(feed):
...     print(f"{q:>5.4g} {unit:<4} {slug}")
    7 each conduit:emt-103-straight
    1 each conduit:emt-103-elbow-90-r48in
    1 each generic:pull-box-36in
    6 each conduit:emt-103-coupling
3.315 m    generic:strut-41x41-12ga-slotted
10.64 m    generic:rod-3-8
    9 each conduit:emt-103-conduit-clamp
    4 each conduit:emt-103-box-connector
    4 each conduit:emt-103-bushing
   18 each generic:beam-clamp-3-8
   36 each generic:hex-nut-3-8
   36 each generic:square-washer-3-8
```

The same run on the plan, its elbow drawn at its radius:

```pycon
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> plan = floor_plan(feed, title="Corridor conduit")
```

<!-- output: plan as conduit-run.svg -->
![The corridor plan: 4 in conduit C-1 with a wide elbow at the corner and pull box PB-1 on the straight run](images/conduit-run.svg)

Power conduit (`service="power"`) takes the standard elbow, and `check` holds it only to the NEC's
360° of bends between pull points. `Pathway.bend_radius_mm` sets any other radius. The radii,
counts and box sizes are in
[`conduit_fittings.toml`](../reference/data/conduit_fittings.md) and need validation.

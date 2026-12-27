---
index: 113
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
Every count comes from [`tray_assemblies.toml`](../reference/data/tray_assemblies.md) and is a
typical value that needs validation against the product a project buys.

## The room

A 12 in wire basket tray along one wall turns down the next, with a branch off it, at 2.4 m
under a 3 m ceiling:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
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
hardware. A trapeze's rods are counted by length, the drop from the ceiling to the tray:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> for q, unit, slug, name, level in bom(lay):
...     print(f"{q:>5g} {unit:<4} {slug}")
    9 each generic:basket-12x4-straight
   14 each generic:strut-41
 16.8 m    generic:threaded-rod-m10
   28 each generic:hold-down-clip
   32 each generic:basket-splice-kit
   28 each generic:beam-clamp
   56 each generic:rod-nut-washer
   10 each generic:basket-field-bend-kit
```

Bought as prefabricated radius kits instead, the turns no longer use up straight sections:

```pycon
>>> for q, unit, slug, name, level in bom(lay, field_turns=()):
...     if slug.startswith(("generic:basket-12x4", "generic:basket-r")):
...         print(f"{q:>5g} {unit:<4} {slug}")
    7 each generic:basket-12x4-straight
    2 each generic:basket-radius-kit
```

## The schedule

`bom_drawing` draws the same list as a schedule for a sheet, and `bom_table(lay).csv()` writes
it for a spreadsheet:

```pycon
>>> from ictdesign.pathways.assemblies import bom_drawing
>>> d = bom_drawing(lay, title="TR 1 pathway bill of materials")
```

<!-- output: d as pathway-bom.svg -->
![The pathway bill of materials for TR 1: pieces, accessories and hardware](images/pathway-bom.svg)

## A conduit run

A conduit is counted the same way: 10 ft lengths, an elbow at each turn, a coupling at each
joint, a strap at each support, and a connector and bushing at each end. Its elbow is picked by
[`pathways.conduit_parts`](../reference/pathways/conduit_parts.md): telecom conduit over 2 in
bends at 10 times its inside diameter or more, so 4 in EMT takes a 48 in elbow, not the
standard 16 in one. A [`PullBox`](../reference/pathways/drops.md) with no size of its own is 8 times
the conduit's trade size, rounded up to a stock box:

```pycon
>>> from ictdesign.pathways.drops import PullBox, check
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
>>> check(feed)
[]
>>> for q, unit, slug, name, level in bom(feed):
...     print(f"{q:>5g} {unit:<4} {slug}")
    7 each conduit:emt-103-straight
    1 each conduit:emt-103-elbow-90-r48in
    1 each generic:pull-box-36in
    7 each conduit:emt-103-coupling
    8 each generic:strut-41
    8 m    generic:threaded-rod-m10
    8 each conduit:emt-103-conduit-clamp
    4 each conduit:emt-103-box-connector
    4 each conduit:emt-103-bushing
   16 each generic:beam-clamp
   32 each generic:rod-nut-washer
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

---
index: 147
group: "Pathways"
summary: "hold a cable tray from a wall, one rod, wire ropes, the cabinets under it, a raised floor's pedestals or a roof: which arm holds it, how far apart, what the load puts on each, the parts list, the 3D model and the hall planner."
---

# Hold trays from a wall or one rod

A trapeze takes two rods and closes both sides of the tray. Two other supports leave a side open to lay
cable in: a *wall arm*, for a tray that runs along a wall, and a *center hanger*, one rod through the
middle of the tray with a short strut under it.
[`pathways.tray_supports`](../reference/pathways/tray_supports.md) picks one, spaces it and checks its
load. [Five more](#other-ways-to-hold-a-tray) hold a tray where neither fits. Supports with two rods are
in [Trays and conduit as assemblies](pathway-assemblies.md).

## Pick the support

What an arm holds depends on its length, so on the width of the tray. `choose` is the lightest one that
holds a load:

```pycon
>>> from ictdesign.pathways.tray_supports import choose, spacing_m
>>> # Which support suits each width?
>>> for width_mm in (300, 450, 600, 900):
...     print(width_mm, "mm:", choose("wall", width_mm, load_kg=200).name)
300 mm: Wall arm, single strut
450 mm: Wall arm, single strut
600 mm: Wall arm, double strut
900 mm: Wall arm, double strut
```

`spacing_m` is how far apart they may be for the weight of the tray and its cables, here 75 kg/m in a
tray 600 mm wide:

```pycon
>>> # How far apart may they be?
>>> for slug in ("wall-arm-heavy", "wall-arm-braced", "center-hanger"):
...     print(slug, round(spacing_m(slug, 600, kg_per_m=75), 1), "m")
wall-arm-heavy 4.0 m
wall-arm-braced 9.7 m
center-hanger 3.7 m
```

That is only what the support holds. The tray's own span is often shorter, and the wall and its anchors
are the structural engineer's to check. The ratings are in
[`tray_supports.toml`](../reference/data/tray_supports.md). They come from one maker's public catalog and
need validation.

## Put them in the room

`held_by` names the support of a [`Pathway`](../reference/spaces/floor.md). The arms find the wall by
themselves:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A room with a tray along the wall
>>> room = Layout(Floor("TR", rect(0, 0, 5000, 3600), ceiling_mm=3300))
>>> room.pathways += [
...     Pathway(
...         "T1",
...         ((400, 230), (4600, 230)),
...         305,
...         elevation_mm=2500,
...         product="generic:ladder-12x4",
...         held_by="wall-arm-braced",
...     ),
...     Pathway(
...         "T2",
...         ((400, 1800), (4600, 1800)),
...         610,
...         elevation_mm=2500,
...         product="generic:ladder-24x4",
...         held_by="center-hanger",
...     ),
... ]
>>> from ictdesign.pathways.detail import pathway_plan
>>> # Draw it
>>> plan = pathway_plan(room, title="Trays in the telecommunications room")
```

<!-- output: plan as tray-supports-plan.svg -->
![The room from above: a narrow ladder tray along one wall on two arms that start at the wall, and a wider one in the middle of the room on two struts with one rod each](images/tray-supports-plan.svg)

## Check them

`check` puts each tray's full rated load on its supports, or the cables routed there when it is given a
cable plan. These hold:

```pycon
>>> from ictdesign.pathways.tray_supports import check
>>> # An empty list: no problems
>>> check(room)
[]
```

A tray further from the wall gets a longer arm. Once no arm reaches it, it hangs from trapezes:

```pycon
>>> from dataclasses import replace
>>> # Move the tray away from the wall
>>> away = replace(room.pathways[0], points=((400, 1400), (4600, 1400)))
>>> for problem in check(replace(room, pathways=[away])):
...     print(problem.message)
2 of the 2 supports of T1 have no wall in reach of a wall arm with a brace under it, so they are trapezes: move the tray to the wall, or use a longer arm.
```

An arm that is too light for its load is an error. Here the tray itself is made to weigh 200 kg/m, to show
one:

```pycon
>>> # Use a lighter arm and a heavy load
>>> light = replace(room.pathways[0], held_by="wall-arm")
>>> for problem in check(replace(room, pathways=[light]), kg_per_m={"T1": 200}):
...     print(problem.message)
A wall arm, single strut under T1 carries 576 kg, over the 290 kg it holds for that width: put them closer, or use a stronger one.
```

[`check_supports`](../reference/pathways/components.md) looks for a center hanger's rod that runs into a
duct, a light or another tray, as it does for a trapeze's two.

## Other ways to hold a tray

| `held_by` | What it is | Use it |
| --- | --- | --- |
| `wire-rope` | A strut on two wire ropes | Where cutting and threading rods takes too long, for trays up to 24 in wide |
| `basket-c-bracket` | A bracket round one side of a basket tray, on one rod or right on the ceiling | To lay cable in from the open side, up to 18 in wide |
| `cabinet-top` | Clips on the top frame of the cabinets | For a basket tray that lies on a row of cabinets |
| `post-clamp` | An arm clamped to a raised floor's pedestal | For a tray under the floor, beside a row of pedestals: see [`pathways.underfloor.on_posts`](../reference/pathways/underfloor.md) |
| `roof-base`, `roof-base-high` | A rubber base with a strut on it, 142 or 305 mm high | On a roof, with the layout's floor as the roof |

Here the same basket tray is held in two of these ways, and a ladder tray lies on rooftop bases:

```pycon
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # One tray for each support
>>> yard = Layout(Floor("Roof and room", rect(0, 0, 5000, 3600), ceiling_mm=3300))
>>> for name, y, width_mm, z, product, held_by in (
...     ("Ropes", 600, 305, 2500, "generic:basket-12x4", "wire-rope"),
...     ("C-brackets", 1600, 305, 2500, "generic:basket-12x4", "basket-c-bracket"),
...     ("Roof", 2800, 610, 142, "generic:ladder-24x4", "roof-base"),
... ):
...     way = ((400, y), (4600, y))
...     yard.pathways.append(Pathway(name, way, width_mm, z, product=product, held_by=held_by))
>>> # See them in 3D
>>> ways = model_view(ifc_model(yard, detail="fine"), azimuth_deg=35, elevation_deg=20, labels=False)
```

<!-- output: ways as tray-supports-other-ways.svg -->
![A 3D view of three trays: a basket tray on struts that hang from two wire ropes each, one in C-shaped brackets on one rod each, and a ladder tray low over the floor on rooftop bases](images/tray-supports-other-ways.svg)

`check` says what each carries. Where a maker publishes no load, it gives the weight to ask about:

```pycon
>>> for problem in check(yard):
...     print(problem.message)
Each support of C-brackets carries up to 66.4 kg, and no load is published for a basket-c-bracket: ask its maker.
```

What a roof or the top of a cabinet may carry is for its maker or the engineer to say.

## Under wide bends, tees and crosses

Supports on the runs do not hold the middle of a wide fitting, so
[`components`](../reference/pathways/components.md) puts more under it by itself:

| Tray | Its own support |
| --- | --- |
| Basket, 12 in wide or more | One across the middle of a bend of 45° or more |
| Basket, 18 in wide and 4 in deep or more | One on the diagonal under a tee |
| Ladder, ventilated or solid, with an inside radius of 24 in or more | One across a bend, one on the diagonal under a tee, two under a cross |

The supports on the runs beside a fitting may be 2 ft from it, and 18 in for a basket tray 24 in wide or
more. The rules are in [`support_rules.toml`](../reference/data/support_rules.md), and need validation.

```pycon
>>> from ictdesign.pathways.components import components
>>> # Basket trays that turn and branch
>>> wide = Layout(Floor("TR", rect(0, 0, 5000, 3600), ceiling_mm=3300))
>>> for name, points in (
...     ("Main", ((400, 700), (4300, 700), (4300, 3300))),
...     ("Branch", ((1900, 700), (1900, 3300))),
... ):
...     wide.pathways.append(Pathway(name, points, 457, 2500, product="generic:basket-18x4"))
>>> # Which supports are the fittings' own?
>>> for c in components(wide):
...     if c.kind == "support" and c.key.startswith("fitting:"):
...         print(c.key)
fitting:Branch:v0+Main:r1:support:1
fitting:Main:v1:support:1
>>> turns = pathway_plan(wide, title="Supports under a bend and a tee")
```

<!-- output: turns as tray-supports-fittings.svg -->
![A plan of a basket tray with a bend and a tee: a strut crosses the middle of the bend at 45 degrees, and another lies on the diagonal under the tee, beside the square ones on the runs](images/tray-supports-fittings.svg)

A pipe or another tray in the way leaves the support out, and `check_supports` says so.

## Order and model them

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # What to order for the supports
>>> for quantity, unit, part, *_ in bom(room):
...     if any(word in part for word in ("arm", "hanger", "rod", "anchor", "clamp")):
...         print(quantity, unit, part)
2 each generic:wall-arm-braced-18
2 each generic:center-hanger-30
1.6 m generic:rod-1-2
4 each generic:wall-anchor
2 each generic:beam-clamp-1-2
```

With the wall drawn behind it, the narrow tray's arms and braces can be seen to end on it:

```pycon
>>> from ictdesign.spaces.floor import Keepout
>>> # Add the wall, to draw it
>>> wall = Keepout("Wall", rect(0, -100, 5000, 100), "wall", 1700, 3200)
>>> room.floor.keepouts.append(wall)
>>> # Look at it in 3D
>>> view = model_view(ifc_model(room, detail="fine"), azimuth_deg=35, elevation_deg=20, labels=False)
```

<!-- output: view as tray-supports-model.svg -->
![A 3D view of two ladder trays: the wider one hangs by one rod through its middle at each strut, the narrower one runs along a wall on two arms, each with a brace under it that ends on the wall](images/tray-supports-model.svg)

## In the hall planner

[The hall planner](plan-a-hall.md) hangs its trays from center hangers when the hall's file asks for it:

```toml
[trays]
held_by = "center-hanger"
```

The strut is made for trays up to 24 in wide. A wider backbone tray stays on trapezes, and the planner's
notes say which ones.

## What is not here

- Center hangers are rated with up to 60 % of the load on one side of the rod. The check does not look at
  how the cables lie in the tray.
- Fiber raceway has brackets of its own, for a rod, a ladder rack or a raised floor's pedestals: see
  [Run patch cords in fiber raceway](fiber-raceway.md#hold-it-store-slack-and-reach-the-racks).
- Wire ropes need bracing against sway, and are for loads that hang straight down.
- The loads of the rooftop bases are their maker's maximum, with no safety factor stated.

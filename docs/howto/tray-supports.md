---
index: 147
group: "Pathways"
summary: "hold a cable tray from the wall it runs along, or by one rod through its middle: which arm holds it, how far apart, what the load puts on each, the parts list, the 3D model and the hall planner."
---

# Hold trays from a wall or one rod

A trapeze takes two rods and closes both sides of the tray. Two other supports leave a side open to lay
cable in: a *wall arm*, for a tray that runs along a wall, and a *center hanger*, one rod through the
middle of the tray with a short strut under it.
[`pathways.tray_supports`](../reference/pathways/tray_supports.md) picks one, spaces it and checks its
load. Supports with two rods are in [Trays and conduit as assemblies](pathway-assemblies.md).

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
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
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
- Rack-top, rooftop, wire rope and C-shaped supports for a tray are not included: no public load table was
  found for them. For trays under a raised floor, see [`pathways.underfloor`](../reference/pathways/underfloor.md).

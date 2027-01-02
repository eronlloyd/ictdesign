# Changing width, branching and crossing

A tray is widest where all its cables are together. As they leave, it can narrow. Each change of width, each branch
and each crossing is a fitting to order and a place where cables pile up. So keep one width through a run, and change
it only at a tee or a cross, which the branch needs anyway.

## Narrow after the branch

Narrow where the cables have left, never before. The tray at each point is sized for what is in it there:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.tray import calculate
>>> from ictdesign.units import in_to_mm
>>> # Cable count and tray width, before and after a branch leaves
>>> for place, count, width_in in (("Before", 400, 24), ("After", 160, 24), ("After", 160, 12)):
...     cables = [CableLine.of("cat6a", count)]
...     fill = calculate("nec", "ladder", in_to_mm(width_in), in_to_mm(4), cables).fill_pct
...     print(f"{place} the branch, {count} cables in {width_in} in: {fill:.0f} %")
Before the branch, 400 cables in 24 in: 29 %
After the branch, 160 cables in 24 in: 12 %
After the branch, 160 cables in 12 in: 24 %
```

`check_narrowed` ([`routing.tray_widths`](../../../../reference/routing/tray_widths.md)) finds the trays of a
[tray study](../../../../howto/tray-study-file.md) that narrow at a tee or a cross and are then over their limit.

## Draw it

Trays that meet at one level join by themselves. Two in line of different width get a **reducer**, a side branch a
**tee**, and two that pass through each other a **cross**:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=35):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.components import components
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> wide, narrow = in_to_mm(24), in_to_mm(12)
>>> room = Layout(Floor("Room", rect(0, 0, 10000, 5000), ceiling_mm=3500))
>>> # Four runs that meet, in two widths: the library picks the fittings
>>> room.pathways += [
...     Pathway("Main", ((500, 2500), (5000, 2500)), wide, product="generic:ladder-24x4"),
...     Pathway("On", ((5000, 2500), (9500, 2500)), narrow, product="generic:ladder-12x4"),
...     Pathway("Branch", ((3000, 2500), (3000, 4700)), narrow, product="generic:ladder-12x4"),
...     Pathway("Row", ((7500, 300), (7500, 4700)), narrow, product="generic:ladder-12x4"),
... ]
>>> # The fittings it chose
>>> [part.kind for part in components(room) if part.kind in ("tee", "cross", "reducer")]
['tee', 'reducer', 'cross']
>>> view = look(room, 30, 40)
```

<!-- output: view as branches.svg -->
![A wide ladder with a tee, then a reducer to a narrower one that crosses a third](images/branches.svg)

## Reducers

By the library's convention, a reducer is only for a design that asks for one.

- **Straight** reducers narrow both sides. **Left** and **right** ones keep one side straight, as seen from the wider
  tray. Prefer to keep straight the side that is against a wall, or that most cables lie along.
- No one makes a bend that is also a reducer. Bend first at the narrow width, then widen. The library draws it that
  way, and `check_widths` lists the reducers nobody asked for, at a bend, a change of level or along a run.

For a left or right one, draw the narrower tray so that one side of both is in line. The library then finds the hand,
and the length from the makers' usual taper. And a branch at 45 degrees is a **wye**, which turns cables more gently
than a tee, as long as they all leave the same way:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # The narrower tray's center is off by half of what it narrows, so one side stays in line
>>> beside = Layout(Floor("Room", rect(0, 0, 10000, 5000), ceiling_mm=3500))
>>> off = (wide - narrow) / 2
>>> beside.pathways += [
...     Pathway("Main", ((300, 1500), (6500, 1500)), wide, product="generic:ladder-24x4"),
...     Pathway("On", ((6500, 1500 - off), (9700, 1500 - off)), narrow, product="generic:ladder-12x4"),
...     Pathway("Branch", ((2500, 1500), (5500, 4500)), narrow, product="generic:ladder-12x4"),
... ]
>>> # What to order
>>> for quantity, unit, part, name, level in bom(beside, levels=("element",)):
...     if "Straight" not in name:
...         print(quantity, name)
1 Horizontal wye 45°, right hand, 610 x 610 x 305 mm, generic:ladder-24x4
1 Left-hand reducer, 610 x 305 mm, generic:ladder-24x4
>>> view = look(beside, 20, 50)
```

<!-- output: view as wye-and-reducer.svg -->
![A wide ladder with a narrower branch that leaves at 45 degrees, then a reducer whose far side stays straight](images/wye-and-reducer.svg)

A wye is long. Its sharp inside corner sweeps round the same radius as a tee's, so it takes more than twice the length
of run. A cross of two widths, or a tee with a narrower branch, is a **reducing** one, and the bill of materials gives
every width to order it by.

## Crossing at two levels

A cross mixes two routes, and their cables lie on each other in the middle. Where the two have nothing to do with
each other, pass one over. Leave 12 in (300 mm) between the tiers to work in:

```pycon
>>> # Two trays that cross on two levels don't join
>>> apart = Layout(Floor("Room", rect(0, 0, 8000, 5000), ceiling_mm=4000))
>>> apart.pathways += [
...     Pathway("Lower", ((500, 2500), (7500, 2500)), narrow, 2600, product="generic:ladder-12x4"),
...     Pathway("Upper", ((4000, 300), (4000, 4700)), narrow, 3010, product="generic:ladder-12x4"),
... ]
>>> [part.kind for part in components(apart) if part.kind in ("tee", "cross", "vertical-tee")]
[]
>>> view = look(apart, 30, 25)
```

<!-- output: view as crossing.svg -->
![One ladder crossing over another at a higher level](images/crossing.svg)

Where both must stay at one level and the crossing is busy, a [cable bridge](waterfalls.md) keeps the two apart.

## Watch for

- **Tees with cables both ways.** Cables from the branch turn left and right over each other. Size the tee for
  the sum of both.
- **Rungs in a tee.** They run one way only, so small cables going the other way sag between them. Put a solid
  bottom in it.
- **Dividers.** A divider in the run must go on through the fitting, or it ends where it matters most.

---

Sources: Eaton, *B-Line series Cable Tray Systems* (CA302006EN), pp. 249, 250 and 253, for reducers, reducing tees and
wyes; [`data/tray_fittings.toml`](../../../../reference/data/tray_fittings.md);
[`pathways.components`](../../../../reference/pathways/components.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

# One floor, three trays

An equipment room feeds a workshop floor. Three routes leave it, and each wants a different tray:

- **The backbone**, 400 Category 6A cables along the equipment room to its racks: ladder.
- **The offices**, 90 cables down a corridor with a crowded ceiling: basket.
- **The machine line**, 40 shielded control cables past motor drives: solid steel, covered.

The building is made up.

## Size each one

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.tray import LoadInput, basket_rating, calculate
>>> from ictdesign.units import in_to_mm
>>> # Each route: its kind of tray, width in inches, cables and rating
>>> routes = {
...     "Backbone": ("ladder", 24, 400, LoadInput(span_m=3.0, load_class="12C")),
...     "Offices": ("basket", 12, 90, basket_rating(in_to_mm(12))),
...     "Machine line": ("solid", 12, 40, LoadInput(span_m=3.0, load_class="12A")),
... }
>>> for name, (kind, width_in, count, load) in routes.items():
...     cables = [CableLine.of("cat6a", count)]
...     r = calculate("nec", kind, in_to_mm(width_in), in_to_mm(4), cables, load=load)
...     print(
...         f"{name}: {kind}, {width_in} in: {r.fill_pct:.0f} % of {r.limit_pct:.0f} % full, "
...         f"{r.load_pct:.0f} % of its load at {r.span_m:g} m"
...     )
Backbone: ladder, 24 in: 29 % of 50 % full, 16 % of its load at 3 m
Offices: basket, 12 in: 13 % of 50 % full, 9 % of its load at 1.524 m
Machine line: solid, 12 in: 6 % of 40 % full, 3 % of its load at 3 m
```

The backbone is past the 25 % to aim for at first. A 30 in ladder would bring it down, or a second tier later.
This design keeps 24 in and leaves the height for that tier.

## Draw it

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # The three routes on the floor
>>> floor = Layout(Floor("Level 1", rect(0, 0, 12000, 7000), ceiling_mm=3600))
>>> floor.pathways += [
...     Pathway(
...         "Backbone",
...         ((600, 1200), (7200, 1200)),
...         product="generic:ladder-24x4",
...         width_mm=609.6,
...         elevation_mm=2700,
...     ),
...     Pathway(
...         "Offices",
...         ((8200, 700), (8200, 3200), (11400, 3200)),
...         product="generic:basket-12x4",
...         elevation_mm=2700,
...     ),
...     Pathway(
...         "Machine line",
...         ((600, 5600), (6400, 5600), (6400, 3000)),
...         product="generic:solid-12x4",
...         elevation_mm=2700,
...     ),
... ]
>>> plan = pathway_plan(floor)
```

<!-- output: plan as three-trays-plan.svg -->
![The three trays in plan: the ladder with its rungs, the basket with its mesh turning a corner, and the solid tray with a swept bend](images/three-trays-plan.svg)

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> model = ifc_model(floor, detail="fine")
>>> model.spaces = []
>>> view = model_view(model, azimuth_deg=30, elevation_deg=38, labels=False)
```

<!-- output: view as three-trays.svg -->
![The same three trays in three dimensions, each hung on struts and rods from the ceiling](images/three-trays.svg)

## Check how they hang

`check_trapezes` loads every hanger with its tray's own weight and full rated load, and checks strut, rods and anchors:

```pycon
>>> from ictdesign.pathways.trapezes import check_trapezes
>>> # The trapezes for every route, each checked for load
>>> found = check_trapezes(floor)
>>> sum(len(result.problems) for _, result in found)
2
>>> for name in ("Backbone", "Offices", "Machine line"):
...     loads = [max(a.load_kg for a in r.anchors) for t, r in found if name in str(t.holds)]
...     print(f"{name}: {len(loads)} hangers, up to {max(loads):.0f} kg on an anchor")
Backbone: 3 hangers, up to 167 kg on an anchor
Offices: 6 hangers, up to 34 kg on an anchor
Machine line: 5 hangers, up to 126 kg on an anchor
```

The middle hanger of the Backbone is over: each of its two beam clamps is rated for 150 kg. A tray that runs on over a hanger
rests more of its weight there than halfway to each side, up to a quarter more. `fit_trapezes` finds the rods and clamps that hold:

```pycon
>>> from ictdesign.pathways.trapezes import fit_trapezes
>>> # The lightest rods that hold, for each hanger of the Backbone
>>> held = fit_trapezes(floor)
>>> sum(len(result.problems) for _, result in held)
0
>>> [t.frame.hangers[0].size for t, _ in held if "Backbone" in str(t.holds)]
['3/8', '1/2', '3/8']
```

## Count it

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> for quantity, unit, part, name, level in bom(floor):
...     if level != "hardware":
...         print(f"{quantity:g} {unit} {name}")
2 each Straight section, generic:ladder-24x4
3 each Straight section, generic:basket-12x4
3 each Straight section, generic:solid-12x4
1 each Horizontal bend 90°, generic:solid-12x4
4 each Splice plate kit (two plates)
8.7376 m Strut channel, 1-5/8 x 1-5/8 in, 12 gauge, slotted
27.7564 m Threaded rod, 3/8 in
28 each Hold-down clip (tray to support)
8 each Wire basket splice kit (clamp washers and bolts)
```

## What to look at again

- **The offices' corner** is made on site. Ask for a sweep, with a hanger on each side of it.
- **The machine line's cover** and its bonding are what make it a shield. Put both on the drawing.
- **The backbone** leaves the room through a rated wall. Stop it at the wall, with sleeves.

---

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

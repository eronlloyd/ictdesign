# Fill and load

A tray has to pass two tests: the cables must fit, and the tray must hold them at its span. Small cables run out
of room first. Large ones run out of strength.

## Fill

Fill is the area of the cables over the area of the tray inside. For data and control cables the NEC limit is
50 % for ladder and ventilated, and 40 % for solid. Round cables never pack tight, so 50 % by area looks full.
Design the first installation to **25 %**, which leaves as much again for later.

[`pathways.tray`](../../../../reference/pathways/tray.md) works it out. Here are 200 Category 6A cables in each type:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.tray import calculate
>>> from ictdesign.units import in_to_mm
>>> # 200 cables in each kind of tray, in three widths
>>> cables = [CableLine.of("cat6a", 200)]
>>> for kind in ("ladder", "basket", "solid"):
...     for width_in in (12, 18, 24):
...         r = calculate("nec", kind, in_to_mm(width_in), in_to_mm(4), cables)
...         print(f"{kind:<7}{width_in} in: {r.fill_pct:.0f} % of {r.limit_pct:.0f} %")
ladder 12 in: 29 % of 50 %
ladder 18 in: 20 % of 50 %
ladder 24 in: 15 % of 50 %
basket 12 in: 29 % of 50 %
basket 18 in: 20 % of 50 %
basket 24 in: 15 % of 50 %
solid  12 in: 29 % of 40 %
solid  18 in: 20 % of 40 %
solid  24 in: 15 % of 40 %
```

## Depth

Four inches suits most data runs. Deeper trays hold more, but the cables at the bottom carry the rest and can't
be reached. For fill, no more than 6 in of depth counts. Prefer a wider tray, or a second one above.

## Load

Weigh the tray **full** and not as first installed, because the next installer will fill it. The load classes give
what a tray holds at a span:

```pycon
>>> from ictdesign.pathways.tray import LOAD_CLASSES
>>> # A class sets the load and the span it was tested at
>>> for name in ("8A", "8C", "12A", "12C", "20A", "20C"):
...     c = LOAD_CLASSES[name]
...     print(f"{name:<4}{c.load_kg_per_m:>4.0f} kg/m at {c.span_m:.1f} m")
8A    74 kg/m at 2.4 m
8C   149 kg/m at 2.4 m
12A   74 kg/m at 3.7 m
12C  149 kg/m at 3.7 m
20A   74 kg/m at 6.1 m
20C  149 kg/m at 6.1 m
```

Now the same 200 cables on each tray's usual span:

```pycon
>>> from ictdesign.pathways.tray import LoadInput, basket_rating
>>> # A usual rating for each kind of tray, at 18 in wide
>>> usual = {
...     "ladder": LoadInput(span_m=3.6, load_class="12A"),
...     "basket": basket_rating(in_to_mm(18)),
...     "solid": LoadInput(span_m=3.6, load_class="12A"),
... }
>>> for kind, load in usual.items():
...     r = calculate("nec", kind, in_to_mm(18), in_to_mm(4), cables, load=load)
...     weight, rating = r.cable_weight_kg_per_m, r.load_rating_kg_per_m
...     print(f"{kind:<7}{weight:.1f} of {rating:.0f} kg/m at {r.span_m:g} m")
ladder 11.9 of 74 kg/m at 3.6 m
basket 11.9 of 83 kg/m at 1.524 m
solid  11.9 of 74 kg/m at 3.6 m
```

All three hold them with ease. Data cables rarely test a ladder. They test a basket on supports set too far
apart, and copper power cables test everything.

## Deflection

Tray sags. A common guideline is no more than 1/200 of the span. A run over several supports sags about half as
much as a single span, so keep splices away from the middle of a span and avoid a single span at the end.

---

Sources: NFPA 70 Article 392 as described in Eaton, *B-Line series Cable Tray Systems* (CA302006EN), pp. C-12 to C-18;
[`pathways.tray`](../../../../reference/pathways/tray.md). The 25 % target is common design practice.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.

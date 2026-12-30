---
index: 160
group: "Pathways"
summary: "conduit drops checked for fill, the smallest size a mix of cables needs, the fill across trade sizes, and the J-hooks a run takes."
---

# Size pathways for horizontal cables

This recipe sizes the conduit drops and the J-hook runs that carry horizontal cables from the
ceiling to the outlets: one drop for a wireless access point, a mixed drop that doesn't fit,
the smallest size that does, the fill across every trade size, and the hooks a run needs. It
uses [`pathways.conduit`](../reference/pathways/conduit.md) for the fill and
[`pathways.components`](../reference/pathways/components.md) for the J-hooks.

The [horizontal pathways](../resources/reference-sheets.md#horizontal-pathways-how-many-cables-fit-in-a-conduit)
reference sheet tabulates the same counts for each cable and trade size.

!!! warning "Code values need validation"

    The fill limits are those of NEC Chapter 9, Table 1, and the conduit areas those of its
    Table 4. Confirm them in the edition your authority having jurisdiction (AHJ) has
    adopted, and use the cable maker's diameter for a final design.

## One drop for an access point

A ceiling outlet for a wireless access point takes two Cat 6A cables. A
[`CableLine`](../reference/cabling/cables.md) is a count of one kind of cable at its typical
diameter, and `calculate` checks them in a conduit type and metric designator (21 is
3/4 in):

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.conduit import calculate
>>> # Two cables in a 3/4 in conduit
>>> ap = calculate("emt", 21, [CableLine.of("cat6a", 2)])
>>> ap.trade_size, round(ap.fill_pct, 1), ap.limit_pct, ap.passes
('3/4', 26.5, 31.0, True)

```

Two cables may fill only 31% of a conduit, less than the 40% that three or more may, since two
round cables can jam side by side in a bend.

## A mixed drop, and the size it needs

The next drop feeds a four-port wall outlet: two Cat 6A for data and two Cat 6 for a phone
and a printer. In the same 3/4 in EMT it is over the limit, and `min_size` names the smallest
size of the same conduit that passes:

```pycon
>>> # Add two more of another size, and it is too full
>>> lines = [CableLine.of("cat6a", 2), CableLine.of("cat6", 2)]
>>> mixed = calculate("emt", 21, lines)
>>> round(mixed.fill_pct, 1), mixed.limit_pct, mixed.passes, mixed.min_size
(42.1, 40.0, False, 27)
>>> # The next size that holds them
>>> calculate("emt", mixed.min_size, lines).trade_size
'1'

```

## The fill in every trade size

A [bar chart](charts.md) shows where the mix fits. Each bar is the fill in one trade size,
drawn in the status color where it is over the limit:

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> # How full each size would be
>>> sizes = (16, 21, 27, 35, 41)
>>> results = [calculate("emt", s, lines) for s in sizes]
>>> fills = tuple(round(r.fill_pct, 1) for r in results)
>>> fills
(73.8, 42.1, 26.0, 15.0, 11.0)
>>> # The same as a chart
>>> chart = BarChart(
...     tuple(f"{r.trade_size} in" for r in results),
...     (
...         Series(
...             "Fill",
...             fills,
...             colors=tuple(None if r.passes else "#c0392b" for r in results),
...             labels=tuple(f"{f:g}%" for f in fills),
...         ),
...     ),
...     value_axis=Axis("Fill of the conduit (%)", lo=0, hi=80),
...     category_title="EMT trade size (limit 40% for three cables or more)",
...     title="Two Cat 6A and two Cat 6 in EMT",
...     value_labels=True,
...     bar_mm=10,
... )

```

<!-- output: chart as horizontal-pathways-fill.svg -->
![Fill of two Cat 6A and two Cat 6 cables in EMT: 73.8% in 1/2 in and 42.1% in 3/4 in, both over the 40% limit and drawn in red, then 26% in 1 in, 15% in 1-1/4 in and 11% in 1-1/2 in](images/horizontal-pathways-fill.svg)

A 1 in drop leaves room for a cable added later; 3/4 in would be full on the day it is
installed.

## J-hooks along a run

Above the ceiling, the cables run in J-hooks from the telecommunications room to the drops.
The library's generic 2 in J-hook is spaced 4 ft apart, inside the 1.5 m most that
ANSI/TIA-569 allows between supports of an open pathway (needs validation). A 24 m run needs
a hook at each end and one every spacing between:

```pycon
>>> import math
>>> from ictdesign.pathways.components import products
>>> # How many hooks for a 24 m run?
>>> hook = products()["generic:jhook-2"]
>>> hook.spacing_m, math.ceil(24 / hook.spacing_m) + 1
(1.2192, 21)

```

To place hooks along a drawn pathway instead, give a `Pathway` of carrier `"jhook"` to a
floor's layout: `pathways.components.components(layout)` lists each hook with its position.

## Learn more

- [`pathways.conduit`](../reference/pathways/conduit.md), with the pulling tension of a run
  through `pathways.pull`
- [Horizontal pathways](../resources/reference-sheets.md#horizontal-pathways-how-many-cables-fit-in-a-conduit)
  and [Horizontal cabling at a glance](../resources/reference-sheets.md#horizontal-cabling-at-a-glance-outlets-cps-and-mutoas):
  the reference sheets
- [Lay out a data hall](floor-plan.md): pathways and cable routes on a floor

[Check J-hooks for count and load](check-j-hooks.md) says how many cables each size holds and whether the
hook and its fastener can take the weight.

---
index: 175
group: "Networks and PON"
summary: "the split ratio from homes, take rate and distance, an ODN of cabinet and terminal splitters, the budget both ways with the attenuator check, return loss, reach, the split plan and per-ONT charts, and a feeder shared with G-PON and video."
---

# Plan and check an XGS-PON serving area

This recipe plans the PON for a subdivision of 120 homes about 6 km from the central office.
It chooses the split ratio from the homes, the take rate and the distance, builds one OLT
port's optical distribution network (ODN) as a cabinet splitter and terminal splitters, and
checks it in both directions: the power budget of every ONT, the return loss, the reach, and
the wavelengths when the feeder fiber is shared with G-PON and an RF video overlay. Then it
draws the split plan and charts every ONT against the class. Each step uses one module of
[`network.pon`](../reference/network/pon.md).

!!! warning "Planning values"

    Class limits come from the ITU-T Recommendations cited in `data/pon.toml`, and splitter
    losses from ITU-T G.671. The fiber backscatter in the return loss and the coexistence
    element losses are typical planning values that need validation against the parts used.

The [PON at a glance](../resources/reference-sheets.md#pon-at-a-glance-wavelengths-loss-classes-and-a-split-worked) reference sheet puts the
wavelengths and class windows used below on one page.

## Choose the split

[`network.pon.planner`](../reference/network/pon/planner.md) turns a serving area into a
split ratio. Every home passed gets a splitter output, plus 10 % spare; the subscribers are
the take rate of the homes plus growth. XGS-PON class N1 allows 14 to 29 dB, and the
planner tries each ratio at the farthest home's distance. It takes the largest that works and keeps
3 dB to spare for repairs and aging:

```pycon
>>> from ictdesign.network.pon import plan_area
>>> # How many homes, how far, and how many will buy
>>> plan = plan_area(
...     "Maple Ridge", 120, distance_m=6000, take_rate_pct=60, growth_pct=10, pon_class="xgs-pon-n1"
... )
>>> # Homes to serve, outputs to build, and the split it chose
>>> plan.subscribers, plan.outputs_needed, plan.chosen.split
(80, 132, 32)
>>> # The splitters and ports that takes
>>> c = plan.chosen
>>> c.splitters, c.olt_ports, round(c.fill_pct, 1)
(5, (3, 5), 50.0)
>>> # Why a larger split wasn't chosen
>>> largest = plan.options[-1]
>>> largest.split, largest.fits, largest.keeps_margin, round(largest.margin_db, 2)
(64, True, False, 2.88)

```

A 1:64 split works at 6 km but leaves a little under 3 dB, so the area takes five 1:32
splits: five OLT ports at most, three if the subscribers are packed onto the first splits.

## Build one port's ODN

[`network.pon.odn`](../reference/network/pon/odn.md) builds the plan as it is installed.
Here each 1:32 is a 1:4 in a street cabinet 5.5 km out and four 1:8 terminals 400 m beyond,
each 100 m of drop from its homes:

```pycon
>>> from ictdesign.network.pon import cascaded
>>> # Split in two steps: by 4 in a cabinet, then by 8 near the homes
>>> odn = cascaded([4, 8], 5500, distribution_m=[400], drop_m=100)
>>> odn.graph.nodes["s1-1"]["kind"], odn.graph.nodes["s2-1"]["kind"], odn.spare_legs()
('cabinet', 'terminal', {})

```

## Check the budget both ways

[`network.pon.budget`](../reference/network/pon/budget.md) gives each ONT's most and least
loss, downstream at 1577 nm and upstream at 1270 nm, and the power each receiver sees:

```pycon
>>> from ictdesign.network.pon import ont_budgets
>>> # The loss and the light at one home
>>> b = ont_budgets(odn.graph, pon_class="xgs-pon-n1")["ont-1"]
>>> round(b.max_loss_db, 2), round(b.downstream.rx_min_dbm, 2)
(24.42, -21.4)
>>> # How much is to spare, down and up
>>> round(b.downstream.sensitivity_margin_db, 2), round(b.upstream.sensitivity_margin_db, 2)
(5.6, 4.58)
>>> # The least it can lose is too little
>>> round(b.min_loss_db, 2), b.passes
(13.6, False)

```

The worst case closes in both directions, with 4.6 dB to spare upstream. The least loss is the
problem: with no fiber loss counted, the two splitters' G.671 minimum alone is under the
class's 14 dB floor. [`network.pon.check`](../reference/network/pon/checks.md) runs every
analysis at once and says what to change, as the library's
[`Problem`](../reference/problems.md) type:

```pycon
>>> from collections import Counter
>>> from ictdesign.network.pon import check
>>> # Every home gets too much light
>>> found = check(odn, pon_class="xgs-pon-n1")
>>> Counter(p.kind for p in found)
Counter({'overload': 64, 'attenuator': 32})
>>> # What the check says about one
>>> print(found[0].message)
ont-1: the path can lose as little as 13.6 dB, under the class minimum of 14 dB: add an attenuator.

```

Counting the cable's lowest attenuation, 0.25 dB/km, the 6 km of fiber brings every path
over the floor, and the port passes:

```pycon
>>> # Counted with better fiber, so with less loss, it fits
>>> check(odn, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25)
[]

```

Where the cable's figure is not known, plan the attenuator: a short feeder is where it bites.

## Return loss and reach

The check above includes them; each can be read on its own.
[`network.pon.orl`](../reference/network/pon/orl.md) gives the return loss the OLT and each
ONU see, against the class's 32 dB floor, and
[`network.pon.reach`](../reference/network/pon/reach.md) names the limit that binds each ONT
first:

```pycon
>>> from ictdesign.network.pon import odn_return_loss, port_reach
>>> # The light sent back, against what is allowed
>>> orl = odn_return_loss(odn.graph, pon_class="xgs-pon-n1")
>>> round(orl.from_olt_db, 1), round(min(orl.from_onu_db.values()), 1), orl.min_orl_db
(34.6, 47.6, 32.0)
>>> # How far a home could be, and what stops it
>>> reach = port_reach(odn.graph, pon_class="xgs-pon-n1")
>>> ont = reach.onts["ont-1"]
>>> ont.fiber_km, ont.limit, round(ont.spare_km, 2), reach.category.slug
(6.0, 'power budget', 9.74, 'dd20')

```

The power budget, not the 20 km fiber distance, sets how much farther a home could be:
9.7 km. To plan with the 3 dB still in hand, give `margin_db=3`. Every home is the same distance out here, so the port fits DD20.

## Draw the split plan

[`network.pon.draw`](../reference/network/pon/draw.md) draws the port left to right, with each
splitter's ratio, leg length and the most loss at its outputs, each ONT's length and most
loss, and the worst ONT in red. The losses are downstream, at 1577 nm; give
`direction="upstream"` for 1270 nm, where the fiber loses more (the 24.4 dB above):

```pycon
>>> from ictdesign.network.pon import split_plan
>>> # The network with its losses
>>> d = split_plan(odn, pon_class="xgs-pon-n1")
>>> d.title
'Split plan, XGS-PON class N1: worst ONT ont-1, 23.4 dB'

```

<!-- output: d as pon-split-plan.svg -->
![The split plan of one XGS-PON port: the OLT, a 1:4 cabinet splitter 5500 m out at 10.8 dB, four 1:8 terminal splitters 400 m beyond at 22.7 dB, and 32 ONTs on 100 m drops at 23.4 dB, the first in red as the worst](images/pon-split-plan.svg)

## Chart every ONT

`budget_drawing` charts every ONT, in order of most loss, against the class window: the loss
against 14 to 29 dB, then the power at the ONU downstream and at the OLT upstream against
each receiver's sensitivity with the path penalty and its overload. With the cable's lowest
attenuation counted, every line sits inside its window:

```pycon
>>> from ictdesign.network.pon import budget_drawing
>>> chart = budget_drawing(odn, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25)
>>> chart.title
'Power budget per ONT, XGS-PON class N1'

```

<!-- output: chart as pon-budget-charts.svg -->
![Three charts over 32 ONTs: the most loss near 24 dB and the least near 15 dB, between the class minimum of 14 dB and maximum of 29 dB; downstream receive power between the ONU's sensitivity and overload; upstream receive power between the OLT's sensitivity and overload](images/pon-budget-charts.svg)

## Share a fiber with G-PON and video

The feeder may also carry the existing G-PON and an RF video overlay.
[`network.pon.wavelengths`](../reference/network/pon/wavelengths.md) collects each service's
bands and finds a coexistence element with a port for each. G-PON's regular upstream band
overlaps XGS-PON's, which the check reports when told the services:

```pycon
>>> # Can G-PON and XGS-PON share the fiber? Not like this
>>> [
...     p.kind
...     for p in check(
...         odn, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25, services=["gpon", "xgs-pon"]
...     )
... ]
['wavelengths', 'wavelengths']

```

So G-PON must use its reduced upstream band. Then the three services share the fiber through
a WDM1r element, whose port losses go into each service's budget:

```pycon
>>> from ictdesign.network.pon import wavelength_plan
>>> # With narrower G-PON and a filter they can
>>> plan = wavelength_plan(["gpon", "xgs-pon", "video"], gpon_upstream="reduced")
>>> plan.passes, [e.slug for e in plan.elements]
(True, ['wdm1r-video-otdr'])
>>> # What that filter costs each service
>>> plan.loss_db("wdm1r-video-otdr")
{'gpon': 1.0, 'xgs-pon': 1.5, 'video': 1.7}
>>> print(plan.notes[0])
G-PON ONUs need a wavelength blocking filter against the other services (G.984.5 clause 8).

```

The 1.5 dB the element takes from XGS-PON comes out of the 4.6 dB of upstream margin found
above, which leaves about the 3 dB to keep: count the element's data sheet loss in the budget, or
move the cabinet closer.

## Learn more

- [Designing a PON for a neighborhood](../resources/design-guides/pon-neighborhood/index.md): the
  design guide, from what a PON is to what to order.
- [Draw an FDH and schedule a PON](pon-schedules.md) and [Test an installed PON](pon-testing.md):
  the same port built and accepted.
- [`network.pon`](../reference/network/pon.md): every module used here.
- [PON at a glance](../resources/reference-sheets.md#pon-at-a-glance-wavelengths-loss-classes-and-a-split-worked): the wavelengths and class
  windows on one page.
- [Network design](network.md): the other network recipes.

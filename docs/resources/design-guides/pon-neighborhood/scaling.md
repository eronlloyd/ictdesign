# From one neighborhood to a town

A larger town is more serving areas, not larger ones. This page doubles the design, finds how far it
can reach, and lists what to settle before the first trench.

## Twice the homes

```pycon
>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.spaces.towns import town
>>> # Double the homes, and see what grows
>>> for homes in (500, 1000):
...     net = design(town(homes, seed=0), pon_class="xgs-pon-n1")
...     loss_db = max(b.downstream.max_loss_db for b in net.budgets().values())
...     print(
...         f"{homes:5} homes: {len(net.fdhs)} hubs, {len(net.splitters)} splitters, "
...         f"{net.olts} OLTs, {loss_db:.1f} dB at worst"
...     )
  500 homes: 4 hubs, 20 splitters, 2 OLTs, 22.7 dB at worst
 1000 homes: 8 hubs, 41 splitters, 4 OLTs, 23.0 dB at worst
```

The hubs, splitters and OLTs double, and the worst loss barely moves. The [how-to guide for a
thousand homes](../../../howto/pon-neighborhood.md) shows that town in full.

## How far it reaches

Distance matters once the homes are far from the central office. The same serving area, moved
outward:

```pycon
>>> from ictdesign.network.pon import plan_area
>>> print("km  " + "".join(f"{f'1:{split}':>8}" for split in (8, 16, 32, 64)))
km       1:8    1:16    1:32    1:64
>>> # The margin left at each distance and split
>>> for km in (2, 5, 10, 15, 20):
...     area = plan_area("One hub", 125, distance_m=km * 1000, take_rate_pct=60, pon_class="xgs-pon-n1")
...     print(f"{km:2}  " + "".join(f"{o.margin_db:8.1f}" for o in area.options))
 2      15.1    11.6     8.2     4.8
 5      13.7    10.2     6.8     3.4
10      11.3     7.8     4.4     1.0
15       8.9     5.4     2.1    -1.3
20       6.6     3.1    -0.3    -3.7
```

Each number is the margin in decibels, and a negative one doesn't work. Keep about 3 dB
of it for repairs and aging. This table is a first estimate. The finished design counts more splices and its attenuator, so it reaches less:

```pycon
>>> from ictdesign.network.pon import port_reach
>>> # How much farther could the longest port reach?
>>> net = design(town(500, seed=0), pon_class="xgs-pon-n1")
>>> longest = net.splitters[-1]
>>> reach = port_reach(net.odns[longest.name].graph, longest.olt_port, pon_class="xgs-pon-n1")
>>> far = reach.onts["ONT-P-0418"]
>>> far.fiber_km, far.limit, round(far.spare_km, 1)
(1.8376, 'power budget', 12.8)
```

The farthest home could be 12.8 km farther, so about 14 km from the central office, with nothing kept for repairs. Past that, first
leave out the attenuator, since a long path no longer needs one. Then there are three more answers:
split less, buy optics of a higher class, or put a small OLT nearer to the homes.

## A second generation on the same glass

An operator with G-PON customers doesn't have to move them all in one night. The two use different
colors, so both can run on one feeder, joined by a filter in the central office called a
**coexistence element**:

```pycon
>>> from ictdesign.network.pon import wavelength_plan
>>> # GPON and XGS-PON together on the same fiber
>>> both = wavelength_plan(["gpon", "xgs-pon"], gpon_upstream="reduced")
>>> both.passes, both.loss_db("wdm1r")
(True, {'gpon': 0.8, 'xgs-pon': 1.0})
>>> print(both.notes[0])
G-PON ONUs need a wavelength blocking filter against the other services (G.984.5 clause 8).
```

Its loss comes out of the margin on [the loss budget](loss-budget.md), so count it on the first day
if you expect to use one.

## What repeats and what doesn't

| Repeats with every serving area | Decided once for the whole town |
| --- | --- |
| Hub, splitters, terminals, drops | Split ratio and class of the optics |
| Five feeder fibers and five OLT ports | Size of the central office, its power and its ODF |
| Test sheets and address sheets | The address plan and its VLANs |
| Closures and hand holes | Poles or ducts, and the agreements for them |

## Decide on day one

1. **The split ratio.** It fixes the hubs and the cables. Changing it later means rebuilding.
2. **The spare share.** It costs a little glass now, or a trench later.
3. **Fibers in the feeder.** A cable of 72 where 12 would do is cheap, and there is no second chance.
4. **An empty duct** wherever the ground is open.
5. **The connector on the drop.** The terminals, the drops and the stock on the vans all depend on it.
6. **Where the central office for the next 10,000 homes will be.** The first feeder should leave in
   its direction.
7. **How it is recorded.** Choose the system for maps and test results before there is anything to
   put in it.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.

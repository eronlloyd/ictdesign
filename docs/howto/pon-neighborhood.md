# Design an FTTH network for a neighborhood

This recipe takes a neighborhood of a thousand parcels and serves every one from a central office
over XGS-PON: F1 feeders from the central office break out into F2 feeders at splice cases, the
F2s drop into fiber distribution hubs (FDHs) where 1:32 splitters sit, distribution cables carry
the splitter outputs out to 8-port fiber access terminals (FATs), and a drop runs from each FAT
to a parcel. Every cable is routed by the [routing engine](../reference/routing.md) along
the street centerlines, the guide outside plant follows before its duct routes and pole lines
are drawn. The result is a route plan, a PON tree with the loss to every ONT, and an IP plan
for the ONTs.

The neighborhood is fictional and every number in it is a planning value: use the owner's
standards, the products' data sheets and the real streets.

## The neighborhood

[`neighborhood`](../reference/spaces/streets.md) makes a fictional one: a grid of blocks with
streets of random spacing, each block split into two rows of lots of random frontage and depth,
some left vacant, and a central office west of the grid at the end of one street. The same seed
always gives the same neighborhood:

```pycon
>>> from ictdesign.spaces.streets import neighborhood
>>> site = neighborhood(1000, seed=0)
>>> len(site.parcels), len(site.streets), site.buildings[0].name
(1000, 17, 'CO')
>>> p = site.parcels[0]
>>> p.id, p.address, round(p.area_m2)
('P-0001', '100 Ash St', 640)
```

The streets and parcels live on the [`Site`](../reference/spaces/site.md) with everything else
outside the buildings, on the site grid: mm, x east and y south. A
[`Street`](../reference/spaces/streets.md) is a named centerline; a
[`Parcel`](../reference/spaces/streets.md) is a lot with the street it fronts and its house
number.

## Streets as a routing graph

[`routing.streets.build`](../reference/routing/streets.md) makes a routing graph of the
centerlines: a junction where streets meet, a tap where each stop meets its street, and for a
stop off the street, such as a parcel's centroid, a lateral square to the street. Every node is
one where a cable may turn any way, as at a hand hole, so the engine's own search routes on it:

```pycon
>>> from ictdesign.routing.streets import Stop, build
>>> (x0, y0), _, (x1, y1), _ = site.buildings[0].footprint
>>> stops = [Stop("CO", ((x0 + x1) / 2, (y0 + y1) / 2))] + [
...     Stop(p.id, p.centroid, p.street) for p in site.parcels[:3]
... ]
>>> g = build(site, stops)
>>> r = g.route("CO", "P-0003")
>>> round(r.length_mm / 1000, 1), list(dict.fromkeys(e.key for e in r.edges))
(972.7, ['lateral:CO', 'street:Fir St', 'street:1st Ave', 'street:Ash St', 'lateral:P-0003'])
```

## The design

[`network.pon.ftth.design`](../reference/network/pon/ftth.md) lays out the whole network. It
shares each block face's parcels among FATs, splits the FATs into hub areas that fit a 288-port
hub, stands each hub at the street node nearest its FATs along the streets, groups the hubs
under splice cases, routes the F1 and F2 feeders and grows each hub's distribution cables along
the tree of shortest street routes to its FATs, with a branch closure wherever a lighter branch
leaves. Every stage keeps 15 % of its capacity spare: a FAT serves at most 6 of its 8 ports, a
splitter feeds at most 27 of its 32 outputs, an OLT lights 13 of its 16 ports, and a cable's
working fibers leave at least 15 % of its count dark:

```pycon
>>> from ictdesign.network.pon.ftth import design
>>> d = design(site, pon_class="xgs-pon-n1", spare_pct=15)
>>> len(d.onts), len(d.fats), len(d.fdhs), len(d.splice_cases), len(d.splitters), d.olts
(1000, 189, 7, 3, 42, 4)
```

The cable schedule lists each feeder and distribution cable, its fiber count and the fibers it
works. An F2 works one fiber per splitter in its hub, an F1 the F2 fibers it feeds, and a
distribution cable every port of the FATs on it:

```pycon
>>> from ictdesign.network.pon.ftth import CABLE_HEADER, cable_schedule
>>> print(CABLE_HEADER)
('Cable', 'Level', 'From', 'To', 'Fibers', 'Working', 'Length (m)')
>>> for row in cable_schedule(d)[:6]:
...     print(row)
('F1-1', 'F1', 'CO', 'SC-1', 24, 12, '717')
('F2-2', 'F2', 'SC-1', 'FDH-2', 12, 6, '313')
('F2-1', 'F2', 'SC-1', 'FDH-1', 12, 6, '26')
('F1-2', 'F1', 'CO', 'SC-2', 24, 12, '762')
('F2-3', 'F2', 'SC-2', 'FDH-3', 12, 6, '313')
('F2-4', 'F2', 'SC-2', 'FDH-4', 12, 6, '736')
```

## The route plan

[`route_plan`](../reference/network/pon/ftth_views.md) draws it at 1:5000: the F1 feeders in
black, the F2s in brown, each hub's distribution cables and drops in its own color, the splice
cases, hubs and FATs:

```pycon
>>> from ictdesign.network.pon.ftth_views import route_plan
>>> plan = route_plan(d)
```

<!-- output: plan as pon-neighborhood-plan.svg -->
![The neighborhood at 1:5000: eleven east-west streets and six avenues, the central office to the west, three black F1 feeders along the collector, brown F2 feeders to seven hubs, and each hub's area of distribution cables, FATs and drops in its own color](images/pon-neighborhood-plan.svg)

Give it a hub to draw that hub's area alone, at a larger scale, with each FAT numbered and the
drops it serves in brackets:

```pycon
>>> zoom = route_plan(d, hub="FDH-4", scale=2000)
```

<!-- output: zoom as pon-neighborhood-fdh-4.svg -->
![FDH-4's area at 1:2000: the hub, the F2 from its splice case, distribution cables along the streets with a FAT every few lots, and a drop from each FAT to each parcel](images/pon-neighborhood-fdh-4.svg)

## The PON tree and the loss to every ONT

Each splitter's tree is an [`Odn`](../reference/network/pon/odn.md) from its OLT port. The
feeder leg counts a splice at the central office, at the splice case and at the hub, and the ODF
connector; each ONT's leg counts a splice at the hub's output, at each branch closure and at the
FAT, and the FAT port's connector. `budgets` works out every ONT's budget in both directions
with [`ont_budgets`](../reference/network/pon/budget.md):

```pycon
>>> b = d.budgets()
>>> worst = max(b.values(), key=lambda x: x.downstream.max_loss_db)
>>> worst.ont, round(worst.length_m), round(worst.downstream.max_loss_db, 2)
('ONT-P-0043', 2724, 24.92)
>>> round(worst.downstream.sensitivity_margin_db, 2), round(worst.upstream.sensitivity_margin_db, 2)
(4.08, 3.62)
```

[`pon_tree`](../reference/network/pon/ftth_views.md) draws one row for each PON, as its light
travels: the OLT port, the F1 to its splice case, the F2 to its hub, the splitter and its 32
outputs, each colored by its ONT's downstream margin and the spares gray:

```pycon
>>> from ictdesign.network.pon.ftth_views import loss_chart, pon_tree
>>> tree = pon_tree(d, b)
```

<!-- output: tree as pon-neighborhood-tree.svg -->
![The PON tree: four OLTs down the left, their 42 ports running through three splice cases and seven hubs to 42 splitters, each with 22 to 26 green outputs and the rest gray, and the worst loss of each between 24.3 and 24.9 dB](images/pon-neighborhood-tree.svg)

```pycon
>>> chart = loss_chart(d, b)
```

<!-- output: chart as pon-neighborhood-loss.svg -->
![How many ONTs lose how much at most: downstream between 24.2 and 24.9 dB, upstream between 24.4 and 25.4 dB, all well inside the class's 14 to 29 dB](images/pon-neighborhood-loss.svg)

Every path closes with more than 3 dB to spare. The other end of the range is the catch: the
least a path can lose counts the 1:32 splitter's ITU-T G.671 minimum and no fiber, splice or
connector, and that is under XGS-PON N1's floor of 14 dB, so `check` asks for an attenuator on
every port:

```pycon
>>> round(worst.min_loss_db, 1)
13.3
>>> from collections import Counter
>>> Counter(p.kind for p in d.check())
Counter({'attenuator': 1000})
```

## The IP plan

Each OLT gets a management subnet with an address for every splitter output it feeds, spares
included, from [`network.ipam`](../reference/network/ipam/plan.md). An ONT's address follows
from its OLT port and splitter output, so it never moves when a spare output is lit:

```pycon
>>> for s in d.ip.subnets:
...     print(s.name, s.network, s.vlan, s.gateway)
OLT-1 ONTs 10.64.0.0/23 100 10.64.0.1
OLT-2 ONTs 10.64.2.0/23 101 10.64.2.1
OLT-3 ONTs 10.64.4.0/23 102 10.64.4.1
OLT-4 ONTs 10.64.6.0/25 103 10.64.6.1
>>> from ictdesign.network.pon.ftth import ont_schedule
>>> ont_schedule(d, b)[0]
('ONT-P-0001', '100 Ash St', 'FAT-2.10/1', 'FDH-2/S6/19', 'OLT-1/12', '1539', '24.46', '4.54', '10.64.1.116')
```

```pycon
>>> from ictdesign.network.ipam.drawing import address_plan
>>> ip = address_plan(d.ip, title="ONT management addresses, one subnet per OLT")
```

<!-- output: ip as pon-neighborhood-ip.svg -->
![The address plan of 10.64.0.0/16: a /23 for each of the first three OLTs, a /25 for the fourth, each on its own VLAN, and the rest of the block free](images/pon-neighborhood-ip.svg)

## What comes next

The routes follow street centerlines only. Later iterations put the plant in pathways: pole lines
with spans ([`pathways.aerial`](../reference/pathways/aerial.md)) and duct routes between hand
holes ([`pathways.underground`](../reference/pathways/underground.md)), so the same design runs
on the [site's routing graph](../reference/routing/site.md) with duct assignment and pole
loading, as in [Plan a campus's outside plant](outside-plant.md).

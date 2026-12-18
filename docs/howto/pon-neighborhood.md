# Design an FTTH network for a neighborhood

This recipe takes a neighborhood of a thousand parcels and serves every one from a central office
over XGS-PON: F1 feeders from the central office break out into F2 feeders at splice cases, the
F2s drop into fiber distribution hubs (FDHs) where 1:32 splitters sit, distribution cables carry
the splitter outputs out to 8-port fiber access terminals (FATs), and a drop runs from each FAT
to a parcel. Every cable is routed by the [routing engine](../reference/routing.md) along
the street centerlines, the guide outside plant follows before its duct routes and pole lines
are drawn. The result is a route plan with each cabling level on a layer of its own, a PON tree
with the loss to every ONT, a bill of materials, a dual-stack IP plan of every host with each
ONT's assignments, and a linked PDF report of it all.

The neighborhood is fictional and every number in it is a planning value: use the owner's
standards, the products' data sheets and the real streets.

## The neighborhood

[`neighborhood`](../reference/spaces/streets.md) makes a fictional one: a pseudo-grid of
gently curving streets, each block split into two rows of lots of random frontage and depth,
some blocks or block faces zoned commercial or industrial with larger lots, some lots left
vacant, and a central office on a lot of its own along the collector street. The same seed
always gives the same neighborhood:

```pycon
>>> from collections import Counter
>>> from ictdesign.spaces.streets import neighborhood
>>> site = neighborhood(1000, seed=0)
>>> len(site.parcels), len(site.streets), site.buildings[0].name
(1001, 17, 'CO')
>>> Counter(p.use for p in site.parcels)
Counter({'residential': 939, 'commercial': 53, 'industrial': 8, 'central office': 1})
>>> p = site.parcels[0]
>>> p.id, p.address, p.use, round(p.area_m2)
('P-0001', '100 Ash St', 'residential', 856)
>>> co = site.parcels[-1]
>>> co.id, co.address, co.use
('P-CO', '211 Fir St', 'central office')
```

The thousand parcels to serve come with one more, the central office's own, which the design
leaves out.

The streets and parcels live on the [`Site`](../reference/spaces/site.md) with everything else
outside the buildings, on the site grid: mm, x east and y south. A
[`Street`](../reference/spaces/streets.md) is a named centerline; a
[`Parcel`](../reference/spaces/streets.md) is a lot with the street it fronts, its house
number and its use.

## Streets as a routing graph

[`routing.streets.build`](../reference/routing/streets.md) makes a routing graph of the
centerlines: a junction where streets meet, a tap where each stop meets its street, and for a
stop off the street, such as a parcel's centroid, a lateral square to the street. Every node is
one where a cable may turn any way, as at a hand hole, so the engine's own search routes on it:

```pycon
>>> from ictdesign.routing.streets import Stop, build
>>> xs, ys = zip(*site.buildings[0].footprint)
>>> stops = [Stop("CO", (sum(xs) / 4, sum(ys) / 4), co.street)] + [
...     Stop(p.id, p.centroid, p.street) for p in site.parcels[:3]
... ]
>>> g = build(site, stops)
>>> r = g.route("CO", "P-0003")
>>> round(r.length_mm / 1000, 1), list(dict.fromkeys(e.key for e in r.edges))
(1008.3, ['lateral:CO', 'street:Fir St', 'street:2nd Ave', 'street:Ash St', 'lateral:P-0003'])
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
(1000, 188, 7, 3, 42, 4)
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
('F1-1', 'F1', 'CO', 'SC-1', 24, 12, '29')
('F2-2', 'F2', 'SC-1', 'FDH-2', 12, 6, '264')
('F2-3', 'F2', 'SC-1', 'FDH-3', 12, 6, '599')
('F1-2', 'F1', 'CO', 'SC-2', 24, 12, '279')
('F2-5', 'F2', 'SC-2', 'FDH-5', 12, 6, '301')
('F2-4', 'F2', 'SC-2', 'FDH-4', 12, 6, '426')
```

## The route plan

[`route_plan`](../reference/network/pon/ftth_views.md) draws it at 1:5000: the F1 feeders in
black, the F2s in brown, each hub's distribution cables and drops in its own color, the splice
cases, hubs and FATs, and each lot tinted by its use. Each cabling level is a layer of its own
(F1 feeder, F2 feeder, Distribution, Drops), so a PDF of the plan
([`pdf_file`](../reference/draw/pdf.md)) lets the reader turn each one on and off:

```pycon
>>> from ictdesign.network.pon.ftth_views import route_plan
>>> plan = route_plan(d)
```

<!-- output: plan as pon-neighborhood-plan.svg -->
![The neighborhood at 1:5000: eleven gently curving east-west streets and six avenues, the central office on its lot by the collector, three black F1 feeders, brown F2 feeders to seven hubs, each hub's area of distribution cables, FATs and drops in its own color, and the commercial and industrial lots tinted blue and mauve](images/pon-neighborhood-plan.svg)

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
('ONT-P-0988', 1586, 25.68)
>>> round(worst.downstream.sensitivity_margin_db, 2), round(worst.upstream.sensitivity_margin_db, 2)
(3.32, 3.05)
```

[`pon_tree`](../reference/network/pon/ftth_views.md) draws one row for each PON, as its light
travels: the OLT port and its attenuator, the F1 to its splice case, the F2 to its hub, the
splitter and its 32 outputs, each colored by its ONT's downstream margin and the spares gray.
The OLT ports are given out splice case by splice case, so each splice case's PONs sit together:

```pycon
>>> from ictdesign.network.pon.ftth_views import loss_chart, pon_tree
>>> tree = pon_tree(d, b)
```

<!-- output: tree as pon-neighborhood-tree.svg -->
![The PON tree: four OLTs down the left, their 42 ports each through a 1 dB attenuator, three splice cases and seven hubs to 42 splitters, each with 22 to 26 green outputs and the rest gray, and the worst loss of each between 25.3 and 25.7 dB](images/pon-neighborhood-tree.svg)

```pycon
>>> chart = loss_chart(d, b)
```

<!-- output: chart as pon-neighborhood-loss.svg -->
![How many ONTs lose how much at most, attenuators included: all inside the class's 14 to 29 dB](images/pon-neighborhood-loss.svg)

Every path closes with more than 3 dB to spare. The other end of the range is the catch: the
least a path can lose counts the 1:32 splitter's ITU-T G.671 minimum and no fiber, splice or
connector, 13.3 dB, under XGS-PON N1's floor of 14 dB. So the design gives each OLT port the
smallest fixed attenuator on hand that lifts its least loss over the floor while its farthest
ONT still closes, here 1 dB on every port, and lists it in the splitter schedule. Without them,
`check` asks for one on every port:

```pycon
>>> from ictdesign.network.pon.ftth import SPLITTER_HEADER, splitter_schedule
>>> dict(zip(SPLITTER_HEADER, splitter_schedule(d)[0]))
{'Splitter': 'FDH-2/S1', 'Hub': 'FDH-2', 'OLT port': 'OLT-1/1', 'ONTs': 24, 'Spare outputs': 8, 'Feeder (m)': '293', 'Farthest ONT (m)': '501', 'Attenuator (dB)': '1'}
>>> round(min(x.min_loss_db for x in b.values()), 1), d.check()
(14.3, [])
>>> Counter(p.kind for p in design(site, attenuators=()).check())
Counter({'attenuator': 1000})
```

## The bill of materials

[`bom`](../reference/network/pon/ftth.md) counts the plant: the OLTs and their optics, the
ONTs, hubs, splitters, FATs, splice cases and branch closures, the attenuators, each cable by
level and fiber count with its length, the drops, the fusion splices and the patch cords.
The parts are generic, named by what they must do; `bom_table` sets it as a schedule:

```pycon
>>> from ictdesign.network.pon.ftth import bom, bom_table
>>> for row in bom(d)[:4]:
...     print(row)
('OLT', 'XGS-PON OLT, 16 PON ports', 4, 'each')
('OLT optic', 'XGS-PON OLT transceiver, class N1', 42, 'each')
('ONT', 'XGS-PON ONT, class N1', 1000, 'each')
('FDH', 'Fiber distribution hub, 288 distribution ports, 9 splitter slots', 7, 'each')
>>> from ictdesign.draw.drawing import Drawing
>>> t = bom_table(d)
>>> sheet = Drawing(view=(0, 0, t.width, t.height())).add(*t.draw(0, 0))
```

<!-- output: sheet as pon-neighborhood-bom.svg -->
![The bill of materials: four OLTs, 42 optics, a thousand ONTs, seven hubs, 42 splitters, 188 FATs, three splice cases, the branch closures and 1 dB attenuators, the F1, F2 and distribution cable by fiber count in meters, the drops, the fusion splices and the patch cords](images/pon-neighborhood-bom.svg)

## The IP plan

The address plan from [`network.ipam`](../reference/network/ipam/plan.md) counts every host of
the network, in IPv4 and IPv6 alike: a management subnet at the central office for the OLTs and
the aggregation switch; for each OLT an ONT management subnet and a subscriber subnet (the WAN
side of the gateway behind each ONT), each with an address for every splitter output it feeds,
spares included; a routed uplink for each OLT; and in IPv6 a pool of prefixes to delegate, a /56
for every output:

```pycon
>>> for s in d.ip.subnets[:3] + d.ip.subnets[-5:]:
...     print(s.name, s.network, s.vlan, s.hosts)
OLT-1 ONT management 10.64.0.0/23 100 416
OLT-1 subscribers 10.64.2.0/23 200 416
OLT-2 ONT management 10.64.4.0/23 101 416
CO management 10.64.13.0/28 10 5
OLT-1 uplink 10.64.13.16/31 None 2
OLT-2 uplink 10.64.13.18/31 None 2
OLT-3 uplink 10.64.13.20/31 None 2
OLT-4 uplink 10.64.13.22/31 None 2
>>> for s in d.ip6.subnets[:6]:
...     print(s.name, s.network, s.vlan)
OLT-1 delegated prefixes 2001:db8:6400::/47 None
OLT-2 delegated prefixes 2001:db8:6402::/47 None
OLT-3 delegated prefixes 2001:db8:6404::/47 None
OLT-4 delegated prefixes 2001:db8:6406::/49 None
CO management 2001:db8:6406:8000::/64 10
OLT-1 ONT management 2001:db8:6406:8001::/64 100
```

Each ONT's addresses follow from its OLT port and splitter output, so lighting a spare output
never moves one. [`address_schedule`](../reference/network/pon/ftth.md) lists them, ONT by ONT:

```pycon
>>> from ictdesign.network.pon.ftth import ADDRESS_HEADER, address_schedule
>>> for k, v in zip(ADDRESS_HEADER, address_schedule(d)[0]):
...     print(f"{k}: {v}")
ONT: ONT-P-0001
OLT port/output: OLT-2/10/11
Mgmt VLAN: 101
Mgmt IPv4: 10.64.5.44
Mgmt IPv6: 2001:db8:6406:8003::12c
Subscriber VLAN: 201
WAN IPv4: 10.64.7.44
WAN IPv6: 2001:db8:6406:8004::12c
Delegated prefix: 2001:db8:6403:2a00::/56
```

```pycon
>>> from ictdesign.network.ipam.drawing import address_plan
>>> ip = address_plan(d.ip, title="IPv4: every host of the network")
```

<!-- output: ip as pon-neighborhood-ip.svg -->
![The IPv4 address plan of 10.64.0.0/16: an ONT management and a subscriber subnet for each OLT, each on its own VLAN, the central office's management subnet and the four uplinks, and the rest of the block free](images/pon-neighborhood-ip.svg)

```pycon
>>> ip6 = address_plan(d.ip6, title="IPv6: every host of the network")
```

<!-- output: ip6 as pon-neighborhood-ip6.svg -->
![The IPv6 address plan of 2001:db8:6400::/40: four pools of delegated /56 prefixes, then a /64 for each management and subscriber subnet and a /127 for each uplink](images/pon-neighborhood-ip6.svg)

## The report

[`report_pdf`](../reference/network/pon/ftth_views.md) puts it all in one PDF: the route plan,
the PON tree, the loss chart, both address plans, the bill of materials, each hub's route plan
and a sheet for each splitter. The pages link to one another: on the PON tree, a splitter or any
of its outputs opens that splitter's sheet, which lists each output's ONT, street address, lot
use, FAT port, loss and margin, and address assignments (a spare output shows the addresses held
for it); an OLT opens the IP plan and a hub its route plan. The route plans keep their cabling
levels on layers, and an outline lists the pages:

```pycon
>>> from ictdesign.network.pon.ftth_views import report, report_pdf, splitter_sheet
>>> [p.anchor for p in report(d)][:8]
['route-plan', 'pon-tree', 'losses', 'ip-v4', 'ip-v6', 'bom', 'plan-FDH-1', 'plan-FDH-2']
>>> pdf = report_pdf(d)
>>> page = splitter_sheet(d, "FDH-2/S1", b)
```

<!-- output: page as pon-neighborhood-splitter.svg -->
![The sheet of splitter FDH-2/S1 on OLT-1/1: its 32 outputs, 24 with an ONT, the street address, lot use, FAT port, length, loss and margin of each, and the management, WAN and delegated addresses, the 8 spares holding theirs](images/pon-neighborhood-splitter.svg)

## What comes next

The routes follow street centerlines only. Later iterations put the plant in pathways: pole lines
with spans ([`pathways.aerial`](../reference/pathways/aerial.md)) and duct routes between hand
holes ([`pathways.underground`](../reference/pathways/underground.md)), so the same design runs
on the [site's routing graph](../reference/routing/site.md) with duct assignment and pole
loading, as in [Plan a campus's outside plant](outside-plant.md).

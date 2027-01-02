---
index: 179
group: "Networks and PON"
summary: "a thousand parcels served over XGS-PON: feeders, hubs, splitters, terminals and drops routed along the streets, checked and drawn."
---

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

New to passive optical networks? The design guide [Designing a PON for a
neighborhood](../resources/design-guides/pon-neighborhood/index.md) explains each part and each
decision, on a town half this size.

The neighborhood is fictional and every number in it is a planning value: use the owner's
standards, the products' data sheets and the real streets.

## The neighborhood

[`town`](../reference/spaces/towns.md) makes a fictional one, laid out the way towns in the
mid-Atlantic grew, oldest layer first: a tight core grid turned off north, numbered streets one
way and named ones the other with `Main St` down the middle, two rows of narrow rowhouse lots
back to back in each block with an alley between them and shops on `Main St`; an old pike
running diagonally through the grid with storefronts in the core and larger commercial lots out
of town; a rail line past the south of the core with `Railroad Ave` and its industrial lots
beside it, and a creek down the west side; and post-war suburban pods off the core, each on a
curving collector with loop streets and cul-de-sacs off it and wider lots, pie-shaped round
each cul-de-sac's bulb. Some lots are left vacant, and the central office stands on a lot of
its own on `Main St`. The same seed always gives the same town:

```pycon
>>> from collections import Counter
>>> from ictdesign.spaces.towns import town
>>> # A made-up town of 1,000 lots
>>> site = town(1000, seed=0)
>>> len(site.parcels), len(site.streets), site.buildings[0].name
(1001, 55, 'CO')
>>> # Its streets, by kind
>>> Counter(s.kind for s in site.streets)
Counter({'local': 39, 'collector': 10, 'alley': 3, 'arterial': 1, 'rail': 1, 'creek': 1})
>>> # What its lots are used for
>>> Counter(p.use for p in site.parcels)
Counter({'residential': 913, 'commercial': 79, 'industrial': 8, 'central office': 1})
>>> for p in site.parcels[0], site.parcels[500]:
...     print(p.id, p.address, p.use, round(p.area_m2))
P-0001 101 North St residential 192
P-0501 904 Meadowbrook Rd residential 938
>>> # The central office, where the network starts
>>> co = site.parcels[-1]
>>> co.id, co.address, co.use
('P-CO', '206 Main St', 'central office')
```

The rail line and the creek are on the site for the plan to show and for routes to cross, never
to follow: only the kinds in [`ROUTED`](../reference/spaces/streets.md) (arterial, collector,
local and alley) carry cable. [`check`](../reference/spaces/towns.md) warns of a base map that
lacks a layer of the pattern, as a bent grid lacks alleys, an arterial, a barrier, cul-de-sacs
and loops:

```pycon
>>> from ictdesign.spaces.towns import check
>>> # An empty list: the map is sound
>>> check(site)
[]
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
>>> # A route along the streets, from the office to one house
>>> xs, ys = zip(*site.buildings[0].footprint)
>>> stops = [Stop("CO", (sum(xs) / 4, sum(ys) / 4), co.street)] + [
...     Stop(p.id, p.centroid, p.street) for p in site.parcels[:3]
... ]
>>> # Which streets it takes, and how far it is
>>> g = build(site, stops)
>>> r = g.route("CO", "P-0003")
>>> round(r.length_mm / 1000, 1), list(dict.fromkeys(e.key for e in r.edges))
(252.1, ['lateral:CO', 'street:Main St', 'street:2nd St', 'street:North St', 'lateral:P-0003'])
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
>>> # Design the whole network, with some spare
>>> d = design(site, pon_class="xgs-pon-n1", spare_pct=15)
>>> len(d.onts), len(d.fats), len(d.fdhs), len(d.splice_cases), len(d.splitters), d.olts
(1000, 214, 8, 3, 41, 4)
```

The cable schedule lists each feeder and distribution cable, its fiber count and the fibers it
works. An F2 works one fiber per splitter in its hub, an F1 the F2 fibers it feeds, and a
distribution cable every port of the FATs on it:

```pycon
>>> from ictdesign.network.pon.ftth import CABLE_HEADER, cable_schedule
>>> print(CABLE_HEADER)
('Cable', 'Level', 'From', 'To', 'Fibers', 'Working', 'Length (m)')
>>> # The first few cables
>>> for row in cable_schedule(d)[:6]:
...     print(row)
('F1-1', 'F1', 'CO', 'SC-1', 24, 16, '125')
('F2-6', 'F2', 'SC-1', 'FDH-6', 12, 5, '454')
('F2-1', 'F2', 'SC-1', 'FDH-1', 12, 6, '74')
('F2-3', 'F2', 'SC-1', 'FDH-3', 12, 5, '10')
('F1-2', 'F1', 'CO', 'SC-2', 12, 10, '230')
('F2-2', 'F2', 'SC-2', 'FDH-2', 12, 5, '168')
```

## The route plan

[`route_plan`](../reference/network/pon/ftth_views.md) draws it, here at 1:7500: the F1 feeders in
black, the F2s in brown, each hub's distribution cables and drops in its own color, the splice
cases, hubs and FATs, and each lot tinted by its use. Each cabling level is a layer of its own
(F1 feeder, F2 feeder, Distribution, Drops), so a PDF of the plan
([`pdf_file`](../reference/draw/pdf.md)) lets the reader turn each one on and off:

```pycon
>>> from ictdesign.network.pon.ftth_views import route_plan
>>> # The plan of the town, then one hub closer up
>>> plan = route_plan(d, scale=7500)
```

<!-- output: plan as pon-neighborhood-plan.svg -->
![The town at 1:7500: the core grid turned off north with its alleys, the pike crossing it diagonally, the rail line with its cross ties past the south and the creek down the west side, suburban pods of curving collectors, loops and cul-de-sacs all round, the central office on its lot on Main St, three black F1 feeders, brown F2 feeders to eight hubs, each hub's area of distribution cables, FATs and drops in its own color, and the commercial and industrial lots tinted blue and mauve](images/pon-neighborhood-plan.svg)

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
>>> # The loss to every home, and the worst one
>>> b = d.budgets()
>>> worst = max(b.values(), key=lambda x: x.downstream.max_loss_db)
>>> worst.ont, round(worst.length_m), round(worst.downstream.max_loss_db, 2)
('ONT-P-0617', 3089, 23.03)
>>> # How much signal is to spare, down and up
>>> round(worst.downstream.sensitivity_margin_db, 2), round(worst.upstream.sensitivity_margin_db, 2)
(5.97, 5.45)
```

[`pon_tree`](../reference/network/pon/ftth_views.md) draws one row for each PON, as its light
travels: the OLT port and its attenuator, the F1 to its splice case, the F2 to its hub, the
splitter and its 32 outputs, each colored by its ONT's downstream margin and the spares gray.
The OLT ports are given out splice case by splice case, so each splice case's PONs sit together:

```pycon
>>> from ictdesign.network.pon.ftth_views import loss_chart, pon_tree
>>> # The network as a tree
>>> tree = pon_tree(d, b)
```

<!-- output: tree as pon-neighborhood-tree.svg -->
![The PON tree: four OLTs down the left, their 41 ports each through a 1 dB attenuator, three splice cases and eight hubs to 41 splitters, each with 21 to 27 green outputs and the rest gray, and the worst loss of each between 22.1 and 23.0 dB](images/pon-neighborhood-tree.svg)

```pycon
>>> chart = loss_chart(d, b)
```

<!-- output: chart as pon-neighborhood-loss.svg -->
![How many ONTs lose how much at most, attenuators included: all inside the class's 14 to 29 dB](images/pon-neighborhood-loss.svg)

Every path closes with more than 5 dB to spare, so it keeps 3 dB for repairs and aging. The other end of the range is the catch: the
least a path can lose counts the 1:32 splitter's ITU-T G.671 minimum and no fiber, splice or
connector, 13.3 dB, under XGS-PON N1's floor of 14 dB. So the design gives each OLT port the
smallest fixed attenuator on hand that lifts its least loss over the floor while its farthest
ONT still closes, here 1 dB on every port, and lists it in the splitter schedule. Without them,
`check` asks for one on every port:

```pycon
>>> from ictdesign.network.pon.ftth import SPLITTER_HEADER, splitter_schedule
>>> # One splitter, line by line
>>> dict(zip(SPLITTER_HEADER, splitter_schedule(d)[0]))
{'Splitter': 'FDH-6/S1', 'Hub': 'FDH-6', 'OLT port': 'OLT-1/1', 'ONTs': 22, 'Spare outputs': 10, 'Feeder (m)': '580', 'Farthest ONT (m)': '791', 'Attenuator (dB)': '1'}
>>> # The least loss anywhere, and no problems
>>> round(min(x.min_loss_db for x in b.values()), 1), d.check()
(14.3, [])
>>> # Without attenuators, every home gets too much light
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
>>> # What to order, first as text, then on a sheet
>>> for row in bom(d)[:4]:
...     print(row)
('OLT', 'XGS-PON OLT, 16 PON ports', 4, 'each')
('OLT optic', 'XGS-PON OLT transceiver, class N1', 41, 'each')
('ONT', 'XGS-PON ONT, class N1', 1000, 'each')
('FDH', 'Fiber distribution hub, 288 distribution ports, 9 splitter slots', 8, 'each')
>>> from ictdesign.draw.drawing import Drawing
>>> t = bom_table(d)
>>> sheet = Drawing(view=(0, 0, t.width, t.height())).add(*t.draw(0, 0))
```

<!-- output: sheet as pon-neighborhood-bom.svg -->
![The bill of materials: four OLTs, 41 optics, a thousand ONTs, eight hubs, 41 splitters, 214 FATs, three splice cases, the branch closures and 1 dB attenuators, the F1, F2 and distribution cable by fiber count in meters, the drops, the fusion splices and the patch cords](images/pon-neighborhood-bom.svg)

## The IP plan

The address plan from [`network.ipam`](../reference/network/ipam/plan.md) counts every host of
the network, in IPv4 and IPv6 alike: a management subnet at the central office for the OLTs and
the aggregation switch; for each OLT an ONT management subnet and a subscriber subnet (the WAN
side of the gateway behind each ONT), each with an address for every splitter output it feeds,
spares included; a routed uplink for each OLT; and in IPv6 a pool of prefixes to delegate, a /56
for every output:

```pycon
>>> # Some of the addresses, IPv4 and then IPv6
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
OLT-4 delegated prefixes 2001:db8:6406::/50 None
CO management 2001:db8:6406:4000::/64 10
OLT-1 ONT management 2001:db8:6406:4001::/64 100
```

Each ONT's addresses follow from its OLT port and splitter output, so lighting a spare output
never moves one. [`address_schedule`](../reference/network/pon/ftth.md) lists them, ONT by ONT:

```pycon
>>> from ictdesign.network.pon.ftth import ADDRESS_HEADER, address_schedule
>>> # One home's addresses
>>> for k, v in zip(ADDRESS_HEADER, address_schedule(d)[0]):
...     print(f"{k}: {v}")
ONT: ONT-P-0001
OLT port/output: OLT-1/10/4
Mgmt VLAN: 100
Mgmt IPv4: 10.64.1.37
Mgmt IPv6: 2001:db8:6406:4001::125
Subscriber VLAN: 200
WAN IPv4: 10.64.3.37
WAN IPv6: 2001:db8:6406:4002::125
Delegated prefix: 2001:db8:6401:2300::/56
```

```pycon
>>> from ictdesign.network.ipam.drawing import address_plan
>>> # Both plans, drawn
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
>>> # The report's pages, then the report as a PDF
>>> [p.anchor for p in report(d)][:8]
['route-plan', 'pon-tree', 'losses', 'ip-v4', 'ip-v6', 'bom', 'plan-FDH-1', 'plan-FDH-2']
>>> pdf = report_pdf(d)
>>> page = splitter_sheet(d, "FDH-2/S1", b)
```

<!-- output: page as pon-neighborhood-splitter.svg -->
![The sheet of splitter FDH-2/S1 on OLT-2/4: its 32 outputs, 27 with an ONT, the street address, lot use, FAT port, length, loss and margin of each, and the management, WAN and delegated addresses, the 5 spares holding theirs](images/pon-neighborhood-splitter.svg)

## On pole lines

The plant goes up on poles next. [`pole_lines`](../reference/pathways/pole_lines.md) sets a
pole line along every street, the way an older town's plant stands: in the core, the poles run
down the alleys behind the rowhouses and the streets in front keep none; elsewhere they stand
just inside the right of way, no more than 45 m apart, with a pole on each corner that both
lines take. Each span records the street, rail line or creek it crosses, a span over the rails
hangs higher on taller poles, and every dead end and sharp angle gets a down guy:

```pycon
>>> from ictdesign.pathways.pole_lines import pole_lines
>>> # The same town with pole lines
>>> poled = pole_lines(site)
>>> spans = [w for w in poled.pathways if w.kind == "aerial"]
>>> len(poled.poles), len(spans), len(poled.systems)
(522, 552, 50)
>>> # What the spans cross
>>> Counter(c.surface for w in spans for c in w.crossings)
Counter({'road': 95, 'water': 2, 'railroad': 2})
>>> # How many poles have guys
>>> sum(1 for p in poled.poles if p.guys)
160
```

`design(..., guide="aerial")` routes the same network on the pole lines instead of the
centerlines: each lot is served from the line nearest it, so the rowhouses' drops come in from
the alley, two lines meet only at a pole they share, and every cable runs pole to pole on the
spans:

```pycon
>>> # Design again, on the poles
>>> air = design(poled, guide="aerial")
>>> len(air.onts), len(air.fats), len(air.fdhs), len(air.splitters), air.check()
(1000, 221, 8, 41, [])
>>> # The first home, and the first terminal on a pole
>>> air.onts[0].address, air.fats[0].street
('101 North St', '2nd St pole line')
>>> aerial_plan = route_plan(air, scale=7500)
```

<!-- output: aerial_plan as pon-neighborhood-aerial.svg -->
![The town's pole lines at 1:7500: gray spans and poles down the core's alleys and along every other street, the feeders, distribution cables and drops of the aerial design on them](images/pon-neighborhood-aerial.svg)

```pycon
>>> aerial_zoom = route_plan(air, hub="FDH-2", scale=2000)
```

<!-- output: aerial_zoom as pon-neighborhood-aerial-fdh-2.svg -->
![FDH-2's area on pole lines at 1:2000: distribution cables down the alleys between the rows of rowhouses, a FAT every few lots and the drops coming in to the back of each lot](images/pon-neighborhood-aerial-fdh-2.svg)

[`lashed`](../reference/network/pon/ftth.md) lashes each feeder and distribution cable to the
spans it runs on, each run of spans with the same cables a tension section of its own, so
[`pathways.aerial.check`](../reference/pathways/aerial.md) works the strand's sag, tension and
clearance over every crossing, and
[`pathways.pole_loading.check`](../reference/pathways/pole_loading.md) each pole's groundline
moment. Where sections of different cables meet on a pole the pulls no longer cancel:
[`guy`](../reference/pathways/pole_loading.md) guys each unguyed pole past half its capacity,
away from the pull:

```pycon
>>> from ictdesign.network.pon.ftth import lashed
>>> from ictdesign.pathways import aerial, pole_loading
>>> # Hang the cables, and check the clearances
>>> strung = lashed(air)
>>> aerial.check(strung)
[]
>>> # One pole is pulled too hard
>>> [p.refs for p in pole_loading.check(strung)]
[('P-012', 'S-0011', 'S-0012', 'S-0136', 'S-0137')]
>>> # Let the library add the guys it needs
>>> guyed = pole_loading.guy(strung)
>>> pole_loading.check(guyed), sum(1 for p in guyed.poles if p.guys)
([], 166)
```

## What comes next

Later iterations put the plant underground, in duct routes between hand holes
([`pathways.underground`](../reference/pathways/underground.md)) with duct assignment, as in
[Plan a campus's outside plant](outside-plant.md), then mix aerial and underground with riser
poles between them. The town is a fictional base
map; a real one, street centerlines and parcels from a county's GIS, comes in the same `Site`
shape.

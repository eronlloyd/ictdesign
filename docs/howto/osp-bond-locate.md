---
index: 316
group: "Outside plant"
summary: "how far duct routes keep from gas and power, a dip under a crossing and an encased duct bank, tracer wire, test stations and warning tape, and the strand, closure and entrance bonds."
---

# Bond and locate outside plant

Buried plant shares the ground with gas, power and water, and it has to be found again once the
trench is closed. Aerial plant shares the pole with power, and its strand and the metal in its
cables have to be grounded. This recipe takes a small campus, checks how far its duct routes
keep from the other utilities with
[`pathways.locates`](../reference/pathways/locates.md), fixes the two that come too close,
lays out tracer wire, test stations and warning tape, and lists the bonds
[`pathways.osp_bonding`](../reference/pathways/osp_bonding.md) asks for. It builds on
[Plan a campus's outside plant](outside-plant.md), which places routes on a site.

The separations, locating rule and bonding rules in
[`locates.toml`](../reference/data/locates.md) and
[`osp_bonding.toml`](../reference/data/osp_bonding.md) are typical numbers that need
validation: use the owner's and the utilities' specifications, and the editions your
jurisdiction adopts.

## The campus

HQ feeds a maintenance hole on the road (MH-1) and a hand hole (HH-2), where a splice closure
splits the plant: an armored 144-fiber cable (F-1) goes on up a pole line, P-1 to P-6, and an
all-dielectric 72-fiber cable (F-2) goes south to HH-3. P-3 carries the electric company's
neutral. A gas main (G-1) crosses the road between HQ and MH-1, and a buried power line (E-1)
runs along the road between MH-1 and HH-2:

```pycon
>>> from ictdesign.cabling.osp import Closure, Placement
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.locates import Utility
>>> from ictdesign.pathways.structures import Attachment, Pole, Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.entrance import EntranceConduit
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> # A site with a building, holes, poles and what joins them
>>> hq = Layout(Floor("Level 1", rect(0, 0, 30000, 20000)))
>>> hq.entrance.append(EntranceConduit("EC-1", ((30000, 10000), (27000, 10000))))
>>> site = Site("West campus", boundary=rect(-10000, -40000, 740000, 320000))
>>> site.buildings.append(
...     SiteBuilding("HQ", rect(0, -10000, 30000, 20000), origin_mm=(0, -10000), layouts=[hq])
... )
>>> site.structures += [
...     Structure("MH-1", 150000, 0, "mh-4x6x7-h20", "roadway"),
...     Structure("HH-2", 300000, 0, "handhole-30x48x36-t22"),
...     Structure("HH-3", 300000, 260000, "handhole-30x48x36-t22"),
... ]
>>> neutral = (Attachment(9.1, "neutral", "Electric co."),)
>>> site.poles += [
...     Pole(f"P-{k}", 300000 + 60000 * k, 0, 12.2, attachments=neutral if k == 3 else ())
...     for k in range(1, 7)
... ]
>>> site.pathways += [
...     DuctRoute("D-1", ((30000, 0), (150000, 0)), a="HQ", b="MH-1", ducts=2, elevation_mm=-760),
...     DuctRoute("D-2", ((150000, 0), (300000, 0)), a="MH-1", b="HH-2", ducts=2, elevation_mm=-760),
...     DuctRoute("D-3", ((300000, 0), (360000, 0)), a="HH-2", b="P-1", elevation_mm=-610),
...     DuctRoute("D-4", ((300000, 0), (300000, 260000)), a="HH-2", b="HH-3", elevation_mm=-610),
... ]
>>> site.pathways += [
...     Span(f"S-{k}", ((300000 + 60000 * k, 0), (360000 + 60000 * k, 0)), a=f"P-{k}", b=f"P-{k + 1}")
...     for k in range(1, 6)
... ]
>>> # One cable along the ducts and the poles, and one to the side
>>> f1 = ("D-1", "D-2", "D-3", "S-1", "S-2", "S-3", "S-4", "S-5")
>>> site.cables += [
...     Placement("F-1", "loose-tube-armored-144", f1, a="HQ"),
...     Placement("F-2", "loose-tube-72", ("D-4",), a="HH-2"),
... ]
>>> site.closures.append(Closure("SC-1", "HH-2"))
>>> # What is already in the ground
>>> site.utilities += [
...     Utility("G-1", "gas", ((90000, -30000), (90000, 30000)), -1100, 150),
...     Utility("E-1", "electric", ((230000, 400), (280000, 400)), -900, 100),
... ]
```

A utility's points are on the site grid, like the routes', and its elevation is its center
above the site datum. Its kind is one of the APWA uniform locate colors, which is how the site
plan draws it:

```pycon
>>> # The color each one is marked with
>>> [(u.name, u.color.color, u.color.hex) for u in site.utilities]
[('G-1', 'yellow', '#ffd100'), ('E-1', 'red', '#e4002b')]
```

## How close the routes come

`approaches` measures each duct route against each utility. Where they cross in plan it gives
the vertical clear distance between the formation and the utility; where they run side by
side, the closest clear distance in plan. `check` reports the ones that don't keep their
separation, and the site's own `check` includes them:

```pycon
>>> from ictdesign.pathways import locates
>>> # Where our ducts come near them, and how near
>>> for row in locates.schedule(site):
...     print(row)
('D-1', 'G-1', 'gas', 'crossing', 60.0, 150.7, 300.0, 'no')
('D-2', 'E-1', 'electric', 'parallel', 80.0, 197.6, 300.0, 'no')
>>> # Too near, twice
>>> for p in site.check():
...     print(p.message)
D-1 crosses gas utility G-1 60.0 m from its start, 151 mm clear; it needs 300 mm.
D-2 runs beside electric utility E-1 80.0 m from its start, 198 mm clear; it needs 300 mm.
```

D-1's ducts pass 151 mm over the gas main, and D-2 runs 198 mm from the power line for 50 m.

## Fix the two that come too close

D-1 can't go over the gas main without losing its cover, so it dips under it: a `profile`
drops the formation 750 mm for the 20 m around the crossing. The dip adds four bends, and the
route's 914 mm sweeps are tighter than the ten times the inside diameter that the
[ANSI/TIA-758 rule](../reference/data/underground.md) asks of a 4 in duct, so the dip gets
1219 mm (48 in) sweeps too. D-2 is set in a concrete-encased duct bank instead of moved, and
the NESC asks 75 mm of concrete from supply where it asks 300 mm of earth:

```pycon
>>> from dataclasses import replace
>>> # Go deeper under the gas, and encase the duct by the power
>>> site.pathways[0] = replace(
...     site.pathways[0], profile=((50, -750), (70, -750)), sweep_radius_mm=1219.2
... )
>>> site.pathways[1] = replace(site.pathways[1], formation="duct-bank")
>>> for row in locates.schedule(site):
...     print(row)
('D-1', 'G-1', 'gas', 'crossing', 60.0, 335.0, 300.0, 'yes')
('D-2', 'E-1', 'electric', 'parallel', 80.0, 197.6, 75.0, 'yes')
>>> site.check()
[]
```

The profile shows the dip, with 1.5 m of cover over D-1 where it passes under the gas main:

```pycon
>>> from ictdesign.pathways.underground import profile_points
>>> # How deep the first duct now is along its way
>>> [(p.station_m, p.cover_mm) for p in profile_points(site, site.pathways[0])]
[(0.0, 760.0), (50, 1510.0), (70, 1510.0), (120.0, 760.0)]
```

## Tracer wire, test stations and tape

`locating` says how each route is found again. F-1 is armored, so a locator can trace its armor
and its ducts need no tracer. D-4 carries only the all-dielectric F-2 in nonmetallic duct, so it
gets a tracer wire, with access at HH-2 and HH-3 and a test station halfway along its 260 m, so
no run of tracer passes the rule's 152.4 m (500 ft). Every trenched route gets warning tape
305 mm below grade:

```pycon
>>> # How each duct will be found again
>>> for lo in locates.locating(site):
...     print(lo.route, lo.dielectric, lo.tracer, lo.access, lo.test_stations_m, lo.tape)
D-1 False False ('HQ', 'MH-1') () True
D-2 False False ('MH-1', 'HH-2') () True
D-3 False False ('HH-2', 'P-1') () True
D-4 True True ('HH-2', 'HH-3') (130.0,) True
```

A route that leaves the tracer out says so with `tracer=False`, and `check` warns that it
can't be found once it's buried:

```pycon
>>> # Leave out the tracer wire, and it can't be
>>> unlocated = replace(site, pathways=[*site.pathways])
>>> unlocated.pathways[3] = replace(unlocated.pathways[3], tracer=False)
>>> [(p.severity, p.message) for p in locates.check(unlocated)]  # doctest: +NORMALIZE_WHITESPACE
[('warning', "D-4 is nonmetallic duct with only dielectric cable and no tracer wire: once buried,
  it can't be located.")]
```

## The bonds

`bonds` lays out the bonding the rules ask for. The strand from P-1 to P-6 is grounded at both
ends and bonded to the supply system's vertical ground at P-3, the joint use pole. F-1's armor
is bonded across SC-1 and to HH-2's ground, and where F-1 enters HQ it is bonded to the
building's bonding point, within 6 m of the entrance. F-2 is all dielectric and needs no bond:

```pycon
>>> from ictdesign.pathways import osp_bonding
>>> osp_bonding.SCHEDULE_HEADER
('Kind', 'At', 'Bonds', 'To', 'Conductor', 'Max length (m)')
>>> # What to bond, and where
>>> for row in osp_bonding.schedule(site):
...     print(row)
('strand', 'P-1', 'S-1, S-2, S-3, S-4, S-5', 'ground rod', '6 AWG', '')
('strand', 'P-6', 'S-1, S-2, S-3, S-4, S-5', 'ground rod', '6 AWG', '')
('joint-use', 'P-3', 'S-1, S-2, S-3, S-4, S-5', 'supply vertical ground', '6 AWG', '')
('closure', 'SC-1', 'F-1', 'structure ground', '6 AWG', '')
('entrance', 'HQ', 'F-1', 'building bonding point', '14 AWG', 6.0)
```

Inside HQ, the bonding point is part of the building's TIA-607 bonding
([`spaces.bonding`](../reference/spaces/bonding.md)).

## Draw it

The site plan draws the other utilities in their locate colors, on their own layer, with the
routes, structures, poles and closure:

```pycon
>>> from ictdesign.spaces.site_plan import site_plan
>>> d = site_plan(site)
```

<!-- output: d as osp-bond-locate-site-plan.svg -->
![The west campus site plan: HQ at the left, D-1 east to MH-1 crossing the yellow gas main G-1, D-2 on to HH-2 beside the red power line E-1, D-4 south to HH-3, and the pole line P-1 to P-6 east of HH-2](images/osp-bond-locate-site-plan.svg)

The separations and bonds go on sheets as tables with the other schedules of the site
(`spaces.site_bom.schedules`), and the tracer wire, tape and ground rods go in its bill of materials, as in [Plan a campus's outside plant](outside-plant.md).

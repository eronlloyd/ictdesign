---
index: 312
group: "Outside plant"
summary: "structures and poles on a site, duct routes with a profile, a pull, strand sag and clearance, pole loading, a cable routed between buildings and kept in its duct, locating and bonding, the OSP prints and an IFC model."
---

# Plan a campus's outside plant

Between buildings a cable leaves the trays and racks behind. It runs underground through duct
from one hand hole or maintenance hole to the next, comes up a pole, and is lashed to a strand
from pole to pole. This recipe designs that outside plant for a small campus, with
[`spaces.site`](../reference/spaces/site.md) as the place everything outside the buildings
lives. It places the structures and poles, lays duct routes between them and checks their
bends, pulls a cable through a duct section, works the strand's sag and tension and checks its
clearance and the poles, routes a cable from one building's entrance room to the other's, keeps
each cable in its duct, plans locating and bonding, draws the prints and the bill of materials,
and writes the whole plant to IFC.

This is the [outside plant plan](https://github.com/eronlloyd/ictdesign/issues/670). Every
structure, strand, cable and rule in its data files is a typical value from a public source,
marked to be checked: use the project's own products, and the owner's and the authority's rules.
The aerial checks are planning numbers, not a pole loading analysis by an engineer of record.

## The site

A [`Site`](../reference/spaces/site.md) holds what is outside the buildings, on the **site
grid**: mm, x east and y south, the plan convention every floor plan uses, with heights above
the site datum. `crs` and `origin_m` tie it to a projected coordinate system for GIS work
later. Each [`SiteBuilding`](../reference/spaces/site.md) has a footprint on the site grid and
the floor layouts inside it, placed where their origin falls, so a building's entrance conduit
has a place on the site:

```pycon
>>> from ictdesign.spaces.entrance import EntranceConduit
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> # Two buildings, each with a conduit where cables come in
>>> hq = Layout(Floor("Level 1", rect(0, 0, 30000, 20000)))
>>> hq.entrance.append(EntranceConduit("EC-1", ((30000, 10000), (27000, 10000))))
>>> shop = Layout(Floor("Level 1", rect(0, 0, 15000, 10000)))
>>> shop.entrance.append(EntranceConduit("EC-1", ((0, 5000), (3000, 5000))))
>>> # The site they stand on, with its place on the map
>>> site = Site(
...     "North campus",
...     boundary=rect(-10000, -20000, 420000, 70000),
...     crs="EPSG:2272",
...     origin_m=(2690000.0, 230000.0),
... )
>>> site.buildings += [
...     SiteBuilding("HQ", rect(0, -10000, 30000, 20000), origin_mm=(0, -10000), layouts=[hq]),
...     SiteBuilding(
...         "Shop", rect(390000, -5000, 15000, 10000), origin_mm=(390000, -5000), layouts=[shop]
...     ),
... ]
>>> # Where each building can be reached
>>> [b.entrances() for b in site.buildings]
[[('Level 1', 'EC-1', (30000.0, 0.0))], [('Level 1', 'EC-1', (390000.0, 0.0))]]
```

## Structures and poles

Maintenance holes, hand holes, pedestals and poles are
[structures](../reference/pathways/structures.md): the points the plant runs between. Their
types are in [`osp_structures.toml`](../reference/data/osp_structures.md), with the load rating
each takes, which the site checks against where it is set (`roadway` takes traffic); [Pick a
hand hole or vault size](hand-holes-and-vaults.md) draws each typical size to scale. A
[`Pole`](../reference/pathways/structures.md) has its length and class, its setting depth (10 %
of its length plus 2 ft unless given) and its guys, each with its lead and bearing
(counterclockwise from east, so 180 is west):

```pycon
>>> from ictdesign.pathways.structures import Guy, Pole, Structure
>>> # Two holes in the ground and three poles
>>> site.structures += [
...     Structure("MH-1", 80000, 0, "mh-4x6x7-h20", "roadway"),
...     Structure("HH-1", 200000, 0, "handhole-30x48x36-t22"),
... ]
>>> site.poles += [
...     Pole("P-1", 250000, 0, 12.2, guys=(Guy(7.0, 4.0, 180),)),
...     Pole("P-2", 310000, 0, 12.2),
...     Pole("P-3", 370000, 0, 12.2, guys=(Guy(7.0, 4.0, 0),)),
... ]
>>> # How deep a pole goes
>>> round(site.poles[0].setting_depth_m, 2)
1.83
```

## Duct routes

A [`DuctRoute`](../reference/pathways/underground.md) runs from one structure (or building) to
the next: its centerline in plan, its formation (direct buried, encased in concrete), how many
ducts in how many rows, and the top of the formation below the site datum. Its `profile` dips
along the way, here 400 mm lower at 60 m to pass under a water main. Spans of strand between
poles are [`Span`](../reference/pathways/aerial.md)s, and a span's `section` puts it in a tension
section with the spans strung with it:

```pycon
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.underground import DuctRoute
>>> # Ducts and spans between them
>>> site.pathways += [
...     DuctRoute(
...         "D-1", ((30000, 0), (80000, 0)), a="HQ", b="MH-1", ducts=4, rows=2, elevation_mm=-760
...     ),
...     DuctRoute(
...         "D-2",
...         ((80000, 0), (200000, 0)),
...         a="MH-1",
...         b="HH-1",
...         ducts=2,
...         elevation_mm=-760,
...         profile=((60, -400),),
...     ),
...     DuctRoute("D-3", ((200000, 0), (250000, 0)), a="HH-1", b="P-1", elevation_mm=-610),
...     Span("S-1", ((250000, 0), (310000, 0)), a="P-1", b="P-2", section="L-1", heights_m=(6.5, 6.5)),
...     Span("S-2", ((310000, 0), (370000, 0)), a="P-2", b="P-3", section="L-1", heights_m=(6.5, 6.5)),
...     DuctRoute("D-4", ((370000, 0), (390000, 0)), a="P-3", b="Shop", elevation_mm=-610),
... ]
```

[`underground.check`](../reference/pathways/underground.md) takes each route against the duct
rule of [`underground.toml`](../reference/data/underground.md): at most 180° of bends between
structures, and sweeps of at least ten times the duct's inside diameter. The dip under the water
main bends D-2 four times on the default 36 in sweeps, which are too tight for 4 in duct:

```pycon
>>> from ictdesign.pathways import underground
>>> # A bend that is too tight
>>> [p.message for p in underground.check(site)]
["D-2's sweeps are 914 mm in radius; ANSI/TIA-758 duct section asks 1023 mm (10 times the duct's inside diameter)."]
>>> from dataclasses import replace
>>> # Make it wider, and the list is empty
>>> site.pathways[1] = replace(site.pathways[1], sweep_radius_mm=1219.2)
>>> underground.check(site)
[]
```

The [`duct_profile`](../reference/spaces/site_plan.md) draws the route down its stations, with
grade, the formation and its cover, the height drawn ten times the length:

```pycon
>>> from ictdesign.spaces.site_plan import duct_profile
>>> d = duct_profile(site, "D-2")
```

<!-- output: d as osp-duct-profile.svg -->
![D-2's profile from MH-1 to HH-1: grade along the top, the two ducts 760 mm below it, dipping 400 mm at 60 m and coming back up, with the cover marked at each end](images/osp-duct-profile.svg)

## Pull a cable through a section

The cables come from [`osp_cables.toml`](../reference/data/osp_cables.md), each with the
placements it is made for, its tension and its bends. A route is a run for
[`pathways.pull`](../reference/pathways/pull.md): `pull_cables` pulls the cable both ways and
says which end to feed from:

```pycon
>>> from ictdesign.cabling.osp import osp_cable
>>> # A cable that suits ducts and poles
>>> fiber = osp_cable("loose-tube-144")
>>> fiber.label, fiber.placements, fiber.max_tension_n
('Loose tube, single jacket, all-dielectric, 144F', ('duct', 'lashed'), 2700.0)
>>> # Can it be pulled through the longest duct?
>>> s = underground.pull_cables(site.pathways[1], [("F-1", [fiber.line()])])
>>> p = s.pulls[0]
>>> p.direction, round(p.tension_n), s.passes
('feed at A, pull out at B', 62, True)
```

## The strand: sag, tension and clearance

[`aerial`](../reference/pathways/aerial.md) works each tension section the way a pole line is
designed: the ruling span of its spans, the strand from
[`strand.toml`](../reference/data/strand.md) strung at its stringing tension, then the change of
state to the loading district's ice and wind
([`aerial_loading.toml`](../reference/data/aerial_loading.md)). The schedule gives each span's
loaded tension, against the strand's breaking strength, and its sag:

```pycon
>>> from ictdesign.pathways import aerial
>>> # What hangs between the poles
>>> for row in aerial.schedule(site):
...     print(dict(zip(aerial.SCHEDULE_HEADER, row)))
{'Span': 'S-1', 'From': 'P-1', 'To': 'P-2', 'Length (m)': '60.0', 'Strand': '6M, 1/4 in', 'Cables': '', 'Section': 'L-1', 'Ruling span (m)': '60.0', 'Loaded tension (kN)': '5.90', 'Of breaking (%)': '22', 'Loaded sag (m)': '1.13'}
{'Span': 'S-2', 'From': 'P-2', 'To': 'P-3', 'Length (m)': '60.0', 'Strand': '6M, 1/4 in', 'Cables': '', 'Section': 'L-1', 'Ruling span (m)': '60.0', 'Loaded tension (kN)': '5.90', 'Of breaking (%)': '22', 'Loaded sag (m)': '1.13'}
```

Clearances are taken at the lowest point of each span, in the worse of the hot and iced states,
against the surface the span runs over (`other` ground here; `road`, `driveway`, `railroad` and
others in [`aerial_clearances.toml`](../reference/data/aerial_clearances.md)). The sag chart is
the table a crew strings by:

```pycon
>>> # How high it is, and how high it must be
>>> [(c.span, c.clearance_m, round(c.required_m, 2), c.state) for c in aerial.clearances(site)]
[('S-1', 5.525, 4.72, 'ice'), ('S-2', 5.525, 4.72, 'ice')]
>>> # The tension and the sag at three temperatures
>>> [row[4:] for row in aerial.sag_chart(site, temperatures_c=(-20, 20, 40)) if row[2] == "S-1"]
[('-20', '2.31', '0.34'), ('20', '1.25', '0.64'), ('40', '1.00', '0.80')]
```

[`pole_loading`](../reference/pathways/pole_loading.md) adds up what pulls on each pole: the
unbalanced strand at the ends of the line, which the guys take, and the wind on the spans,
against the groundline moment the pole's class takes
([`pole_loading.toml`](../reference/data/pole_loading.md)). Its numbers are for planning, and
say so:

```pycon
>>> from ictdesign.pathways import pole_loading
>>> # How much of its strength each pole uses
>>> for row in pole_loading.schedule(site):
...     print(row[0], row[2], row[7], row[8])
P-1 9.74 12 yes
P-2 0.00 9 no
P-3 9.74 12 yes
>>> pole_loading.check(site)
[]
```

The strand map draws the pole line the way it is mapped, each guy drawn out along its bearing to
its anchor, and the pole elevation shows what is attached to a pole at what height:

```pycon
>>> from ictdesign.spaces.site_plan import pole_elevation, strand_map
>>> d = strand_map(site)
```

<!-- output: d as osp-strand-map.svg -->
![The strand map: poles P-1 to P-3 with their height and class, spans S-1 and S-2 with their length and strand, and the guys at each end of the line](images/osp-strand-map.svg)

```pycon
>>> d = pole_elevation(site, "P-1")
```

<!-- output: d as osp-pole-elevation.svg -->
![P-1 in elevation: the pole above grade and its setting depth below, the strand at 6.5 m and the guy to its anchor](images/osp-pole-elevation.svg)

## Route a cable between buildings

[`routing.site`](../reference/routing/site.md) builds a graph of the site: its structures,
poles and buildings as nodes, and each duct route and span as an edge, so the routing engine
finds a cable's way through the plant. `campus_route` goes from one building's entrance room to
the other's, through each building's entrance conduit, and `placement` gives the cable's
[`Placement`](../reference/cabling/osp.md) on the site:

```pycon
>>> from ictdesign.routing.site import campus_route, placement
>>> # The way from one building to the other
>>> r = campus_route(site, "HQ", "Shop")
>>> [(leg.where, leg.through, leg.length_m) for leg in r.legs]
[('HQ', ('EC-1',), 3.0), ('site', ('D-1', 'D-2', 'D-3', 'S-1', 'S-2', 'D-4'), 360.0), ('Shop', ('EC-1',), 3.0)]
>>> # A cable that takes it
>>> f1 = placement(site, "F-1", "loose-tube-144", "HQ", "Shop")
>>> f1.path
('D-1', 'D-2', 'D-3', 'S-1', 'S-2', 'D-4')
```

A placement also stores slack, where a closure will want it, and says where the cable is
spliced. [`cabling.osp`](../reference/cabling/osp.md) gives its length with slack, its reels
(broken at the last closure before the reel runs out) and its check:

```pycon
>>> from ictdesign.cabling import osp
>>> from ictdesign.cabling.osp import Closure, Slack
>>> # Leave 15 m spare in the hand hole, and splice there
>>> f1 = replace(f1, slack=(Slack("HH-1", 15),))
>>> site.cables.append(f1)
>>> site.closures.append(Closure("SC-1", "HH-1"))
>>> osp.length_m(site, f1), osp.check(site)
(375.0, [])
```

The straight-line diagram straightens the cable out: the structures it passes, evenly spaced,
the pathway and length between them, and its slack and closures:

```pycon
>>> from ictdesign.spaces.site_plan import straight_line
>>> # The whole cable drawn as one line
>>> d = straight_line(site, "F-1")
```

<!-- output: d as osp-straight-line.svg -->
![F-1's straight-line diagram from HQ through MH-1, HH-1 and the poles to the Shop, with the pathway and length between each, the slack coil and the splice closure at HH-1](images/osp-straight-line.svg)

## Keep each cable in its duct

Through a run of structures a cable should keep its duct, so the duct a crew finds it in at one
hand hole is the duct it leaves by. `assign_ducts` gives each placed cable a duct position in
each route (`A1` is row A, duct 1), keeping the one it had where it can. The butterfly drawing
unfolds a structure's walls about its floor, with each route's ducts where they come in and the
cables in them. There each duct is named by its wall's letter and its number on that wall
([`pathways.penetrations`](../reference/pathways/penetrations.md), `W1` for the west wall's
first):

```pycon
>>> from ictdesign.routing.site import assign_ducts
>>> # Which duct each cable is in
>>> a = assign_ducts(site)
>>> [a.occupants(r) for r in ("D-1", "D-2", "D-3")]
[{'A1': ['F-1']}, {'A1': ['F-1']}, {'A1': ['F-1']}]
>>> from ictdesign.spaces.site_plan import butterfly
>>> # One hole, opened out flat
>>> d = butterfly(site, "MH-1")
```

<!-- output: d as osp-butterfly.svg -->
![MH-1's butterfly: its four walls unfolded about the floor, D-1's four ducts in two rows on the west wall and D-2's two ducts on the east wall, each named by its wall and number, F-1 in W1 and E1](images/osp-butterfly.svg)

## Locate and bond it

Buried plant has to be found again. [`locates`](../reference/pathways/locates.md) gives what
each route needs to be located: tracer wire where the duct and its cables are dielectric,
reached at every structure, and warning tape over a trenched formation, from the rule in
[`locates.toml`](../reference/data/locates.md). The other utilities on the site go in
`site.utilities`, each with its kind (and so its APWA color), and `locates.check` holds the
plant to its separations from them. Here a water main crosses D-2 where it dips:

```pycon
>>> from ictdesign.pathways import locates
>>> from ictdesign.pathways.locates import Utility
>>> # A water pipe crosses the second duct
>>> site.utilities.append(
...     Utility("W-1", "water", ((140000, -15000), (140000, 15000)), elevation_mm=-1500, size_mm=200)
... )
>>> # How the ducts will be found again
>>> [(n.route, n.tracer, n.tracer_m, n.tape) for n in locates.locating(site)][:2]
[('D-1', True, 50.0, True), ('D-2', True, 120.0, True)]
>>> # Too near the pipe
>>> [p.message for p in locates.check(site)]
['D-2 crosses water utility W-1 60.0 m from its start, 126 mm clear; it needs 300 mm.']
```

The dip is too shallow for the main. Take D-2 down 1.2 m instead of 400 mm, well under the
main, and the crossing clears:

```pycon
>>> # Go under it
>>> site.pathways[1] = replace(site.pathways[1], profile=((60, -1200),))
>>> locates.check(site), underground.check(site)
([], [])
```

[`osp_bonding`](../reference/pathways/osp_bonding.md) lists the bonds the plant needs: the
strand grounded at the ends of the line, at every joint-use pole and at intervals along it, and
splice closures and building entrances where a cable has metal in it. F-1 is all-dielectric,
so only the strand is grounded:

```pycon
>>> from ictdesign.pathways import osp_bonding
>>> # What to bond to the ground
>>> [(b.kind, b.at) for b in osp_bonding.bonds(site)]
[('strand', 'P-1'), ('strand', 'P-3')]
```

## The plan and the bill of materials

The OSP plan draws the whole site at full size: the buildings, the structures at their size,
the duct routes as wide as their formation, the spans dashed, the closures and the other
utilities in their locate colors:

```pycon
>>> from ictdesign.spaces.site_plan import site_plan
>>> d = site_plan(site)
```

<!-- output: d as osp-site-plan.svg -->
![The North campus OSP plan: HQ at the west, MH-1 and HH-1 on the duct line, the pole line P-1 to P-3 and the Shop at the east, with the water main crossing D-2 in blue](images/osp-site-plan.svg)

[`site_bom`](../reference/spaces/site_bom.md) counts what the plant is made of, through the same
assemblies as the trays and racks inside: structures, duct, strand, guys and anchors, cable,
closures, tracer and tape, and the bonding hardware:

```pycon
>>> from ictdesign.spaces.site_bom import bom_drawing
>>> # What to order
>>> d = bom_drawing(site)
```

<!-- output: d as osp-bom.svg -->
![The outside plant bill of materials, one row per part with its quantity and unit](images/osp-bom.svg)

`schedules(site)` gives every schedule of this recipe as a drawn table, to put on sheets with
[the drawing set](drawing-sets.md).

## Write it to IFC

[`ifc.osp`](../reference/ifc/osp.md) writes the plant as an IFC model of the site: maintenance
and hand holes as distribution chambers, poles and guys as members, each duct as its own conduit
segment following the profile, the strand sagged between its poles, and each cable through the
ducts and spans it is in. It needs the `ifc` extra, as in [Model a telecom room in IFC](ifc.md):

```pycon
>>> from ictdesign.ifc.osp import osp_model
>>> # The site as a building model
>>> m = osp_model(site, project="North campus")
>>> sorted({e.ifc_class for e in m.elements})
['IfcCableCarrierSegment', 'IfcCableSegment', 'IfcDistributionChamberElement', 'IfcJunctionBox', 'IfcMember']
```

`write_osp_ifc(site, "north-campus.ifc", issued=...)` writes it through IfcOpenShell, as
IFC4X3 (or IFC4 with `schema="IFC4"`).

## Draw the pathway schematic

The plan draws the plant where it is, so on a long campus the short routes and the crowded
structures shrink to nothing. [`site_schematic`](../reference/spaces/site_schematic.md) draws
the same pathways as a schematic, not to scale, laid out from how they join: from HQ the run
that carries the most cables goes straight across, each branch steps down below the run it
leaves, and a pathway that closes a loop runs on a lane under the tree. Give the campus a
fiber distribution cabinet fed from MH-1, and a second way to the Shop through a new hand hole,
so the cable has a diverse route:

```pycon
>>> from ictdesign.spaces.site import SiteSpace
>>> # A cabinet and a branch to it
>>> site.spaces.append(SiteSpace("outdoor-cabinet", "FDH-1", rect(79400, 30000, 1200, 600)))
>>> site.structures.append(Structure("HH-2", 200000, 40000, "handhole-30x48x36-t22"))
>>> site.pathways += [
...     DuctRoute("D-5", ((80000, 0), (80000, 30000)), a="MH-1", b="FDH-1", elevation_mm=-610),
...     DuctRoute(
...         "D-6", ((30000, 5000), (200000, 40000)), a="HQ", b="HH-2", ducts=2, elevation_mm=-760
...     ),
...     DuctRoute(
...         "D-7", ((200000, 40000), (390000, 3000)), a="HH-2", b="Shop", ducts=2, elevation_mm=-760
...     ),
... ]
>>> site.cables.append(placement(site, "F-2", "direct-buried-96", "HQ", "FDH-1"))
>>> from ictdesign.spaces.site_schematic import layout, pathway_schematic
>>> # Which row each place is drawn in
>>> [(n.name, n.row) for n in layout(site).nodes]
[('HQ', 0), ('MH-1', 0), ('HH-1', 0), ('P-1', 0), ('P-2', 0), ('P-3', 0), ('Shop', 0), ('FDH-1', 1), ('HH-2', 2)]
>>> d = pathway_schematic(site)
```

<!-- output: d as osp-pathway-schematic.svg -->
![The North campus pathway schematic: HQ to the Shop straight across through MH-1, HH-1 and poles P-1 to P-3, each duct route with its ducts, length and cables and each span with its strand; FDH-1 branching down from MH-1 on D-5 with F-2; HH-2 branching from HQ on D-6, and D-7 closing the loop to the Shop on a lane underneath; SC-1 and F-1's 15 m coil listed under HH-1, and a legend at the bottom right](images/osp-pathway-schematic.svg)

Each place says what it is (a hand hole's type, a pole's height and class), with its splice
closures and the slack stored there, and each pathway its ducts and trade size or its strand,
its length along the plan and the cables placed in it. What `site.check()` finds is written in
red under the diagram, on the *checks* layer; here it finds nothing.

## Put the whole set on sheets

`sheet_set` draws every print of the site at once: the plan with a north arrow; the details
(each structure's butterfly, each duct route's profile, each pole's elevation and the strand
map, four to a sheet); the pathway schematic; every cable's straight line; and the schedules
with the bill of materials. Each sheet has its title block, with the notice
"© <year> ictdesign.dev · CC BY 4.0" unless the `Project` gives its own:

```pycon
>>> from ictdesign.draw.sheets import Project
>>> from ictdesign.spaces.site_schematic import sheet_set
>>> # The whole set of sheets
>>> ss = sheet_set(site, Project("North campus outside plant", "P-014"), year="2026")
>>> pages = ss.pages()
>>> [p.title for p in pages]  # doctest: +NORMALIZE_WHITESPACE
['T-000 Cover sheet', 'T-001 Sheet index', 'T-101 Outside plant plan',
 'T-501 Outside plant details', 'T-502 Outside plant details', 'T-503 Outside plant details',
 'T-504 Outside plant details', 'T-601 Outside plant pathway schematic',
 'T-602 Cable straight-line diagrams', 'T-603 Outside plant schedules']
>>> # The notice on each sheet, and no problems
>>> ss.project.notice, ss.check(pages)
('© 2026 ictdesign.dev · CC BY 4.0', [])
```

<!-- output: pages[7] as osp-sheet-t601.svg -->
![Sheet T-601: the pathway schematic on an ARCH D sheet with its view title, the sheet note that it is not to scale, and the title block with the notice © 2026 ictdesign.dev · CC BY 4.0](images/osp-sheet-t601.svg)

`ss.pdf()` writes the set as one PDF, a page a sheet, with the notice in its metadata too.

## Check a data center campus

A campus whose buildings can't lose their fiber has more rules to keep.
[`spaces.campus`](../reference/spaces/campus.md) checks the ones in the
[design conventions](../topics/conventions.md): fiber reaches the campus at three vaults or more
in the street (the *zero vaults*), each building has two laterals or more, each from its own vault
to its own entrance and 20 m apart over their whole length, entrances stay off the side with the
generator yard or the tanks, no duct comes within 1.5 m of a yard, and the two ways round a
backbone ring share no duct. The limits are rows of
[`campus.toml`](../reference/data/campus.md), and your own go in as arguments.

A `Campus` holds the buildings, yards, streets, vaults, ducts and cables as plain records.
`example()` gives a made-up one that keeps every rule:

```pycon
>>> from ictdesign.spaces import campus
>>> # Two halls on a ring of 17 vaults, with their yards and tanks
>>> halls = campus.example().site()
>>> # Where each of DC-1's laterals comes from
>>> [(way.route, way.vault) for way in campus.laterals(halls, "DC-1")]
[(('L-1',), 'MH-17'), (('L-2',), 'MH-16'), (('L-3',), 'MH-13'), (('L-4',), 'MH-12')]
>>> # Every check of the site, the campus rules among them
>>> halls.check()
[]
>>> campus_plan = site_plan(halls)
```

<!-- output: campus_plan as osp-campus.svg -->
![Plan of the example campus: halls DC-1 and DC-2 with a generator yard and a tank farm each, a ring of 17 vaults joined by duct banks, four laterals into each hall, and zero vaults ZV-1, ZV-2 and ZV-3 in North Rd, West Rd and South Rd](images/osp-campus.svg)

Move a duct too close to a yard, or run both halves of the ring through one duct, and the check
names them:

```pycon
>>> from dataclasses import replace
>>> # Bring R-9 up to 1 m from DC-2's generator yard
>>> spot = next(k for k, w in enumerate(halls.pathways) if w.name == "R-9")
>>> near = ((650000, 380000), (560000, 332000), (540000, 332000), (470000, 380000))
>>> halls.pathways[spot] = replace(halls.pathways[spot], points=near)
>>> # Send the east cable of the ring through R-10 too, where the west one runs
>>> east = halls.cables[0]
>>> halls.cables[0] = replace(east, path=(*east.path, "R-10"))
>>> for p in campus.check(halls):
...     print(p.kind, p.message)
yard-clearance R-9 comes within 1 m of DC-2 yard; keep ducts 1.5 m clear of the whole yard.
ring-shared RING-E and RING-W are the two ways round a ring and both run in R-10: one cut there breaks both.
```

These are design conventions, so each problem is a warning. An agent gets the same check as the
`campus_check` tool of the [MCP server](mcp-server.md).

## Define a PON on the plant

A [`SitePon`](../reference/network/pon/osp.md) puts a passive optical network on the same
site: an OLT in HQ, a splitter at the hand hole HH-1 fed over F-1, a second splitter in the
cabinet FDH-1 fed over F-2, and ONTs at the Shop and on pole P-2. Each part names the cables
that carry its feed, so its fiber is measured along their length marks, with the slack coiled
on the way. Each run is spliced at both ends, where it changes cables, and at every reel
break it passes:

```pycon
>>> from ictdesign.network.pon.osp import Olt, Ont, SitePon, Splitter, budgets, check, runs
>>> # A passive network on those cables
>>> pon = SitePon(
...     [Olt("OLT-1", "HQ", ports=16, pon_class="xgs-pon-n1")],
...     [
...         Splitter("SP-1", "HH-1", "OLT-1/1", ("F-1",), split="1:8"),
...         Splitter("SP-2", "FDH-1", "OLT-1/2", ("F-2",), split="1:32"),
...     ],
...     [
...         Ont("ONT-1", "Shop", "SP-1/1", ("F-1",), drop_m=20),
...         Ont("ONT-2", "P-2", "SP-1/2", ("F-1",), drop_m=40),
...     ],
... )
>>> # An empty list: the network is complete
>>> check(site, pon)
[]
>>> # Each run, its length and its splices
>>> [(r.name, r.a, r.b, r.length_m, r.splices) for r in runs(site, pon)]
[('SP-1', 'HQ', 'HH-1', 170.0, 2), ('SP-2', 'HQ', 'FDH-1', 80.0, 2), ('ONT-1', 'HH-1', 'Shop', 210.0, 2), ('ONT-2', 'HH-1', 'P-2', 150.0, 2)]
```

`odns` turns each lit OLT port into an [ODN](../reference/network/pon/odn.md), so every
analysis of [`network.pon`](../reference/network/pon.md) runs on it. `budgets` gives
each ONT's power budget against its OLT's class:

```pycon
>>> # The most and least loss to each home
>>> {
...     name: (b.length_m, round(b.max_loss_db, 2), round(b.min_loss_db, 2))
...     for name, b in budgets(site, pon).items()
... }
{'ONT-1': (380.0, 14.18, 8.2), 'ONT-2': (320.0, 14.15, 8.2)}
```

## Draw the PON on its own layer

The pathway schematic draws its content as layers: `pathways`, `cables`, `pon` and
`checks`. Each is a layer of its own in SVG, PDF and DXF, so a viewer shows and hides them
one by one, and `layers` picks the ones to draw. With the PON, each OLT, splitter and ONT is
written under its place with what feeds it, and each lit OLT port's fibers are traced in a
color of their own along the pathways they ride:

```pycon
>>> # The network over the pathways, then by itself
>>> d = pathway_schematic(site, pon=pon)
```

<!-- output: d as osp-pon-schematic.svg -->
![The pathway schematic with the PON layer on: OLT-1 under HQ, SP-1 1:8 at HH-1 fed from OLT-1/1, SP-2 1:32 at FDH-1 fed from OLT-1/2, ONT-1 at the Shop and ONT-2 at P-2, with OLT-1/1's fibers traced in blue along D-1 to D-4 and the spans, and OLT-1/2's in green along D-1 and D-5](images/osp-pon-schematic.svg)

Draw only the `pon` layer (the pathways are always drawn) and the cable names, closures, slack
and checks go, so the network reads alone:

```pycon
>>> d = pathway_schematic(site, pon=pon, layers=("pon",))
```

<!-- output: d as osp-pon-layer.svg -->
![The same schematic with only the pathways and the PON layer: the places, the pathways with their ducts and lengths, the OLT, splitters and ONTs and the two ports' traces](images/osp-pon-layer.svg)

`sheet_set(site, project, pon=pon)` draws the PON on the set's pathway schematic, where the
PDF switches each layer on and off.

## Draw the PON's tree, loss ladders and fibers

[`osp_views`](../reference/network/pon/osp_views.md) draws the PON's own diagrams from the
same model. `pon_tree` lays each lit OLT port out as a tree, from the port through its
splitters to the ONTs. Each leg is labeled with the output it leaves, its cables, its fiber
length and its splices. Each ONT is colored by its downstream margin, and the outputs no one
uses are counted:

```pycon
>>> from ictdesign.network.pon.osp_views import assignment_diagram, loss_ladder, pon_tree
>>> d = pon_tree(site, pon)
```

<!-- output: d as osp-pon-tree.svg -->
![The PON tree: OLT-1 port 1 at HQ feeds SP-1 1:8 at HH-1 over 170 m of F-1, whose outputs 1 and 2 feed ONT-1 at the Shop (210 m) and ONT-2 at P-2 (150 m), both green at 14.2 dB with 14.9 dB of margin, with 6 outputs spare; port 2 feeds SP-2 1:32 in the cabinet FDH-1 over 80 m of F-2, all 32 outputs spare](images/osp-pon-tree.svg)

`ladder` lists every loss on an ONT's path in order: the connectors at the OLT and its ODF, the
splices and fiber of each run, the splitters, the terminal's port, the drop and the ONT's
connector. Its last total is the budget's most loss at the direction's
wavelength (downstream here; `budgets` above gives the larger of the two directions):

```pycon
>>> from ictdesign.network.pon.osp import assignments, ladder
>>> # Each loss on the way to one home
>>> steps = ladder(site, pon, "ONT-1")
>>> [(e.kind, e.place, round(e.loss_db, 2)) for e in steps if e.kind == "splitter"]
[('splitter', 'HH-1', 10.6)]
>>> len(steps), round(steps[-1].total_db, 2)
(14, 14.11)
```

`loss_ladder` draws it: the path laid out straight with each step's loss, the places it
passes, and the running loss stepping down against the class's window:

```pycon
>>> d = loss_ladder(site, pon, "ONT-1")
```

<!-- output: d as osp-pon-ladder.svg -->
![The loss ladder of ONT-1, downstream at 1577 nm: two connectors at HQ, a splice, 170 m of fiber, the splice, connectors and 10.6 dB splitter at HH-1, 190 m to the Shop, the terminal port, a 20 m drop and the ONT's connector; the running loss steps down to 14.11 dB, inside the XGS-PON N1 window of 14 to 29 dB](images/osp-pon-ladder.svg)

`assignments` gives each run a fiber in every cable it rides, port by port, so a splitter's
feed and the outputs it serves sit side by side in the same tube. `check` reports a cable that
runs out of fibers:

```pycon
>>> # Which fiber does what
>>> [(a.cable, a.fiber, a.tube_color, a.color, a.part) for a in assignments(site, pon)]
[('F-1', 1, 'Blue', 'Blue', 'SP-1'), ('F-1', 2, 'Blue', 'Orange', 'ONT-1'), ('F-1', 3, 'Blue', 'Green', 'ONT-2'), ('F-2', 1, 'Blue', 'Blue', 'SP-2')]
>>> d = assignment_diagram(site, pon)
```

<!-- output: d as osp-pon-fibers.svg -->
![The PON fiber assignments: F-1 fibers 1 to 3 in tube 1 Blue (Blue, Orange, Green) carry OLT-1/1 to SP-1, SP-1/1 to ONT-1 and SP-1/2 to ONT-2; F-2 fiber 1 Blue carries OLT-1/2 to SP-2, with each cable's used and spare count](images/osp-pon-fibers.svg)

`assignment_table` gives the same as a table for a sheet's schedules.

## Splice the PON in its closures

`splice_plans` gives every closure's splice plan with the PON's fibers joined in it, starting
from [`cabling.osp.splice_plan`](../reference/cabling/osp.md), which splices each reel break
straight through. Where a splitter sits in a closure, its feed fiber goes to the splitter's
input and each output to the fiber of the run it feeds. A cable the PON opens where it only
passes through shows its two stretches, named for the way each one runs. In SC-1 at HH-1,
F-1 is opened mid-span: fiber 1 from HQ feeds SP-1, and outputs 1 and 2 go out on fibers 2
and 3 toward the Shop:

```pycon
>>> from ictdesign.cabling.splices import schedule, splice_diagram
>>> from ictdesign.network.pon.osp import splice_plans
>>> # The splices in one closure
>>> plan = splice_plans(site, pon)["SC-1"]
>>> [(row[2], row[4], row[6], row[8]) for row in schedule(plan)]
[('F-1 toward HQ', 1, 'SP-1', 'IN'), ('SP-1', 'OUT 1', 'F-1 toward Shop', 2), ('SP-1', 'OUT 2', 'F-1 toward Shop', 3)]
>>> d = splice_diagram(plan)
```

<!-- output: d as osp-pon-splices.svg -->
![The splice diagram of SC-1 at HH-1: F-1 toward HQ fiber 1 Blue spliced to SP-1's input, and SP-1's outputs 1 and 2 spliced to fibers 2 Orange and 3 Green of F-1 toward the Shop](images/osp-pon-splices.svg)

## Count the fibers on each cable

[`cable_schematic`](../reference/spaces/site_schematic.md) draws every placed fiber cable as
a line of its own between its ends, the closures it passes, its reel breaks and the places the
PON takes a fiber in or out. Each stretch shows its length along the cable's marks, and, with
the PON, the fibers working on it and the fibers spare:

```pycon
>>> from ictdesign.spaces.site_schematic import cable_schematic
>>> d = cable_schematic(site, pon=pon)
```

<!-- output: d as osp-cable-schematic.svg -->
![The fiber cable schematic: F-1, 144 fibers, from HQ through SC-1 at HH-1 (15 m of slack) and P-2 to the Shop, with 1, 2 and 1 fibers working on its three stretches; F-2, 96 fibers, from HQ to FDH-1 with 1 working](images/osp-cable-schematic.svg)

## Put the PON on the sheets

With `pon`, `sheet_set` draws all of this on sheets of its own after the schedules. T-701 is
the PON tree, T-702 the fiber cable schematic beside the fiber assignments, T-703 on the
loss ladders three to a sheet, and then the splice diagram of every closure with a splice
in it, four to a sheet. The fiber assignments join the schedules:

```pycon
>>> # The sheets now show the network too
>>> ss = sheet_set(site, pon=pon)
>>> [(s.number, s.title) for s in ss.sheets if s.number.startswith("T-7")]
[('T-701', 'PON tree'), ('T-702', 'PON fiber cables and assignments'), ('T-703', 'PON loss ladders'), ('T-704', 'PON splice diagrams')]
```

## Carry a generated FTTH design over

A neighborhood designed by [`network.pon.ftth`](../reference/network/pon/ftth.md) is routed on
its street centerlines, before any plant is drawn.
[`to_site_pon`](../reference/network/pon/ftth_osp.md) builds that plant on a copy of its
site. The central office becomes a building, each hub an outdoor cabinet and each FAT a
pedestal. A hand hole goes wherever the cables meet or part, and a duct route along each run
of street between them. Each F1, F2 and distribution cable is placed in those ducts, with
closures at the splice cases and branch splices. The PON comes over with it, so every diagram
above draws the design:

```pycon
>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.network.pon.ftth_osp import to_site_pon
>>> from ictdesign.spaces.streets import neighborhood
>>> # A made-up neighborhood, designed for you
>>> d = design(neighborhood(parcels=40, seed=3))
>>> town, town_pon = to_site_pon(d)
>>> check(town, town_pon), len(town.structures), len(town.pathways), len(town.cables)
([], 11, 12, 6)
>>> # Its splitters, and the port that feeds each
>>> [(s.name, s.at, s.feed) for s in town_pon.splitters]
[('FDH-1-S1', 'FDH-1', 'OLT-1/1'), ('FDH-1-S2', 'FDH-1', 'OLT-1/2')]
```

The site model counts its own splices and lengths, so each ONT's budget comes within a few
hundredths of a decibel of the design's:

```pycon
>>> # Both ways of counting the loss agree
>>> mine, theirs = budgets(town, town_pon), d.budgets()
>>> round(max(abs(mine[n].max_loss_db - theirs[n].max_loss_db) for n in mine), 2)
0.01
>>> d = pathway_schematic(town, pon=town_pon, layers=("pon",), root="CO")
```

<!-- output: d as osp-ftth-schematic.svg -->
![The neighborhood's pathway schematic with its PON layer: the central office, hand holes, the hub FDH-1 with its two splitters, and pedestals at each FAT listing the ONTs it serves, with the two OLT ports' fibers traced along the duct routes](images/osp-ftth-schematic.svg)

A design routed on pole lines (`guide="aerial"`) carries over too, on the site's own poles and
spans. Each cable is lashed to the spans it runs on, and the central office reaches the line by
a duct to its first pole. Each hub, splice case and FAT stands on a pole, and a FAT the design
hangs mid-span moves to the nearer pole of its span:

```pycon
>>> from ictdesign.pathways import aerial, pole_loading
>>> from ictdesign.pathways.pole_lines import pole_lines
>>> # The same neighborhood on poles
>>> d = design(pole_lines(neighborhood(parcels=40, seed=3)), guide="aerial")
>>> town, town_pon = to_site_pon(d)
>>> check(town, town_pon), town.check(), aerial.check(town), pole_loading.check(town)
([], [], [], [])
>>> sorted({w.kind for w in town.pathways}), len(town.cables)
(['aerial', 'underground'], 7)
>>> # They agree here too
>>> mine, theirs = budgets(town, town_pon), d.budgets()
>>> round(max(abs(mine[n].max_loss_db - theirs[n].max_loss_db) for n in mine), 2)
0.01
>>> d = pathway_schematic(town, pon=town_pon, layers=("pon",), root="CO")
```

<!-- output: d as osp-ftth-aerial.svg -->
![The 40-parcel neighborhood carried over on its pole lines: the CO's duct lead to pole P-014, the spans pole to pole with their strand and lengths, the hub's two splitters and splice case SC-1 on poles, and the ONTs listed under the poles their FATs moved to, with the two OLT ports' fibers traced along the spans](images/osp-ftth-aerial.svg)

## Use the lengths measured in the field

Once a cable is pulled, its length is what its sheath says, not what the plan measures. A
placement can give its `stations` instead of a path: each place the cable passes, with the
sheath marks read there as it arrives and as it leaves (a [`Mark`](../reference/cabling/osp.md)).
Slack is whatever lies between a station's two marks. Here F-1 is read off its sheath at
HQ, MH-1, the hand hole, where 18 m is coiled, the pole that carries ONT-2's drop, and the
Shop. Every run, budget, splice plan and drawing of the PON then follows the measured lengths:

```pycon
>>> from ictdesign.cabling.osp import Mark, Placement
>>> # Give the cable's length by its marks instead
>>> site.cables[0] = Placement(
...     "F-1",
...     "loose-tube-144",
...     (),
...     stations=(
...         Mark("HQ", 1020, 1020),
...         Mark("MH-1", 1071, 1071),
...         Mark("HH-1", 1193, 1211),
...         Mark("P-2", 1322, 1322),
...         Mark("Shop", 1404, 1404),
...     ),
... )
>>> # The lengths now come from the marks
>>> check(site, pon), [(r.name, r.length_m) for r in runs(site, pon)]
([], [('SP-1', 173.0), ('SP-2', 80.0), ('ONT-1', 213.0), ('ONT-2', 151.0)])
>>> {n: (b.length_m, round(b.max_loss_db, 2)) for n, b in budgets(site, pon).items()}
{'ONT-1': (386.0, 14.18), 'ONT-2': (324.0, 14.15)}
```

A measured cable follows no pathway, so the plan and the pathway schematic don't trace it.
`Placement.from_length("F-3", "loose-tube-72", "HQ", "Lab", 312.5)` gives a cable known only
by its two ends and its length.

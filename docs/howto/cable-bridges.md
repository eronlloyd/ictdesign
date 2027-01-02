---
index: 117
group: "Pathways"
summary: "an optional plate over a cross fitting that keeps two busy flows of cable apart: its fill over and under, routing spools, a drawing to scale, and where in a hall one is worth a look."
---

# Keep crossing cables apart with a cable bridge

Where two trays cross, the cables that go straight on lie over each other in the middle of the
fitting, and get harder to trace and to pull out with every one added. A **cable bridge** is a plate
over the cross fitting, on the same tray tier. It sits at the top of the tray's sides, so the cables
under it keep the tray's full depth. The other tray's cables pass over it. Those that turn on top go
round **routing spools** and drop off the plate's curved edges.

A bridge is an optional accessory, mostly added where an intersection is congested. No layout, tray
fill or [search](search-a-hall.md) adds one or counts on one: you ask for it.
[`pathways.bridges`](../reference/pathways/bridges.md) checks one, and suggests one where it is worth
having.

## Ask whether a crossing is congested

Describe the fitting and what runs through it. A `Flow` joins two of the fitting's arms. The counts
here are made up:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.bridges import Cross, Flow, propose
>>> # A bundle of 3 mm cords
>>> def cords(count):
...     return CableLine.custom(3.0, count, label="MPO cord", min_bend_radius_mm=30)
>>> # Where a row's tray crosses the backbone
>>> cross = Cross("Row 3", row_width_mm=610, backbone_width_mm=762, depth_mm=152.4, radius_mm=305)
>>> # Three flows: two cross, and one turns
>>> flows = [
...     Flow("Row cords", cords(2400), "west", "east"),
...     Flow("Backbone cords", cords(3600), "north", "south"),
...     Flow("Turning cords", cords(600), "west", "south"),
... ]
>>> # Is a bridge worth it here?
>>> got = propose(cross, flows)
>>> got.reason
'Two flows cross in Row 3 and fill its middle 40.2%: from 25% a bridge is worth a look.'
>>> # It works: the room under it, and which side each flow takes
>>> got.works, got.bridge.under_mm, [f.side for f in got.bridge.flows]
(True, 152.4, ['over', 'under', 'over'])
```

Without a plate, the fills of the two flows that cross add up in the middle. The 25 % is
[the target for a new tray](../reference/pathways/tray.md) in TIA-569 practice. Change it with
`busy_pct`. Cables that only turn can keep to their own corners, so they alone never lead to a
bridge: `propose` returns `None`.

## Draw it

[`pathways.bridge_views`](../reference/pathways/bridge_views.md) draws the bridge to scale, in plan and
in a section along each tray:

```pycon
>>> from ictdesign.pathways.bridge_views import drawing
>>> d = drawing(got.bridge)
```

<!-- output: d as cable-bridge.svg -->
![A plate across a cross fitting in plan, the backbone's cords dashed under it, the row's over it, and turning cords round a black spool at the corner; two sections show the plate at the top of the tray's sides and the cables that sweep up to it, and a table each side's fill](images/cable-bridge.svg)

The cables on top climb in an S-curve: they bend up off the tray's floor before the plate, as gently
as they bend over its edge.

## See what it changes

With the plate in, the two flows no longer add up. The middle of the fitting is as full as the fuller
tray:

```pycon
>>> # How full each part of the crossing is, before and after
>>> [(f.place, f.fill_pct) for f in got.before]
[('west', 22.81), ('east', 18.25), ('north', 21.91), ('south', 25.56), ('middle', 40.16)]
>>> [(f.side, f.place, f.fill_pct) for f in got.after]
[('over', 'west', 22.81), ('over', 'east', 18.25), ('over', 'south', 3.65), ('under', 'north', 21.91), ('under', 'south', 21.91)]
```

The trays on either side of the plate still carry every cable, so [their own fill](tray-branches.md)
has to be within its limit with or without a bridge.

The cables on top have no tray sides to hold them. They are given as much height as the tray is deep,
which is an assumption, and the plate is 3 mm thick, which is a placeholder. Take both from your
product, as [below](#put-a-makers-kit-on-it). With less height on top, the same crossing may not fit:

```pycon
>>> # Too little room over the plate, and it doesn't work
>>> low = propose(cross, flows, over_mm=60)
>>> low.works
False
>>> print(low.problems[0])
error (fill): Row 3: over the plate, at the west arm, 3,000 cables fill 57.9% against a limit of 50.0%.
```

## Put a maker's kit on it

[`pathways.bridge_kits`](../reference/pathways/bridge_kits.md) lists the kits one maker sells, from
[`tray_bridges.toml`](../reference/data/tray_bridges.md). They come in set pairs of tray widths, and
there is none for this crossing's 610 and 762 mm. One fits where a 457 mm row tray crosses a 610 mm
backbone tray:

```pycon
>>> from ictdesign.pathways.bridge_kits import kits_for
>>> # No kit is made for these widths, but one is for narrower trays
>>> kits_for(610, 762)
[]
>>> kit = kits_for(457, 610)[0]
>>> kit.part, kit.post_height_mm, kit.hole_pitch_mm
('RHXB600-450KIT', 75.0, 76.2)
>>> small = Cross("Row 4", row_width_mm=457, backbone_width_mm=610, depth_mm=152.4, radius_mm=305)
>>> fewer = [
...     Flow("Row cords", cords(1200), "west", "east"),
...     Flow("Backbone cords", cords(3000), "north", "south"),
...     Flow("Turning cords", cords(300), "west", "south"),
... ]
>>> # Build the bridge from the kit, and check its fill
>>> fitted = propose(small, fewer).bridge.with_kit(kit)
>>> max(f.fill_pct for f in fitted.fills())
30.93
>>> for problem in fitted.check():
...     print(problem)
warning (guide): Turning cords needs a bend of 30.0 mm radius and a post has 9.5 mm: lay it in a wider curve and don't pull it tight.
>>> d = drawing(fitted)
```

<!-- output: d as cable-bridge-kit.svg -->
![The kit's plate over a smaller cross fitting: its edges roll down a little way and stop, a thin post stands inside the curve of the turning cords, and the row's cords sweep over it in an S-curve below the tops of the posts](images/cable-bridge-kit.svg)

The cables on top may rise as high as the kit's posts. A post is thin, so it guides the cables round
the corner but doesn't protect their bend. The sheets give only the widths and the spacing of the
holes: `kit.estimated` says how the other sizes were worked out, so check them against the maker's
drawing before you order.

## Check a bridge of your own

Give `Bridge` the plate and the spools you have in mind. A spool has to be at least
as large as the largest of the least bend radii that turn round it:

```pycon
>>> from ictdesign.pathways.bridges import Bridge, Spool
>>> # A post in the wrong place is caught
>>> mine = Bridge(cross, got.bridge.flows, spools=[Spool(-400, 325, 20)])
>>> for problem in mine.check():
...     print(problem)
error (bend): Turning cords turns from west to south round a spool of 20.0 mm radius: it needs at least 30.0 mm.
>>> # Let the library place the posts, and the list is empty
>>> mine.with_spools().check()
[]
```

It also checks each side's fill, that every cable and pulling head is low enough for its side, the
bend over the plate's edges, and that the spools fit in the fitting and leave the straight cables their
width.

## Find the congested crossings of any layout

`at_junctions` does the same at every tee and cross of a layout, from [the cables routed through
it](tray-routing.md):

```pycon
>>> from ictdesign.pathways.bridges import at_junctions
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Five cabinets, one at each end of the trays
>>> room = Layout(Floor("TR", rect(0, 0, 8000, 7000), ceiling_mm=3500))
>>> cabinets = {
...     "W": (700, 2500),
...     "E": (7300, 2500),
...     "N": (2500, 700),
...     "S": (2500, 6300),
...     "T": (5500, 6300),
... }
>>> for name, (x, y) in cabinets.items():
...     _ = room.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name=name), x, y)
>>> # Two trays that cross, and a branch. The row's tray has bridges fitted
>>> row = Pathway(
...     "Row",
...     ((400, 2500), (7600, 2500)),
...     457.2,
...     2600,
...     product="generic:basket-18x4",
...     fitted=("crossover-bridge",),
... )
>>> backbone = Pathway(
...     "Backbone", ((2500, 400), (2500, 6600)), 609.6, 2600, product="generic:basket-24x4"
... )
>>> branch = Pathway("Branch", ((5500, 2500), (5500, 6600)), 304.8, 2600, product="generic:basket-12x4")
>>> room.pathways += [row, backbone, branch]
>>> # The bundles that run through them
>>> plan = route_cables(
...     room,
...     [
...         Cable("Along the row", "W", "E", cords(900)),
...         Cable("Backbone", "N", "S", cords(1500)),
...         Cable("Turning", "W", "S", cords(200)),
...         Cable("Down the branch", "E", "T", cords(600)),
...     ],
... )
>>> # Where is a bridge worth it?
>>> for b in at_junctions(room, plan):
...     print(b.proposal.reason, [kit.part for kit in b.kits])
Two flows cross in Backbone at Row and fill its middle 30.8%: from 25% a bridge is worth a look. ['RHXB600-450KIT']
```

Nothing has to cross at the tee, so no bridge is proposed there.

Proposing changes nothing in the layout. To put bridges in, name `crossover-bridge` in a pathway's
`fitted`, as the row's tray has above. Every level tee and cross of that tray then gets one, in place of
any cover. It is drawn in the 3D model and its IFC export, and counted: a maker's kit where one is made
for the two widths, and otherwise a plate made to order.

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.assemblies import bom
>>> for quantity, unit, part, name, level in bom(room):
...     if "bridge" in name:
...         print(quantity, name)
1 Crossover bridge, Legrand Cablofil RHXB600-450KIT
1 Crossover bridge, tee, trays 457 and 305 mm wide, made to order
>>> # The model in 3D, without the room itself
>>> model = ifc_model(room, detail="fine")
>>> model.spaces = []
>>> d = model_view(model, azimuth_deg=30, elevation_deg=40, labels=False)
```

<!-- output: d as cable-bridges-fitted.svg -->
![Two wire trays that cross over a room's cabinets and one that branches off, with a plate on top of the cross and another on top of the tee](images/cable-bridges-fitted.svg)

## Find the congested crossings of a hall

[`planning.floor.pod_bridges`](../reference/planning/floor/pod_bridges.md) goes through every crossing of
a [hall plan with its cables laid](pods-and-trays.md#fill-the-trays):

```pycon
>>> from ictdesign.planning.floor.pod_bridges import add_bridges, bridges
>>> from ictdesign.planning.floor.pod_cables import PodCable, cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> from ictdesign.spaces.floor import Floor, Layout, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Plan a whole hall, and look for crossings that need a bridge
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=8, mdas=1)
>>> plan = fit_pods(Room(30_000, 26_000), sizes, racks).best
>>> hall = plan.place(
...     Layout(Floor("Hall", rect(0, 0, 30_000, 26_000), ceiling_mm=4000)),
...     Rack(rack_type("generic-cabinet-42u-600x1070")),
... )
>>> cord = TrayAssembly("MPO cord", cords(1))
>>> laid = cabling(
...     plan,
...     hall,
...     [
...         PodCable(cord, "R*", "R*", 9),
...         PodCable(cord, "NET", "MDA-A-*", 18, within="hall"),
...     ],
... )
>>> # One bridge for each crossing that is full enough
>>> found = bridges(laid)
>>> for b in found:
...     print(b.name, b.proposal.before[-1].fill_pct, b.proposal.works)
Corridor 1 at Rows 9 and 10 35.83 True
Corridor 1 at Rows 5 and 6 28.82 True
Corridor 1 at Rows 11 and 12 28.82 True
>>> d = add_bridges(floor_plan(laid.layout, clearances=False, problems=False), found)
```

<!-- output: d as cable-bridges-in-a-hall.svg -->
![A small hall of rows either side of one corridor, with numbered marks where three rows cross the backbone tray](images/cable-bridges-in-a-hall.svg)

Each `proposal.bridge` can be drawn as above, and `kits` lists the kits made for its two trays.

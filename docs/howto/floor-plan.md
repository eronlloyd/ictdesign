---
index: 60
group: "Spaces and data halls"
summary: "the floor and its grids, spaces, a capacity study, rows of cabinets with their clearances checked, and a cabinet's plan, side and front views."
---

# Lay out a data hall

This recipe lays out a computer room with [`spaces.floor`](../reference/spaces/floor.md). It
starts with the floor, before any cabinet is placed. You set the floor's outline, keepouts, load
rating and grids, mark the functional spaces, and find how many cabinets fit. Then it places
rows of cabinets in hot and cold aisles, checks the layout and draws the plan. Last, it draws
one cabinet in plan, side, front and rear views with its clearances. The whole script is
[`examples/floor/data_hall.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/floor/data_hall.py).
For an overview first, read the [data hall design](../blog/posts/2026-12-07-data-hall-design.md)
post.

## The floor first

A `Floor` has an outline in millimeters, with x to the east and y to the south (north is up
the page). It also has keepouts, where nothing may stand, a `Structure` with its load rating,
and grids. The first `Grid` is the 600 mm tile grid. It is lettered and numbered so that a
rack's location reads as TIA-606 gives it: the tile under the rack's front right corner.

```pycon
>>> from ictdesign.spaces.floor import Floor, Grid, Keepout, Structure, rect
>>> # The room, a column in it, and what the floor carries
>>> floor = Floor(
...     "Data hall 1",
...     rect(0, 0, 19200, 13200),
...     keepouts=[Keepout("Column B-2", rect(6900, 6300, 600, 600), "column")],
...     structure=Structure(12.0, raised_floor_mm=600, tile_mm=600),
...     grids=(Grid(), Grid("Columns", pitch_mm=7200, pitch_y_mm=6600, kind="columns")),
... )
>>> # The whole floor, and what the column leaves of it
>>> floor.area_m2, floor.net_area_m2
(253.44, 253.08)
>>> # A point's name on each grid
>>> floor.grids[0].location(650, 1250), floor.grids[1].location(8000, 7000)
('AB03', 'B-2')
```

Electrical gear needs its NEC 110.26 working space kept clear. `working_space` gives it for a
voltage to ground and a condition, so you can add it to the floor as a keepout:

```pycon
>>> from ictdesign.spaces.clearances import clearance, working_space
>>> # The clear space the code asks for in front of live parts
>>> ws = working_space(277, condition=2)
>>> ws.front_mm, ws.width_mm
(1000.0, 762.0)
```

## Spaces, and how many cabinets fit

A `Space` marks a functional area with the names TIA-942 and TIA-569 use, such as an MDA,
HDA, ZDA, EDA, entrance room, telecommunications room or work area. `pack` fills a space with
rows of a cabinet in hot and cold aisle pairs. Each row's front sits on a tile edge, and the
rows avoid keepouts:

```pycon
>>> from ictdesign.spaces.floor import Layout, Space, pack
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Fill an area with rows, aisles and all
>>> eda = Space("eda", "Equipment distribution area", rect(4800, 0, 13500, 13200))
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> rows = pack(Layout(floor, [eda]), cabinet, clearance=clearance("generic-cold-aisle"), space=eda)
>>> [r.facing for r in rows[:2]], sum(r.count for r in rows)
(['south', 'north'], 108)
```

`floor_plan(layout, candidates=rows)` draws the study. This one is from the example script,
which adds the CRAH units and a PDU with its working space:

![A capacity study: rows of possible cabinet positions in the EDA](images/capacity.svg)

## Place rows and check them

`Layout.row` places cabinets side by side as one `RackGroup`, facing one way. Each rack carries
the fields NetBox organizes racks with: role, status, tenant, tags and facility ID. It can also
carry a clearance. `check` reports:

- a rack off the floor, on a keepout, or overlapping another rack;
- a clearance blocked by a rack or keepout, or running off the floor;
- a front not on a tile edge, or a row whose fronts are out of line;
- a rack outside its space, or one that straddles a tile seam;
- a rack heavier than the floor's rating over its footprint, or than a tile's concentrated or
  rolling load on each caster;
- a rack with no pathway over or under it;
- spaces that overlap without one nested in the other, or are smaller than `min_area_m2`;
- a space cabled from the wrong kind of space, or from none (the TIA-942 hierarchy);
- a perforated tile outside a cold aisle;
- a telecom pathway closer to a power pathway than `power_separation_mm`;
- rows across an aisle that do not start and end together.

`Problem.warning` marks advice, such as a tile seam, rather than a mistake.

```pycon
>>> from ictdesign.spaces.floor import RackGroup, RackRole
>>> # Or place each row yourself
>>> layout = Layout(floor, [eda])
>>> cold = clearance("generic-cold-aisle")
>>> row_a = layout.row(
...     [Rack(rack_type("generic-cabinet-42u-600x1070")) for _ in range(20)],
...     (5400, 2530),
...     facing="south",
...     group=RackGroup("row-a", "Row A"),
...     role=RackRole("server", "Server", "#6250d6"),
...     clearance=cold,
... )
>>> # The tile the first cabinet is on, and an empty list of problems
>>> layout.location(row_a[0]), layout.check()
('AJ06', [])
```

The example's full layout has an entrance room, an MDA row facing east, four rows in two cold
aisles, overhead ladder racks and an underfloor power run. The check flags the cabinets whose
rear clearance runs into a column or into the PDU's working space, and they are outlined in
red:

![A data hall floor plan with spaces, rows, aisles, pathways and clearances](images/data-hall.svg)

`save` writes the plan, in the format its name ends with:

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> floor_plan(layout).save("plan.svg")  # doctest: +SKIP
```

`floor_plan(layout, color_by="status")` colors racks by status instead of role, and
`show=layout.select(group="row-a")` draws only some of them. `labels="identifier"` names each
rack by its TIA-606 identifier, the floor's `code` and the grid location, such as `1DC.AJ06`.

The example also lays the same hall out with one mistake for each check: a ZDA cabled from the
entrance room, a perforated tile in a hot aisle, a busway 90 mm from a cable ladder, a battery
cabinet over the floor's ratings and a cabinet moved off the tile lines.

![The data hall with a mistake for each check, the racks concerned outlined in red](images/checks.svg)

## Spaces and the cabling hierarchy

A space's `served_by` names the space its cabling comes from, as TIA-942 arranges them: an EDA
from an HDA, a ZDA or the MDA; an HDA from the MDA or an IDA; the MDA from the entrance room,
or from a meet-me room (`meet-me-room`, MMR) where access providers and tenants cross-connect,
itself fed from the entrance room. `SERVED_BY` lists them. A space inside another, such as a ZDA in the EDA, gives it as `parent`.
`floor_plan(hierarchy=True)` draws an arrow from each space to the ones it serves:

```pycon
>>> # The rooms, and which one feeds which
>>> er = Space("entrance-room", "Entrance room", rect(0, 0, 4800, 3000))
>>> mda = Space("mda", "Main distribution area", rect(0, 3000, 4800, 7200), served_by=er)
>>> zda = Space("zda", "Zone 1", rect(9000, 600, 1200, 1200), parent=eda, served_by=er)
>>> # Two spaces are not cabled from where they should be
>>> [p.message for p in Layout(floor, [er, mda, eda, zda]).check()]  # doctest: +NORMALIZE_WHITESPACE
['Equipment distribution area (EDA) has no space it is cabled from.',
 'Zone 1 (ZDA) is cabled from Entrance room (ER), but ZDAs are cabled from HDA or MDA or IDA.']
```

![The spaces of the data hall, with arrows from the entrance room to the MDA and the MDA to the EDA](images/spaces.svg)

## Floor tiles, loads and airflow

`Structure` takes the slab's distributed rating and the access floor tiles' concentrated and
rolling loads, from their data sheets. `check` spreads each rack's weight (its rack type's and
its devices') over its casters and compares it with both tile ratings. `Layout.perforate()`
places perforated tiles in every cold aisle, in front of each rack, and `check` warns about any
that end up elsewhere.

## Pathways and cable routes

A `Pathway` is `overhead` or `underfloor`, and its `service` is `telecom` or `power`. An
overhead one hangs at 2700 mm unless you give its `elevation_mm`. `check` wants 304.8 mm clear
above it, so under a floor's default ceiling of 3000 mm a tray has to hang lower:

```pycon
>>> from ictdesign.spaces.floor import Pathway
>>> # A tray at the default height, then one where the check says
>>> small = Layout(Floor("Hall", rect(0, 0, 6000, 6000)))
>>> small.pathways.append(Pathway("Tray", ((500, 3000), (5500, 3000)), 300))
>>> [p.message for p in small.check()]
['Tray leaves 200 mm to the ceiling; keep 304.8 mm above it: lower it to 2595 mm, or raise the ceiling.']
>>> small.pathways[0] = Pathway("Tray", ((500, 3000), (5500, 3000)), 300, 2595)
>>> small.check()
[]
```

Set
`layout.power_separation_mm` to the separation your design keeps between them, and `check`
measures the gap in plan and in height. TIA-569 asks for separation but leaves the distance to
the design and the electrical code, so the library has no default.

[`spaces.routes`](../reference/spaces/routes.md) treats the telecom pathways as a network.
`drops(layout)` finds where each rack meets a pathway. `route(layout, a, b)` finds the shortest
route between two racks with its horizontal and vertical lengths, and `lengths(layout, to)`
gives the route from every rack to one, such as the MDA's, for a first estimate of cable
lengths:

```pycon
>>> from ictdesign.spaces.floor import Pathway
>>> from ictdesign.spaces.routes import route
>>> # Two cabinets with a tray above them
>>> lay = Layout(Floor("Room", rect(0, 0, 12000, 9600), grids=(Grid(),)))
>>> a = lay.place(cabinet, 1200, 1330)
>>> b = lay.place(cabinet, 6000, 1330)
>>> lay.pathways.append(Pathway("Tray", ((600, 1865), (9000, 1865)), 300, 2700))
>>> # The cable between them: across, up and down, and slack
>>> r = route(lay, a, b, slack_m=3)
>>> r.horizontal_m, r.vertical_m, r.length_m
(5.088, 1.4, 12.488)
```

The horizontal length is more than the 4.8 m between the cabinets' centers: at each end the
cable sweeps off the run across the tray, onto the waterfall and over its curve, as the
routing engine ([`routing`](../reference/routing.md)) traces it.

`floor_plan(routes=..., drops=True)` draws them, each with its length:

![Cable routes from the end of each row to MDA-01 through the ladders and the spine tray](images/routes.svg)

## Setting out

`floor_plan(dimensions=True)` dimensions each row from the west and north walls, for setting it
out on site:

![The data hall with each row dimensioned from the walls](images/dimensions.svg)

## Rows facing east and west

`capacity(facing="east")` finds rows that run north to south, and `pack(axis="y")` packs them
in hot and cold aisle pairs. Compare the two to choose the orientation of a hall:

![A capacity study with the rows running north to south](images/capacity-east-west.svg)

## To NetBox, and to CAD

`spaces.netbox.to_netbox(layout, site)` gives the layout as NetBox objects, ready for JSON:
locations for the floor and its spaces, rack roles, rack groups, rack types, racks and their
devices. Each rack keeps its place on the plan in custom fields (`plan_x_mm`, `plan_y_mm`,
`facing` and `grid_location`), and each location its outline and the space it is cabled from.
Custom field `part_id` holds the id of each space, row, rack and device, the same as its `data-id`
on the plan.
`from_netbox(data, floor)` builds the layout again. The module only shapes data, so send it
with pynetbox or the REST API.

`draw.dxf.to_dxf(floor_plan(layout))` writes the plan as DXF, with the `dxf` extra.

## One cabinet, every view

`rack_views` draws a cabinet's plan, left side, front, right side and rear on one sheet in
third-angle projection. The clearance zones are tinted and dimensioned, and the doors are drawn
swinging into them. `rack_plan`, `rack_side` and `rack_face` draw each view on its own.

```pycon
>>> from ictdesign.spaces.rack_views import rack_views
>>> # One cabinet from every side, with its clearances
>>> sheet = rack_views(cabinet, clearance("tia-569-rack-access"))
>>> [g.title for g in sheet.items if hasattr(g, "transform")]
['PLAN', 'LEFT SIDE', 'FRONT', 'RIGHT SIDE', 'REAR']
```

<!-- output: sheet as rack-views.svg -->
![The cabinet's five views drawn from the code: a plan with its front, rear and side access clearances tinted red, then the left side, front, right side and rear elevations, each with its clearance](images/rack-views.svg)

The clearances come from `data/clearances.toml`. That file has the TIA-569 front and rear
clearances, a generic cold-aisle layout, and NEC 110.26 working space by voltage and condition,
each with its source. Use `Clearance(...)` for your own values, and `union` to meet two at once.

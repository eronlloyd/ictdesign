# Place outlets and link them to the telecom room

Horizontal cabling runs from a patch panel in the telecommunications room to an outlet in a
work area. This recipe models one office floor with
[`cabling.horizontal`](../reference/cabling/horizontal.md). It places the outlets, checks them,
links each jack to its panel port (some through a consolidation point), estimates every cable's
length, and draws the plan and the schedules. Faceplates, mountings and the rules come from
[`outlets.toml`](../reference/data/outlets.md). The ANSI/TIA-568.1 limits are as
specifications reproduce them and still need validation.

## The floor and its spaces

A [`spaces.floor.Layout`](../reference/spaces/floor.md) holds the floor, its spaces and its
racks. Here there is one telecommunications room with a cabinet named after its grid tile, an
open office, two private offices and a conference room:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> tr = Space("telecommunications-room", "TR-2", rect(30000, 14000, 6000, 6000))
>>> lay = Layout(
...     Floor("Level 2", rect(0, 0, 36000, 20000)),
...     spaces=[
...         tr,
...         Space("work-area", "Open office", rect(0, 0, 24000, 14000)),
...         Space("work-area", "Office 201", rect(24000, 0, 6000, 7000)),
...         Space("work-area", "Office 202", rect(30000, 0, 6000, 7000)),
...         Space("work-area", "Conference", rect(0, 14000, 14000, 6000)),
...     ],
... )
>>> rack = lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 33000, 15500)

```

## Place the outlets

An `Outlet` is a faceplate at a point of the plan, with its jacks. Each jack has its media and,
once cabled, `link`: the panel port its cable lands on, as a TIA-606 port identifier, which is
also the label on the jack. A ceiling outlet for a wireless access point, a floor box and a
furniture outlet each take their mounting height from the faceplate's row:

```pycon
>>> from ictdesign.cabling.horizontal import ConsolidationPoint, Jack, Outlet, check
>>> ports = iter(range(1, 100))
>>> def jack(media="cat6a", cp=""):
...     return Jack(media, f"2TR.A01-40:{next(ports):02d}", cp=cp)
>>> lay.consolidation_points.append(ConsolidationPoint("CP-1", 12000, 7000, served_from="TR-2"))
>>> for i, x in enumerate((3000, 8000, 16000, 21000)):
...     lay.outlets.append(
...         Outlet(f"2-10{i}", x, 4500, faceplate="4-port-furniture", served_from="TR-2",
...                jacks=(jack(cp="CP-1"), jack(cp="CP-1")))
...     )
>>> lay.outlets += [
...     Outlet("2-AP1", 6000, 7000, faceplate="2-port-ceiling", use="wireless",
...            served_from="TR-2", jacks=(jack(), jack())),
...     Outlet("2-201", 24200, 3500, served_from="TR-2", jacks=(jack(), jack())),
...     Outlet("2-202", 35800, 3500, faceplate="1-port-wall", served_from="TR-2",
...            jacks=(jack(),)),
...     Outlet("2-301", 7000, 15500, faceplate="4-port-floor", served_from="TR-2",
...            jacks=(jack(), jack(), jack("os2"))),
... ]
>>> lay.outlets[4].mounting, lay.outlets[4].center_height_mm
('ceiling', None)
>>> lay.outlets[7].mounting, lay.outlets[7].center_height_mm
('floor', 0.0)

```

A ceiling outlet's height is the ceiling's, so `center_height_mm` is None and the schedule
reads the ceiling height from the space or the floor.

## Check them

`check` finds outlets off the floor or outside the space they name, tags and panel ports used
twice, outlets served from a space that isn't a telecommunications space, links over the
permanent link limit, consolidation point and MUTOA limits, and work areas with too few ports:

```pycon
>>> for p in check(lay):
...     print(p)
error (work-area): Work area Office 202 has 1 outlet ports; it needs at least 2.

```

Office 202 has a one-port faceplate; ANSI/TIA-568.1 asks for at least two outlet ports in
each work area, the first of them twisted pair of Category 5e or better.

## Draw the plan

[`floor_plan`](../reference/spaces/floor.md) draws each outlet as the TIA triangle with its
tag. A floor box gets a square around it, a ceiling outlet a ring, and a consolidation point is
a diamond marked CP. With `links=True` it also draws each link's estimated path:

```pycon
>>> plan = floor_plan(lay, links=True, title="Level 2 outlets and links")

```

<!-- output: plan as horizontal-cabling-plan.svg -->
![The Level 2 plan: four furniture outlets in the open office linked through consolidation point CP-1, a ceiling outlet for an access point, outlets in two private offices and a floor box in the conference room, each link drawn square across the ceiling to cabinet A01 in TR-2](images/horizontal-cabling-plan.svg)

## Estimate the lengths

`links` gives one link for each cabled jack: up from the outlet to the ceiling, square across
it (through the CP, if the jack names one) and down to the top of the rack that holds the panel,
with 3 m of slack in the room and 0.3 m at the outlet. Every length is an estimate until a route
through the pathways replaces it:

```pycon
>>> from ictdesign.cabling.horizontal import cable_schedule_csv, links
>>> lk = links(lay)[0]
>>> lk.outlet, lk.cp, lk.horizontal_m, lk.length_m
('2-100', 'CP-1', 41.835, 48.835)
>>> print(cable_schedule_csv(lay).splitlines()[0])
Cable,Outlet,Jack,Media,CP,Horizontal (m),Vertical (m),Slack (m),Length (m),Basis

```

## The schedules

`schedule_table` and `cable_schedule_table` give the outlet and horizontal cable schedules as
[`draw.sheets.Table`](../reference/draw/sheets.md)s to place on a sheet. `schedule_csv` and
`cable_schedule_csv` give the same rows as CSV.

```pycon
>>> from ictdesign.cabling.horizontal import cable_schedule_table, schedule_table
>>> from ictdesign.draw import Drawing
>>> outlets, cables = schedule_table(lay), cable_schedule_table(lay)
>>> sheet = Drawing(view=(-5, -5, max(outlets.width, cables.width) + 10,
...                       outlets.height() + cables.height() + 18))
>>> _ = sheet.add(*outlets.draw(0, 0), *cables.draw(0, outlets.height() + 8))

```

<!-- output: sheet as horizontal-cabling-schedules.svg -->
![The outlet schedule, one row per outlet with its space, faceplate, height, jacks and panel port labels, and the horizontal cable schedule, one row per cable with its outlet, jack, CP and estimated lengths](images/horizontal-cabling-schedules.svg)

---
index: 165
group: "Cabling and fiber"
summary: "faceplates and outlets with TIA-606 IDs, links to their patch panel ports, access points on their outlets, drops, sleeves and firestop, the entrance and bonding, and the schedules for each."
---

# Place outlets and link them to the telecom room

Horizontal cabling runs from a patch panel in the telecommunications room to an outlet in a
work area. This recipe models one office floor with
[`cabling.horizontal`](../reference/cabling/horizontal.md). It places the outlets, checks them,
links each jack to its panel port (some through a consolidation point), estimates every cable's
length, and draws the plan and the schedules. Faceplates, mountings and the rules come from
[`outlets.toml`](../reference/data/outlets.md). The ANSI/TIA-568.1 limits are as
specifications reproduce them and still need validation.

If the subject is new to you, start with the design guide [Designing a telecommunications
room](../resources/design-guides/telecom-room/index.md), which explains the ideas and works through
one floor.

## The floor and its spaces

A [`spaces.floor.Layout`](../reference/spaces/floor.md) holds the floor, its spaces and its
racks. Here there is one telecommunications room with a cabinet named after its grid tile, an
open office, two private offices and a conference room:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # The floor: the telecom room, an open office and more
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
>>> # The rack the cables end in
>>> rack = lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 33000, 15500)

```

## Place the outlets

An `Outlet` is a faceplate at a point of the plan, with its jacks. Each jack has its media and,
once cabled, `link`: the panel port its cable lands on, as a TIA-606 port identifier, which is
also the label on the jack. A ceiling outlet for a wireless access point, a floor box and a
furniture outlet each take their mounting height from the faceplate's row:

```pycon
>>> from ictdesign.cabling.horizontal import ConsolidationPoint, Jack, Outlet, check
>>> # Number the panel's ports as they are used
>>> ports = iter(range(1, 100))
>>> def jack(media="cat6a", cp=""):
...     return Jack(media, f"2TR.A01-40:{next(ports):02d}", cp=cp)
>>> # A box in the ceiling for the open office
>>> lay.consolidation_points.append(ConsolidationPoint("CP-1", 12000, 7000, served_from="TR-2"))
>>> # Four outlets, 5 m or more apart
>>> for i, x in enumerate((3000, 8000, 16000, 21000)):
...     lay.outlets.append(
...         Outlet(
...             f"2-10{i}",
...             x,
...             4500,
...             faceplate="4-port-furniture",
...             served_from="TR-2",
...             jacks=(jack(cp="CP-1"), jack(cp="CP-1")),
...         )
...     )
>>> # An access point, and outlets in the other rooms
>>> lay.outlets += [
...     Outlet(
...         "2-AP1",
...         6000,
...         7000,
...         faceplate="2-port-ceiling",
...         use="wireless",
...         served_from="TR-2",
...         jacks=(jack(), jack()),
...     ),
...     Outlet("2-201", 24200, 3500, served_from="TR-2", jacks=(jack(), jack())),
...     Outlet("2-202", 35800, 3500, faceplate="1-port-wall", served_from="TR-2", jacks=(jack(),)),
...     Outlet(
...         "2-301",
...         7000,
...         15500,
...         faceplate="4-port-floor",
...         served_from="TR-2",
...         jacks=(jack(), jack(), jack("os2")),
...     ),
... ]
>>> # How each outlet is mounted, and how high its middle is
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
>>> # One office has too few ports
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
>>> # The plan, with a line for each cable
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
>>> # One cable's length: along the floor plan, then in all
>>> lk = links(lay)[0]
>>> lk.outlet, lk.cp, lk.horizontal_m, lk.length_m
('2-100', 'CP-1', 41.835, 48.835)
>>> print(cable_schedule_csv(lay).splitlines()[0])
Id,Cable,Outlet,Jack,Media,CP,Horizontal (m),Vertical (m),Slack (m),Length (m),Basis

```

## The schedules

`schedule_table` and `cable_schedule_table` give the outlet and horizontal cable schedules as
[`draw.sheets.Table`](../reference/draw/sheets.md)s to place on a sheet. `schedule_csv` and
`cable_schedule_csv` give the same rows as CSV.

```pycon
>>> from ictdesign.cabling.horizontal import cable_schedule_table, schedule_table
>>> from ictdesign.draw import Drawing
>>> # Both schedules on one sheet
>>> outlets, cables = schedule_table(lay), cable_schedule_table(lay)
>>> sheet = Drawing(
...     view=(-5, -5, max(outlets.width, cables.width) + 10, outlets.height() + cables.height() + 18)
... )
>>> _ = sheet.add(*outlets.draw(0, 0), *cables.draw(0, outlets.height() + 8))

```

<!-- output: sheet as horizontal-cabling-schedules.svg -->
![The outlet schedule, one row per outlet with its space, faceplate, height, jacks and panel port labels, and the horizontal cable schedule, one row per cable with its outlet, jack, CP and estimated lengths](images/horizontal-cabling-schedules.svg)

## Place access points and devices

The devices the outlets serve come from [`cabling.devices`](../reference/cabling/devices.md).
A `Device` stands at a point of the plan, plugged into jacks of an outlet. Its type, from
[`devices.toml`](../reference/data/devices.md) or a `DeviceType` of your own, gives how many
cables it takes, its PoE class and where it mounts. An `AccessPoint`, from
[`network.wireless.wifi`](../reference/network/wireless/wifi.md), is a device whose type also
lists its radios ([`access_points.toml`](../reference/data/access_points.md)). An
`AccessSwitch` is a PoE switch in a rack of the floor:

```pycon
>>> from ictdesign.cabling.devices import AccessSwitch, Device
>>> from ictdesign.network.wireless.wifi import AccessPoint, access_point_type
>>> # What this kind of access point does, and the power class it asks for
>>> t = access_point_type("wifi6e-tri-band")
>>> t.standard, [(r.ghz, r.streams, r.eirp_dbm) for r in t.radios], t.pd_class
('IEEE 802.11ax', [('2.4', 2, 24.0), ('5', 4, 25.0), ('6', 2, 23.0)], 5)
>>> # A switch with 120 W to give, and what plugs in
>>> lay.switches.append(AccessSwitch("SW1", rack="A01", budget_w=120, pse="Type 3"))
>>> lay.devices += [
...     AccessPoint("AP-1", 6000, 7600, type="wifi6e-tri-band", outlet="2-AP1"),
...     Device("PH-1", 3700, 5900, type="ip-phone", outlet="2-100", jacks=(2,)),
...     Device("WS-1", 2300, 5900, type="workstation", outlet="2-100"),
...     Device("RDR-1", 24600, 6500, type="card-reader", outlet="2-201", jacks=(2,)),
...     Device("DSP-1", 7000, 19400, type="display-poe", outlet="2-301"),
... ]

```

Every type here is a generic planning row. Take a maker's figures, radios and antenna patterns
from its data sheet, as a type of your own.

## Patch them and budget the PoE

`services` follows each device's jack to its panel port and patches it to the next free port of
a switch in that rack, unless the device names its own switch and port. `poe_budget` then works
out each switch's budget with [`power.poe.budget`](../reference/power/poe.md), each cable as long
as its estimated link:

```pycon
>>> from ictdesign.cabling.devices import check as check_devices, poe_budget, services
>>> # Which panel port and switch port each device gets
>>> [(s.device, s.panel_port, s.switch_port) for s in services(lay)][:2]
[('AP-1', '2TR.A01-40:09', 1), ('PH-1', '2TR.A01-40:02', 2)]
>>> # How much power they ask for, and who goes without
>>> b = poe_budget(lay)["SW1"]
>>> b.demand_w, b.denied
(171.7, ('DSP-1 (SW1:5)',))
>>> for p in check_devices(lay):
...     print(p)
error (pse): Device DSP-1 asks for class 8; SW1's Type 3 ports give up to class 6.
error (budget): Switch SW1: PoE demand is 171.7 W against a 120 W budget; it would deny DSP-1 (SW1:5).

```

The display asks for Class 8, which only a Type 4 port gives, and it would push the switch over
its budget. A Type 4 switch with a larger budget clears both:

```pycon
>>> # A larger switch that gives more power to each port
>>> lay.switches[0] = AccessSwitch("SW1", rack="A01", budget_w=370, pse="Type 4")
>>> check_devices(lay)
[]

```

## Keep networks apart

Cameras, phones and staff computers often belong on networks of their own. Give a device its `network`, and
a switch the one its ports are on, with `port_networks` for the ports on another. A device then takes a free
port that suits it, and `check` finds one patched to the wrong network:

```pycon
>>> # A copy to try it on: staff ports, with the last eight for building systems
>>> split = lay.copy()
>>> split.switches[0].network = "Staff"
>>> split.switches[0].port_networks = {port: "Building" for port in range(41, 49)}
>>> for device in split.devices:
...     if device.tag == "RDR-1":
...         device.network = "Building"
>>> [(s.device, s.switch_port) for s in services(split) if s.device == "RDR-1"]
[('RDR-1', 41)]
>>> # Patch the card reader by hand, to a staff port
>>> reader = next(d for d in split.devices if d.tag == "RDR-1")
>>> reader.switch, reader.switch_port = "SW1", 7
>>> for p in check_devices(split):
...     print(p)
error (network): Device RDR-1 is on the network Building, but port 7 of SW1 is on Staff.

```

`check_networks` compares the networks with an address plan from
[`network.ipam`](../reference/network/ipam.md): each needs a subnet of the same name, with addresses for
every device on it:

```pycon
>>> from ictdesign.cabling.devices import check_networks, networks
>>> from ictdesign.network.ipam import Need, allocate
>>> # Who is on which network
>>> networks(split)
{'Building': ['RDR-1'], 'Staff': ['AP-1', 'PH-1', 'WS-1', 'DSP-1']}
>>> # An address plan that forgot the building systems
>>> addresses = allocate("10.2.0.0/24", [Need("Staff", hosts=40, vlan=10)])
>>> for p in check_networks(split, addresses):
...     print(p)
error (network): The address plan has no subnet for the network Building, which RDR-1 is on.

```

## Draw and schedule them

`floor_plan` draws an access point as a ring marked AP and any other device as a square marked
with its kind's letter, tethered to its outlet by a dashed line. The access point schedule, the
device schedule and the PoE budget are tables to place on a sheet, and each has a CSV form:

```pycon
>>> from ictdesign.cabling.devices import poe_table, schedule_table as device_table
>>> from ictdesign.network.wireless.wifi import schedule_table as ap_table
>>> # The plan, then the three tables on one sheet
>>> plan = floor_plan(lay, title="Level 2 devices")
>>> tables = [ap_table(lay), device_table(lay), poe_table(lay)]
>>> sheet = Drawing(
...     view=(-5, -5, max(t.width for t in tables) + 10, sum(t.height() + 8 for t in tables) + 10)
... )
>>> y = 0.0
>>> for table in tables:
...     _ = sheet.add(*table.draw(0, y))
...     y += table.height() + 8

```

<!-- output: plan as horizontal-devices-plan.svg -->
<!-- output: sheet as horizontal-devices-schedules.svg -->

![The Level 2 plan with an access point under ceiling outlet 2-AP1, a phone and a workstation at furniture outlet 2-100, a card reader in Office 201 and a display at the conference room floor box, each tethered to its outlet](images/horizontal-devices-plan.svg)

![The access point schedule with bands, streams, height, cables and switch port; the device schedule with each device's outlet, cables, switch ports, PoE class and draw; and the PoE budget of switch SW1](images/horizontal-devices-schedules.svg)

## Predict the Wi-Fi coverage

[`wifi.coverage`](../reference/network/wireless/wifi.md) reads the access points where they
stand on the plan. Every access point with a radio in the band radiates its planned power
through its integrated antenna from the ceiling (or the height it gives), and each cell of the
floor gets its best server. It returns the same
[`Coverage`](../reference/network/wireless/coverage.md) a DAS prediction does, so its shares,
margins and calibration work the same way. Walls from
[`materials`](../reference/network/wireless/materials.md) switch the model to multi-wall:

```pycon
>>> from ictdesign.network.wireless.heatmap import heat_layer
>>> from ictdesign.network.wireless.materials import Wall
>>> from ictdesign.network.wireless.wifi import coverage
>>> # A second access point
>>> lay.outlets.append(
...     Outlet(
...         "2-AP2",
...         18000,
...         7000,
...         faceplate="2-port-ceiling",
...         use="wireless",
...         served_from="TR-2",
...         jacks=(jack(), jack()),
...     )
... )
>>> lay.devices.append(AccessPoint("AP-2", 18000, 7600, type="wifi6e-tri-band", outlet="2-AP2"))
>>> # The walls the signal goes through
>>> walls = [
...     Wall((24000, 0), (24000, 14000), "plasterboard", thickness_m=0.1),
...     Wall((30000, 0), (30000, 7000), "plasterboard", thickness_m=0.1),
...     Wall((0, 14000), (30000, 14000), "concrete", thickness_m=0.15),
... ]
>>> # Signal over the floor, at two frequencies
>>> wifi5 = coverage(lay, "5 GHz", walls=walls)
>>> wifi6 = coverage(lay, "6 GHz", walls=walls)
>>> wifi5.model
'multi-wall (ITU-R P.525 plus ITU-R P.2040 walls)'
>>> # The share of the floor that is strong enough
>>> wifi5.share(-67.0), wifi6.share(-67.0), wifi6.servers()
(0.91, 0.71, {'AP-1': 264, 'AP-2': 456})
>>> heat = floor_plan(
...     lay,
...     coverage=heat_layer(wifi6, lay.floor.outline, threshold_dbm=-67, walls=walls, font=300),
...     title="Level 2 at 6 GHz",
... )

```

<!-- output: heat as horizontal-wifi-6ghz.svg -->
![The Level 2 plan at 6 GHz: strong coverage around AP-1 and AP-2 in the open office, weaker past the plasterboard into Office 201, and under -67 dBm in Office 202 and the telecom room behind the walls](images/horizontal-wifi-6ghz.svg)

Two access points cover 91% of the floor at -67 dBm or better at 5 GHz but only 71% at 6 GHz,
where the path and the walls lose more. The offices east of the open office need their own
access point. The levels are a prediction from generic planning types: calibrate them against a
survey, and take the radios and patterns of the access point you buy.

## Drops, sleeves and pull boxes

The cables leave the ceiling pathway and reach the outlets through the pieces in
[`pathways.drops`](../reference/pathways/drops.md), held in `layout.pathway_items`. A `Drop`
runs down a wall cavity, a conduit stub, surface raceway or a pole. A `Sleeve` is an opening
through a wall or the floor: a sleeve, slot, core or poke-through. `SurfaceRaceway` runs along
a wall where there is no cavity, and a `PullBox` is a pull point on a conduit pathway. Each
names the outlets whose cables it carries, so its fill follows the model. `check` holds them to
the limits in [`drops.toml`](../reference/data/drops.md):

```pycon
>>> from ictdesign.pathways.drops import Drop, PullBox, Sleeve, SurfaceRaceway
>>> from ictdesign.pathways.drops import check as check_pathway, schedule_table as pathway_table
>>> from ictdesign.spaces.floor import Pathway
>>> # A conduit with three bends
>>> conduit = ((24500, 15500), (24500, 8000), (30500, 8000), (30500, 2000), (33000, 2000))
>>> lay.pathways.append(
...     Pathway("C-1", conduit, width_mm=27, carrier="conduit", product="conduit:emt-27")
... )
>>> # Drops down the walls, and sleeves through them
>>> lay.pathway_items += [
...     Drop("D-201", 24200, 3500, outlets=("2-201",)),
...     Drop("D-202", 35800, 3500, outlets=("2-202",), kind="conduit", size=21),
...     Sleeve("S-1", 24000, 5000, diameter_mm=16, outlets=("2-201", "2-202"), rated=True),
...     Sleeve(
...         "PT-1",
...         7000,
...         15500,
...         kind="poke-through",
...         barrier="floor",
...         diameter_mm=76,
...         outlets=("2-301",),
...     ),
...     SurfaceRaceway("R-1", ((30200, 3500), (35800, 3500)), outlets=("2-202",)),
... ]
>>> # One sleeve is too full, and the conduit bends too much
>>> for p in check_pathway(lay):
...     print(p)
error (fill): Sleeve S-1 is 68 % full; the most is 40 %.
error (pull): Conduit C-1 runs 22 m with 270° of bends from C-1 start to C-1 end; put a pull box in so each section is at most 30 m and 180°.

```

The sleeve into Office 201 is too small for three cables, and the conduit has three 90° turns
between its ends. A larger sleeve and a pull box between the second turn and the third clear both.
The box goes on a straight stretch, not at a turn, so the cables still pull round an elbow, and
it is sized from its conduit when it is given no size of its own:

```pycon
>>> # A larger sleeve and a pull box, and the list is empty
>>> lay.pathway_items[2] = Sleeve(
...     "S-1", 24000, 5000, diameter_mm=27, outlets=("2-201", "2-202"), rated=True
... )
>>> lay.pathway_items.append(PullBox("PB-1", 30500, 5000, "C-1"))
>>> check_pathway(lay)
[]
>>> # The plan, and the pathways in a table
>>> plan = floor_plan(lay, title="Level 2 horizontal pathway")
>>> table = pathway_table(lay)
>>> sheet = Drawing(view=(-5, -5, table.width + 10, table.height() + 10))
>>> _ = sheet.add(*table.draw(0, 0))

```

<!-- output: plan as horizontal-pathway-plan.svg -->
<!-- output: sheet as horizontal-pathway-schedule.svg -->

![The Level 2 plan with the drops at outlets 2-201 and 2-202, the rated sleeve into Office 201, the poke-through under the conference room floor box, surface raceway along Office 202 and pull box PB-1 on conduit C-1](images/horizontal-pathway-plan.svg)

![The horizontal pathway schedule: each drop, sleeve, poke-through, raceway and pull box with its size, outlets, cables, length and fill](images/horizontal-pathway-schedule.svg)

## Firestop the rated barriers

A `RatedBarrier` from [`pathways.firestop`](../reference/pathways/firestop.md) is a fire-rated
wall along a line of the plan, or a floor over an area, with its hourly rating and construction.
`penetrations` finds every place the cabling passes through one: each pathway crossing a rated
wall, and each sleeve, slot, core or poke-through on a rated wall or floor. Each penetration
gets the UL firestop system category it needs from the barrier's construction and what passes
through ([`firestop.toml`](../reference/data/firestop.md)). You then pick a listed system of
that category with an F rating of at least the barrier's rating:

```pycon
>>> from ictdesign.pathways.firestop import RatedBarrier, penetrations
>>> from ictdesign.pathways.firestop import check as check_firestop
>>> from ictdesign.pathways.firestop import schedule_table as firestop_table
>>> # The walls that must stop a fire
>>> lay.barriers += [
...     RatedBarrier("Office 201 wall", ((24000, 0), (24000, 7000)), 1),
...     RatedBarrier("TR-2 wall", ((24000, 14000), (30000, 14000), (30000, 20000)), 2, "masonry"),
... ]
>>> # Every place a pathway goes through one
>>> for p in penetrations(lay):
...     print(p.tag, p.via, p.category, p.sleeve or "no opening")
FS-1 C-1 W-J-1xxx no opening
FS-2 S-1 W-L-3xxx S-1
>>> # The conduit has no sleeve there
>>> for p in check_firestop(lay):
...     print(p)
error (sleeve): C-1 crosses the 2 h TR-2 wall at (24500, 14000) with no sleeve or opening there.

```

The conduit leaves the telecom room through its masonry wall with no opening drawn. A sleeve
there, marked rated, gives the penetration its opening:

```pycon
>>> # Add one
>>> lay.pathway_items.append(Sleeve("S-2", 24500, 14000, diameter_mm=53, rated=True))
>>> check_firestop(lay)
[]
>>> # The plan, and the penetrations in a table
>>> plan = floor_plan(lay, title="Level 2 fire-rated barriers")
>>> table = firestop_table(lay)
>>> sheet = Drawing(view=(-5, -5, table.width + 10, table.height() + 10))
>>> _ = sheet.add(*table.draw(0, 0))

```

<!-- output: plan as horizontal-firestop-plan.svg -->
<!-- output: sheet as horizontal-firestop-schedule.svg -->

![The Level 2 plan with the rated Office 201 wall and the masonry TR-2 wall drawn as dashed red bands with their hourly ratings, and the firestop penetrations FS-1 and FS-2 marked as diamonds](images/horizontal-firestop-plan.svg)

![The firestop schedule: each penetration with its barrier, rating, location, what passes, the UL system category and the least F rating](images/horizontal-firestop-schedule.svg)

## Bond the telecom room

The room's bonding goes on the same plan, with the busbars and conductors of
[`spaces.bonding`](../reference/spaces/bonding.md) held in `layout.bonding`. A `Busbar` is the
room's PBB or SBB; a `Bond` runs from it to a rack (a rack bonding conductor, RBC), a tray or
conduit, the panelboard, building steel or up the riser as the bonding backbone (TBB).
`plan_check` finds what the room holds that has no bond. J-hooks and PVC conduit need none:

```pycon
>>> from ictdesign.spaces.bonding import Bond, Busbar, plan_check, rooms
>>> from ictdesign.spaces.bonding import schedule_table as bonding_table
>>> # The runway, the busbar and the first two bonds
>>> lay.pathways.append(Pathway("RW-1", ((30000, 17200), (36000, 17200)), width_mm=300))
>>> lay.bonding += [
...     Busbar("SBB-2", 30800, 19600, panel=True),
...     Bond("BC-1", "tbb", "SBB-2", "TBB-1", "3/0", points=((30300, 19600),), rise_m=4),
...     Bond("BC-2", "rbc", "SBB-2", "A01", points=((33300, 19600),)),
... ]
>>> # What is still not bonded
>>> for p in plan_check(lay):
...     print(p)
error (bond): TR-2: bond RW-1 to SBB-2 (6 AWG min).
error (bond): TR-2: bond the panelboard's ACEG bus to SBB-2 (6 AWG min).

```

The runway over the cabinet and the panelboard that serves the room still need their bonds.
With them, the room is clean, and `rooms` gives the rows that
[`spaces.bonding.bonding_report`](bonding.md) sizes for the whole building:

```pycon
>>> # Bond both, and the list is empty
>>> lay.bonding += [
...     Bond("BC-3", "pathway", "SBB-2", "RW-1", points=((31500, 19600),)),
...     Bond("BC-4", "panel", "SBB-2", "Panel L2A", points=((30800, 18800), (30200, 18800))),
... ]
>>> plan_check(lay)
[]
>>> # The room as other checks see it
>>> [(r.name, r.busbar, r.racks, r.racks_bonded) for r in rooms(lay)]
[('TR-2', 'SBB', 1, 1)]
>>> # The plan, and the bonds in a table
>>> plan = floor_plan(lay, title="Level 2 bonding")
>>> table = bonding_table(lay)
>>> sheet = Drawing(view=(-5, -5, table.width + 10, table.height() + 10))
>>> _ = sheet.add(*table.draw(0, 0))

```

<!-- output: plan as horizontal-bonding-plan.svg -->
<!-- output: sheet as horizontal-bonding-schedule.svg -->

![The Level 2 plan with busbar SBB-2 in the telecom room and its bonds in dashed green: the TBB up the riser, the rack bonding conductor to cabinet A01, the bond to runway RW-1 and the panelboard bond, each marked with its size](images/horizontal-bonding-plan.svg)

![The bonding schedule: busbar SBB-2, then each bond with its kind, what it bonds, its size and its length](images/horizontal-bonding-schedule.svg)

## Bring the services in

The access providers' cables reach the building on the ground floor, in the entrance room.
[`spaces.entrance`](../reference/spaces/entrance.md) models them on that floor's plan, in
`layout.entrance`: each `EntranceConduit` from the point of entrance at the wall, the
`EntranceCable` in it, the `Protector` a cable with metal in it ends at, and each provider's
`Demarc`. `check` holds them to [`entrance.toml`](../reference/data/entrance.md), and to the
bonding of the room:

```pycon
>>> from ictdesign.spaces.entrance import Demarc, EntranceCable, EntranceConduit, Protector
>>> from ictdesign.spaces.entrance import check as check_entrance
>>> from ictdesign.spaces.entrance import schedule_table as entrance_table
>>> # The room where the outside cables come in
>>> er = Space("entrance-room", "ER-1", rect(0, 14000, 6000, 6000))
>>> level1 = Layout(Floor("Level 1", rect(0, 0, 36000, 20000)), spaces=[er])
>>> level1.entrance += [
...     EntranceConduit("EC-1", ((0, 16000), (3000, 16000)), provider="Telco"),
...     EntranceConduit("EC-2", ((0, 17000), (3000, 17000)), provider="Fiber co"),
...     EntranceCable("OSP-1", "Telco", "copper", "EC-1", od_mm=40, end="PR-1", pairs=100),
...     EntranceCable("OSP-2", "Fiber co", "fiber", "EC-2", od_mm=15, end="DM-2"),
...     Protector("PR-1", 3800, 15200, "Telco", pairs=100),
...     Demarc("DM-1", 3800, 16600, "Telco"),
...     Demarc("DM-2", 3800, 18000, "Fiber co"),
... ]
>>> level1.bonding.append(Busbar("PBB", 5200, 19500, role="PBB"))
>>> # No spare conduit, and a protector with no bond
>>> for p in check_entrance(level1):
...     print(p)
warning (spare): 0 spare entrance conduits; keep at least 1 empty.
error (bond): Protector PR-1 has no bond to a busbar.

```

A third conduit, kept empty for growth, and a short bond from the protector to the room's
primary busbar clear both:

```pycon
>>> # Add both
>>> level1.entrance.append(EntranceConduit("EC-3", ((0, 18500), (3000, 18500)), spare=True))
>>> level1.bonding.append(Bond("BC-1", "equipment", "PBB", "PR-1", points=((5200, 15200),)))
>>> check_entrance(level1)
[]
>>> # The plan, and the entrance in a table
>>> plan = floor_plan(level1, title="Level 1 entrance room")
>>> table = entrance_table(level1)
>>> sheet = Drawing(view=(-5, -5, table.width + 10, table.height() + 10))
>>> _ = sheet.add(*table.draw(0, 0))

```

<!-- output: plan as horizontal-entrance-plan.svg -->
<!-- output: sheet as horizontal-entrance-schedule.svg -->

![The Level 1 plan with three entrance conduits into the entrance room, the spare one dashed, protector PR-1 bonded to the PBB, and the demarcation points DM-1 and DM-2](images/horizontal-entrance-plan.svg)

![The entrance schedule: each entrance conduit with its size and fill, each cable with its media, length inside the building and where it ends, the protector and the demarcation points](images/horizontal-entrance-schedule.svg)

## Serve a floor from an enclosure

A small floor needs no telecom room of its own: a wall-mount telecommunications enclosure (TE)
can serve it, cabled from the room below. An `Enclosure` from
[`cabling.enclosures`](../reference/cabling/enclosures.md), of a type in
[`enclosures.toml`](../reference/data/enclosures.md), counts the jacks of the outlets it serves
against its ports. A zone distribution area (ZDA) enclosure counts them the same way, and a
fiber splice closure counts its splices against its trays:

```pycon
>>> from ictdesign.cabling.enclosures import Enclosure
>>> from ictdesign.cabling.enclosures import check as check_enclosures
>>> from ictdesign.cabling.enclosures import schedule_table as enclosure_table
>>> from ictdesign.cabling.splices import FiberCable, SplicePlan
>>> # A small floor served from a cabinet, not a room
>>> te = Space("telecommunications-enclosure", "TE-3", rect(17000, 0, 1000, 600))
>>> level3 = Layout(
...     Floor("Level 3", rect(0, 0, 18000, 8000)),
...     spaces=[te, Space("work-area", "Studio", rect(0, 0, 17000, 8000))],
... )
>>> # Thirty outlets in three rows
>>> level3.outlets += [
...     Outlet(
...         f"3-{i:03d}",
...         1500 + (i % 10) * 1500,
...         2000 + (i // 10) * 2500,
...         faceplate="4-port-wall",
...         served_from="TE-3",
...         jacks=(Jack(), Jack(), Jack()),
...     )
...     for i in range(20)
... ]
>>> # Splice 12 fibers of the riser to the cabinet's own cable
>>> riser, local = FiberCable("BB-3", 24), FiberCable("TE-3 FO", 12)
>>> fiber = SplicePlan([riser], [local])
>>> fiber.join(riser, 1, local, 1, count=12)
>>> level3.enclosures += [
...     Enclosure("TE-3", 17500, 300, "te-wall-6u", served_from="TR-2"),
...     Enclosure("SC-3", 17500, 1200, "wall-splice-48", plan=fiber),
... ]
>>> # The cabinet has too few ports
>>> for p in check_enclosures(level3):
...     print(p)
error (ports): TE-3 serves 60 jacks; the Wall-mount TE cabinet, 6U has 48 ports.

```

Sixty jacks don't fit one 48-port panel. The 12U cabinet, with two, takes them with room to
grow:

```pycon
>>> # Take the next size
>>> level3.enclosures[0] = Enclosure("TE-3", 17500, 300, "te-wall-12u", served_from="TR-2")
>>> check_enclosures(level3)
[]
>>> # The plan, and the enclosures in a table
>>> plan = floor_plan(level3, title="Level 3 served from a TE")
>>> table = enclosure_table(level3)
>>> sheet = Drawing(view=(-5, -5, table.width + 10, table.height() + 10))
>>> _ = sheet.add(*table.draw(0, 0))

```

<!-- output: plan as horizontal-enclosure-plan.svg -->
<!-- output: sheet as horizontal-enclosure-schedule.svg -->

![The Level 3 plan with twenty three-port outlets in the studio, served from the 12U TE-3 on the east wall, using 60 of its 96 ports, and splice closure SC-3 beside it with 12 of its 48 splices](images/horizontal-enclosure-plan.svg)

![The enclosure schedule: TE-3 with 60 of 96 ports used, served from TR-2, and SC-3 with 12 of 48 splices](images/horizontal-enclosure-schedule.svg)

## Size the rooms

Each telecommunications room is sized for the floor area it serves: the work areas that name it
as `served_by`, or that hold an outlet served from it.
[`spaces.sizing`](../reference/spaces/sizing.md) holds a TR to the least inside dimensions for
that area, and to the most one room may serve, from
[`room_sizing.toml`](../reference/data/room_sizing.md). An equipment or entrance room is held to
its least area, and a TE to the most floor it may serve. TR-2 is large enough for Level 2:

```pycon
>>> from ictdesign.spaces.sizing import check as check_sizing
>>> from ictdesign.spaces.sizing import schedule_table as sizing_table
>>> # An empty list: every room is large enough
>>> check_sizing(lay)
[]

```

A floor of the same size with nothing naming its one closet is served whole, and a closet of
3 m by 2.5 m is too small for it. `floor_plan(sizing=True)` outlines the room and says what it
needs:

```pycon
>>> # A floor whose room is too small for it
>>> level4 = Layout(
...     Floor("Level 4", rect(0, 0, 36000, 20000)),
...     spaces=[Space("telecommunications-room", "TR-4", rect(33000, 17500, 3000, 2500))],
... )
>>> for p in check_sizing(level4):
...     print(p)
error (size): TR-4 is 3 m x 2.5 m; a TR serving 720 m² is at least 3 m x 2.8 m.
>>> # The plan, and the sizes in a table
>>> plan = floor_plan(level4, sizing=True, title="Level 4 room sizing")
>>> table = sizing_table(level4)
>>> sheet = Drawing(view=(-5, -5, table.width + 10, table.height() + 10))
>>> _ = sheet.add(*table.draw(0, 0))

```

<!-- output: plan as horizontal-sizing-plan.svg -->
<!-- output: sheet as horizontal-sizing-schedule.svg -->

![The Level 4 plan with closet TR-4 in the corner outlined in red and marked too small, needing 3 m by 2.8 m](images/horizontal-sizing-plan.svg)

![The room sizing table: TR-4, 3 m by 2.5 m, serving 720 m², needing 3 m by 2.8 m](images/horizontal-sizing-schedule.svg)

## Label everything

Every element on the plan takes a label. [`cabling.labels`](../reference/cabling/labels.md)
gives each its ANSI/TIA-606 identifier, after a `prefix` such as a floor code if you give one. A
jack and its cable carry the panel port the cable lands on, and every other element carries its
tag. A cable, conductor, pathway or sleeve is labeled at both ends, and a firestop penetration on
both sides of its barrier, with its system category. `check` finds two elements with the same
label, a jack with no cable to label, and text a printer may not take. `label_csv` writes them all for the label
printer. Its first column is the element's id ([`spaces.keys`](../reference/spaces/keys.md)), which
the plan's SVG has as `data-id` and every `schedule_csv` on this page has as `Id` too, so a label, a
row and a symbol can be matched:

```pycon
>>> from ictdesign.cabling.labels import check as check_labels
>>> from ictdesign.cabling.labels import label_csv, label_table
>>> # An empty list: every label is unique and in order
>>> check_labels(lay)
[]
>>> # The labels to print
>>> for line in label_csv(lay).splitlines()[:5]:
...     print(line)
Id,Label,Kind,Element,Copies,X (mm),Y (mm)
outlet:2-100,2-100,outlet,2-100,1,3000,4500
outlet:2-100/jack:1,2TR.A01-40:01,jack,2-100 jack 1,1,3000,4500
cable:2TR.A01-40:01,2TR.A01-40:01,cable,2-100 jack 1,2,3000,4500
outlet:2-100/jack:2,2TR.A01-40:02,jack,2-100 jack 2,1,3000,4500
>>> # The same as a table
>>> table = label_table(lay)
>>> sheet = Drawing(view=(-5, -5, table.width + 10, table.height() + 10))
>>> _ = sheet.add(*table.draw(0, 0))

```

<!-- output: sheet as horizontal-labels.svg -->

![The label schedule for Level 2: each outlet, jack and cable, the consolidation point, the pathways, sleeves and drops, the firestop penetrations, the busbar and bonds and the devices, with the copies each takes](images/horizontal-labels.svg)

## Stack the backbone risers

The backbone reaches TR-2 from the entrance room through a riser, a sleeve through each floor
slab. A [`spaces.backbone.Riser`](../reference/spaces/backbone.md) marks where a riser pathway
passes through a floor, in `layout.risers`. `plan_check` finds a riser that doesn't stand over
the one below it, and `building` turns the floors' plans into the building's backbone, with
each riser pathway running from the lowest floor with a riser to the highest, for the
[backbone check](backbone.md):

```pycon
>>> from ictdesign.spaces.backbone import BackboneCable, Riser, building, plan_check
>>> from ictdesign.spaces.backbone import backbone_report
>>> from ictdesign.spaces.backbone import schedule_table as backbone_table
>>> # The same sleeve on two floors, but not in line
>>> level1.risers.append(Riser("R-1", 5500, 19500, "SLV-A"))
>>> lay.risers.append(Riser("R-2", 30500, 19500, "SLV-A"))
>>> for p in plan_check([level1, lay]):
...     print(p)
error (align): R-2 on Level 2 is 25000 mm off R-1 on Level 1, below it on SLV-A.

```

The entrance room is at the other end of the building from TR-2, so the riser rises in a
telecom room under TR-2. A horizontal backbone from the entrance room feeds it, in conduit
under the Level 1 ceiling:

```pycon
>>> # Move the lower one under the upper one
>>> level1.spaces.append(Space("telecommunications-room", "TR-1", rect(30000, 14000, 6000, 6000)))
>>> level1.risers[0] = Riser("R-1", 30500, 19500, "SLV-A")
>>> plan_check([level1, lay])
[]
>>> # The building: its floors, and the cables between them
>>> hq = building(
...     "HQ",
...     [level1, lay],
...     [
...         BackboneCable(
...             "BB-1",
...             "ER-1",
...             "TR-1",
...             "smf-os2",
...             48,
...             32,
...             od_mm=13,
...             a_panel="1ER.A01-42",
...             b_panel="1TR.A01-42",
...         ),
...         BackboneCable(
...             "BB-2",
...             "TR-1",
...             "TR-2",
...             "smf-os2",
...             24,
...             8,
...             ("SLV-A",),
...             od_mm=12,
...             a_panel="1TR.A01-41",
...             b_panel="2TR.A01-42",
...         ),
...     ],
... )
>>> # The floors the sleeve joins
>>> [(p.name, p.floors) for p in hq.pathways]
[('SLV-A', (1, 2))]
>>> backbone_report(hq).problems
()
>>> # The plan, and the backbone in a table
>>> plan = floor_plan(level1, title="Level 1 entrance room and riser")
>>> table = backbone_table(hq)
>>> sheet = Drawing(view=(-5, -5, table.width + 10, table.height() + 10))
>>> _ = sheet.add(*table.draw(0, 0))

```

<!-- output: plan as horizontal-riser-plan.svg -->
<!-- output: sheet as horizontal-backbone-schedule.svg -->

![The Level 1 plan with the entrance room in the west corner and riser R-1 in TR-1 at the east end, under TR-2](images/horizontal-riser-plan.svg)

![The backbone cable schedule: BB-1 from the entrance room to TR-1 and BB-2 up riser SLV-A to TR-2, each with the panels it lands on](images/horizontal-backbone-schedule.svg)

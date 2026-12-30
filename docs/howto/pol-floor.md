---
index: 155
group: "Networks and PON"
summary: "ONTs at the work areas or in zones, splitters and attenuators in the room, PoE from the ONTs, and the floor's switched LAN compared with it option by option."
---

# Plan a passive optical LAN on one floor

This recipe takes one office floor and plans its LAN two ways. The first is a passive
optical LAN (POL): an OLT and splitters in the telecommunications room, single-mode fiber
out to ONTs at the work areas, and short copper from each ONT to its outlets. The second is
the usual switched LAN, with access switches in the room and a copper cable to every jack.
Then the two are compared the way a sweep compares options. Each step uses
[`network.pon.pol`](../reference/network/pon/pol.md).

!!! warning "Planning values"

    The ONT, OLT and switch sizes in [`data/pol.toml`](../reference/data/pol.md) are typical
    of the products APOLAN members publish, each one marked needs validation. So is the PoE
    a device draws on each outlet use. For a design, use the data sheets of the products the
    project names.

## The floor

Level 4 is 60 by 30 m. The telecommunications room is on the west wall, with twelve
offices along the north side and an open office below them. Each office has a two-port
data outlet and a phone. The open office has 32 floor boxes of two jacks each. Six ceiling
access points and four cameras in the corners make 66 outlets and 110 copper jacks. The
outlets come from [`cabling.horizontal`](../reference/cabling/horizontal.md), on a
[`spaces.floor`](../reference/spaces/floor.md) layout:

```pycon
>>> from ictdesign.cabling.horizontal import Jack, Outlet, check
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> # A floor with its telecom room, twelve offices and an open office
>>> tr = Space("telecommunications-room", "TR-4", rect(0, 12000, 6000, 6000))
>>> offices = [
...     Space("work-area", f"Office 4{i:02}", rect(6000 + 4500 * i, 0, 4500, 6000)) for i in range(12)
... ]
>>> open_office = Space("work-area", "Open office", rect(6000, 9000, 54000, 21000))
>>> lay = Layout(Floor("Level 4", rect(0, 0, 60000, 30000)), spaces=[tr, *offices, open_office])
>>> # Two outlets in each office
>>> for i in range(12):
...     x = 8250 + 4500 * i
...     lay.outlets.append(Outlet(f"4{i:02}-A", x, 150, served_from="TR-4"))
...     lay.outlets.append(
...         Outlet(
...             f"4{i:02}-P",
...             x + 1500,
...             150,
...             faceplate="1-port-wall",
...             jacks=(Jack(),),
...             use="voice",
...             served_from="TR-4",
...         )
...     )
>>> # Thirty-two desks in the open office
>>> for row in range(4):
...     for col in range(8):
...         lay.outlets.append(
...             Outlet(
...                 f"D{row}{col}",
...                 9000 + 6000 * col,
...                 12000 + 4500 * row,
...                 faceplate="4-port-floor",
...                 space="Open office",
...                 served_from="TR-4",
...             )
...         )
>>> # Access points and cameras in the ceiling
>>> ceiling = [
...     (
...         "AP",
...         "wireless",
...         (15000, 3000),
...         (33000, 3000),
...         (51000, 3000),
...         (15000, 19500),
...         (33000, 19500),
...         (51000, 19500),
...     ),
...     ("CAM", "security", (7000, 8000), (59000, 8000), (7000, 29000), (59000, 29000)),
... ]
>>> for prefix, use, *points in ceiling:
...     for k, (x, y) in enumerate(points, 1):
...         lay.outlets.append(
...             Outlet(
...                 f"{prefix}-{k}",
...                 x,
...                 y,
...                 faceplate="2-port-ceiling",
...                 jacks=(Jack(),),
...                 use=use,
...                 served_from="TR-4",
...             )
...         )
>>> # No problems; the outlets and jacks to serve
>>> check(lay), len(lay.outlets), sum(len(o.jacks) for o in lay.outlets)
([], 66, 110)

```

## A POL with an ONT at every work area

`plan` puts the copper jacks of each work area on as few ONTs of one type as hold them. A
wall ONT has eight ports, all with PoE, and 120 W to give. It stands at its work area's
first outlet, and the rest of the work area's outlets get copper from it. The splitters
go in the room, one per OLT port:

```pycon
>>> from ictdesign.network.pon import pol
>>> # Serve the floor with fiber, and a small terminal near the outlets
>>> p = pol.plan(lay, ont="wall-8", pon_class="xgs-pon-n1")
>>> len(p.onts), p.splitters, p.olts, p.problems
(23, 1, 1, ())
>>> # One terminal: the outlets it serves, and its fiber
>>> o = p.onts[1]
>>> o.name, o.space, o.outlets, o.fiber_m
('ONT-02', 'Office 401', ('401-A', '401-P', 'AP-1'), 30.4)
>>> # What each of its ports feeds: copper and power
>>> [(q.outlet, q.copper_m, q.draw_w) for q in o.ports]
[('401-A', 0.0, 0.0), ('401-A', 0.0, 0.0), ('401-P', 6.9, 6.49), ('AP-1', 7.9, 25.5)]
>>> # The power it gives, and the power it takes
>>> o.poe.demand_w, o.input_w
(36.7, 48.7)

```

The first access point is over Office 401, so its copper comes from the office's
ONT. The cameras in the corridors are in no work area, so each gets an ONT of its own.

The fiber in a building is short, so an XGS-PON class N1 path under a 1:32 split loses less
than the class's 14 dB minimum, and the ONTs nearest the room could overload. `plan` puts the
smallest whole-dB fixed attenuator on each OLT port that clears both. On G-PON class B+,
whose minimum is 13 dB, the same floor needs none:

```pycon
>>> # The attenuator each kind of network needs on a floor this small
>>> p.pads_db, pol.plan(lay, ont="wall-8", pon_class="gpon-b-plus").pads_db
((1.0,), (0.0,))

```

The OLT port's ODN is an ordinary [`Odn`](../reference/network/pon/odn.md), so
[`split_plan`](../reference/network/pon/draw.md) draws it like any other:

```pycon
>>> from ictdesign.network.pon import split_plan
>>> # Every split and loss, drawn
>>> d = split_plan(p.odns[0], pon_class="xgs-pon-n1")
>>> d.title
'Split plan, XGS-PON class N1: worst ONT ONT-12, 23.9 dB'

```

<!-- output: d as pol-split-plan.svg -->
![The split plan of the floor's one OLT port: a 1:32 splitter with its 1 dB pad in TR-4, then 23 ONTs, each with its fiber length and loss, the one that loses most in red](images/pol-split-plan.svg)

## Draw its PON tree and loss ladders

[`to_site_pon`](../reference/network/pon/pol.md) carries the plan over to the site model as
a building holding the floor, with a PON on it. The OLT and splitter stand in the room, the
splitter patched to its OLT port with that port's pad. Each ONT stands in its work area, fed
over its own fiber of the plan's length, and each corridor camera's ONT gets a small space
of its own. The budgets come out the same as the plan's, and the PON's drawings from
[outside plant](outside-plant.md#draw-the-pons-tree-loss-ladders-and-fibers) work on it:

```pycon
>>> from ictdesign.network.pon.osp import budgets, check
>>> from ictdesign.network.pon.osp_views import loss_ladder, pon_tree
>>> # The same network as a passive network on a site
>>> site, pon = pol.to_site_pon(lay, p)
>>> check(site, pon)
[]
>>> # The loss is the same either way
>>> budgets(site, pon)["ONT-02"].max_loss_db == p.onts[1].optical.max_loss_db
True
>>> d = pon_tree(site, pon)

```

<!-- output: d as pol-pon-tree.svg -->
![The floor's PON tree: OLT-1 port 1 in TR-4, its 1:32 splitter with the 1 dB pad, and the 23 ONTs under it, each with its fiber length and margin](images/pol-pon-tree.svg)

The loss ladder of one ONT shows the pad as its own step, between the OLT port and the
splitter:

```pycon
>>> d = loss_ladder(site, pon, "ONT-02")

```

<!-- output: d as pol-loss-ladder.svg -->
![The loss ladder of ONT-02: the OLT port's connector, the 1 dB attenuator, the splices and connectors at the splitter, the 1:32 split, 30.4 m of fiber to Office 401 and the cable margin, each step with its running total](images/pol-loss-ladder.svg)

## Too little PoE

A desktop ONT has four ports and gives PoE on two of them, with 30 W in all. Put one on
every work area and the access points overload the ONTs they share:

```pycon
>>> # A smaller terminal lacks ports and power
>>> desk = pol.plan(lay, ont="desktop-4")
>>> sorted({x.kind for x in desk.problems})
['poe', 'ports']
>>> print(desk.problems[0].message)
ONT-02: PoE demand is 36.7 W against a 30 W budget; the ONT would deny AP-1:1.

```

## Zone cabling

Zone cabling groups the outlets by squares of the plan instead of by work area. With
`zone_mm=15000`, a 24-port zone ONT in an enclosure in the ceiling at the middle of each
square serves the outlets around it. That takes eight fibers to the room instead of 23:

```pycon
>>> # Or one large terminal for each zone of the ceiling
>>> z = pol.plan(lay, ont="enclosure-24", zone_mm=15000)
>>> [(o.space, len(o.ports)) for o in z.onts]
[('Zone 1.1', 9), ('Zone 2.1', 16), ('Zone 3.1', 16), ('Zone 4.1', 16), ('Zone 1.2', 7), ('Zone 2.2', 19), ('Zone 3.2', 13), ('Zone 4.2', 14)]
>>> z.problems
()

```

## The switched LAN

`switched` runs a copper cable from the room to every jack and fills 48-port PoE access
switches with them. It flags any jack farther from the room than the 90 m permanent link
allows, which would need another telecommunications room:

```pycon
>>> # The same floor with switches and copper
>>> s = pol.switched(lay)
>>> s.switches, len(s.cables), round(s.copper_m), s.room_rack_units, s.problems
(3, 110, 4733, 6, ())

```

## Compare them

`compare` builds each POL option and the switched LAN and scores them all. Every score is a
number to make smaller: cables to the room, copper and fiber meters, active devices, rack
units and draw in the room, and the whole LAN's draw. The options read like those of
[`planning.sweep`](../reference/planning/sweep.md), so its `table`, `pareto` and `rank`
compare them:

```pycon
>>> from ictdesign.planning.sweep import pareto, table
>>> # Compare them all
>>> options = pol.compare(lay, onts=("wall-8", "enclosure-24"), zones_mm=(None, 15000))
>>> for row in table(options, ["cables", "copper_m", "room_rack_units", "power_w"]):
...     print(
...         row["lan"],
...         row.get("ont", ""),
...         row.get("zone_mm"),
...         row["cables"],
...         round(row["copper_m"]),
...         row["room_rack_units"],
...         round(row["power_w"]),
...     )
pol wall-8 None 23.0 1111 1.0 825
pol wall-8 15000 16.0 1229 1.0 732
pol enclosure-24 None 17.0 1296 1.0 1179
pol enclosure-24 15000 8.0 1130 1.0 829
switched  None 110.0 4733 6.0 618
>>> # The ones no other beats on cables, rack space and power
>>> [o.label() for o in pareto(options, ["cables", "room_rack_units", "power_w"])]
['lan=pol, ont=wall-8, zone_mm=15000', 'lan=pol, ont=enclosure-24, zone_mm=15000', 'lan=switched']

```

On this floor the zone POLs take 8 or 16 cables to the room against the switched LAN's 110,
about a quarter of its copper, and one rack unit instead of six. The switched LAN draws less in
all, because one switch powers 48 ports where each ONT has its own supply. Which of the
three a project picks depends on what it weighs. `rank(options, {"cables": 1, "power_w": 1})`
weighs them for you.

## Learn more

- [`network.pon.pol`](../reference/network/pon/pol.md): the planner, the switched LAN
  and the comparison.
- [`network.pon.draw`](../reference/network/pon/draw.md): the split plan and the budget
  charts of any ODN.
- [`network.pon.osp_views`](../reference/network/pon/osp_views.md): the PON tree, loss
  ladders and fiber assignments of a PON on the site model.
- [Size pathways for horizontal cables](horizontal-pathways.md): the conduit and J-hooks
  the copper from each ONT or switch takes.

---
index: 184
group: "Spaces and data halls"
summary: "plan a data hall that lies across an expansion joint of the building: find the joint in the model, keep rows, racking and closed aisles off it, and give each tray over it a splice that moves."
---

# Plan around a building's expansion joint

A long building is often built in parts with a gap between them, so that each can grow, shrink and sway
without cracking the next. Where that expansion joint goes through a data hall, a cabinet can't stand on
it, and nothing stiff may be fixed to both sides. Trays, busways and pipes still have to cross.

The planner keeps the rows off the joint and lists everything that goes over it. The joint itself is a
[`BuildingJoint`](../reference/spaces/building_joints.md) of the floor, and what the hall's file says of it
is read by [`planning.floor.hall_joints`](../reference/planning/floor/hall_joints.md).

## Say where it is

Add a `[[joint]]` to [the hall's file](plan-a-hall.md). `x_mm` puts it north to south across the hall and
`y_mm` west to east, both from the room's top left corner:

```toml
[[joint]]
name = "EJ1"
x_mm = 11300
width_mm = 50
moves_mm = 20       # how far it opens and closes, from the structural engineer
cover_kn = 9        # what its cover carries on one wheel, from its maker
```

A joint that steps aside or runs at an angle takes a `line` of places instead, such as
`line = [[9000, 0], [9000, 6000], [12000, 6000], [12000, 17000]]`. The search keeps rows off each
straight part right across the room. It doesn't keep them off a part at an angle, and a warning says so.

What you leave out is assumed: 50 mm wide, 25 mm of movement and a tray splice that takes 25.4 mm. Those
values go on the hall's [list of assumed values](hand-a-hall-plan-over.md), the first two for the
structural engineer to confirm. The width and movement are only placeholders, so ask early.

## Or find it in the building's model

IFC 4 has no class for an expansion joint, so
[`ifc.building_joints`](../reference/ifc/building_joints.md) looks for one when it
[reads a room](one-hall.md):

| What the model has | What it counts as |
|---|---|
| An element named or typed as one, such as *Expansion joint 2* or *EJ-1* | A joint, drawn with its mark or name |
| An element of Revit's category *Expansion Joints*, whatever its family is called | A joint, when the file says the category |
| A long, narrow element named as a gap, such as *Gap 50* | *Likely joint 1*, and a note |
| Two slabs with a gap of 10 to 300 mm between long sides | *Likely joint 1*, and a note |
| Two lines of columns up to 1.5 m apart, side by side | *Likely joint 1*, and a note |

Revit exports its expansion joints as generic `IfcBuildingElementProxy` objects
([Autodesk's mapping](https://help.autodesk.com/cloudhelp/2027/ENU/Revit-Model/files/GUID-9242BC69-F943-4EFF-986A-BAAD69A3E08B.htm)).
Ask for the export with *Export Revit property sets* on: the file then has each one's category and mark.

A likely joint changes nothing until the hall's file says what it is. Give its name to confirm it, and
its movement if you have it, or say that it isn't one:

```toml
[[joint]]
name = "Likely joint 1"
moves_mm = 20

[[joint]]
name = "Likely joint 2"
is_joint = false
```

## Plan the hall

Here is a small made-up hall with a joint across its rows:

```pycon
>>> from ictdesign.planning.floor.hall_file import example_texts, loads
>>> from ictdesign.planning.floor.hall_results import crossed, finish, plan
>>> from ictdesign.planning.floor.rules import loads as loads_rules
>>> from ictdesign.planning.floor.search import search
>>> # A small hall, 22 by 17 m, with an expansion joint 11.3 m from its west wall
>>> TEXT = """
... format = "ictdesign.hall-layout"
... schema = 1
... name = "Small hall"
... rules = "rules.toml"
... [room]
... length_mm = 22000
... width_mm = 17000
... door = [
...     {name = "Dock", x_mm = 0, y_mm = 800, width_mm = 100, depth_mm = 1800, height_mm = 2500},
...     {name = "Exit", x_mm = 21900, y_mm = 800, width_mm = 100, depth_mm = 1200},
... ]
... [[joint]]
... name = "EJ1"
... x_mm = 11300
... moves_mm = 20
... [pods]
... su = ["NET", "GPU1", "GPU2"]
... sus = 6
... network = {SPINE = 2}
... mda = 4
... mdas = 1
... [[assembly]]
... name = "Trunk"
... build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 30 m"
... od_mm = 10.7
... [[cable]]
... assembly = "Trunk"
... a = "SPINE"
... b = "MDA-*"
... quantity = 12
... within = "hall"
... [equipment]
... doors = ["Dock"]
... [[equipment.load]]
... name = "Crate"
... length_mm = 1300
... width_mm = 1000
... height_mm = 2200
... weight_kg = 1200
... side_mm = 100
... """
>>> # Find the best layout, and compare its pods with the most that could ever fit
>>> hall, rules = loads(TEXT), loads_rules(example_texts()[1])
>>> found = search(**hall.request(rules))
>>> made = finish(hall, found.designs[:1], rules)[0]
>>> len(made.design.plan.pods), found.at_most
(4, 4)
>>> # Draw it, with the joint and the crate's route
>>> d = plan(hall, found.best, made)
```

<!-- output: d as building-expansion-joint.svg -->
![A plan of a small hall with a double teal line, EJ1, from the north wall to the south. The line runs through the corridor between two columns of rows, beside the backbone tray, and each row tray goes over it. A dashed violet route takes a crate from the dock over the line to a far cabinet, and the legend names the expansion joint](images/building-expansion-joint.svg)

The corridor lies over the joint and no row does. The most pods that could fit (`found.at_most`) is
worked out with the joint in the room, so it shows what the joint costs.
[A layout given by hand](search-a-hall.md) with a cabinet on the joint gets a `joint-cabinet` error.

## See what goes over it

`crossed` lists everything that goes over a joint, with where it does and what it takes there:

```pycon
>>> # What goes over the joint, and what the first tray needs there
>>> over = crossed(hall, made)
>>> for c in over:
...     print(c.label, "|", c.name, "|", c.at_mm)
Cable tray | Row 2 tray | (11300.0, 3005.0)
Cable tray | Row 4 tray | (11300.0, 6164.0)
Cable tray | Row 6 tray | (11300.0, 8803.0)
Cable tray | Row 8 tray | (11300.0, 11962.0)
Cable tray | Row 10 tray | (11300.0, 14601.0)
Equipment route | Crate | (11300.0, 7169.0)
>>> print(over[0].needs)
an expansion splice at the joint, a bonding jumper on each side of the tray, and a support on each side, none across it
```

| Goes over the joint | What the planner does |
|---|---|
| Cable and power trays | An expansion splice at the joint, a bonding jumper on each side of the tray and a support on each side of the joint, none across it. All of them are in the parts list |
| Busways, busbars, pipes, conduit, raceways | Lists each one with the fitting it needs. Their makers size those |
| Raised floor | Lists it: the panels and stringers have to break at the joint |
| [Racking](hall-racking.md) | Splits it in two, with posts of its own on each side |
| [A closed aisle](close-the-aisles.md) | Leaves the aisle open where its roof would go over the joint, and says so |
| [Equipment routes](equipment-routes.md) and [walks](hall-doors.md#measure-the-walks-from-check-in) | May cross. The joint's cover is checked against the load on one wheel |

`check_building_joints` says what is wrong. Nobody has rated this joint's cover yet, so that is a warning:

```pycon
>>> from ictdesign.planning.floor.hall_joints import check_building_joints
>>> # The routes are given too, so that the joint's cover is checked
>>> for problem in check_building_joints(made.layout, hall.equipment_routes(made.layout)):
...     print(problem.severity, problem.kind)
...     print(problem.message)
warning joint-cover
Crate rolls over EJ1 with 5.9 kN on one wheel, and nobody has said what the joint's cover carries: ask its maker.
```

A joint that moves more than the splice takes is an error for every tray over it. Here the same hall has
its joint along the rows, in an aisle, and it moves 30 mm:

```pycon
>>> # Turn the joint to run along the rows, plan again and check the best layout
>>> along = loads(TEXT.replace("x_mm = 11300\nmoves_mm = 20", "y_mm = 8000\nmoves_mm = 30"))
>>> best = finish(along, search(**along.request(rules)).designs[:1], rules)[0]
>>> print(check_building_joints(best.layout)[0].message)
Corridor 1 backbone tray goes over EJ1, which moves 30 mm, and an expansion splice takes 25.4 mm: use one that takes more, or two with a short length of tray between them.
```

Give `splice_takes_mm` when your maker's splice takes more.

## Show it on a section

[The overhead section](overhead-section.md) shows a joint where its cut goes over one: across the rows for
a joint that runs along them.

```pycon
>>> from ictdesign.planning.floor.overhead import overhead_section, section_across
>>> # Cut across Row 3 and the rows beside it
>>> d = overhead_section(best.layout, section_across(best.layout, "Row 3"))
```

<!-- output: d as building-expansion-joint-section.svg -->
![A cut across Rows 1, 3 and 5. In the cold aisle between Rows 3 and 5 the floor has a narrow gap, and a dashed teal line goes up from it to the ceiling with the words EJ1: expansion joint, moves 30 mm. The backbone tray goes over it behind the cut](images/building-expansion-joint-section.svg)

`ictutils hall-plan` draws the joint on every plan, puts the same list under `joints` in its results, and
gives the structural engineer both tables on [the handoff sheet](hand-a-hall-plan-over.md).

## In a second hall, or a later phase

The joint stays where the building has it. When [a layout is mirrored](mirror-a-hall.md) into a second
hall, `misfits` names each row that would stand over that hall's own joint, and `row_plans_for_both`
finds rows that clear it in both halls.

In a hall that [opens in phases](open-a-hall-in-phases.md), a tray gets its expansion splice and jumpers in
the phase it is laid in. When the architect [sends a newer model](building-changes.md),
`ictutils hall-check` says whether a joint came, went or moved, and what now stands on it.

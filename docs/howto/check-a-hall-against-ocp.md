---
index: 412
group: "Spaces and data halls"
summary: "grade a hall's aisles, floor ratings, ceiling, doors and cabinets against what an OCP platform asks for, each with its clause."
---

# Check a hall against an OCP platform

Equipment built to an Open Compute Project (OCP) design comes with requirements for the room it goes into:
how wide the aisles are, what the floor carries, how large the doors are.
[`planning.platform_profiles`](../reference/planning/platform_profiles.md) measures a layout and grades it
against them, one clause at a time. Three profiles are in
[`platform_profiles.toml`](../reference/data/platform_profiles.md):

| Profile | What it is | Grades |
| --- | --- | --- |
| `ocp-colo` | the OCP Ready guidelines for colocation facilities that take Open Racks | optimum, acceptable |
| `deschutes-redmond-hac` | the hot aisle containment of Project Deschutes | acceptable |
| `ocp-ml` | the hall of the Open Data Center design principles | acceptable |

A requirement the hall misses is `not-acceptable`. One that nobody has given a value for, such as a floor
with no rating, is `not-known`, and never counts as a pass.

## Grade a layout

Here is a small hall: two pairs of rows around cold aisles, a door for equipment and an exit. The
structural engineer has given the spread load the slab carries, and nothing else:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, RackGroup, Structure, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # The room, its two doors and the one rating the engineer gave
>>> doors = [
...     Keepout(
...         "Equipment door",
...         rect(0, 800, 100, 1200),
...         "door",
...         z_max_mm=2400,
...         uses=("equipment",),
...         access="restricted",
...     ),
...     Keepout(
...         "Exit",
...         rect(13900, 9500, 100, 1000),
...         "door",
...         z_max_mm=2100,
...         uses=("emergency",),
...         access="restricted",
...     ),
... ]
>>> slab = Structure(distributed_kn_m2=9.6, source="Drawing S-001")
>>> hall = Layout(Floor("Hall 2", rect(0, 0, 14000, 11500), doors, slab, ceiling_mm=3600))
>>> # Four rows of fourteen cabinets: 1,500 mm cold aisles, and an 800 mm hot aisle between B and C
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y, facing in (
...     ("A", 2000, "south"),
...     ("B", 4570, "north"),
...     ("C", 6440, "south"),
...     ("D", 9010, "north"),
... ):
...     racks = [Rack(cabinet, name=f"{row}{n:02}") for n in range(1, 15)]
...     _ = hall.row(
...         racks, (2500, y), facing=facing, group=RackGroup(f"row-{row.lower()}", f"Row {row}")
...     )
>>> plan = floor_plan(hall, title="Hall 2")
```

<!-- output: plan as check-a-hall-against-ocp.svg -->
![Hall 2 in plan: four rows of fourteen cabinets, with a wide aisle inside each pair, a narrow one between the pairs, an equipment door in the west wall and an exit in the east](images/check-a-hall-against-ocp.svg)

`check_platform` grades it. Each finding has the clause, what was measured and the grade:

```pycon
>>> from ictdesign.planning.platform_profiles import check_platform
>>> # Hold the hall against the colocation guidelines
>>> report = check_platform(hall, "ocp-colo")
>>> for f in report.findings:
...     print(f"{f.clause}  {f.attribute.name}: {f.measured}, {f.grade}")
1.02  Dock to goods-in, clear width: not known, not-known
1.02  Dock to goods-in, clear height: not known, not-known
1.03  Goods-in to white space, clear width: 1200 mm, acceptable
1.03  Goods-in to white space, clear height: 2400 mm, optimum
4.01  Floor, rolling load: not known, not-known
4.02  Floor, uniform load: 9.6 kN/m², acceptable
4.03  Floor, concentrated load: not known, not-known
4.04  Finished floor to ceiling: 3600 mm, acceptable
4.05  Access floor, height: no access floor, optimum
6.04  Cold aisle: 1500 mm, optimum
6.06  Hot aisle: 800 mm, not-acceptable
>>> # The lowest grade of all that was measured, and whether nothing is below acceptable
>>> report.grade, report.ok
('not-acceptable', False)
```

`problems` says what to change. What isn't known is a warning that says what is missing:

```pycon
>>> # What falls short, and what nobody has said
>>> for p in report.problems():
...     print(p)
warning (dock_width): Dock to goods-in, clear width: not known, as the way from the dock isn't part of the hall's layout; 1.02 asks for at least 900 mm.
warning (dock_height): Dock to goods-in, clear height: not known, as the way from the dock isn't part of the hall's layout; 1.02 asks for at least 2300 mm.
warning (floor_rolling): Floor, rolling load: not known, as nobody has given the floor's rating; 4.01 asks for at least 4.5 kN.
warning (floor_point): Floor, concentrated load: not known, as nobody has given the floor's rating; 4.03 asks for at least 4.5 kN.
error (hot_aisle_least): Hot aisle: 800 mm (row-b to row-c); 6.06 asks for at least 900 mm.
```

The hot aisle is the one thing to move. The rest is for the structural engineer, and for whoever knows
the way in from the dock.

## Give the values that are missing

Ratings go in as [`FloorRatings`](../reference/planning/structural_loads.md), and `dock_mm` is the width
and height of the narrowest place between the dock and the goods-in area, which a layout of the hall
doesn't have. Ask for the better grade with `problems("optimum")`:

```pycon
>>> from ictdesign.planning.structural_loads import FloorRatings
>>> # What the engineer answered, and the smallest door on the way from the dock
>>> ratings = FloorRatings(distributed_kn_m2=9.6, concentrated_kn=7, rolling_kn=5)
>>> full = check_platform(hall, "ocp-colo", ratings=ratings, dock_mm=(1500, 2400))
>>> # Nothing is left to ask
>>> full.of("not-known")
()
>>> # What the guidelines want explained
>>> [f.note for f in full.findings if f.note]
['Under 5.56 kN the document asks the site for notes.']
>>> # What keeps it from the optimum
>>> for p in full.problems("optimum"):
...     print(p.message)
Dock to goods-in, clear width: 1500 mm (as given); 1.02 asks for at least 2400 mm.
Dock to goods-in, clear height: 2400 mm (as given); 1.02 asks for at least 2700 mm.
Goods-in to white space, clear width: 1200 mm (Equipment door); 1.03 asks for at least 1800 mm.
Floor, rolling load: 5 kN; 4.01 asks for at least 6.67 kN.
Floor, uniform load: 9.6 kN/m²; 4.02 asks for at least 11.97 kN/m².
Finished floor to ceiling: 3600 mm; 4.04 asks for at least 4500 mm.
Hot aisle: 800 mm (row-b to row-c); 6.06 asks for at least 1200 mm.
```

On a raised floor, give its `panel` too ([`spaces.raised_floor`](../reference/spaces/raised_floor.md)). The
grade is then for the weaker of the panel and the slab.

## From the command line

`ictutils hall-profile` grades a layout that [`hall-plan`](plan-a-hall.md) wrote, or any other saved one.
Save this one:

```pycon
>>> from pathlib import Path
>>> from ictdesign.serialize import dumps
>>> # The same file that hall-plan would write
>>> _ = Path("hall-2.json").write_text(dumps(hall), encoding="utf-8")
```

```console
$ ictutils hall-profile hall-2.json --profile deschutes-redmond-hac
Clause        Project Deschutes Redmond hot aisle containment  Hall     Asked for            Grade
------------  -----------------------------------------------  -------  -------------------  --------------
Table 18.2.1  Cold aisle                                       1500 mm  at least 1371.6 mm   acceptable
Table 18.2.1  Hot aisle, narrowest                             800 mm   at least 1737.4 mm   not-acceptable
Table 18.2.1  Hot aisle, widest                                800 mm   at most 2590.8 mm    acceptable
Table 18.2.1  Row length, shortest                             8400 mm  at least 14020.8 mm  not-acceptable
Table 18.2.1  Transport aisle, the other                       2500 mm  at least 1828.8 mm   acceptable
Table 18.2.1  Transport aisle, widest                          3100 mm  at least 3048 mm     acceptable
Table 18.2.1  Ceiling                                          3600 mm  at least 4267.2 mm   not-acceptable
18.1          Cabinet depth, deepest                           1070 mm  at most 1270 mm      acceptable
18.1          Cabinet height, tallest                          2000 mm  at most 2300 mm      acceptable
18.1          Cabinet height, shortest                         2000 mm  at least 2050 mm     not-acceptable
error (hot_aisle_least): Hot aisle, narrowest: 800 mm (row-b to row-c); Table 18.2.1 asks for at least 1737.4 mm.
error (row_length_least): Row length, shortest: 8400 mm (row-a); Table 18.2.1 asks for at least 14020.8 mm.
error (ceiling): Ceiling: 3600 mm; Table 18.2.1 asks for at least 4267.2 mm.
error (cabinet_height_least): Cabinet height, shortest: 2000 mm (A01); 18.1 asks for at least 2050 mm.
$ echo $?
1
```

The exit code is 1 when something falls short, for use in a script; `--strict` also fails on what isn't
known, and `--grade optimum` asks for the better grade. With `--hall hall.toml`, the ratings and the raised
floor come from [the hall's own file](plan-a-hall.md), as `check_hall` does in Python. `--list` names the
profiles.

## How it measures

- **Aisles** are between two rows that face each other or stand back to back. An aisle is as wide as its
  rows are apart: a column in it isn't taken off.
- **Transport aisles** run across the rows. One counts at the width that is clear past every row, to a
  column or a wall.
- **The door** is the best of those marked for equipment, or of all but the exits when none is marked.
- **Deschutes' hot aisle** is 68.4 in between rear door heat exchangers and at most 102 in between cabinets
  without them. Give the cabinets their depth with the exchangers on, or read the narrowest width yourself.
- **The floor of `ocp-ml`** is worked out, not stated: an 8,000 lb rack on its own footprint. The
  [structural check](structural-loads.md) spreads a rack over its share of the aisles too.

What a layout doesn't say isn't graded: power feeds, ramps, lifts, air and cabling, which are also in the
colocation guidelines. These are planning values. The OCP document, the adopted codes and the equipment's
manuals govern. To check a layout against the Open Data Center's row pitch and power density while you draw
it, see [Lay out an OCP ML hall and check it](ocp-ml-hall.md).

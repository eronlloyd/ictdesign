---
index: 108
group: "Spaces and data halls"
summary: "keep what a hall must meet and what makes it better in one TOML file: limits with their basis and who can change them, goals in order, and several designs of the trays judged and ranked by them."
---

# Judge a hall's designs by a rule file

Several designs for the same trays could work. Which ones meet every limit, and which of those is
best? A rule file answers the same way each time, whoever asks: a person, a script or an agent. It
is read by [`planning.floor.rules`](../reference/planning/floor/rules.md). To place the rows of
cabinets first, see [fit rows around a room's columns](rows-around-columns.md). To have the library
find the designs too, [search for a hall's best layout](search-a-hall.md).

## Write the rules

A file has limits, which every design must meet, and goals, in order of importance. Each limit says
where it comes from, why it is there and who has to agree before it changes:

```pycon
>>> from pathlib import Path
>>> # The rules, in words a program can read
>>> text = """
... format = "ictdesign.layout-rules"
... schema = 1
... name = "Hall trays"
...
... [[limit]]
... id = "fill"
... name = "Fullest tray"
... measure = "limit_used_pct"
... at_most = 100
... basis = "standard"
... source = "ANSI/TIA-569"
... why = "No tray past its own limit"
... ask = "nobody"
...
... [[limit]]
... id = "reach"
... name = "Longest cable"
... measure = "cable_length_m"
... at_most = 30
... basis = "owner"
... tied_to = "ANSI/TIA-568, 100 m channel: stricter"
... why = "The longest length in stock"
... ask = "owner"
...
... [[goal]]
... id = "cable"
... name = "All the cable in the hall"
... measure = "cable_length_m"
... args = {stat = "total"}
... want = "least"
... """
>>> _ = Path("rules.toml").write_text(text)
```

- `basis` is `code`, `standard`, `owner`, `engineering` or `assumed`. A code or a standard also
  needs a `source`: the document and the clause.
- Any other rule is your own, and it can't stand alone. `tied_to` names the standard or code value
  it goes by, and how: the same, stricter, or a multiple of it.
- `ask = "nobody"` fixes a rule. Nothing can change it, not even a file that extends this one.
- `try = [1676, 1524]` lists other values worth testing, for
  [advice on what would reach a goal](reach-a-goal.md).
- The first goal decides. The next ones only break ties.

A file with something wrong is refused, with a list of everything to fix.

## Judge a design

A design is a [tray study](../reference/routing/tray_study.md): racks, trays, and the cables on
each route. This one is the hall of
[the tray report guide](tray-study-file.md):

```pycon
>>> from ictdesign.planning.floor.rules import load
>>> from ictdesign.routing.tray_records import example, run
>>> # Is the hall within them?
>>> rules = load("rules.toml")
>>> drawn = run(example()).study
>>> for p in rules.judge(drawn).problems:
...     print(p.message)
Fullest tray is 186.98 %; the limit is at most 100 %. It is fixed.
```

## Compare designs

The feed tray is too full because the grips of six trunk cables have to pass through it. One change
sends a pair of the trunks the other way around the hall. Another puts all six in a second tray tier.
`rank` puts the designs that meet every limit first, then sorts by the goals:

```pycon
>>> from ictdesign.planning.floor.rules import rank
>>> # Put the trunks on a second tray, over three routes
>>> def trunks_up(study):
...     for route in ("MDA to B6", "MDA to C6", "A6 by the west"):
...         study = study.add_tier(route).move("144F trunk", 2, route=route, phase=3, to_tier=2)
...     return study
>>> # Three ways to fix it
>>> around = drawn.move("144F trunk", 2, route="A6 by the west", phase=3, to_route="A6 by the east")
>>> designs = {
...     "as drawn": drawn,
...     "one pair goes east": around,
...     "trunks on tray tier 2": trunks_up(drawn),
... }
>>> # Those that meet the limits first, then by least cable
>>> for j in rank(rules, designs.values()):
...     name = next(n for n, s in designs.items() if s is j.subject)
...     verdict = "meets" if j.ok else "breaks"
...     print(f"{name}: {verdict} the limits, {j.goals['cable']:,.0f} m of cable")
trunks on tray tier 2: meets the limits, 9,656 m of cable
as drawn: breaks the limits, 9,656 m of cable
one pair goes east: breaks the limits, 9,663 m of cable
```

The second tray tier clears the limit with the same amount of cable. Sending a pair around costs more
cable and clears nothing, because every trunk still leaves through the feed tray. To see where a tray
fills up, draw the study's [bottleneck map](tray-study-file.md#the-report).

## Change a rule

`changed` gives new rules and leaves the old ones as they are. A fixed rule refuses, whoever asks:

```pycon
>>> from ictdesign.planning.floor.rules import RuleError
>>> # A value you may change, and one you may not
>>> rules.changed("reach", 15).value("reach")
15
>>> try:
...     rules.changed("fill", 200)
... except RuleError as e:
...     print(e)
fill is fixed: No tray past its own limit.
```

Write `rules.digest` beside a result. Two results with the same digest were judged by the same rules.

## Say what you would rather have

A limit says what a design must meet. `recommended` says what you'd rather have, on the better side of it.
A design between the two passes, and `judge` says how far off it is:

```pycon
>>> from ictdesign.planning.floor.hall_file import example as example_hall
>>> from ictdesign.planning.floor.rules import loads
>>> from ictdesign.planning.floor.search import search
>>> # The hall that the library's example file plans
>>> hall = search(**example_hall().request(), target_value=4).designs[0].layout
>>> # Hot aisles at least 1,200 mm wide, and better 2,000
>>> text = """
... format = "ictdesign.layout-rules"
... schema = 1
... name = "Room for people"
...
... [[limit]]
... id = "hot-aisle"
... name = "Narrowest hot aisle"
... measure = "aisle_mm"
... args = {kind = "hot"}
... at_least = 1200
... recommended = 2000
... basis = "owner"
... tied_to = "NFPA 70, 110.26 working space: wider"
... why = "Two people pass behind open doors"
... ask = "owner"
... """
>>> judged = loads(text).judge(hall)
>>> judged.ok, judged.advice[0].message
(True, 'Narrowest hot aisle is 1829 mm: within the limit, and 171 mm short of the 2000 mm recommended.')
```

A setting of the search, such as the narrowest aisle, takes a `recommended` value too.
[`ictutils hall-plan`](plan-a-hall.md) says the same in its notes, and the sheet of limits in
[the handoff sheets](hand-a-hall-plan-over.md) shows both values.

## Tie a value to another

Some limits only make sense beside another value: an aisle at least as wide as a cabinet is deep, so that one
can be pulled out of its row. In place of a number, a value can follow a dimension of the hall's largest cabinet
(`width_mm`, `depth_mm` or `height_mm`) or another rule, `times` a number and `plus` another:

```pycon
>>> # Room to pull a cabinet out, and 150 mm for a hand on each side of it
>>> follows = text.replace("at_least = 1200", 'at_least = {cabinet = "depth_mm", plus = 300}')
>>> room = loads(follows)
>>> # What it comes to for two cabinets: width, depth and height
>>> room.for_cabinet(600, 1070, 2000).value("hot-aisle")
1370
>>> room.for_cabinet(600, 1200, 2200).value("hot-aisle")
1500
>>> # A rule can't follow itself
>>> try:
...     loads(text.replace("at_least = 1200", 'at_least = {rule = "hot-aisle"}'))
... except RuleError as e:
...     print(e)
line 11: hot-aisle follows itself
```

With a hall's file the cabinet is the hall's own, so the limit changes when the cabinet does. Change the rule that
another one follows, and both change.

## Know which rules win

A rule file holds your design's limits. Where the code your jurisdiction adopted asks for more, the code wins, and
the authority having jurisdiction decides what it asks for. Every result of `ictutils hall-plan` and the sheet of
limits say so.

## Keep a project's rules apart

A project's file `extends` another and holds only what differs. A rule with the same `id` changes
the fields it gives; a new `id` adds a rule. This one keeps more room in the trays over the rows, with no code:

```pycon
>>> # A project's own rules, on top of the others
>>> project = """
... extends = "rules.toml"
... name = "Hall trays, rows kept light"
...
... [[limit]]
... id = "rows"
... name = "Fullest row tray"
... measure = "tray_fill_pct"
... args = {pathway = "Row *"}
... at_most = 15
... basis = "owner"
... tied_to = "ANSI/TIA-569, 50 % maximum fill: stricter"
... why = "The cabinets will be cabled again in a few years"
... ask = "owner"
... """
>>> _ = Path("project.toml").write_text(project)
>>> for p in load("project.toml").judge(trunks_up(drawn)).problems:
...     print(p.message)
Fullest row tray is 17.83 %; the limit is at most 15 %. To change it, ask: owner.
```

## Measure something new

A rule can name any of these. `measures()` gives them with their units and arguments:

| Measure | What it gives | Arguments |
|---|---|---|
| `tray_fill_pct` | The fullest tray's fill | `pathway`, `tray_tier` |
| `limit_used_pct` | The most any tray uses of its own limit | `pathway`, `tray_tier` |
| `cable_length_m` | The longest, average or total cable | `assembly`, `stat` |
| `shared_tray_m` | Tray that [two groups of racks both use](diverse-trunks.md), such as two MDAs | `a`, `b` |
| `gap_m` | Clear floor between two groups of racks | `a`, `b` |
| `racks` | How many racks | `name` |
| `areas` | How many areas, such as pods | `name` |
| `walk_m` | The longest walk to a door | `doors`, `way_mm`, `one_blocked` |
| `check_in_walk_m` | The walk from [the check-in door](hall-doors.md) to a pod: the longest, or the average | `stat`, `name`, `way_mm` |
| `aisle_mm` | How wide the aisles are, `hot`, `cold` or both | `kind`, `stat` |
| `corridor_mm` | How wide the corridors are, by [their kind](pods-and-trays.md#tell-the-corridors-apart) | `kind`, `stat` |
| `row_m` | How long the rows are | `name`, `stat` |
| `door_mm` | How wide the doors are, by [their use](hall-doors.md) | `use`, `stat` |
| `ceiling_mm` | The ceiling's height | |
| `open_floor_m2` | The largest rectangle of floor nothing needs | `shortest_side_mm`, `work_mm`, `door_mm`, `corridor_mm` |

The first four need cables: a tray study, or the
[cables of a plan's pods](pods-and-trays.md#fill-the-trays). The others also take a layout on its own,
such as [a hall with its pods placed](pods-and-trays.md#measure-the-walk-out-and-the-open-floor).

A name can end in `*` to take in every rack, tray or assembly that starts the same. To add a measure,
write a function of the study and give its unit. The rest of its arguments are those a rule may set
in `args`:

```pycon
>>> from ictdesign.planning.floor.rules import measure
>>> # A measure of your own
>>> @measure("tiers")
... def most_tray_tiers(study):
...     """The most trays stacked on any route."""
...     return max(study.stacks.values())
>>> # A goal that uses it
>>> goal = """
... format = "ictdesign.layout-rules"
... schema = 1
... name = "Few tray tiers"
... [[goal]]
... id = "tiers"
... name = "Tray tiers"
... measure = "most_tray_tiers"
... want = "least"
... """
>>> loads(goal).judge(trunks_up(drawn)).goals
{'tiers': 2}
```

---
index: 133
group: "Spaces and data halls"
summary: "say which door of a data hall is for check-in, which are emergency exits and where equipment comes in, check each against the corridors, and measure the walk from check-in to every pod."
---

# Say what each door of a hall is for

The building model says where the doors of a data hall are. It rarely says what each one is for, which
decides how people and cabinets move. [`planning.floor.doors`](../reference/planning/floor/doors.md) adds
that, checks the doors against a layout's corridors, and measures the walks that follow.

## Give each door its use

In [the hall's file](plan-a-hall.md), name each door and its use. Here is the made-up example hall, with one
way in and one emergency exit:

```pycon
>>> from ictdesign.planning.floor.hall_file import example_texts, loads
>>> # Say what each door is for
>>> text, rules_text = example_texts()
>>> hall = loads(
...     text
...     + """
... [doors]
... no_doors_on = ["north", "south"]
...
... [[doors.door]]
... name = "Way in"
... use = ["check-in", "equipment"]
...
... [[doors.door]]
... name = "*"
... use = ["emergency"]
... """
... )
>>> # The doors as the planner reads them
>>> [(k.name, k.uses, k.access) for k in hall.layout().floor.keepouts if k.kind == "door"]
[('Way in', ('check-in', 'equipment'), 'restricted'), ('Exit', ('emergency',), 'restricted')]
```

| Use | What it means |
|---|---|
| `check-in` | The one way in and out for people |
| `emergency` | A way out only, so it has no other use |
| `equipment` | Where cabinets come in. The check-in door may be this one too |

`*` stands for any letters, and a door's own name goes first. Every door is `restricted`, locked from outside
and free to leave from inside, unless you add `access = "open"`. When
[`[equipment]`](equipment-routes.md) names no doors, it uses those that are for equipment.

## Check the doors against a layout

Two settings in [the rule file](layout-rules.md) say how strict to be. Leave either out and it isn't checked.
These numbers are only examples:

```pycon
>>> from ictdesign.planning.floor.rules import loads as rules_of
>>> # A rule about where the check-in door goes
>>> rules = rules_of(
...     rules_text
...     + """
... [[setting]]
... id = "door-off-middle"
... name = "Door off the middle of its corridor"
... value = 150
... unit = "mm"
... basis = "engineering"
... tied_to = "no code: people and carts go straight in"
... why = "A door in line with its corridor keeps the way clear"
... ask = "owner"
...
... [[setting]]
... id = "check-in-door"
... name = "Narrowest check-in door for cabinets"
... value = 1500
... unit = "mm"
... basis = "engineering"
... tied_to = "no code: a crated cabinet with room to spare"
... why = "Cabinets come in through it"
... ask = "owner"
... """
... )
>>> from ictdesign.planning.floor.search import search
>>> # Find a layout, then check its doors
>>> found = search(**hall.request(rules), target_value=8)
>>> layout = found.best.layout
>>> for problem in hall.check_doors(layout, rules):
...     print(problem.message)
Way in stands 298 mm off the middle of the corridor along the north wall; the most is 150 mm.
```

A door opens onto what is straight ahead of it. The check also reports:

- no check-in door, or more than one;
- a door that opens onto an aisle or a cabinet instead of a corridor;
- a door in a wall of `no_doors_on`;
- a check-in door that cabinets come in through and that is narrower than `check-in-door`.

A strip of floor wider than the rules' widest corridor is open floor, with no middle to line up with. The exit
of this hall opens onto one:

```pycon
>>> from ictdesign.planning.floor.doors import door_ways
>>> from ictdesign.planning.floor.rows import Spacing
>>> # What each door opens onto
>>> widest_mm = Spacing.of(rules).corridor_mm[1]
>>> [(w.door, w.onto, w.off_mm) for w in door_ways(layout, widest_mm=widest_mm)]
[('Way in', 'corridor', 298.0), ('Exit', 'open floor', None)]
```

## Measure the walks from check-in

The walk to a pod ends in front of its nearest cabinet:

```pycon
>>> from ictdesign.planning.floor.doors import pod_walks
>>> from ictdesign.planning.floor.walks import add_walk
>>> from ictdesign.spaces.floor import floor_plan
>>> # The longest walk to a pod, and the usual one
>>> inside = pod_walks(layout)
>>> pod, far = inside.longest
>>> print(f"{pod}: {far.length_m:.1f} m; {inside.mean_m:.1f} m on average")
Pod 8: 36.4 m; 23.3 m on average
>>> # Draw it on the plan
>>> d = floor_plan(layout, clearances=False, problems=False)
>>> d = add_walk(d, far, said=f"{far.length_m:.1f} m to {pod}")
```

<!-- output: d as hall-doors.svg -->
![The example hall from above. The check-in door on the west wall has a blue mark and a tag that says check-in and equipment, restricted; the exit on the east wall has a green mark and says emergency, restricted. A dashed line runs from the check-in door along the north side and down the main corridor to a cabinet of Pod 8, 36.4 m away](images/hall-doors.svg)

To keep it short, add a limit to the rule file on `check_in_walk_m`, whose `stat` is `max` or `mean`. The
search then leaves out the layouts beyond it and counts them. Every door stays a way out, so the longest walk
to one, `walk_m`, still goes to all of them.

## From the command line

`ictutils hall-plan hall.toml -o layouts` prints the same problems and walks as notes, with the longest walk out
when any one door is blocked. The plan shows each door's use and access, and its two walks, the longest
way out and the one from check-in, are on layers that are hidden at first.

## Related

- [Secure a hall's doors](secure-hall-doors.md): the lock, reader and alarm of each door, and a search that
  picks the check-in door.

---
index: 171
group: "Spaces and data halls"
summary: "give every door of a planned data hall its lock, reader and alarm, check that people can always get out, wire the doors to a controller, and let the search pick the check-in door."
---

# Secure a hall's doors

[What each door is for](hall-doors.md) decides what goes on it. A check-in door needs a reader and an electric
lock; an emergency exit must not open from outside.
[`planning.floor.door_security`](../reference/planning/floor/door_security.md) gives each door a hardware set
from its use, checks the set against the codes and the door, and wires it to a controller. If you don't know yet
which door people come in by, [`planning.floor.check_in`](../reference/planning/floor/check_in.md) lets the
search choose.

## Let the search pick the check-in door

Here is the made-up example hall, with two doors. `[doors.check_in]` says which of them may be the check-in
door, and `[security]` asks for the doors to be secured:

```pycon
>>> from ictdesign.planning.floor.hall_file import example_texts, loads
>>> from ictdesign.planning.floor.hall_results import finish, plan
>>> from ictdesign.planning.floor.rules import loads as rules_of
>>> from ictdesign.planning.floor.search import search
>>> # Start from the example hall
>>> text, rules_text = example_texts()
>>> # Add doors, people and security to it
>>> rules, hall = (
...     rules_of(rules_text),
...     loads(
...         text
...         + """
... [doors.check_in]
... among = ["Way in", "Exit"]
... use = ["check-in", "equipment"]
...
... [cameras]
...
... [security]
... people = 40
...
... [security.controller]
... rack = ["MDA*"]
... readers = 4
... inputs = 8
... outputs = 4
... supply_a = 4
... supply_outputs = 4
... battery_ah = 7
... """
...     ),
... )
>>> # Search for a layout
>>> found = search(**hall.request(rules), target_value=8)
>>> # Which door should people check in at?
>>> for t in hall.check_in_choice().tried(found.best.layout, rules):
...     print(f"{t.door}, {t.where}: {t.mean_m:.1f} m to a pod on average, {t.longest_m:.1f} m at most")
Way in, west wall: 23.3 m to a pod on average, 36.4 m at most
Exit, east wall: 23.5 m to a pod on average, 50.8 m at most
```

The search tries each door in every layout and keeps the best. A door is left out if it breaks a rule, such as a
limit on a walk, a wall that should have no door, or a load of [equipment](equipment-routes.md) that doesn't fit
through it. The others rank by how many cabinets the equipment can't reach, then by the walk to the pods, then
by the equipment's route. The doors stay where the building has them, and those not picked are emergency exits.

A room with no building model can leave the door out altogether. Without `among`, the planner tries a new door
in the middle of every corridor's end and keeps the best. The plan, the notes and
[the list of assumptions](hand-a-hall-plan-over.md) all say that its place and width are assumed.

## See what is on each door

```pycon
>>> # Finish the best layout
>>> made = finish(hall, found.designs[:1])[0]
>>> # What each door needs
>>> secured = made.secured
>>> # List each door's hardware
>>> for door in secured.doors:
...     what = ", ".join(
...         h.kind.name.lower() for h in door.hardware.ordered if h.kind.group != "hanging"
...     )
...     print(f"{door.name} ({door.hardware.name}): {what}")
Way in (CI): flush bolts, electrified lock (mortise or bored), closer, door position switch, request-to-exit device, power supply
Exit (EX): exit device, closer, door position switch, exit alarm (sounds at the door when it opens)
>>> # What it had to assume about the first door
>>> secured.doors[0].assumed
('height', 'leaves', 'swing', 'hinge', 'hardware', 'reader')
```

| Use | Set | What it takes |
|---|---|---|
| Check-in | `CI` | A card reader and an electrified lock |
| Emergency exit | `EX` | An exit device with nothing to open it by outside, and an alarm |
| Equipment only | `EQ` | A key lock |
| Open to anyone | `OP` | A latch |

The sets are our own proposal, in
[`data/hall_door_security.toml`](../reference/data/hall_door_security.md), for the owner's security designer to
confirm. The plan marks what is at each door, with the letters explained under it:

```pycon
>>> # Draw the hall with its doors
>>> d = plan(hall, made.design, made)
```

<!-- output: d as secure-hall-doors-plan.svg -->
![The example hall from above. Outside the check-in door on the west wall are the letters L, R, C and X, and outside the exit on the east wall are C and A. A line under the plan says what they mean: lock, card reader, door contact, exit sensor and exit alarm](images/secure-hall-doors-plan.svg)

## Check them

`secure` reports what is wrong, naming the door and the clause:

- a lock that keeps people from leaving, whatever its kind;
- a door too narrow, too low, or of a kind that can't take its hardware;
- a check-in door that no camera watches, or one whose [camera](hall-devices.md) sees a face with too few pixels
  for `camera`, which is `identify` unless you say otherwise;
- a controller with too few ports, and a supply or battery too small for the locks.

Some rules depend on how many people the hall is for. Without `people`, the number comes from the floor area and
is marked as assumed. Here the exit swings into the hall:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.door_security import secure
>>> from ictdesign.planning.floor.doors import DoorUse
>>> # What if the exit swings in?
>>> inward = [DoorUse("Exit", ("emergency",), swing="in")]
>>> # Try it with 40 and with 60 people
>>> for people in (40, 60):
...     want = replace(hall.security, people=people, camera="")
...     print(people, [p.message for p in secure(made.layout, want, uses=inward).problems])
40 []
60 ['Door Exit swings into the hall; with 60 people it has to swing the way they leave (IBC 2021 1010.1.2.1).']
```

The clauses still need validation, and the authority having jurisdiction has the last word.

## Read the schedules

[`door_sheet`](../reference/planning/floor/door_sheet.md) has the door schedule, the hardware sets, the cable of
every device and what the controller has to hold:

```pycon
>>> from ictdesign.planning.floor.door_sheet import door_sheet
>>> # Make the door schedule
>>> d = door_sheet(secured, hall.name)
```

<!-- output: d as secure-hall-doors-sheet.svg -->
![The schedules of the hall's doors: a door schedule with each door's size, hand and hardware set, the hardware in sets CI and EX, a cable for each device with its length to the controller, what the controller has against what the doors need, and what to confirm](images/secure-hall-doors-sheet.svg)

The controller goes in the one cabinet, of those that `rack` names, with the least cable to all the doors. For a
controller elsewhere in the building, give `outside_m`, the cable from a door to it, in place of `rack`.

## Use your own sets

Name a door to change its lock or reader, or give it a set of your own:

```toml
[[security.door]]
name = "Way in"
lock = "electromagnetic-lock"

[[security.door]]
name = "Exit*"
set = "HW-3"

[[security.set]]
name = "HW-3"
items = [
    {category = "hinge", quantity = 3},
    {category = "exit-device", function = "exit-only", grade = 1},
    {category = "closer", grade = 1},
]
```

A set of yours named `CI`, `EX`, `EQ` or `OP` takes the place of ours everywhere. For
[a second hall that mirrors this one](mirror-a-hall.md), `DoorSecurity.mirrored` keeps every set and puts the
hinges on the other side.

## From the command line

`ictutils hall-plan hall.toml -o layouts` prints the same notes and writes the schedules to
`layout-1-doors.svg`. With `--model`, the hardware, readers, controller and cables are in the parts list, and
[the building model](hall-ifc.md) has each device with its own type. In a hall
[built in phases](open-a-hall-in-phases.md), all of it goes in with the first. A door from the architect's model
stays in that model: ours has only what goes on it.

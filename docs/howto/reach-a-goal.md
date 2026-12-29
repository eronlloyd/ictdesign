---
index: 110
group: "Spaces and data halls"
summary: "which rule to change when a hall falls short of a goal: each change your rule file allows is tested, with what it gains, who has to agree to it, and proof where a goal is out of reach."
---

# Ask what would reach a goal

[A search](search-a-hall.md) finds the best layouts of a room under your rules. When the best is not
enough, [`planning.floor.advice`](../reference/planning/floor/advice.md) says which rule stands in the
way: it tests the changes [your rule file](layout-rules.md) allows, and tells you what each one gains
and who has to agree to it.

## Say what may change

A setting or a limit with a `try` lists the other values worth testing, and its `ask` names who decides.
A rule with no `try` stays as it is, and one with `ask = "nobody"` can't have one. Here the owner may
narrow the aisles, and the fire marshal has a say in the corridors. The values are examples:

```pycon
>>> from ictdesign.planning.floor.rules import loads
>>> # Writes one rule: its value, who may change it, and what to try
>>> def setting(name, value, unit="mm", ask="owner", tries=()):
...     return f"""
... [[setting]]
... id = "{name.lower().replace(" ", "-")}"
... name = "{name}"
... value = {value}
... try = {list(tries)}
... unit = "{unit}"
... basis = "engineering"
... tied_to = "an example"
... why = "To show the advice"
... ask = "{ask}"
... """
>>> # The rules of the hall
>>> rules = loads(
...     'format = "ictdesign.layout-rules"\nschema = 1\nname = "Hall 1"\n'
...     + setting("Aisle min", 1829, tries=[1676, 1524])
...     + setting("Aisle max", 2440)
...     + setting("Corridor min", 2700, ask="fire marshal", tries=[1524])
...     + setting("Corridor max", 3050, tries=[3660])
...     + setting("Row min", 10, "cabinets")
...     + setting("Row max", 26, "cabinets")
...     + """
... [[limit]]
... id = "tray-fill"
... name = "Fullest tray"
... measure = "tray_fill_pct"
... at_most = 50
... basis = "owner"
... tied_to = "ANSI/TIA-569, 50 % maximum fill: the same"
... why = "Room to add cables later"
... ask = "owner"
... [[goal]]
... id = "pods"
... name = "Pods"
... measure = "areas"
... args = {name = "Pod *"}
... want = "most"
... """
... )
```

## Ask

`advise` takes what `search` takes, and `target_value`, what the first goal is to reach:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.planning.floor.advice import advise
>>> from ictdesign.planning.floor.pod_cables import PodCable, add_fills
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # The room, and what a pod is made of
>>> door = Keepout("Way in", rect(0, 900, 100, 1000), "door")
>>> hall = Layout(Floor("Hall 1", rect(0, 0, 26000, 17600), [door], ceiling_mm=4000))
>>> pod = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> cord = TrayAssembly("MPO cord", CableLine.custom(3.0, 1, label="MPO cord"))
>>> cables = [PodCable(cord, "NET", "SPINE", 27)]
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> # Which way the rows run, and where to save the layouts
>>> ask = {"rows_along": "x", "folder": "layouts"}
>>> # What would it take to fit four pods?
>>> advice = advise(hall, rules, pod, cables, cabinet, target_value=4, **ask)
>>> print(advice)
Pods: 2 under the rules as they are; 4 asked for.
- Corridor min from 2700 to 1524 mm: reaches 4. Ask: fire marshal.
- Aisle min from 1829 to 1676 mm: can't: no layout holds more than 2.
- Aisle min from 1829 to 1524 mm: can't: no layout holds more than 2.
- Corridor max from 3050 to 3660 mm: can't: no layout holds more than 2.
```

The changes that reach the goal come first, the smallest one at the top. Three things can be said of
the others:

- **can't**: no layout holds that many pods under those sizes, whatever the search. It is worked out,
  not searched, so it takes seconds even in a large hall.
- **no layout found reaches it**: the search found nothing that good, which is not proof. The advice
  counts the plans that had enough pods and broke a limit, by the limit: that is what to look at next.
- **not tested**: you stopped it first.

Each option has the layout behind it, to draw or check:

```pycon
>>> # The layout that reaches it
>>> best = advice.reaching[0].best
>>> best.goals, best.limits
({'pods': 4}, {'tray-fill': 4.11})
>>> d = add_fills(floor_plan(best.layout, clearances=False, problems=False), best.cabling)
```

<!-- output: d as reach-a-goal.svg -->
![The hall with four pods either side of one main corridor, once the corridor may be 1,524 mm wide, with every tray shaded by its fill](images/reach-a-goal.svg)

## Change more than one rule

`together=2` tries the rules two at a time, but only when no single change is enough:

```pycon
>>> # Five pods take two changes
>>> print(advise(hall, rules, pod, cables, cabinet, target_value=5, together=2, **ask))
Pods: 2 under the rules as they are; 5 asked for.
- Aisle min from 1829 to 1524 mm and Corridor min from 2700 to 1524 mm: reaches 5. Ask: owner, fire marshal.
- Aisle min from 1829 to 1676 mm: can't: no layout holds more than 2.
- Aisle min from 1829 to 1524 mm: can't: no layout holds more than 2.
- Corridor max from 3050 to 3660 mm: can't: no layout holds more than 2.
- Corridor min from 2700 to 1524 mm: can't: no layout holds more than 4.
- Aisle min from 1829 to 1676 mm and Corridor max from 3050 to 3660 mm: can't: no layout holds more than 2.
- Aisle min from 1829 to 1524 mm and Corridor max from 3050 to 3660 mm: can't: no layout holds more than 2.
- Aisle min from 1829 to 1676 mm and Corridor min from 2700 to 1524 mm: can't: no layout holds more than 4.
- Corridor min from 2700 to 1524 mm and Corridor max from 3050 to 3660 mm: can't: no layout holds more than 4.
```

Five pods take a word from both the owner and the fire marshal. When even every change at once can't hold enough pods,
the answer says so and nothing more is searched:

```pycon
>>> # Eight can't be reached, whatever is changed
>>> print(advise(hall, rules, pod, cables, cabinet, target_value=8, **ask))
Pods: 2 under the rules as they are; 8 asked for.
No combination of the changes the rules allow can hold more than 5.
```

## Ask about something else

The advice is about the first goal. To ask about anything else, make it a limit and keep the pods as
the goal. "Could the trays stay under 30 % with four pods?" is a limit of 30 % on the fill and
`target_value=4`. A limit can have a `try` as well, so the advice can also tell you that a limit is
what stands in the way.

A large hall takes minutes. Each change is searched only for layouts that reach the goal, so to see
what a change gains short of it, ask for a lower `target_value`. `workers`, `folder`, `progress` and `stop`
work [as they do for a search](search-a-hall.md#watch-it-stop-it-and-go-on), and with a `folder` the
same question is only read the next time.

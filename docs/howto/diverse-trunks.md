---
index: 146
group: "Spaces and data halls"
summary: "check that two MDAs' trunks run apart: the trays and corridors they share, the pods one cut takes off both, and the same check with the routing engine."
---

# Check that two MDAs' trunks run apart

A hall has two main distribution areas (MDAs) so that one event can't take a pod off the network. That only
works where the trunks to each run apart.
[`planning.floor.diverse_paths`](../reference/planning/floor/diverse_paths.md) compares them on a
[planned hall](plan-a-hall.md).

Diverse paths are [preferred](../topics/conventions.md#mda-trunks-apart). The hall's availability requirement
says whether they are required, so the check warns unless you tell it that they are.

## Lay the cables

This is the made-up example hall, with its [cables laid in its trays](pods-and-trays.md#fill-the-trays).
Every spine rack sends 12 trunks to a rack of each MDA:

```pycon
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> # Plan a hall and route its cables
>>> ask = example().request()
>>> def lay(racks):
...     plan = fit_pods(Room.of(ask["room"]), Spacing.of(ask["rules"]), racks, ask["trays"]).best
...     return cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> laid = lay(ask["racks"])
```

## See what the trunks share

```pycon
>>> from ictdesign.planning.floor.diverse_paths import diverse_paths
>>> # Do the trunks of the two MDAs run apart?
>>> [found] = diverse_paths(laid)
>>> found.diverse, found.gap_m, found.corridors, round(found.shared_m, 1)
(False, 15.03, (1, 2), 99.6)
>>> for p in found.problems()[:3]:
...     print(p)
warning (mda-corridor): MDA A and MDA B share main corridors 1 and 2: each stands beside them or has trunks there.
warning (mda-tray): Corridor 2 backbone tray carries trunks of both MDA A and MDA B for 1.6 m. One cut there takes Pod 3, Pod 4 and Pod 5 off both.
warning (mda-tray): Corridor 2 backbone tray carries trunks of both MDA A and MDA B for 2.6 m. One cut there takes Pod 3 and Pod 4 off both.
```

Where the availability requirement asks for diverse paths, say so, and each becomes an error:

```pycon
>>> # If they must run apart, the warnings become errors
>>> {p.severity for p in found.problems(required=True)}
{'error'}
```

The MDAs stand 15 m apart, yet their trunks don't run apart. Each pod's trunks to both MDAs start in the
one backbone tray over its main corridor. Trays count as shared in any tray tier, because the tiers hang
from the same hangers. The lengths of tray that cut the most pods off come first.

`cut_off` lists the pods that losing one tray or one fitting takes off both MDAs:

```pycon
>>> # The pods one cut would take down, and the fittings to blame
>>> found.cut_off
('Pod 1', 'Pod 3', 'Pod 4', 'Pod 5', 'Pod 6', 'Pod 7', 'Pod 8')
>>> found.fittings
(('Pod 6', 'Corridor 2 backbone tray'),)
```

No single tray carries all of pod 6's trunks, but they all pass the fitting where its rows meet the
backbone tray. Only pod 2 keeps an MDA whatever is lost: a cross tray meets the backbone tray between its
two lines of spines, so its trunks never all meet.

```pycon
>>> from ictdesign.planning.floor.diverse_paths import add_shared_trays
>>> from ictdesign.spaces.floor import floor_plan
>>> # Mark the shared trays on the plan
>>> d = floor_plan(laid.layout, clearances=False, problems=False)
>>> d = add_shared_trays(d, laid, [found])
```

<!-- output: d as diverse-trunks.svg -->
![The example hall in plan: each backbone tray red over the lengths where one cut takes a pod off both MDAs, and purple over the rest of them, the two cross trays and the row trays nearest the main corridors, where no pod loses both](images/diverse-trunks.svg)

## Compare two places for the MDAs

An [area rule](area-rules.md) that puts both MDAs in the first rows of pod 1 makes it worse:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.distribution import AreaRule, AreaRules
>>> # Put both MDAs in the first rows, and look again
>>> first = AreaRules((AreaRule("MDA", "1-4", pod=1),))
>>> [close] = diverse_paths(lay(replace(ask["racks"], areas=first)))
>>> close.gap_m, round(close.shared_m, 1), len(close.cut_off)
(1.829, 101.3, 8)
```

The MDAs are now one aisle apart, and every pod can lose both.

## Check it with the routing engine

The check above is arithmetic on straight trays. `study` finds the same trunks with the
[routing engine](tray-routing.md), and [`routing.diverse`](../reference/routing/diverse.md) reads the shared
risks off their routes:

```pycon
>>> from ictdesign.routing.diverse import fail, shared
>>> # The same answer from the routes themselves
>>> study = laid.study("MDA-*")
>>> a, b = ([r for n, r in study.routes.items() if m in n] for m in ("MDA-A", "MDA-B"))
>>> trays = {t.split(":")[1] for t in shared(a, b, kinds=["tray"])}
>>> trays == {t.tray for t in found.trays}
True
```

`fail` takes a tray out and looks for another way for every route it cut. Here is the first length of
corridor 2's backbone tray, past pod 3:

```pycon
>>> # Cut one tray, and see which links are lost
>>> cut = fail(study.graph, list(study.routes.values()), "tray:Corridor 2 backbone tray:1:1")
>>> len(cut.lost), cut.cut_off
(8, 8)
```

All eight of pod 3's routes are lost, four to each MDA, and none has a way round.

## Judge layouts by it

The measure `shared_tray_m` in a [rule file](layout-rules.md) gives the shared length, as a limit or as a
goal for [the search](search-a-hall.md):

```pycon
>>> from ictdesign.planning.floor.rules import loads
>>> # Make it a goal: score each plan by the length they share
>>> rules = loads("""
... format = "ictdesign.layout-rules"
... schema = 1
... name = "Trunks apart"
...
... [[goal]]
... id = "apart"
... name = "Tray both MDAs share"
... measure = "shared_tray_m"
... args = {a = "MDA-A*", b = "MDA-B*"}
... want = "least"
... """)
>>> round(rules.judge(laid).goals["apart"], 1)
99.6
```

Where diverse paths are required, make it a limit instead. The search then leaves out every layout that
breaks it:

```pycon
>>> # Or make it a limit a plan must meet
>>> rules = loads("""
... format = "ictdesign.layout-rules"
... schema = 1
... name = "Trunks apart, required"
...
... [[limit]]
... id = "apart"
... name = "Tray both MDAs share"
... measure = "shared_tray_m"
... args = {a = "MDA-A*", b = "MDA-B*"}
... at_most = 0
... basis = "owner"
... tied_to = "The hall's availability requirement: diverse paths"
... why = "One cut must not take a pod off both MDAs"
... ask = "owner"
... """)
>>> rules.judge(laid).ok
False
```

`ictutils hall-plan` runs the check on the best layout of a hall with two MDAs or more, and its notes name
the corridors, the length of tray they share and the pods that can lose both.

## Lay a second backbone tray

The planner lays one backbone tray over each main corridor, so a pod with trunks to both MDAs always shares
part of it. Where diverse paths are only preferred, that is fine: use the check to compare layouts and to see
which pods depend on one tray. Where they are required, `backbone_trays=2` lays two, A along one side of each
main corridor and B along the other. It takes three more choices to share nothing:

- **Each MDA at its own end of the hall.** The two cross trays then hang either side of all the pods. The
  trunks to MDA A leave by one and those to MDA B by the other.
- **Each spine rack with trunks to one MDA.** `beside` takes the spines in the rows beside tray A for MDA A,
  and those beside tray B for MDA B. Each has 24 trunks here in place of 12 to both, so a pod has as many as
  before.
- **Rows that give each pod as many spines on both sides.** Rows of 22 cabinets at most do that here. The
  planner refuses a layout where fewer than half of a pod's spines stand beside the tray.

```pycon
>>> from ictdesign.planning.floor.pods import PodTrays
>>> from ictdesign.planning.floor.search import search
>>> # Two 24 in backbone trays, an MDA at each end, and spines for each
>>> trays = PodTrays(backbone_in=(24, 6), cross_in=(24, 6), backbone_trays=2)
>>> ends = AreaRules((AreaRule("MDA", "1-2, 27-28"),))
>>> cables = [replace(c, beside=c.b[4], quantity=24) if c.a == "SPINE" else c for c in ask["cables"]]
>>> asked = ask | {
...     "rules": ask["rules"].changed("row-max", 22),
...     "cables": cables,
...     "trays": trays,
...     "racks": replace(ask["racks"], areas=ends),
... }
>>> best = search(**asked).best
>>> [apart] = diverse_paths(best.cabling)
>>> apart.trays, apart.fittings, apart.cut_off, apart.a_trunks == apart.b_trunks
((), (), (), True)
```

```pycon
>>> # The trays over the plan: none is marked as shared
>>> d = floor_plan(best.cabling.layout, clearances=False, problems=False)
>>> d = add_shared_trays(d, best.cabling, [apart])
```

<!-- output: d as diverse-trunks-two-trays.svg -->
![The example hall in plan with two backbone trays along the sides of each main corridor, an MDA in the first line and one in the last, and a cross tray outside each. No tray is red or purple](images/diverse-trunks-two-trays.svg)

The routing engine finds no tray and no fitting in common either:

```pycon
>>> # Ask the routing engine for the same trunks
>>> study = best.cabling.study("MDA-*")
>>> a, b = ([r for n, r in study.routes.items() if m in n] for m in ("MDA-A", "MDA-B"))
>>> shared(a, b, kinds=["tray", "fitting"])
()
```

One thing is still shared. Both backbone trays hang over the same main corridor, and the check says so:

```pycon
>>> # What is left: the corridors themselves
>>> for p in apart.problems():
...     print(p)
warning (mda-corridor): MDA A and MDA B share main corridors 1 and 2: each stands beside them or has trunks there.
```

Whether two trays over one corridor are enough depends on what the availability requirement asks for. If it
asks for separate corridors, this layout doesn't meet it. The limit on `shared_tray_m` above passes.

## Weigh what it adds

`second_tray` compares the plan with the same rows under one backbone tray:

```pycon
>>> from ictdesign.planning.floor.diverse_paths import second_tray
>>> # The price of the second tray
>>> more = second_tray(best.cabling)
>>> round(more.tray_m), more.supports, more.corridor_mm, more.was_mm
(47, 28, 2489, 1830)
```

It adds 47 m of tray on 28 more supports. The main corridors have to be 2,489 mm wide or wider, for both trays
and their fittings, where the rules allow 1,830 mm. Two 30 in trays need 3,098 mm, and the planner says so when
the rules don't allow a corridor that wide.

The rest of the price is in the layout. This one holds 7 pods where the first held 8, because the MDAs stand at
the ends of the hall, and its longest cable is longer:

```pycon
>>> # Pods, and the longest cable in meters: before and after
>>> for got in (laid, best.cabling):
...     print(len(got.plan.pods), round(max(r.length_mm for r in got.routes.values()) / 1000, 1))
8 37.4
7 48.6
```

In [a hall's file](plan-a-hall.md), the same choices are:

```toml
[trays]
backbone_in = [24, 6]
cross_in = [24, 6]
backbone_trays = 2

[[distribution.rule]]
area = "MDA"
rows = "1-2, 27-28"

[[cable]]
assembly = "MPO trunk"
a = "SPINE"
b = "MDA-A-*"
quantity = 24
within = "hall"
in_turn = true
beside = "A"            # and "B" for the trunks to MDA B
```

`ictutils hall-plan` then notes what the second tray adds.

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

## What it takes to pass

The planner lays one backbone tray over each main corridor, so a pod with trunks to both MDAs always shares
part of it. Where diverse paths are only preferred, that is fine: use the check to compare layouts and to see
which pods depend on one tray. Where they are required, trunks that share nothing need a second way out of each pod, such as another backbone tray on its own side of the hall, which
the planner doesn't lay yet.

# Poles or ducts

So far the cables follow the middle of the street. Real ones hang from poles or lie in ducts. The
choice hardly changes the light, but it decides most of the cost, the permits and what can go wrong.

| | On poles | In ducts |
| --- | --- | --- |
| Speed and cost to build | Faster and usually cheaper, if the poles exist | Slow, since every meter is dug or bored |
| Who decides | The poles' owner, who may ask for changes first | The street's owner, with a permit |
| What breaks it | Storms, trees, vehicles | Digging |
| Adding a cable later | Another application for each pole | Quick, if a duct was left empty |
| Look | Visible | Hidden |

Many towns end up with both: poles where they already stand, and ducts in new streets.

## On poles

[`pathways.pole_lines`](../../../reference/pathways/pole_lines.md) sets a line of poles along each
street, or in the alley where there is one, no more than 45 m apart:

```pycon
>>> from collections import Counter
>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.pathways.pole_lines import pole_lines
>>> from ictdesign.spaces.towns import town
>>> # Put poles along the town's streets
>>> site = town(500, seed=0)
>>> poled = pole_lines(site)
>>> spans = [w for w in poled.pathways if w.kind == "aerial"]
>>> len(poled.poles), len(spans)
(289, 303)
>>> # What the spans cross
>>> Counter(crossing.surface for span in spans for crossing in span.crossings)
Counter({'road': 53, 'water': 2, 'railroad': 1})
```

The 56 crossings need the most care. A cable must hang high enough over a road, and higher over a
railroad, which also has an owner of its own to ask. The same design now runs from pole to pole:

```pycon
>>> # The same design, run on the poles
>>> air = design(poled, pon_class="xgs-pon-n1", guide="aerial")
>>> len(air.fats), len(air.fdhs), len(air.splitters), air.check()
(115, 4, 20, [])
>>> from ictdesign.network.pon.ftth_views import route_plan
>>> d = route_plan(air, scale=5000)
```

<!-- output: d as aerial-plan.svg -->
![The same network on pole lines at 1:5000: poles and spans along the streets and down the alleys, with feeders, distribution cables and drops on them](images/aerial-plan.svg)

The light doesn't notice, but the poles do. Each cable pulls on them, above all where a line turns or ends. The
library lashes the cables to steel strand and checks the height over each crossing and the load on
every pole:

```pycon
>>> from ictdesign.network.pon.ftth import lashed
>>> from ictdesign.pathways import aerial, pole_loading
>>> # Hang the cables, then check clearances and the poles' loads
>>> strung = lashed(air)
>>> aerial.check(strung), pole_loading.check(strung)
([], [])
>>> # Poles that need a guy
>>> sum(1 for pole in strung.poles if pole.guys)
82
```

Both lists are empty, so everything passes, with guy wires on the poles that need them. The check
assumes sound poles with room on them. A real design starts with a survey of each pole, and some will
have to be replaced.

## In ducts

[`network.pon.ftth_osp`](../../../reference/network/pon/ftth_osp.md) puts the network underground: a
duct 610 mm deep along every street that needs one, a hand hole wherever cables meet, and a pedestal
at each terminal:

```pycon
>>> from ictdesign.network.pon.ftth_osp import to_site_pon
>>> # Or put it all underground
>>> below, pon = to_site_pon(design(site, pon_class="xgs-pon-n1"))
>>> Counter(s.type for s in below.structures)
Counter({'pedestal-10x10x36': 108, 'handhole-30x48x36-t22': 30})
>>> Counter(cable.cable for cable in below.cables)
Counter({'loose-tube-72': 38, 'direct-buried-96': 7, 'adss-144': 3})
```

Every cable carries a coil of spare length, so that a closure can be lifted out and worked on, and a
cut can be repaired. The check finds five places where that coil doesn't fit:

```pycon
>>> # Is there room for each cable's spare coil?
>>> found = below.check()
>>> len(found)
5
>>> print(found[0].message)
D-2.2's 300 mm coil does not fit in FAT-2.20, 254 mm across inside.
```

A pedestal is only 254 mm wide inside, and the cable may not be bent that tightly. This is a real
finding, the kind that otherwise turns up on site. Two answers work: put the coil in the nearest hand
hole, or set a hand hole there in place of the pedestal. The second is one line:

```pycon
>>> from dataclasses import replace
>>> tight = {problem.refs[1] for problem in found}
>>> below.structures = [
...     replace(s, type="handhole-30x48x36-t22") if s.tag in tight else s for s in below.structures
... ]
>>> below.check()
[]
```

## Before anyone digs or climbs

- **Ask first.** Call the local utility locating service before digging: 811 in the United States.
- **Keep clear of power.** Communications cables hang below power lines, with a safety space between
  them that the electrical code sets.
- **Leave an empty duct.** It costs little while the trench is open, and a great deal afterward.
- **Record what was built.** The map of the finished network is worth more than the plan.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.

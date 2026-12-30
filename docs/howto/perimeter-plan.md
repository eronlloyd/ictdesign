---
index: 247
group: "Security"
summary: "a fence split into detection zones, gates and crash-rated barriers, clear zones and standoff on one site plan, with every gap reported."
---

# Draw a perimeter security plan

A perimeter plan has to answer a few questions before anyone prices a fence. Which stretch did
the alarm come from? Will the barriers stop the vehicle the owner is worried about? Is
there room between them and the building? This recipe lays out a small site with
[`security.perimeter`](../reference/security/perimeter.md), checks it, fixes what the check
finds, and draws the plan.

Zone lengths, clear zone widths and vehicle ratings are planning values in
[`data/security_perimeter.toml`](../reference/data/security_perimeter.md), marked
`needs_validation`: use the maker's listing, the barrier's test report and the owner's
criteria. The site here is made up. A real perimeter plan is sensitive, so keep it off shared
drives.

## Lay out the fence and its zones

Coordinates are in meters, as on the site plan. A fence is closed unless you say otherwise, and
`zones_along` splits it into equal detection zones no longer than the sensor kind covers:

```pycon
>>> from ictdesign.security.perimeter import (
...     Barrier,
...     Fence,
...     Gate,
...     check,
...     detection_kind,
...     perimeter_plan,
...     rating,
...     zones_along,
... )
>>> # A fence round the site, in meters
>>> fence = Fence("Site fence", [(0, 0), (120, 0), (120, 80), (0, 80)])
>>> fence.length_m
400.0
>>> # How long a zone of this kind may be
>>> detection_kind("fence-vibration").max_zone_m
100.0
>>> # So it takes four
>>> zones = zones_along(fence, "fence-vibration")
>>> [(z.number, z.start_m, z.end_m) for z in zones]
[(1, 0.0, 100.0), (2, 100.0, 200.0), (3, 200.0, 300.0), (4, 300.0, 400.0)]
```

## Add the gate, the barriers and the building

A gate sits at a distance along the fence. A barrier line has the crash rating from its test
report, and an older K rating is read as the ASTM F2656 rating it matches:

```pycon
>>> # The building, a gate, and bollards before the door
>>> building = [(30, 30), (90, 30), (90, 52), (30, 52)]
>>> gate = Gate("Main gate", at_m=98, width_m=8, rating="M50-P1")
>>> bollards = Barrier("Front bollards", [(30, 15), (90, 15)], "K8")
>>> # The older rating's present name
>>> str(rating("K8"))
'M40-P1'
```

The [vehicle barrier ratings sheet](../resources/reference-sheets.md#vehicle-barrier-ratings-what-m50-p1-means)
takes a rating apart: the vehicle, its speed and how far it got.

## Check it against what the site needs

Say what the owner requires: here an M50-P1 rating, 25 m between the barriers and the building,
and clear ground on both sides of the fence. The generator pad stands 4 m inside it:

```pycon
>>> # What the site needs, and what doesn't meet it
>>> needs = {"required": "M50-P1", "building": building, "standoff_m": 25}
>>> for p in check(fence, zones, gates=[gate], barriers=[bollards], obstacles=[(60, 4)], **needs):
...     print(p.kind, "-", p.message)
gate-zones - Main gate spans zones 1 and 2; put a gate in one zone, or give it its own.
rating - Front bollards is rated M40-P1 (K8); the site needs M50-P1.
standoff - Front bollards is 15 m from the building; the standoff is 25 m.
clear-zone - (60, 4) stands 4 m inside the fence, in the 9 m clear zone.
```

## Fix what it finds

Each message says what to change. The gate moves 12 m along into zone 2, the bollards become M50-P1 and
move out to 4 m from the fence, which leaves 26 m to the building, and the generator pad moves
beside the building:

```pycon
>>> # Move the gate into one zone, and use stronger bollards farther out
>>> gate = Gate("Main gate", at_m=110, width_m=8, rating="M50-P1")
>>> bollards = Barrier("Front bollards", [(30, 4), (90, 4)], "M50-P1")
>>> check(fence, zones, gates=[gate], barriers=[bollards], obstacles=[(100, 45)], **needs)
[]
```

## Draw the plan

`perimeter_plan` draws the zones along the fence in turn, each numbered outside it, with the
gate and barriers named with their ratings, the clear zones and the standoff line:

```pycon
>>> # Draw the plan
>>> plan = perimeter_plan(
...     fence, zones, gates=[gate], barriers=[bollards], building=building, standoff_m=25
... )
```

<!-- output: plan as perimeter-plan.svg -->
![The site plan: a rectangular fence in four numbered detection zones, a gate and a line of bollards on the front, clear zones on both sides of the fence and the standoff line around the building](images/perimeter-plan.svg)

A plan with no problems says the layout holds together. Whether it gives a response force
enough time is a separate question, which
[`security.analysis`](../reference/security/analysis.md) answers for a path through the site.
The [physical security topic guide](../topics/security.md) lists the rest of the package.

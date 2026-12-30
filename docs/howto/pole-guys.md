---
index: 315
group: "Outside plant"
summary: "the pull of a pole line's spans on its dead ends and angles, the groundline moment against each pole's class, down guys at their bearings, the guys' strand and anchors, and the strand map."
---

# Guy a pole line and check its poles

A strand pulls on every pole it is tied to. In a straight line the pulls of the two spans cancel;
at a dead end or an angle they don't, and what is left either goes into a down guy and its
anchor or bends the pole at its groundline. This recipe lays out a short pole line with
[`pathways.aerial`](../reference/pathways/aerial.md), finds the poles that need guys with
[`pathways.pole_loading`](../reference/pathways/pole_loading.md), guys them, and checks the
guys' strand and anchors.

These are **planning numbers, not a structural design**: they find the poles and guys a design
should look at again, and the engineer of record decides. The class loads and load factors in
[`pole_loading.toml`](../reference/data/pole_loading.md) restate ANSI O5.1 and the NESC through
public sources, and need validation.

## The pole line

Quarry Lane runs east from P-1 to P-3, then turns 30° to the north to P-4. Four 12.2 m (40 ft)
class 4 wood poles carry three 60 m spans of 6M strand with a fiber cable lashed to it, in one
tension section:

```pycon
>>> from ictdesign.cabling.osp import osp_cable
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Pole
>>> from ictdesign.spaces.site import Site
>>> # Four poles in a line that turns at the third
>>> fiber = osp_cable("loose-tube-144").line()
>>> at = {"P-1": (0, 0), "P-2": (60000, 0), "P-3": (120000, 0), "P-4": (172000, -30000)}
>>> site = Site("Quarry Lane", poles=[Pole(tag, x, y, 12.2) for tag, (x, y) in at.items()])
>>> tags = list(at)
>>> # A span between each two
>>> site.pathways += [
...     Span(f"S-{i + 1}", (at[a], at[b]), a=a, b=b, cables=(fiber,), section="A", heights_m=(6.5, 6.5))
...     for i, (a, b) in enumerate(zip(tags, tags[1:]))
... ]
>>> [round(s.length_m) for s in site.pathways]
[60, 60, 60]
```

The site grid runs y south, so P-4's negative y puts it north of the line.

## What each pole carries

`pole_loading.schedule` gives each pole's unbalanced pull from its spans' loaded tension, what
is left of it unguyed, the wind on half of each span, and the moment all that makes at the
groundline against what the pole's class takes (its class load applied 2 ft below the top,
times the NESC grade B strength factor):

```pycon
>>> from ictdesign.pathways import pole_loading
>>> # What the wind and the wires ask of each pole
>>> header = pole_loading.SCHEDULE_HEADER
>>> header[0], header[2], header[5], header[7]
('Pole', 'Unbalanced pull (kN)', 'Groundline moment (kN·m)', 'Of capacity (%)')
>>> for row in pole_loading.schedule(site):
...     print(row[0], row[2], row[5], row[7])
P-1 12.13 83.1 123
P-2 0.00 8.4 12
P-3 6.28 49.2 73
P-4 12.13 83.1 123
```

The two dead ends take the section's whole loaded tension, 12 kN, at the strand's height, and no
class 4 pole holds that alone. P-2, in the straight, carries only the wind. The angle at P-3
leaves the resultant of two tensions 30° apart, which the pole can take, at 73 %. The check says
the same with its reasons:

```pycon
>>> # The end poles are pulled over
>>> [p.refs for p in pole_loading.check(site)]
[('P-1', 'S-1'), ('P-4', 'S-3')]
```

## Guy the dead ends and the angle

A [`Guy`](../reference/pathways/structures.md) runs from its height on the pole to an anchor
`lead_m` away, toward a bearing (counterclockwise from east, as on the page). It goes opposite
the pull it takes: west at P-1, back along the line at P-4, and at P-3 opposite the bisector of
the two spans. Guyed at the strand's height, the pull leaves no moment at the groundline:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways.structures import Guy
>>> # A guy at each end and at the corner
>>> guys = {
...     "P-1": Guy(6.5, 4.5, 180),
...     "P-3": Guy(6.5, 4.5, 285, anchor_n=20000),
...     "P-4": Guy(6.5, 4.5, 30),
... }
>>> # Put them on, and look again
>>> site.poles[:] = [replace(p, guys=(guys[p.tag],)) if p.tag in guys else p for p in site.poles]
>>> for row in pole_loading.schedule(site):
...     print(row[0], row[3], row[7], row[8])
P-1 0.00 6 yes
P-2 0.00 12 no
P-3 0.00 12 yes
P-4 0.00 6 yes
>>> # An empty list: every pole holds
>>> pole_loading.check(site)
[]
```

## Draw the pole line

The strand map draws each pole with its height and class, each span with its length and strand,
and each guy out along its bearing to its anchor:

```pycon
>>> from ictdesign.spaces.site_plan import strand_map
>>> d = strand_map(site)
```

<!-- output: d as pole-guys-strand-map.svg -->
![The Quarry Lane strand map: P-1 to P-3 running east and P-4 turned 30° north, each span labeled 60.0 m 6M, with guys drawn from P-1 to the west, from P-3 opposite the angle and from P-4 back along the line](images/pole-guys-strand-map.svg)

## Check the guys and anchors

A guy's tension is its horizontal pull times its length over its lead, so a steep guy pulls far
harder than the strand does. `guy_loads` gives each guy's tension against what its strand allows
(its rated breaking strength times the grade's guy factor) and the anchor's rating when the
anchor maker's is given:

```pycon
>>> # The pull in each guy, and the most it may have
>>> for g in pole_loading.guy_loads(site):
...     print(g.pole, round(g.tension_n / 1000, 1), round(g.allowed_n / 1000, 1), g.anchor_n)
P-1 21.3 24.0 None
P-3 11.0 24.0 20000
P-4 21.3 24.0 None
```

Where a lot line or a driveway shortens the lead, the tension climbs. At a 2 m lead P-1's guy
pulls 41 kN, more than 6M strand allows, and 10M strand takes it:

```pycon
>>> # An anchor too near the pole overloads the guy
>>> site.poles[0] = replace(site.poles[0], guys=(Guy(6.5, 2.0, 180),))
>>> [p.kind for p in pole_loading.check(site)]
['guy']
>>> # A stronger strand holds it
>>> site.poles[0] = replace(site.poles[0], guys=(Guy(6.5, 2.0, 180, strand="10m"),))
>>> pole_loading.check(site)
[]
```

`grade_slug="grade-c"` checks to NESC grade C construction instead, with smaller load
factors; grade B is the default, as for crossings of roads and rails.

The other half of an aerial design is where on the pole the strand goes, and its clearances:
see `aerial.clearances` and `aerial.spacing` in [`pathways.aerial`](../reference/pathways/aerial.md).

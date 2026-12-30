---
date: 2027-01-15T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: who-is-on-the-pole
draft: true
description: "Who is on the pole: a communication strand on a joint-use pole, kept below the power and apart from the streetlight, high enough over a rail spur, and assessed against the NESC provisions."
tags:
  - pathways
  - spaces
---

# Who is on the pole: attachments and clearances

A telecom strand rarely has a pole to itself. On a joint-use pole the electric company owns the
top, with its primary conductors and the neutral below them; a city's streetlight bracket may
sit lower still; and the communication space is below all of them, above the clearance the
strand must keep over whatever it crosses. The
[outside plant](2027-01-08-outside-plant.md) in 0.7 checks both: the separations at the pole
and the clearance at the strand's lowest point.

<!-- more -->

## The pole and what is on it

Each [`Pole`](../../reference/pathways/structures.md) lists the other owners' attachments,
each an [`Attachment`](../../reference/pathways/structures.md) with its height above grade and
its kind (`supply`, `neutral`, `streetlight` or another `communication` attachment). The
strand's own height on each pole is its span's `heights_m`. Mill Road's 13.7 m (45 ft) poles
carry the primary at 10.4 m, the neutral at 9.1 m and a streetlight bracket at 8.2 m, and the
new span crosses a rail spur halfway:

```pycon
>>> from ictdesign.cabling.osp import osp_cable
>>> from ictdesign.pathways.aerial import Crossing, Span, check
>>> from ictdesign.pathways.structures import Attachment, Pole
>>> from ictdesign.spaces.site import Site
>>> # What the electric company and the city have on each pole
>>> def power(light_m):
...     return (
...         Attachment(light_m + 2.2, "supply", "Electric co.", "Primary"),
...         Attachment(light_m + 0.9, "neutral", "Electric co.", "Neutral"),
...         Attachment(light_m, "streetlight", "City", "Streetlight"),
...     )
>>> # Two poles with those on them
>>> site = Site(
...     "Mill Road",
...     poles=[
...         Pole("P-1", 0, 0, 13.7, pole_class="3", attachments=power(8.2)),
...         Pole("P-2", 60000, 0, 13.7, pole_class="3", attachments=power(8.2)),
...     ],
... )
>>> # Our cable between them, over a railroad track
>>> site.pathways.append(
...     Span(
...         "S-1",
...         ((0, 0), (60000, 0)),
...         a="P-1",
...         b="P-2",
...         cables=(osp_cable("loose-tube-144").line(),),
...         heights_m=(8.0, 8.0),
...         crossings=(Crossing(30, "railroad", label="Rail spur"),),
...     )
... )
>>> # What is too close
>>> for p in check(site):
...     print(p.message)
S-1 is 6.79 m above railroad tracks over Rail spur (30.0 m from its first pole, ice state); it needs 7.16 m. Raise its attachments or shorten the span.
On pole P-1, Streetlight and S-1 are 0.20 m apart; they need 0.30 m.
On pole P-2, Streetlight and S-1 are 0.20 m apart; they need 0.30 m.
```

Two things are wrong, and they pull opposite ways. At the pole, the strand is 0.20 m from the
streetlight bracket, which wants 12 in (NESC Rule 238 as joint-use specifications restate it).
Over the rails, the strand's lowest point in the iced state is 6.79 m up, and rails want 23.5 ft
(7.16 m). The separations are the rows of
[`aerial_clearances.toml`](../../reference/data/aerial_clearances.md); the clearance is taken in
the worse of the hot state (120 °F) and the iced one.

## Moving down makes it worse

Lowering the strand to clear the bracket fixes the pole and loses more height over the rails:

```pycon
>>> from dataclasses import replace
>>> # Move the cable down
>>> site.pathways[0] = replace(site.pathways[0], heights_m=(7.85, 7.85))
>>> # Now it is too low over the track
>>> [p.kind for p in check(site)]
['clearance']
>>> from ictdesign.pathways.aerial import clearances
>>> # How high it is, and how high it must be
>>> [(c.where, c.clearance_m, round(c.required_m, 2)) for c in clearances(site)]
[('span', 6.645, 4.72), ('Rail spur', 6.645, 7.16)]
```

There's no room left in the communication space of a 45 ft pole. A 50 ft (15.2 m) pole, with
every attachment moved up the same 1.2 m, makes the room:

```pycon
>>> # Use taller poles
>>> site.poles[:] = [replace(p, length_m=15.2, attachments=power(9.4)) for p in site.poles]
>>> site.pathways[0] = replace(site.pathways[0], heights_m=(9.05, 9.05))
>>> # An empty list: that solved it
>>> check(site)
[]
>>> # The height over each place
>>> [(c.where, c.clearance_m) for c in clearances(site)]
[('span', 7.845), ('Rail spur', 7.845)]
```

The pole elevation shows the result: the owners from the top down, and the strand below the
bracket with the room it needs:

```pycon
>>> from ictdesign.spaces.site_plan import pole_elevation
>>> # Draw a pole
>>> d = pole_elevation(site, "P-1")
```

<!-- output: d as pole-elevation-joint-use.svg -->
![P-1, a 15.2 m joint-use pole in elevation: the primary at 11.6 m, the neutral at 10.3 m, the streetlight bracket at 9.4 m and the communication strand S-1 at 9.05 m, with the setting depth below grade](../images/pole-elevation-joint-use.svg)

## The provisions behind the checks

Each of these rules is a provision of `data/provisions/nesc.toml`, read by
[`provisions`](../../reference/provisions.md),
and `covering` finds the provisions a check tests. With the checks clean, the design meets
them, and `assess` says so. One point stays unknown: separation from the power at mid-span,
which depends on the power's sag, not ours, and is checked by hand:

```pycon
>>> from ictdesign.provisions import assess, covering, document
>>> # The clauses this check follows
>>> [p.clause for p in covering("pathways.aerial.spacing")]
['235C', '238']
>>> # The code itself
>>> nesc = document("nesc")
>>> # Say what has been checked
>>> a = assess(
...     nesc,
...     {
...         "clearances/ground": True,
...         "clearances/sag-states": True,
...         "clearances/at-structure": True,
...         "clearances/streetlight": True,
...     },
... )
>>> # These still need an answer
>>> a.outcome("clearances/mid-span"), a.outcome("clearances")
('unknown', 'unknown')
```

The provisions restate NESC Rules 232, 235 and 238 through USDA RUS bulletins and joint-use
practice; they are `proposed` until someone checks them against the edition the project
names, and the licensing check of the
[outside plant plan](https://github.com/eronlloyd/ictdesign/issues/670) still stands.
[Check a design against codes and standards](../../howto/provisions.md) shows how an
assessment records the points a design sets aside.

## Learn more

- [`pathways.aerial`](../../reference/pathways/aerial.md) and
  [`pathways.structures`](../../reference/pathways/structures.md).
- [Sag and tension on a strand](2027-01-13-sag-and-tension.md), for where the lowest point
  comes from.
- [Guy a pole line and check its poles](../../howto/pole-guys.md), for the pull on the poles.

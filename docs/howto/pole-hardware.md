---
index: 317
group: "Outside plant"
summary: "pole line hardware drawn part by part, the usual attachments sized to the pole, written as text, checked and counted for a site."
---

# Build pole attachments

Every strand, guy and drop on a pole hangs on hardware: a bolt through the pole, a washer
against the wood, a clamp or an eye, and a nut and locknut on the far side.
[`pathways.pole_hardware`](../reference/pathways/pole_hardware.md) has those parts, drawn to
scale. It puts them together the way a crew does, picks the bolt for the pole, checks the
attachment, and counts it for a site. This is phase 1 of the
[outside plant hardware plan](https://github.com/eronlloyd/ictdesign/issues/730).

The parts come from [`pole_hardware.toml`](../reference/data/pole_hardware.md). Their sizes and
ratings are generic and typical of makers' catalogs, and every row has a source and is marked
for validation. Use the products and the pole owner's standards your project names.

## The parts

`parts()` lists every part. Each bolt comes in its stock lengths, and `parts_drawing` draws one
of each kind from the side, to scale:

```pycon
>>> from ictdesign.pathways import pole_hardware as ph
>>> # The lengths this bolt is made in, in inches
>>> ph.bolt_lengths_in("machine-bolt", 0.625)
(8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0)
>>> # One bolt, and what it holds in kilonewtons
>>> b = ph.bolt("thimble-eye-bolt", 0.625, 14)
>>> b.name, round(b.rated_n / 1000, 1)
('5/8 in × 14 in thimble eye bolt', 55.2)
>>> d = ph.parts_drawing()
```

<!-- output: d as pole-hardware-parts.svg -->
![The pole line hardware, each drawn from the side to scale: machine, thimble eye, angle thimble eye, double-arming and J-bolts, square curved and round washers, square nut and locknut, the 3-bolt strand clamp, guy grips, the J-hook, the drop wire clamp, the guy hook, the eye nut, the standoff bracket, the cable extension arm, the lag screw and the lashing wire clamp](images/pole-hardware-parts.svg)

## An attachment, named

The named assemblies in `ASSEMBLIES` build the usual attachments for a pole of a given
diameter. Each one picks the shortest stock bolt that goes through the pole, its washers and
its clamp, and still leaves the nut and locknut full thread. Strand passing a pole goes in a
3-bolt strand clamp:

```pycon
>>> # Hang a strand on a pole, and list the parts
>>> a = ph.strand_suspension(pole_diameter_mm=305)
>>> [(n, p.described) for n, p in a.items()]
[(1, '5/8 in × 16 in machine bolt'), (1, 'square curved washer, 5/8 in'), (1, '3-bolt strand clamp, 5/8 in'), (1, 'square nut, 5/8 in'), (1, 'locknut, 5/8 in')]
>>> # How long the bolt must be, and no problems
>>> round(a.needs_mm), ph.check(a)
(386, [])
>>> d = ph.assembly_drawing(a)
```

<!-- output: d as pole-hardware-suspension.svg -->
![The strand suspension in plan, cut through a 305 mm pole: the machine bolt's head and square curved washer on the left, the strand clamp, square nut and locknut on the right, the strand in the clamp, each part numbered, the parts list beside it and the 16 in bolt dimensioned](images/pole-hardware-suspension.svg)

A 14 in bolt is 356 mm under its head, short of the 386 mm this one needs, so the assembly takes
16 in. On a thinner pole it takes a shorter bolt:

```pycon
>>> # A thinner pole takes a shorter bolt
>>> ph.strand_suspension(pole_diameter_mm=230).head.name
'5/8 in × 14 in machine bolt'
```

A guy or a strand that ends at the pole goes round the thimble of a thimble eye bolt in a guy
grip. When a 5/8 in eye is rated below the strand's breaking strength, the assembly takes a
3/4 in eye:

```pycon
>>> # A stronger strand needs a thicker bolt
>>> [ph.guy_attachment(strand=s).head.name for s in ("6m", "16m")]
['5/8 in × 14 in thimble eye bolt', '3/4 in × 14 in thimble eye bolt']
>>> d = ph.assembly_drawing(ph.guy_attachment(strand="6m"))
```

<!-- output: d as pole-hardware-guy.svg -->
![The guy attachment in plan: the thimble eye bolt's eye on the left with the guy grip round its thimble, and the square curved washer, square nut and locknut on the far side of the pole](images/pole-hardware-guy.svg)

A cable extension arm holds the strand 24 in off the pole, with its clamp at the arm's end and a
lag screw for its brace:

```pycon
>>> d = ph.assembly_drawing(ph.extension_arm())
```

<!-- output: d as pole-hardware-arm.svg -->
![The extension arm in plan: the arm on the far side of the pole, held by the bolt's nut and locknut, with the strand clamp and strand at its end](images/pole-hardware-arm.svg)

## Every named attachment

`named` builds any of the eight by its name in `ASSEMBLIES`, for a strand and a pole. Under
each drawing are the pole's diameter, how far an arm or bracket holds the strand off the pole,
and the bolt's stock length against the length the attachment needs:

```pycon
>>> # The assemblies you can ask for by name
>>> list(ph.ASSEMBLIES)
['strand-suspension', 'strand-dead-end', 'guy-attachment', 'j-bolt-support', 'drop-hook', 'guy-hook', 'extension-arm', 'standoff']
```

A strand that ends at the pole, in a guy grip round a thimble eye bolt:

```pycon
>>> d = ph.assembly_drawing(ph.named("strand-dead-end"))
```

<!-- output: d as pole-hardware-dead-end.svg -->
![The strand dead-end in plan: the thimble eye bolt's eye on the left with the strand's guy grip round its thimble, the square curved washer, square nut and locknut on the far side, and dimensions for the 305 mm pole and the 14 in bolt](images/pole-hardware-dead-end.svg)

Light strand carried in the hook of a J-bolt:

```pycon
>>> d = ph.assembly_drawing(ph.named("j-bolt-support"))
```

<!-- output: d as pole-hardware-j-bolt.svg -->
![The J-bolt support in plan: the strand lies in the J-bolt's hook on the left, and the square curved washer, square nut and locknut hold the bolt on the far side](images/pole-hardware-j-bolt.svg)

A service drop on a J-hook driven into the pole, held by a drop wire clamp:

```pycon
>>> d = ph.assembly_drawing(ph.named("drop-hook"))
```

<!-- output: d as pole-hardware-drop-hook.svg -->
![The drop hook in plan: the J-hook driven into the pole's face, the drop wire clamp hung from it and the drop running off to the right](images/pole-hardware-drop-hook.svg)

A guy on a guy hook under the head of a machine bolt:

```pycon
>>> d = ph.assembly_drawing(ph.named("guy-hook"))
```

<!-- output: d as pole-hardware-guy-hook.svg -->
![The guy hook in plan: the machine bolt's head on the left holding the guy hook, the guy grip hung in the hook, and the washer, nut and locknut on the far side](images/pole-hardware-guy-hook.svg)

A standoff bracket holds the strand clear of the pole on a shorter reach than an arm:

```pycon
>>> d = ph.assembly_drawing(ph.named("standoff"))
```

<!-- output: d as pole-hardware-standoff.svg -->
![The standoff in plan: the bracket on the far side of the pole under the nut and locknut, the strand clamp at its end, and a dimension for how far the strand stands off the pole](images/pole-hardware-standoff.svg)

## As a line of text

`describe` writes an attachment as a line, and `parse` reads it back. The line lists the parts
joined by `+` in the order they go on, with `pole` where the bolt goes through the pole, then
the options: `pole`, its diameter, and `strand`, the strand a clamp or grip holds:

```pycon
>>> # Every assembly can be written in words
>>> ph.describe(ph.guy_hook_attachment())
'5/8 in × 16 in machine bolt + guy hook + pole + square curved washer + square nut + locknut + guy grip 6M, pole 305 mm, strand 6M'
>>> # And read back from them
>>> a = ph.parse(
...     "5/8 in × 16 in machine bolt + square curved washer + pole + standoff bracket + square nut + locknut + strand clamp, pole 12 in"
... )
>>> a.pole_diameter_mm, [p.label for p in a.hung]
(304.8, ['3-bolt strand clamp'])
```

A named assembly's slug works as a line too, as in `guy-attachment, strand 16M, pole 12 in`.
`diagnose` lists everything a line gets wrong, each with the words it is about:

```pycon
>>> # Mistakes in the words are pointed out
>>> for e in ph.diagnose("5/8 in × 13 in machine bolt + pole + square nutt, pole 12 ft"):
...     print(e)
A pole's diameter is a length. Write it as pole 305 mm or pole 12 in.
  5/8 in × 13 in machine bolt + pole + square nutt, pole 12 ft
                                                    ^^^^^^^^^^
A 5/8 in machine bolt comes 8, 10, 12, 14, 16, 18, 20, 22, 24 in long, not 13 in.
  5/8 in × 13 in machine bolt + pole + square nutt, pole 12 ft
  ^^^^^^^^^^^^^^^^^^^^^^^^^^^
“square nutt” is not a part. Did you mean square nut?
  5/8 in × 13 in machine bolt + pole + square nutt, pole 12 ft
                                       ^^^^^^^^^^^
```

## Check an attachment

`check` says what is wrong with an attachment you put together yourself: a bolt too short for
the pole, a bolt head or nut on the wood with no washer, a washer or nut for another thread, a
missing nut or locknut, a clamp or grip for another strand, and an eye or hook rated below the
strand it holds:

```pycon
>>> # A bolt too short, and no washer
>>> a = ph.parse("5/8 in × 12 in machine bolt + pole + 3-bolt strand clamp + square nut, pole 305 mm")
>>> for p in ph.check(a):
...     print(p.severity, p.message)
error 5/8 in × 12 in machine bolt is too short for a 305 mm pole, which needs 370 mm: use 16 in.
error The machine bolt's head bears on the pole with no washer under it. Add a square curved washer.
warning The square nut has no locknut over it. Add a locknut.
>>> # A bolt weaker than the strand it holds
>>> a = ph.parse(
...     "5/8 in × 14 in thimble eye bolt + pole + square curved washer + square nut + locknut + guy grip 25M"
... )
>>> print(ph.check(a)[0].message)
The 5/8 in × 14 in thimble eye bolt is rated 55.2 kN, less than 25M strand's 111.2 kN breaking strength. Use a 3/4 in eye bolt, or two.
```

## Hardware for a whole pole line

`attachments(site)` gives each pole of a [`Site`](../reference/spaces/site.md) the hardware
its spans and guys need. Where two spans meet, the strand passes in a strand clamp. Where a span
ends, it dead-ends on an eye bolt. Each guy gets its guy attachment. The poles' diameters can be
given one by one, since a wood pole tapers:

```pycon
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Guy, Pole
>>> from ictdesign.spaces.site import Site
>>> # Three poles with a strand between them
>>> site = Site("Mill Road")
>>> site.poles += [
...     Pole("P-1", 0, 0, 12.2, guys=(Guy(6.4, 4.0, 180),)),
...     Pole("P-2", 60000, 0, 12.2),
...     Pole("P-3", 120000, 0, 12.2, guys=(Guy(6.4, 4.0, 0),)),
... ]
>>> site.pathways += [
...     Span("S-1", ((0, 0), (60000, 0)), a="P-1", b="P-2", heights_m=(6.5, 6.4)),
...     Span("S-2", ((60000, 0), (120000, 0)), a="P-2", b="P-3", heights_m=(6.4, 6.5)),
... ]
>>> # What each pole needs, and at what height
>>> for hw in ph.attachments(site, pole_diameter_mm={"P-2": 280}):
...     print(hw.pole, hw.role, hw.serves, hw.height_m, hw.assembly.head.name)
P-1 dead-end S-1 6.5 5/8 in × 14 in thimble eye bolt
P-1 guy guy 1 6.4 5/8 in × 14 in thimble eye bolt
P-2 strand S-1 and S-2 6.4 5/8 in × 16 in machine bolt
P-3 dead-end S-2 6.5 5/8 in × 14 in thimble eye bolt
P-3 guy guy 1 6.4 5/8 in × 14 in thimble eye bolt
```

The site's [bill of materials](../reference/spaces/site_bom.md) counts this hardware with the
poles, part by part:

```pycon
>>> from ictdesign.spaces import site_bom
>>> # The bolts, nuts and clamps to order
>>> for row in site_bom.bom(site):
...     if "bolt" in row[2] or "nut" in row[2] or "clamp" in row[2]:
...         print(row[0], row[3])
1 3-bolt strand clamp, 5/8 in
4 5/8 in × 14 in thimble eye bolt
5 square nut, 5/8 in
5 locknut, 5/8 in
1 5/8 in × 16 in machine bolt
```

`bom` gives the same count for any list of attachments, without a site.

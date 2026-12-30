---
date: 2027-01-19T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: detect-delay-respond
draft: true
description: "Path analysis in code: detection, delay and response time for a way into a site, the point after which an alarm comes too late, and the weakest path through the layers."
tags:
  - security
---

# New feature: detect, delay, respond, as path analysis in code

A fence, a sensor and a strong door can each be good and still not stop anyone. What matters is
the order: an alarm has to come early enough that the delay still ahead is longer than the time
a guard takes to arrive. [`security.analysis`](../../reference/security/analysis.md) works that
out for a path through a site, using the EASI method (Estimate of Adversary Sequence
Interruption), a published way to put a number on it.

<!-- more -->


    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The site and all its numbers are made up.
    The library holds no default values for any barrier or sensor: they are yours to estimate,
    and a real analysis is sensitive, so protect it.

## A path is a list of steps

Each step has the chance it is detected, how long it takes, and whether detection comes at its
beginning, middle or end:

```pycon
>>> from ictdesign.security.analysis import Element, Response, interruption
>>> # What an intruder has to pass, and how long each takes
>>> path = [
...     Element("Fence", "Climb fence", detect_probability=0.5, delay_s=10, at="B"),
...     Element("Building", "Force door", detect_probability=0.9, delay_s=90, at="M"),
...     Element("Vault", "Cut vault door", detect_probability=0.9, delay_s=240, at="B"),
...     Element("Target", "Remove asset", detect_probability=0.0, delay_s=60),
... ]
>>> # Guards need three minutes
>>> guards = Response(180, sd_s=60, communicate_probability=0.95)
>>> # Do they arrive in time?
>>> result = interruption(path, guards)
>>> # How likely that is, and the last step where it can still work
>>> round(result.interrupt_probability, 3), result.critical
(0.916, 'Cut vault door')
```

The guards take three minutes, give or take one, and 95 % of alarms reach them. They interrupt
this path about nine times in ten. The critical detection point is the last step where an alarm
still leaves them time: everything that detects after it only records what happened.

```pycon
>>> from ictdesign.security.analysis import path_sheet
>>> # Chart it
>>> chart = path_sheet(result)
```

<!-- output: chart as detect-delay-respond-path.svg -->
![A timely detection chart: the four steps as bars of delay in turn, each detection point marked, and the response time measured back from the end, over a table of the analysis](../images/detect-delay-respond-path.svg)

## Delay without detection buys nothing

Take the alarm off the building door and leave only the fence sensor and the vault's. Then move
the vault's alarm from the start of the cut to the end of it. The barriers are the same; only
the moment the alarm sounds has changed:

```pycon
>>> from dataclasses import replace
>>> # What if they are noticed later?
>>> late = [path[0], replace(path[1], detect_probability=0.0), replace(path[2], at="E"), path[3]]
>>> # Less than half the time
>>> round(interruption(late, guards).interrupt_probability, 3)
0.481
```

By the time the vault is open, a minute of work is left and the guards are three minutes away.

## Find the weakest path

An intruder picks the way in, so the path that matters is the weakest one. Give each layer its
options, and `most_vulnerable` tries every combination:

```pycon
>>> from ictdesign.security.analysis import most_vulnerable
>>> # Several ways through each layer
>>> layers = [
...     [
...         Element("Fence", "Climb fence", detect_probability=0.5, delay_s=10, at="B"),
...         Element("Fence", "Follow a car in", detect_probability=0.3, delay_s=5, at="B"),
...     ],
...     [
...         Element("Building", "Force door", detect_probability=0.9, delay_s=90, at="M"),
...         Element("Building", "Break window", detect_probability=0.4, delay_s=30, at="M"),
...     ],
...     [path[2]],
...     [path[3]],
... ]
>>> # Find the weakest way in
>>> worst = most_vulnerable(layers, guards)
>>> # The steps it takes, and how likely the guards stop it
>>> [e.name for e in worst.path], round(worst.interrupt_probability, 3)
(['Follow a car in', 'Break window', 'Cut vault door', 'Remove asset'], 0.837)
```

The vault door still does most of the work here, because it is detected at the start and holds for
four minutes. Try the same site without it, as a store room might be:

```pycon
>>> # Now leave out the vault
>>> open_room = most_vulnerable([layers[0], layers[1], layers[3]], guards)
>>> # The guards almost never make it
>>> [e.name for e in open_room.path], round(open_room.interrupt_probability, 3)
(['Follow a car in', 'Break window', 'Remove asset'], 0.038)
```

Now a better fence would hardly help. Either the delay after detection has to grow, or the
response has to be quicker:

```pycon
>>> # Even guards who come in 30 seconds stop only about half
>>> for seconds in (180, 120, 60, 30):
...     faster = replace(guards, time_s=seconds, sd_s=seconds / 3)
...     r = most_vulnerable([layers[0], layers[1], layers[3]], faster)
...     print(seconds, "s:", round(r.interrupt_probability, 2))
180 s: 0.04
120 s: 0.12
60 s: 0.44
30 s: 0.55
```

## What the number is for

The estimate is only as good as the times and probabilities you give it, so don't read it as a
promise. It is good for comparing: this fence sensor against that door contact, a guard on
site against one across town. It also settles where the next dollar goes, which a list of
equipment can't.

## Learn more

- [Draw a perimeter security plan](../../howto/perimeter-plan.md): the fence, its zones and
  barriers on a site plan
- [Physical security](../../topics/security.md): what the package covers and how its code
  values are validated
- [From door to panel](2027-01-18-from-door-to-panel.md): the wiring behind the door contacts
- [`security.analysis`](../../reference/security/analysis.md): the path model and its inputs

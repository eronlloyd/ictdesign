---
date: 2027-02-04T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: not-everything-hangs
draft: true
description: "Wall arms, braces, floor stands and cabinet-top frames made of strut channel: what the top bolt really holds, and why a stand has to be held at its top."
tags:
  - supports
---

# Not everything overhead hangs

Most trays hang on two rods with a length of strut between them. Then there is the run along a wall with a duct
over it, the leased room whose ceiling nobody may drill, and the one cabinet whose tray ends in mid air. Those
get an arm, a stand on the floor, or a little frame on top of the cabinet, all made on site from the same strut.
They are also the ones nobody works out. Release 0.7 does, in [`supports`](../../reference/supports/index.md).

<!-- more -->

## The top bolt

Here is a tray of 60 kg on a 600 mm arm. What does the wall hold?

```pycon
>>> from ictdesign.supports.brackets import Bracket, analyze_bracket
>>> from ictdesign.supports.checks import Load
>>> # The same tray on a plain arm, then on one with a brace under it
>>> tray = [Load("arm", 60, 80, 530, "Tray")]
>>> for name, brace_mm in (("plain", 0), ("braced", 500)):
...     arm = Bracket(name, arm_mm=600, z_mm=2700, brace_mm=brace_mm)
...     top = analyze_bracket(arm, tray).fixings[0]
...     print(f"{name}: {top.pull_kg} kg pulls on the top")
plain: 209.0 kg pulls on the top
braced: 37.6 kg pulls on the top
```

The weight is 60 kg and the pull is 209 kg, because the arm is a lever with a 90 mm plate at its short end. An
anchor picked for the weight of the tray is three times too weak. A brace is one more piece of channel, and takes
most of the pull away.

## Strong enough isn't the same as steady

A stand is two posts and a strut. The channel could carry a ton, until it's tall:

```pycon
>>> from ictdesign.supports.checks import analyze
>>> from ictdesign.supports.frame_views import elevation
>>> from ictdesign.supports.frames import Tier, stand
>>> # Two trays, 120 kg each, on a stand that is free at its top and on one that is held
>>> tiers = (Tier(2400, 600), Tier(2000, 600))
>>> loads = [Load("tier-1", 120, 127, 727), Load("tier-2", 120, 127, 727)]
>>> for held in (False, True):
...     result = analyze(stand("S1", tiers, braced=held), loads)
...     print("held at its top:" if held else "free at its top:", len(result.problems), "problems")
free at its top: 2 problems
held at its top: 0 problems
>>> d = elevation(
...     stand("S1", tiers, braced=True),
...     result,
...     carried={"Tray 1": (-300, 2400, 300, 2500), "Tray 2": (-300, 2000, 300, 2100)},
... )
```

<!-- output: d as not-everything-hangs-stand.svg -->
![A strut stand from the end of two trays: two posts with a strut under each tray and 129 kg under each post](../images/not-everything-hangs-stand.svg)

A post whose top can sway counts as twice its height, and past 12 ft the maker of this channel gives no load at
all. So a stand over a person's head has to be tied to something: a wall, or trays that are fixed to one.

## Checked against a maker's arm

We worked out a heavy arm of double strut and set it beside one you can buy. At the same safety factor ours
comes out 2 to 5 % under the maker's published load at every length from 12 to 42 in, which is the side to be on.
The maker's single strut arms are rated about 70 % higher than our number, so for a tray on a wall
[start with the makers' arms](../../howto/tray-supports.md) and build your own for the rest.

## Learn more

The guide has the rest: [build brackets, stands and frames of strut](../../howto/strut-frames.md), with the frame
on a cabinet, a hung display, and all of them in 3D and in IFC. For a whole room, see
[a ceiling grid of strut](../../howto/ceiling-grid.md). The checks are in
[`supports.brackets`](../../reference/supports/brackets.md) and
[`supports.checks`](../../reference/supports/checks.md).

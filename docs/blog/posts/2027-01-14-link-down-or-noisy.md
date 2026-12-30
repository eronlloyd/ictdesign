---
date: 2027-01-14T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: link-down-or-noisy
draft: true
description: "A one-page guide to a fast link that is down or full of errors: the cheap checks first, what each reading points to, and how long a clean test must run."
tags:
  - network
  - refsheets
---

# Link down or full of errors: check the cheap things first

A 400G link won't come up. Swapping the cable can take an hour, a lift and a
second person. Checking
whether the far port is turned on takes a minute. The new
[link fault guide](../../resources/reference-sheets.md#testing-and-otdr) puts the checks in that order, on one
page, and [`network.linkhealth`](../../reference/network/linkhealth.md) works through them in code.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today.

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> d = sheet("link-fault-guide").page("wide")
```

<!-- output: d as link-fault-guide-post.svg -->
![The link fault guide: numbered checks for a link that is down and for one with errors, beside tables of module readings, error correction codes and clean test times](../images/link-fault-guide-post.svg)

## Let the module tell you

A module measures its own light. Give what the switch reports, and `diagnose` says where to look:

```pycon
>>> from ictdesign.network.linkhealth import Reading, diagnose
>>> # A link that is down: no light arrives
>>> for p in diagnose(Reading(up=False, tx_mw=0.9, rx_mw=0.0001)):
...     print(p.message)
No light arrives. Check the far end sends, then the polarity, then the fiber.
>>> # A link that is up but makes errors
>>> for p in diagnose(Reading(up=True, tx_mw=0.9, rx_mw=0.5, ber=1e-9)):
...     print(p.message)
A dirty end face. Inspect and clean both plugs and both receptacles.
A cable bent too tight or pulled. Open the bend past its least radius. Take the strain off the plug.
A bad module or cable. Swap one part at a time, and see whether the errors move with it.
```

## How long is long enough

A minute with no errors sounds convincing. It depends on the rate you need to prove. At 400G:

```pycon
>>> from ictdesign.network.linkhealth import clean_seconds
>>> # Seconds to watch before you call a link clean
>>> round(clean_seconds(1e-12, 400), 1)
7.5
>>> # For a stricter test, hours
>>> round(clean_seconds(1e-15, 400) / 3600, 1)
2.1
```

Seven and a half seconds shows a link meets the InfiniBand limit, with 95 % confidence. The rate
that NVIDIA tests its cables to takes two hours. Decide which one the acceptance test is for before
you write it into a contract.

## Where it stops

The light thresholds are for short-range modules. The error correction math takes errors to fall at
random, and real ones come in bursts, so a real link does worse. Readings point to a cause, and
changing one thing at a time proves it.

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#testing-and-otdr): the sheet, to print or download
- [`network.linkhealth`](../../reference/network/linkhealth.md): the reference

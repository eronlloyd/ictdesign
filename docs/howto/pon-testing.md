---
index: 178
group: "Networks and PON"
summary: "the events an OTDR should show through splitters from each end, telling the software about the splitters, power meter limits per ONT, and acceptance of the readings."
---

# Test an installed PON

An OTDR shot through a splitter looks broken the first time you see one. The trace falls more than
10 dB in one step, and many instruments call that the end of the fiber. This guide works out what the trace
should show before anyone shoots it, then checks the power meter's readings against the design.
Each step uses [`network.pon.testing`](../reference/network/pon/testing.md) or
[`optical.otdr`](../reference/optical/otdr.md).

!!! warning "Planning values"

    Splitter losses are the planning maximums in [`data/pon.toml`](../reference/data/pon.md). IEC
    61280-4-3 sets the methods for testing installed PONs. It is cited here, and its clauses still
    need validation against a copy.

## The network under test

One OLT port feeds a 1:4 splitter 5.5 km out, then four 1:8 terminals 400 m farther, with 100 m
drops:

```pycon
>>> from ictdesign.network.pon import cascaded
>>> # A network split by 4, then by 8
>>> odn = cascaded([4, 8], 5500, distribution_m=[400], drop_m=100)
```

## What the OTDR should show

Shoot from the home, and each splitter shows its full loss:

```pycon
>>> from ictdesign.network.pon.testing import otdr_events
>>> # What a tester should see from each end
>>> for side in ("ont", "olt"):
...     print("from the", side.upper())
...     for e in otdr_events(odn, "ont-1", side=side, wavelength_nm=1550).events:
...         print(f"  {e.position_m:g} m {e.kind} {e.loss_db} dB, {e.branches} branches")
from the ONT
  0 m launch 0.0 dB, 1 branches
  100 m splitter 11.6 dB, 1 branches
  500 m splitter 8.4 dB, 1 branches
  6000 m end 0.0 dB, 1 branches
from the OLT
  0 m launch 0.0 dB, 1 branches
  5500 m splitter 5.39 dB, 1 branches
  5900 m splitter 7.08 dB, 4 branches
  6000 m end 0.0 dB, 32 branches
```

From the OLT each splitter shows less, because the light scattered back from all its branches adds
up. After the last splitter you are looking at 32 fibers at once, and a fault on one of them is
hard to tell from the rest. That is why a fault on one drop is found from the home. A live
network needs a filtered, out-of-band wavelength such as 1625 or 1650 nm for it.

## Reading a trace through splitters

Here is a synthetic trace of that path with the designed losses planted in it, so we know the right
answer. Read it as an ordinary link first, then with `splitters=True`:

```pycon
>>> from ictdesign.optical import otdr
>>> # Make a trace with the two splitters in it
>>> plan = otdr_events(odn, "ont-1", side="ont", wavelength_nm=1550)
>>> planted = [
...     otdr.SyntheticEvent(e.position_m, e.loss_db) for e in plan.events if e.kind == "splitter"
... ]
>>> trace = otdr.synthesize(
...     planted, 6000, wavelength_nm=1550, pulse_width_ns=100, attenuation_db_per_km=0.21, seed=1
... )
>>> # Read as plain fiber, it seems to end at the first splitter
>>> round(otdr.analyze(trace).end_m)
100
>>> # Told about splitters, it finds both
>>> found = otdr.analyze(trace, splitters=True)
>>> [(round(e.position_m), e.loss_db) for e in found.events[:-1]], round(found.end_m)
([(100, 11.603), (500, 8.396)], 6000)
```

Without the setting, the reading stops at the first splitter, 100 m from the home, and reports a
6 km path as a 100 m one. Most instruments have a PON mode that does the same job as `splitters`.

The pulse matters too. A 1 µs pulse lights about 100 m of fiber, so it can't separate the drop from the
terminal in front of it:

```pycon
>>> # With too long a pulse, the two run together
>>> long = otdr.synthesize(
...     planted, 6000, wavelength_nm=1550, pulse_width_ns=1000, attenuation_db_per_km=0.21, seed=1
... )
>>> [round(e.position_m) for e in otdr.analyze(long, splitters=True).events[:-1]]
[620]
```

## Limits for the power meter

A light source and power meter give the number that decides acceptance. `power_meter_limits` gives
the most each home may lose at each wavelength:

```pycon
>>> from ictdesign.network.pon.testing import power_meter_limits
>>> # What a power meter may read at one home, in dB
>>> limits = power_meter_limits(odn)
>>> limits["ont-1"]
{1270: 24.42, 1310: 24.0, 1490: 23.4, 1550: 23.28, 1577: 23.4}
```

These leave out the margin kept for repairs. A new network that has already used its repair margin
shouldn't pass.

## Accept the readings

Give `acceptance` the readings by home and wavelength. Two homes here were read, one has a dirty
connector and the other 30 haven't been visited:

```pycon
>>> from ictdesign.network.pon.testing import acceptance
>>> # Two homes measured
>>> readings = {
...     "ont-1": {1310: 22.9, 1550: 22.1},
...     "ont-2": {1310: 25.3, 1550: 24.6},
... }
>>> # One of them loses too much
>>> for problem in acceptance(odn, readings):
...     print(problem)
error (loss): ont-2 at 1310 nm reads 25.3 dB, over its limit of 24 dB.
error (loss): ont-2 at 1550 nm reads 24.6 dB, over its limit of 23.28 dB.
warning (missing): 30 ONT(s) have no reading: ont-3, ont-4, ont-5, ont-6, ont-7 ….
```

Loss that is too high at every wavelength usually means a connector. Loss that is high only at the
longer wavelengths points to a bend. Clean and read `ont-2` again before touching anything else.

## Learn more

- [Draw an FDH and schedule a PON](pon-schedules.md): the cabinet and the ONT schedule
- [Accept OTDR traces](otdr-acceptance.md): the same for a point-to-point link
- [Plan and check an XGS-PON serving area](pon-serving-area.md): the design being tested

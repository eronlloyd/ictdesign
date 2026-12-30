# Precision

The engine holds every number at full precision, compares it with a tolerance chosen for the
question being asked, and rounds it only where it is written out or shown. The constants and
helpers live in [`precision`](../reference/precision.md), and this page is the policy they carry
out ([#497](https://github.com/eronlloyd/ictdesign/issues/497)).

## How numbers are held

Every quantity is a 64-bit float in the unit its name carries (`length_mm`, `loss_db`), metric
first ([Units and naming](units.md)). That is about 15 significant digits: a point 100 km from
the project origin is still placed to a few nanometers. Nothing is rounded inside a calculation,
and a check compares the unrounded value with its limit, so a reported 40.0 % fill and a
40.04 % fill are told apart by the check even where the report shows one decimal.

There is no smallest feature: a 0.2 mm ferrule gap draws as truly as a 20 m tray run.

## How numbers are compared

Each kind of comparison has one tolerance:

| Question | Tolerance | Use |
| --- | --- | --- |
| Is a computed value at its limit? | `EPS`, 1e-9 of the limit (absolute below 1) | `within`, `at_least`, `close` |
| Are two points one point? | `COINCIDENT_MM`, 1e-6 mm | `coincident` |
| Are two drawn shapes the same shape? | `DIFF_TOLERANCE`, 0.01 drawing units | `draw.diff.compare` |

`EPS` forgives float noise and nothing more: a fill that comes out at 40.000000000001 % of a
40 % limit passes, and one at 40.0001 % fails.

```pycon
>>> from ictdesign.precision import at_least, within
>>> # Compare measured values with a tolerance, not with ==
>>> within(0.1 + 0.2, 0.3), within(40.0001, 40.0), at_least(0.3, 0.1 + 0.2)
(True, False, True)
```

Counts of whole parts forgive the same noise: `round_up` for how many modules or supports cover a
load, `round_down` for how many steps fit.

```pycon
>>> from ictdesign.precision import round_down, round_up
>>> # Round to whole parts without being fooled by the last digit
>>> round_up(3.0000000001), round_up(3.01), round_down(2.9999999999)
(3, 4, 3)
```

`COINCIDENT_MM` is the one tolerance for geometry in plans, routes, sections and drawings, and
the one clash detection will use: two parts clash when they overlap by more than it, so parts
that only touch do not. Where geometry is snapped (wall openings, door swings, route crossings,
section hits), `snap` rounds it to `GEOMETRY_DIGITS` decimals of a millimeter, a micron:

```pycon
>>> from ictdesign.precision import GEOMETRY_DIGITS, snap
>>> # Coordinates are rounded to this many digits
>>> GEOMETRY_DIGITS, snap(1234.56789)
(3, 1234.568)
```

A test keeps new literal tolerances (`1e-9` written in a module) from being added outside
`precision`; the older ones move onto these helpers module by module.

## What each output keeps

Each output keeps enough digits that rounding never shows, and rounds the same way every time,
so the same design always gives the same bytes:

| Output | Keeps | Constant |
| --- | --- | --- |
| SVG coordinates | 4 decimals of a drawing unit (0.1 µm in mm) | `SVG_DIGITS` |
| Stored drawings ([`draw.store`](../reference/draw/store.md)) | 6 decimals of a drawing unit | `STORE_DIGITS` |
| IFC coordinates ([`ifc`](../reference/ifc/index.md)) | 0.001 mm | `IFC_DIGITS` |
| IFC geometric context | `Precision` 1e-5 | `IFC_CONTEXT_PRECISION` |
| PDF | reportlab's own: up to 6 decimals of a point, 7 significant digits | none |
| DXF | the full float, through ezdxf | none |
| PNG | the pixel grid; line widths to a quarter pixel | none |

## How results are reported

A quantity shown to a person, in a problem message, a schedule or a reference sheet, is rounded
to the decimals its unit calls for, read from the unit at the end of its name:

| Unit | Decimals | Unit | Decimals |
| --- | --- | --- | --- |
| mm, mm² | 1 | dB | 2 |
| m | 2 | dBm | 1 |
| km | 3 | % | 1 |
| nm | 2 | W, V | 1 |
| GHz | 1 | kW, A | 2 |
| THz | 5 | kg | 1 |
| degrees | 1 | N | 0 |

```pycon
>>> from ictdesign.precision import fmt
>>> # The name of the quantity decides how many digits it gets
>>> fmt(3.14159, "loss_db"), fmt(-7.04, "rx_min_dbm"), fmt(1234.567, "length_m")
('3.14 dB', '-7 dBm', '1234.57 m')
```

Problem messages read this way, so a value reads the same wherever it is quoted. Two kinds of
number keep their own: positions along an OTDR trace, to 0.1 m, and the routing engine's
lengths, held in whole millimeters.

These follow what the library's reports already show most often. They are provisional until
checked against what the cited standards report.

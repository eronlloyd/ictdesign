# Units and naming

## Metric first

The library works in metric units: millimeters and meters for lengths, mm² for areas, kg/m
for cable weights and newtons for forces. Optical quantities use nm, THz, GHz, km, dB and
dBm. Imperial units are a translation layer at the edges, for input and display, through
[`units`](../reference/units.md).

There are no imperial copies of calls or fields. `length_mm` reads a length typed in any unit,
such as `3' 6"`, where a `_mm` argument is wanted; `length_text` writes one for people; and a
sheet set shows its lengths in feet and inches with `units="ft-in"`, or in both
units with `"ft-in+mm"`.
[Work in feet and inches](../howto/feet-and-inches.md) shows each.

Two kinds of conversion are kept apart:

Soft conversions
:   A measured value (a cable's diameter, a weight) converted with an exact factor, such as
    25.4 mm per inch. It is rounded only for display.

Hard conversions
:   A designation (a conduit trade size, a rebar size) that maps to its metric name by table,
    not by arithmetic. Metric designator 27 is trade size 1, not 25.4 mm.

## Units in every name

Every quantity carries its unit in its name, so a value can't be read in the wrong unit:

| Suffix | Unit | Example |
| --- | --- | --- |
| `_mm`, `_m`, `_km` | length | `od_mm`, `length_km` |
| `_mm2` | area | `area_mm2` |
| `_n` | force | `tension_n` |
| `_nm`, `_thz`, `_ghz` | wavelength, frequency | `center_nm`, `width_ghz` |
| `_db` | ratio (loss, gain, margin) | `loss_db`, `osnr_db` |
| `_dbm` | power relative to 1 mW | `launch_dbm` |
| `_db_per_km` | attenuation coefficient | `attenuation_db_per_km` |
| `_ps`, `_us` | time | `pmd_ps`, `latency_us` |

Data files keep the units they were published in (`od_in`, `weight_lb_per_ft`), and the module
that reads a file converts them when it loads.

Three documented exceptions:

- **Plan coordinates.** A point or box on a floor plan (`Point`, `Box` in
  [`spaces.floor`](../reference/spaces/floor.md)) is in millimeters, as the module says once,
  rather than in every tuple's name. Fields that hold one say so: `PlacedRack.x_mm`,
  `Grid.origin_mm`, `PlacedRack.box_mm`.
- **Cable lengths.** `Assembly.length` and `Cable.length` carry their unit in a separate
  `length_unit` field, as NetBox does, so a record round-trips through NetBox unchanged.
  NetBox's own field names stay as NetBox has them too: `u_height`, `position` (in rack
  units) and `maximum_draw` (in watts).
- **Drawing coordinates.** Positions and sizes in `draw`, `schematic` and the sheet modules
  are in the drawing's own units, millimeters on the sheet, as each drawing says once.

Renamed quantities keep their old name for one minor release with a `DeprecationWarning`: in
0.5.3, `PlacedRack.x`, `.y`, `.size` and `.box`, `Grid.origin`, `.pitch` and `.pitch_y`,
`Candidate.y`, `.x0`, `.x1`, `.width` and `.depth`, the `Frame` sizes from
`spaces.rack_views.frame`, `Layout.row(gap=)`, `capacity(step=)`, `pack(step=)` and
`spaces.hall.top()` gained `_mm`, and `optical.budget.DEFAULT_MARGIN` became
`DEFAULT_MARGIN_DB` (`CONNECTOR_LOSS` and `SPLICE_LOSS`, already
`optical.components.PLANNING_CONNECTION_DB` and `PLANNING_SPLICE_DB`, now warn).

`tests/test_units_in_names.py` checks the rule: every public float constant, dataclass field
and function parameter outside the drawing modules ends in a unit, is a unit, or is unitless by
nature (`ratio`, `efficiency`, a `multiple` of a diameter). Names written before the check are listed in
`tests/units_baseline.txt`; that list may only shrink.

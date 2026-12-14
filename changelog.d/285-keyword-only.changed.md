Quantities and options are keyword-only on 129 public calculations and drawings in `cabling`,
`copper`, `network`, `optical`, `parts`, `pathways`, `planning`, `power`, `schematic`, `spaces`
and `identifiers`: after the first one or two subject arguments, a call names them
(`loop_ohm(c, 50, temperature_c=75)`, `check(spans, link="channel", connections=4)`), so units
can't be swapped by position. Calls that still pass them by position work and warn with
`DeprecationWarning` until 0.6. The coding standard says so for new code. `draw`, `geometry`,
`ifc` and `refsheets` follow (#285).

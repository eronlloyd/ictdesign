The rest of the library follows the keyword-only rule: 44 functions in `draw`, `geometry`,
`ifc` and `refsheets` take their options by keyword (`to_svg(d, standalone=False)`,
`nice_ticks(lo, hi, count=5)`, `save(d, path, revision=...)`). Passing them by position still
works, with a `DeprecationWarning`, until the next minor version. `transform.rotate` keeps its
center point positional.

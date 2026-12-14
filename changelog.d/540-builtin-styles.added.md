Built-in style files `tray-fill`, `colorblind`, `monochrome`, `revit` and `ifc` join `phases`
(`draw.styles.builtin_styles`). Style files gain name patterns (`[styles."rail-*"]`, first
match wins), `merge = "replace"`, the `colors = "grayscale"` filter (`draw.styles.gray`) and
material colors as red, green and blue from 0 to 1. `pathway_plan(look="revit")` and
`ifc.model.STYLES` now come from the `revit` and `ifc` style files, with output unchanged.

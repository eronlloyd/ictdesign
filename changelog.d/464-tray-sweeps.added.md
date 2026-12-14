Tray bends, tees and crosses sweep round an inside radius by default, as Revit draws them, and
straight runs come in stock-length sections (`data/tray_sections.toml`, needs validation) with
supports within 2 ft of each fitting. `Pathway` gains `bend_radius_mm` and `section_mm`;
`pathways.components` adds `sweep_radius`, `section_length`, `fitting_outline`, `runs` and
`check_fittings` (runs too short for their sweeps); `pathways.routing.fit_bends` raises a
pathway's radius to its cables' bend rules. `pathways.detail` draws the sweeps with radial
rungs and splices, and `look="revit"` draws Revit's default ladder, solid bottom and wire
basket tray types; IFC fittings take the swept outline.

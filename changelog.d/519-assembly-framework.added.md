`parts.assembly`: part types, assembly types made of parts and occurrences placed in a layout,
with `explode` (every part keyed under its parent, `part_key`, and placed) and one bill of
materials (`bom`) for elements, accessories and hardware; assembly types round-trip as JSON
(`ictdesign.assembly-type`). Cable assemblies list their plugs, cable, furcation kit and power
pairs with `Assembly.parts()`, and `spaces.keys` gains `part_key` and `parent_key` (#519,
phase 1).

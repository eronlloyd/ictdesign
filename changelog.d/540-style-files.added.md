`draw.styles`: style files (TOML, `schema = 1`) that keep a drawing's look apart from the
drawing, as QGIS styles do: named styles laid over the drawing's, and single, categorized,
graduated and rule-based renderers that pick each part's style from its `Meta` data, with
data-defined values (`width = "0.3 + count / 24"`); `apply_style`, `legend`, `load_style`,
`dumps_style` and `Graduated.from_breaks` with color ramps (#540, step 1).

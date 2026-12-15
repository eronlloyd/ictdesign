`draw.expressions`: a small, safe expression language over a drawn item's data, for the
conditions and data-defined values of styles (`fill_pct > 40 and kind = 'tray'`,
`0.4 + cables / 14`), parsed and never `eval`ed, with null handling, numbers read from text and
sixteen functions (#540, step 1).

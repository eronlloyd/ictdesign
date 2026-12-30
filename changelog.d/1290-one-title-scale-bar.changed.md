A plan in a titled `draw.sheets.View` leaves its title, scale bar, north arrow and legend to the
sheet, so a page has one of each. `View(as_drawn=...)` keeps them on the drawing, and
`Drawing.add_page_part` marks them on a drawing of your own. With `SheetSet(units=...)`, the areas,
lengths and floor loads written on a drawing follow the set's units, not only its dimensions.

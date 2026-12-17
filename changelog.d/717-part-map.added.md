Part maps: where every part landed on a sheet (#717, phase 1; #444, phase 2).
`draw.partmap.part_map(drawings)` lists, for each page, its sheet, size and views (box, scale
and the transform from the view's drawing to the sheet) and each part with a `Meta` id (its
kind, title, box on the sheet in mm and the view it is in); `SheetSet.part_map()` adds the
views. `draw.pdf.pdf_pages(..., part_map=True)` embeds it twice, as the embedded file
`ictdesign-parts.json` and in each page's `PieceInfo`, and `SheetSet.pdf()` now always does
(`parts=False` leaves it out). `markups.read_part_map` reads it back, and `markups.locate`
ties a markup to its sheet, view, point in the view's drawing and the parts it covers, points
at or names, best first. `markups.sample_pdf()` carries its part map.

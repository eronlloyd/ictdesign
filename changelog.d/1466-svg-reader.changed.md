`draw.logos.read_logo` also reads `<line>`, `<use>`, dashes, see-through fills and the plain rules of a
style sheet, and its error names everything it can't draw at once (#1466). It now refuses arrowheads
(markers), which it used to leave out.

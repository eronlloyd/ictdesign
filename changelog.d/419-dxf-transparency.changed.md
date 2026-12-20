DXF output writes a translucent fill (a `Style.opacity` under 1) as a solid hatch in its color
with that transparency, so overlapping camera fans and coverage read in CAD as they do in SVG and
PDF (#419).

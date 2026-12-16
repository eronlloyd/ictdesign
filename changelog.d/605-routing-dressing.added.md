Tray dressing: `routing.dressing.dress(assignment, layout)` lays each tray's cables out across
its cross-section after assignment. Kinds (fiber, copper, coax or a segregation class) keep to
lanes sized by their share of the tray. Each cable lies on the side it leaves by, outermost if
it leaves first, so it drops off without crossing the cables that stay, as in left-edge track
assignment; cables that must change side are listed as moves, with every crossing named.
Layers put the cables that drop first on top. Fill is reported for each section between
drop-offs, with the densest section named, and `section_view` draws the tray at any point.

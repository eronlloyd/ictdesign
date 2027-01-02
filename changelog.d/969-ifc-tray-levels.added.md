An IFC model from another tool gives trays that change level joined as they are there: a riser, a
sloping section or a pair of vertical bends joins the trays at its ends, which the new
`ifc.tray_joins` works out, and a riser that comes up from the floor becomes `Pathway.foot_mm`.
Until now each riser came in as a tray of its own and the trays stayed apart (#969).

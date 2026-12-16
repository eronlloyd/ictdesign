`routing.slack` places slack loops in stores (#605, R12; rows L1 to L5): a `Store` is a
cabinet's spools or slack bay, or a coil zone on a tray, with its coil diameter and capacity; an
`Ask` puts slack at a cable's end or before its first riser. `place` fills stores in assignment
order, refuses coils under twice a cable's bend radius, keeps slack asked before a riser in the
last store before it, adds a droop at each waterfall, and names what it could not place.
`routing.views.slack_plan` draws each store with its use and loops.

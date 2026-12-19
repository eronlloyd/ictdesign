PON drawings (#374, steps 11 and 12): `network.pon.split_plan()` draws one OLT port's tree left
to right with each splitter's ratio, site, leg length and the most loss at its outputs, each
ONT's length and most loss, and the worst ONT in red; `stage_losses()` gives those losses.
`budget_charts()` charts every ONT, in order of most loss, against the class's attenuation
range and, in each direction, the lowest and highest receive power against the receiver's
sensitivity with the path penalty and its overload; `budget_drawing()` sets the three charts
on one drawing.

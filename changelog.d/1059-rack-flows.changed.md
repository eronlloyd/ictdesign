`spaces.rack_flows.cable_flows` draws a rack's cables as a `draw.sankey.SankeyChart`, with a color
for each kind of cable and the number of cables on each box. `SankeyChart` gains `keep`, for steps
that stand in one column in a given order, and `balance=False`, for steps that pass nothing
on. (#1059)

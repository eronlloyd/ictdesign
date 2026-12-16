`routing.equipment.equip` carries a routing graph into each cabinet (#605, R12): a node for every
port of every racked device (front ports, rear ports and interfaces, modules included), and the
path to it from the cabinet's top, down a vertical manager (`Manager`, its fingers' radius
bounding the cables it carries) or, with none, down the cabinet's own side. Routes, assignment
and `verify` then work port to port; rack-to-rack routes are unchanged.

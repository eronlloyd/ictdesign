A room that stands at an angle to its building can be a room plan:
`spaces.placing_layout.from_layout` turns the building until the room is square, `to_layout` and
`next_issue` keep the angle, and the IFC writers put the racks back at it. `spaces.floor_turn` turns
a layout, and `Layout.turned_deg` says how far (#1023).

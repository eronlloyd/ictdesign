`planning.floor.equipment`: `equipment_routes` finds how a crated cabinet, a lift or any other `Load`
gets from the doors equipment may use to every cabinet of a floor plan, with the length, the turns and
the tightest place of each route. Where there is no way it names the door, column, corridor, tray, roof
or turn that stops the load, and it checks the weight on a wheel against the floor's rolling load.
`add_route` draws a route on a floor plan. `ictutils hall-plan` checks the loads in its file's
`[equipment]` table, and containment doors may be narrower than their aisle (`door_mm`). A how-to guide,
[Check equipment routes](https://docs.ictdesign.dev/howto/equipment-routes/), goes with it (#994).

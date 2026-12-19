Floor plans draw overhead trays as installed: each straight run stops at the fittings at its
ends, and each bend, tee and cross is outlined swept round its inside radius
(`pathways.components.fitting_outline`), where the plan drew square overlapping boxes at every
corner. `routing.plan`, `pathways.routing.fill_plan` and every other plan built on
`spaces.floor.floor_plan` show it, and `fill_plan` draws each cable's route swept round the
tightest tray's centerline radius instead of turning square (#464).

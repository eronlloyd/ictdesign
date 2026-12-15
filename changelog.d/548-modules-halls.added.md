`modules.plan_halls`: the planner's halls for a compute requirement, built of copies of one
module: the compute racks fill each copy in turn, phase by phase, halls hold whole copies, and
each hall comes with its copies stamped on a grid and a floor that fits them, ready for the
module checks, sheets and IFC. `planning.modules.Hall(module=...)` does the sizing, and
`compose_draft` is `compose` keeping its draft (#548, phase 7).

`spaces.backbone` puts the backbone on the floor plans: a `Riser` marks where a riser pathway
passes through a floor (the new `Layout.risers`, drawn by `floor_plan` with `risers=True`),
`building` makes a `BuildingBackbone` from the floors' plans (their telecommunications spaces
and each riser pathway from its lowest floor to its highest), and `plan_check` finds risers
that don't stack from floor to floor, a riser pathway on one floor only and a riser outside a
telecommunications space. A `BackboneCable` can name the patch panels it lands on (`a_panel`,
`b_panel`, ANSI/TIA-606 panel identifiers, checked), and the backbone cable schedule comes as a
table and CSV (#571, step 13).

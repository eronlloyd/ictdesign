`cabling.horizontal` models horizontal links: `links()` gives each cabled jack's link from its
panel port, through a `ConsolidationPoint` if any, with an estimated path and length (square
across the ceiling to the top of the panel's rack, with slack); `check` flags links over the
permanent link limit, consolidation points too near their room or serving too many work areas,
and MUTOAs serving too many (ANSI/TIA-568.1 as specifications reproduce it, needs validation);
`data/outlets.toml` adds a MUTOA and an equipment outlet panel for an EDA; `cable_schedule`,
`cable_schedule_csv` and `cable_schedule_table` give the horizontal cable schedule, and
`floor_plan` draws consolidation points (#571, step 3).

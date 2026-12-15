`modules.drawings`: `module_plan` draws a module type with its interfaces on its boundary,
`stamped_plan` draws a floor with its copies outlined and labeled and the links between them,
`interface_table`, `rollup_table` and `bom_table` give the schedules (CSV through
`Table.csv()`, JSON through `rollup_record`), and `module_sheet` and `stamped_sheet` put a
module type (plan, row elevations, schedules) and a stamped hall (plan, roll-up, checks as
sheet notes) on sheets (#548, phase 5).

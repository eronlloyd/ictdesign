`api.hall_plan` and the MCP tool `hall_plan`: an agent sends a data hall and its rules as two TOML texts
and gets the best layouts, the notes `ictutils hall-plan` gives and, when asked, a floor plan. It reads
no files, and each search stops after 15 seconds. `hall_example` gives a made-up pair to start from.
`planning.floor.hall_results` holds what the command and the tool say (#994).

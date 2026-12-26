`ictutils hall-plan`: the best layouts of a data hall from one TOML file that names its room (a space of
an IFC model, or a made-up rectangle), its rules, pods, cables and trays. It writes each layout as a record
and a plan of the best with its tray fill, and `--target` says which rule change would fit more. `--example`
writes a hall to start from, and `planning.floor.hall_file` reads the file in Python (#994).

[A size for each tray tier](https://docs.ictdesign.dev/howto/tray-tier-sizes/) of a planned hall:
`[[trays.tier]]` in its file gives the trays stacked over the first their own width and depth, in the
fills, the clearances, the fittings, the supports, the racking and the parts list. A tray tier can be laid
with no cables yet. `ictutils hall-plan --study` writes the best layout, or the cables of some of its
cabinets, as the file `ictutils tray-study` reads (`planning.floor.study_file`), and `--assemblies` writes
[the schedule of cable assemblies](https://docs.ictdesign.dev/howto/cable-bom/#print-the-assembly-schedule)
by fabric as a PDF (`planning.floor.assembly_schedule`). A hall whose columns leave a corridor's backbone
tray less than its width and its gap is now refused, where it was planned through them (#994, #980).

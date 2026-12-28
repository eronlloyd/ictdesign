[A planned hall that opens in phases](https://docs.ictdesign.dev/howto/open-a-hall-in-phases/):
`[buildout]` in its file says which pods go in when. For the end of each phase `ictutils hall-plan` gives
the tray fills, the cables and trays to buy, the power, heat and floor load, and the way in for the new
cabinets past the live pods, and it names an MDA or an exit that opens too late (`planning.floor.phases`).
`layout-1-phases.svg` draws the phases side by side (`planning.floor.phase_sheet`), and
`hall-plan --study` writes each cable's phase for `ictutils tray-study`. The layout is still the finished
hall's, so a cable keeps its way and its tray tier from the start (#994, #980).

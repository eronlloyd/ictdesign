`routing.density_report` draws a tray study for everyone who has a say in the trays: what the fill
limit is and why it matters, how much of its own limit each tray uses, a map of the bottlenecks, the
fill along the way to each row, and whose cables fill the fullest tray, with changes that would clear
it run through the study again. `ictutils tray-study hall.json -o report.pdf` writes it, and
`--sheets` writes the numbered drawing set. `TrayStudy.stretches` gives the fill of every stretch of
tray (#969).

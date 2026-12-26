`planning.floor.pod_cables`: say what a pod's cabinets send to each other, and `cabling` lays it all in
the plan's trays, each cable the shortest way, and gives every tray's fill and every cable's length.
A hall of 3,000 cabinets takes under a second, and the fills are those of `routing.tray_study`.
`add_fills` colors a floor plan's trays by how near their limit they are, `PodCabling.study` hands the
cables to the tray study, and a rule file judges them as it does a study (#994).

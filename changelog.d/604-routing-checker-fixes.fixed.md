`ictdesign.routing` (`ALGORITHM_VERSION` 2): three defects the new route checker found. A
cable no longer turns a square corner between two edges that meet with no fitting (the search
goes straight on between edges; every turn is a sweep inside one), and a `shared` tray now
joins the telecom trays it meets with fittings (`pathways.components.joins`). A vertical bend
counts the half depth its cable climbs from the run to the riser's centerline, and is never
shorter than the way between its mouths. A drop off an end waterfall short of a cabinet
drapes back onto the cabinet's top instead of landing in front of it.

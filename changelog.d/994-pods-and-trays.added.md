`planning.floor.pods`: pods, MDAs and cable trays on the rows fitted to a room. `pod_plans` tries every
line the MDAs can stand on and gives the plans with the most pods first, with a tray over each row, a
backbone tray along each main corridor and cross trays between them, all clear of the columns and with
room for their fittings. `with_row_crossing` adds a tray across a pod's rows, and `place` gives the
result as a `spaces.floor` layout. A how-to guide,
[Deal pods, MDAs and trays onto the rows](https://docs.ictdesign.dev/howto/pods-and-trays/), goes with
it (#994).

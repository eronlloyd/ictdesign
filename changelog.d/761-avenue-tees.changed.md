Hall templates now default to a 6 ft avenue with a backbone tray along each edge: each
half-row's tray tees into its own side and a tie joins the two near the spine row, so no row
tray crosses the avenue (`HallTemplate.avenue_trays`, `avenue_bend_radius_mm`). `check` warns
on an avenue under 6 ft or a single backbone (`avenue-tees` convention), and its
fitting-clearance warning now sizes the avenue for two trays, their tees and the tie.

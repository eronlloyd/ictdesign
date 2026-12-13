One problem shape for every check: `ictdesign.problems.Problem` (`kind`, `message`, `refs`,
`severity`, `source`), with `errors()`, `warnings()` and `as_dict()` for one JSON shape. Every
module's `Problem` (cabling channels, connections, polarity, TRACE and catalog; draw anchors,
cords and sheets; spaces racks, floor, capacity, backbone and bonding; network topology and
wireless; OTDR acceptance; reference sheets) is now that type or a subclass of it, so one
renderer or severity filter serves them all. Floor grid, pathway and airflow problems and rack
airflow problems carry `severity="warning"` (#128).

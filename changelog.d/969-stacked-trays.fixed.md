Cables can leave a tray stacked over another of the same service, over its own waterfall, when it
is as wide as the lower one or wider: the routing engine could not use an upper tray tier before.
Stacked trays that end together are no longer joined by a riser. `ifc.site_layout` places a tray
modeled across its own x axis where it is, and `check_heights` no longer reports two trays that
meet end to end as overlapping (#969).

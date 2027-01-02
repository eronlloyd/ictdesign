A tray's width may change only at a tee or a cross, and two more checks keep to that.
`routing.tray_widths.check_narrowed` finds a tray that narrows there and is then over its fill limit,
with what it would hold at the wider width; `ictutils tray-study` lists it with the other problems.
`pathways.components.check_widths` also finds a change of width where a tray changes level (#969).

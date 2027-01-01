`PodPlan.with_row_crossing(..., tray_tier=2)` hangs a row crossing on a tray tier of its own, over the
row trays and with no fitting between them (#980, #994), so it needs no room for fittings and carries
cables only between the cabinets under it. A tray tier that the row trays already use, and row trays
too deep or too wide to pass over, are errors that give the size. See
[Deal pods, MDAs and trays onto the rows](https://www.ictdesign.dev/howto/pods-and-trays/#keep-it-apart-from-the-row-trays).

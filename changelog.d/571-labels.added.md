New `cabling.labels` labels every element of a floor's physical channel with its ANSI/TIA-606
identifier: outlets, jacks and their cables (by the panel port), consolidation points,
pathways, sleeves and drops, firestop penetrations (with their system category), busbars and
bonding conductors, entrance conduits, protectors and demarcs, enclosures and devices, after an
optional floor `prefix`, with the copies each takes (both ends of a cable, conductor or pathway).
`check` finds duplicate labels, jacks with no cable and text a printer may not take, and
`label_csv` and `label_table` export them for a label printer (#571, step 12).

`cabling.labels.label_csv` and each `schedule_csv` of a floor start with an `Id` column: the
element's key from `spaces.keys`, the same as its `data-id` on the plan. Read the columns by name,
since each has moved one to the right (#942).

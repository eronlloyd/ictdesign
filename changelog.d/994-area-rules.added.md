`planning.floor.distribution`: say which rows of a data hall each distribution area may stand in. An
`AreaRule` keeps the MDA to the first four rows where a pod starts, or to any of the hall's rows by
number, alone or shared, with a least distance between two MDAs; the IDA, HDA, ZDA and EDA racks of
every pod keep to their own rows the same way. `AreaRules` says which area each kind of rack is in.
The search for a hall's layout keeps to them, says which rule overfills a tray, and still gives a
limit on the pods. `ictutils hall-plan` and the `hall_plan` tool read them from the hall file's
`[distribution]` table, and plans and saved layouts give each cabinet's area. A how-to guide,
[Say which rows each area may use](https://docs.ictdesign.dev/howto/area-rules/), goes with it
(#980, #994).

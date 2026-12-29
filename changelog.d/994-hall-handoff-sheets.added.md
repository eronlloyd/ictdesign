`ictutils hall-plan --handoff` writes a sheet for each person who has to agree to a hall plan, as one PDF
(`planning.floor.handoff`): what the words mean, marked on the plan; every rule beside what the layout
measures; and the numbers, blanks and assumed values for the architect, the structural engineer, the
mechanical and electrical engineers and everybody else who has something to confirm. Every value the plan
uses that the hall's file leaves out is listed once, with what rests on it and who confirms it, in a CSV file
(`planning.floor.assumptions`). `[[confirmed]]` in the file records who agreed to a value and when, and a value
that changes later counts as assumed again. The
[guide](https://www.ictdesign.dev/howto/hand-a-hall-plan-over/) shows it (#994).

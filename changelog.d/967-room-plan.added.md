`spaces.placing` (provisional): racks laid out in a room by statements that stay true, such as
`left 6 in from R1 right` or `front aligned with R1 front`. `check` says how much clearance or NEC
working space is missing, `keep` holds a distance a designer asks for, `infer` and `snap` give the
meaningful places near a cursor, and `drawing` shows each statement as a dimension. `compare` says
what is different between two plans: what moved, what got tighter, which rules changed and which
problems are new, and `drawing(after, was=before)` shows it. A `guide` is a line to place things
from, and `pull` reads a drag as one. `lock` settles an item, so an edit that would move it is
refused. A rule, clearance, position, guide or lock can say why (`because ...`): the reason is
kept in the plan's text and listed on its drawing, and `compare` shows a rule that got looser as
`relaxed`, with its reason. `rename` changes an item's name
everywhere the plan says it, and `compare` shows it as a rename. `walls.Swing.hits` says whether a
door leaf touches something anywhere along its arc.

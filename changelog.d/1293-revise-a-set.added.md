`draw.revise.revise(old, new, Revision("B", ...))` issues a sheet set again. Each plan keeps its own
colors, its dimensions and the set's units, with a revision cloud round each change and a triangle
with the revision's letter. Changed schedule rows and notes are clouded too, and each sheet lists
only the revisions that changed it. `DrawingDiff.clouds` and `View(changes=...)` do it for one plan.

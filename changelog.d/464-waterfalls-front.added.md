Waterfalls sit on the tray edge toward each rack's front, where its cables are patched, with
a curved lip `WATERFALL_LIP_MM` (100 mm) past the edge in plan and IFC, and
`pathways.components.check_waterfalls` warns (`waterfall-front`) of a row's tray whose
waterfall lips miss the cabinet faces, with how far to move it.

Supports step along their run, the least distance, so their hanger rods miss the waterfalls
on the tray's edges, and `check_supports` reports a rod through a waterfall
(`support-clash`) where a run has no room.

A tray that stops short of a cabinet (up to `spaces.routes.END_REACH_MM`, 150 mm) drops its
cables off its end, with the waterfall across the end; `check_waterfalls` reports a lip
short of or past the face and a cabinet off the tray's centerline.

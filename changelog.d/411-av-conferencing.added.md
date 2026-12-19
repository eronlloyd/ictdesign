`av.conferencing` checks a conference room's cameras against its seats: `framed` and `check`
find the seats outside every camera's widest view or too far for a readable face
(`framing_reach_mm`, `px_per_m`), cameras that look toward a window (`backlit`), cameras that
look down too steeply at the nearest face (`camera-tilt`) and zoom cameras that cannot close up
on a talker in their view (`close_up_reach_mm`). `camera_plan` draws each camera's view, the
windows and the framed seats. Generic camera classes and framing rules are in
`data/av_cameras.toml` (#411, step 10). All values are pending validation.

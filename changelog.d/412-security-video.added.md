`security.video` works out camera geometry for video surveillance: a `Camera`'s field of view
(given, or from its lens and sensor), the pixel density it puts on a target at a distance, the
farthest distance for each observation task in `data/security_video.toml` (`dori` for detect,
observe, recognize and identify, after IEC 62676-4, every value marked needs validation), and
for a `Mount`, where along the floor it sees a standing person (`view`) and where it sees their
face well enough for a task (`task_range`) (#412).

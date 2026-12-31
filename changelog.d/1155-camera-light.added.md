**Hall planner:** whether each planned camera has enough light. Give the camera's figures in
`[cameras]` (`color_lux`, `mono_lux`, `ir_range_m`), and `planning.floor.cameras.place_cameras` works
out the light on the face of a person who looks at it, at the darkest place it covers, from the lights
of `planning.floor.lights`. `lights_off` checks a hall that goes dark when nobody is in it.
`LightPlan.on_faces` gives the light on any upright face (#1155).

`draw.directing.insert`, `retime` and `retime_step` put an action at a moment of an animation, and move
and stretch what is there without moving the rest. `draw.sequence.Moment` says when each action ends, and
a `Sequence` keeps named `views` for the camera (#1470).

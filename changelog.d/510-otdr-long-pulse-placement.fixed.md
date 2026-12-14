**Changes results.** `optical.otdr.analyze()` places a step under a long pulse where it starts.
A pulse smears a splice into a ramp one pulse length long, and the event was reported where the
curve crossed a threshold partway down it: up to several hundred meters late on a 20 µs pulse.
It now fits the ramp between the lines either side and reports its start, as an instrument's
marker does. Steps that fall within a few samples are placed as before. Synthetic 20 µs traces:
mean error from +116 m to +23 m. (#510)

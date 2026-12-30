Racking checks each joint against what the post's wall can take from the beam welded to it, by
ANSI/AISC 360 Chapter K (`supports.racking.allowable_joint_n_m`), and reports `racking-joint`. It
used the beam's own strength, up to 2.5 times too much. Each line of posts is now pushed sideways by
the load it carries, and the sway counts what the load adds as the frame leans (#1267).

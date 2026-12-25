`cabling.serving`: which telecommunications room serves which rooms of a floor. `serve` gives each work
area the one with the shortest way to it and estimates the longest cable the room could need, `check`
finds rooms past the longest permanent link, floors with no telecommunications room and rooms that
don't stand over one below, and `suggest` ranks the rooms where one more would help. `plan` draws
the runs, and `schedule` lists them (#1020).

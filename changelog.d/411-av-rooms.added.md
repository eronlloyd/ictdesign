`ictdesign.av`, a new package for audiovisual design, starts with `av.rooms`: a `Room` from an
outline or a `spaces.floor.Space`, with its room type, numbered walls and the side each is on,
a front wall, openings, and surfaces with their finishes for the acoustics to come; its
occupant load from the IBC 2021 load factors in `data/av_rooms.toml`; and `DivisibleRoom`,
rooms joined by operable partitions, with every configuration they open into. `check` and
`check_divisible` report too many seats, openings that don't fit and partitions on no shared
wall as `av.problems.Problem`s. Every code value is pending validation (#411, step 1).

A hall that mixes kinds of pod can now start from a short brief: `ictutils hall-brief --block "GPU=dgx-gb200, count=6"
--block "Storage=storage.toml, count=1"` writes its file, and lists what nobody gave by kind of pod
([Start a hall from a short brief](https://www.ictdesign.dev/howto/hall-brief/)). A `[[block_rule]]` with
`keep = "rows"` gives a kind rows of its own, rules for areas hold in a mixed hall, and floor racking stands under
cabinets of two sizes: in one frame where their gaps line up, and split between them where they don't
([Mix kinds of block in one hall](https://www.ictdesign.dev/howto/mixed-halls/)). `ictutils hall-size` and
`planning.floor.hall_size.hall_sizes` take a mix too, with how many of each kind
([Size a hall](https://www.ictdesign.dev/howto/size-a-hall/)). In long mixed halls the planner also finds layouts with
more pods than before, because it now looks for the best rows with the MDAs beside the middle corridors
(#1188, #994, #980).

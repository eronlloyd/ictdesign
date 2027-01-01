The scorecard gives the SUs, the GPUs and the IT load of each block in a hall that mixes kinds of pod,
and their totals: from `su_gpus` and `su_kw` in the hall's `[[block]]`, or from the power of each cabinet
in `[power]`. A block that nobody described is named as not counted, and a comparison of two layouts
shows each block. `[[distribution.mda]]` in the hall's file, or `planning.floor.distribution.MdaPlace`,
fixes where one MDA stands: beside a main corridor, in rows of its own or inside a part of the room. The
search places the other MDA and the pods around it, in mixed halls too, and a place that can't be is
refused with the line of the file and the reason. The guides
[Say which rows each area may use](https://www.ictdesign.dev/howto/area-rules/) and
[Mix kinds of block in one hall](https://www.ictdesign.dev/howto/mixed-halls/) show both (#994, #980).

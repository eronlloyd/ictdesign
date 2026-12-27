`spaces.containment`: `close_aisles` closes a floor plan's cold or hot aisles, `closures` gives the end
doors, the blanking panel each open position needs and the cabinets left outside, and
`check_containment` finds a door that swings into a corridor's least width, a room door in the way or a
column that leaves too little beside it. Floor plans draw closed aisles, their doors, sliding or
swinging, and their blanking; the height check looks for trays, sprinklers and lights over a roof; walks
count the containment doors they go through; and `ictutils hall-plan` closes the aisles when its file
has a `[containment]` table. A how-to guide,
[Close the cold or hot aisles](https://docs.ictdesign.dev/howto/close-the-aisles/), goes with it (#994).

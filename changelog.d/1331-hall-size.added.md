`ictutils hall-size`: how big a data hall must be for a number of pods. Room sizes side by side, the least
floor first, each with its shape, the floor under cabinets, the places left over and how much longer it must
be for more pods, around an assumed column grid if you give its longest span. It says what isn't counted, and
starts the hall's file for the first size with doors that cost no pod. `planning.floor.hall_size` does the
same in Python and draws the rooms at one scale (#1331).

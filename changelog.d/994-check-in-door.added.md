`planning.floor.check_in`: `[doors.check_in]` in a hall's file leaves the check-in door to the search. It
tries each door you name, leaves out those that break a rule, and keeps the one with the shortest walks and
the best way in for cabinets. A room with no building model can have a new door proposed at the end of a
corridor, marked as assumed (#994, #980).

`routing.slack.assign_with_slack` routes cables and places their slack together: a cable whose
cheapest way has no store before its riser takes the cheapest way that passes a coil zone with
room for its loop, and the other cables stay where they are
([Leave slack before a riser](https://www.ictdesign.dev/howto/tray-routing/#leave-slack-before-a-riser),
#605). `place` now also finds a store on a tray the cable meets again after its riser.

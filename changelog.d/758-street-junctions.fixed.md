`routing.streets.build` gave the two junctions of a loop street with its collector one node id,
so routes and trees jumped from one to the other; the second is now `#2` (#758). Junctions are
found with bounding boxes first, and FTTH hubs stand at junctions and bends, never on a FAT's
own node or an alley.

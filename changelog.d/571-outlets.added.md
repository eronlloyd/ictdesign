`cabling.horizontal`: telecommunications outlets placed on a floor (`Outlet`, `Jack`), their
faceplate types and mountings (`data/outlets.toml`), each jack labeled by the TIA-606 panel port
its cable lands on, held in `Layout.outlets`, and `check()` for outlets off the floor or outside
their space, tags and panel ports used twice, outlets served from a space that isn't a
telecommunications space, and work areas below the ANSI/TIA-568.1 minimum (needs validation)
(#571, step 1).

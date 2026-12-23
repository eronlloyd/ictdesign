`cabling.channels.Part` takes a `tray`, the splice tray a splice sits in (`"Hub closure HC-2,
tray 3"`). Channel drawings outline the tray round the splice and name it under it, and
`Channel.problems()` reports a tray given to a part that isn't a splice.
`Part` also takes a `port`, the splitter port this channel takes: the drawing labels it at the
splitter's face and draws the other ports as short stubs grouped as other channels, and
`Channel.problems()` reports a port the part doesn't have.

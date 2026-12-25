`cabling.channels.Part` takes a `tray`, the splice tray a splice sits in (`"Hub closure HC-2,
tray 3"`). Channel drawings outline the tray round the splice and name it under it, and
`Channel.problems()` reports a tray given to a part that isn't a splice.
`Part` also takes a `port`, the splitter or cassette port this channel takes: the drawing
labels it and draws every port at 1:1, the others with short tails grouped as other
channels, and `Channel.problems()` reports a port the part doesn't have. A short fiber
`Bulk` with a plug on one end is a pigtail, drawn as its 900 µm buffer in its TIA-598
`color` (Blue when not given), and `Channel.problems()` reports a color that isn't one.

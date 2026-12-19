Splicing and fiber counts for a PON on the site model: `network.pon.osp.splice_plans` gives
every closure's splice plan with the PON's fibers joined in it (feed to splitter input,
outputs to the runs they feed, cable changes, drops), cutting the straight-through reel
splices the PON takes, and `spaces.site_schematic.cable_schematic` draws every fiber cable
between its ends, closures and reel breaks with each stretch's length and its working and
spare fibers. `cabling.splices.splice_diagram` lists a part that sits on both faces (a
splitter fed from one side and feeding the other) only with what is spliced from each face
(#768).

Diagrams of a PON defined on the site model: `network.pon.osp_views.pon_tree` draws each lit
OLT port as a tree through its splitters to the ONTs, each leg labeled with its cables, fiber
length and splices and each ONT colored by its margin; `loss_ladder` lays an ONT's path out
straight with every connector, splice, fiber span, splitter and the cable margin, and the
running loss against the class window; `assignment_diagram` and `assignment_table` show the
fiber each run takes in each cable in TIA-598 colors. `network.pon.osp` gains `ladder` (the
loss events, adding up to the budget) and `assignments`, and `check` reports a cable with too
few fibers (#768).

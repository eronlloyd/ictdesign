`SheetSet.check` reads each finished page as a reviewer would. It now reports texts that overlap, labels
cut through by the edge of a cropped view, tables, notes and sheet indexes that run off the paper or into
the title block, title block text that doesn't fit, views on top of each other or with one number, and a
sheet issued at a revision the set doesn't have. A set that passed before may get new problems: overlaps
and cut labels are warnings. The
[drawing sets guide](https://www.ictdesign.dev/howto/drawing-sets/#checking-the-set) lists them (#1287).

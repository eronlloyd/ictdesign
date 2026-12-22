PON designs on the outside plant site model: `network.pon.osp.SitePon` places OLTs, splitters
and ONTs at a site's buildings, site spaces, structures and poles, each fed over named placed
cables. `runs` measures every feed along the cables' length marks, with splices at its ends,
cable changes and reel breaks. `odns` gives one `Odn` per lit OLT port, `budgets` every ONT's
power budget, `check` what doesn't fit and `port_pathways` the pathways each port rides. The
pathway schematic now draws in layers (`pathways`, `cables`, `pon`, `checks`), each its own
switchable layer in SVG, PDF and DXF and picked with `layers=`; the `pon` layer writes each
part under its place and traces each OLT port's fibers in a color of its own. `sheet_set`
takes `pon=` (#768).

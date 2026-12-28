`spaces.attributes.attributes(layout)` gives every rack, space, pathway, piece, fitting, support and cable of a layout a row of
attributes, and `where` selects by an expression, such as `carrier = 'conduit' and pull_bends_deg > 180` (#1222). Style files
test them on plans and in 3D with `apply_style(drawing, sheet, data)` and `model_view(..., data=)`. See
[Color and label a layout by rules](https://www.ictdesign.dev/howto/style-rules/).

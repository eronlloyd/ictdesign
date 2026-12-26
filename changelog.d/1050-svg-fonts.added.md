SVG files carry the characters they use from the bundled fonts (#1050), so they look the same where
the fonts aren't installed. That adds some kilobytes to a file: `svg_file(fonts=False)` leaves them
out, `to_svg(fonts=True)` puts them in, and `draw.truetype` makes the small fonts.

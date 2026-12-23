`draw.paginate` spreads a long drawing over pages of one paper size and orientation at a set
scale. It cuts the drawing only where nothing small is cut (plugs, parts, labels, bends,
dimension text) and makes the pages as even as it can. Portrait pages wrap the drawing into
rows. Each cut gets a lettered match line on both sides that names the other page (linked in
SVG and PDF) and, if you want, how far along the run the cut is (for a channel, also the
cable it cuts). Each page repeats the title, its number, the scale, a key of the whole drawing
with every page's part numbered, and the credit. `cabling.channels.channel_pages` draws a
channel, or a lone long assembly, with its cables to scale and spreads it over pages. A run
over 15 m (`coil_over_m`) shows 15 m and coils the rest, and a cord too short to read at the
scale is drawn at least 40 mm long (`min_cable_mm`) and never cut. See the how-to "Spread a long cable drawing over pages".

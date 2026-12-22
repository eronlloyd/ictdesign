`draw.paginate` spreads a long drawing over pages of one paper size and orientation at a set
scale. It cuts the drawing only where nothing small is cut (plugs, parts, labels, bends,
dimension text) and makes the pages as even as it can. Portrait pages wrap the drawing into
rows. Each cut gets a lettered match line on both sides that names the other page (linked in
SVG and PDF) and, if you want, how far along the run the cut is (for a channel, also the cable it cuts). Each page repeats the title,
its number, the scale, a key of the whole drawing and the credit. `cabling.channels.channel_pages`
draws a channel, or a lone long assembly, with every cable at its true length and spreads it
over pages. See the how-to "Spread a long cable drawing over pages".

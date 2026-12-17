OSP pathway schematics from the site model: `spaces.site_schematic.pathway_schematic` draws a
site's duct routes and spans not to scale, laid out automatically from how they join (the
busiest run straight across from a head end, branches below, loops and diverse routes on lanes
under the tree), with each structure's type, pole's height and class, closures, slack, ducts,
strand, lengths and the cables in each pathway, `Site.check` findings in red and a legend;
`sheet_set` turns a site into its whole OSP sheet set in one call (plan, details, pathway
schematic, every cable's straight line, schedules), with the notice in each title block.
`SheetSet.pdf` writes the project's notice in the PDF's keywords (#732).

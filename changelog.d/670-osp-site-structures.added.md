Outside plant, first step (#670, phase 0): `spaces.site.Site`, the campus around its buildings
on a site grid (mm, x east, y south) with buildings placed over their floor layouts
(`SiteBuilding.site_point`, `entrances`), outdoor cabinets, huts and controlled environment
vaults (`SiteSpace`), and a stored `crs` and `origin_m` for later GIS work; and
`pathways.structures`, the hand holes, maintenance holes (`manhole` taken as another name),
pull boxes, pedestals and poles of the outside plant, with cover load ratings checked against
where each sits (ANSI/SCTE 77 tiers, AASHTO H-20 in a roadway), pole setting depth, a
structure schedule, and `data/osp_structures.toml` (all rows pending validation).

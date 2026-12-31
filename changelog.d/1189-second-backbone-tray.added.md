A second backbone tray over each main corridor of a planned hall, for one whose availability
requirement asks for diverse paths: `backbone_trays = 2` in `[trays]` (`planning.floor.pods.PodTrays`)
lays tray A along one side and tray B along the other, and checks that the corridor is wide enough for
both and their fittings. Trunks to MDA A take tray A and one cross tray, and trunks to MDA B tray B and
the other. `beside` on a cable starts it from the racks beside one of the trays, so that the two can
share no tray and no fitting. `planning.floor.diverse_paths.second_tray` gives the tray, supports and
corridor width it adds, and `ictutils hall-plan` notes them. It is off by default. The guide
[Check that two MDAs' trunks run apart](https://www.ictdesign.dev/howto/diverse-trunks/) works an
example through (#1189).

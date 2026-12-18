`network.pon.Odn.splitter` and `Odn.ont` take a leg's own `splices`, `connectors` and
`attenuation_db` (a fixed attenuator), which `ont_losses` and `ont_budgets` count in place of
`splices_per_run` (and on top of the splitters' connectors and losses, least loss included); the
`odn-1` schema gains the three fields (#758).

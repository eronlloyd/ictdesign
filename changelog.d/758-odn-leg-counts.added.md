`network.pon.Odn.splitter` and `Odn.ont` take a leg's own `splices` and `connectors`, which
`ont_losses` and `ont_budgets` count in place of `splices_per_run` (and on top of the
splitters' connectors); the `odn-1` schema gains both fields (#758).

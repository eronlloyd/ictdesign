PON budgets compare a path's own loss with the class too: `ont_losses`, `ont_budgets`, `port_reach`,
`plan_area`, the loss ladder and the drawings no longer count the 3 dB cable margin as loss, so
losses read 3 dB lower and margins 3 dB higher. `keeps_margin` and `spare_db` say what is left,
`check` warns (`margin`) about a path that works without keeping it, and `plan_area` still prefers
a split that keeps it. `port_reach(margin_db=3)` gives the reach with the margin held (#1392).

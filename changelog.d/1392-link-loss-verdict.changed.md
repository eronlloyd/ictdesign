A transceiver's budget is compared with the link's own loss. `LossResult.passes`, `remaining_db` and
`used_pct` no longer count the cable margin (3 dB by default) as loss, so a link that the channel
check passes no longer fails here. Whether the budget also covers the margin is a separate answer,
`keeps_margin`. `LossResult.total_db` still holds both; compare `nominal_db` with a budget (#1392).

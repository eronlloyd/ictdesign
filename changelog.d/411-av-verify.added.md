`av.verify` starts an A/V room's verification checklist in the phases of ANSI/AVIXA D402.02
(pre-integration, systems integration, post-integration, closeout). `room_checklist` adds an
item for each design check that applies (`av.rooms`, `av.seating`, `av.display`, `av.devices`)
and the on-site items of `data/av_verify.toml`, in the library's own words; `Checklist.add_check`
adds any other check, `record` records a site result, and `table` draws it to sign off (#411,
step 16). All values are pending validation.

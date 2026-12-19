PON schedules and NetBox export (#374, step 15): `network.pon.schedules` gives the splitter
schedule (ratio, site, what feeds it on which output, leg, outputs used and spare), the ONT
schedule (splitter output, drop, fiber distance, most loss and the lowest power at each
receiver against the class), an OLT port schedule over a set of ports, a bill of materials
(OLT ports, splitters by ratio, taps, ONTs and fiber by run), each as a `draw.sheets.Table`,
and `to_netbox()`, the OLT, splitters (a rear port and a front port per output) and ONTs as
NetBox devices cabled as the plan runs.

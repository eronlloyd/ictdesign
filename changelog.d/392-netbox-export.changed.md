The GPU cluster NetBox export (`network.netbox`) fills in what NetBox's own pages showed empty:
device type models no longer repeat the maker ("NVIDIA DGX B200" goes as "DGX B200",
`DeviceType.netbox_model`, also for `spaces.netbox`), racked devices get a U `position` and
`face` (`Build.stack`, on by default in `superpod_build`: servers from U1 up, switches from the
top down; a logical rack too full to stack keeps none), and cables get a `length` in meters
when `Build.measure(layout)` routes them through a floor layout's pathways. `counts()` and the
NetBox round trip check positions and lengths too (#392).

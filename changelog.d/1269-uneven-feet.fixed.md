**Raised floors:** `spaces.raised_floor.check_loads` no longer takes a cabinet's weight as shared evenly by its feet.
Any one foot may carry a third of it, as the `uneven-foot-share` rule says, so a 2,000 kg cabinet is now over a panel
rated 1,250 lb. Pedestals and panels under two feet count the same way, and hall plans may lay more of the stronger
panel. Give `FloorLoad` the `center` of gravity when it is known, and the feet share the weight as it says.
`Layout.check` takes a third for one foot on a raised floor too (#1269).

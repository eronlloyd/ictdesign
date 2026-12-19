Elevations: `draw.elevations` (walls, mounted items, heights above the finished floor, shaded
bands of height) on the section view's coordinates; `security.elevations.door_elevation` draws
an opening from its outside with each item of its hardware set at its mounting height (from
`data/security_mounting.toml`, pending validation), wall devices, dimensioned operable parts and
the accessible hardware band; `camera_section` draws a camera's blind zone and task stretch in
section; the A/V wall elevation draws each display's mount and backbox and shades the forward
reach range when a control panel is on the wall (#419).

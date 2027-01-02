A design is now a short view of a layout: [`design.from_layout`](https://www.ictdesign.dev/reference/design/)
writes a floor's racks, devices and patch cables as a design, and `design.into_layout` puts the
edited design back, keeping where racks stand, the modules in devices and everything else a design
doesn't show. A layout holds its `patch_cables` and the editions it is held to (`basis`), and
`Layout.review` checks them. Agents have both steps as `design_from_layout` and `design_into_layout`
(#1452). See [Design with an agent through MCP](https://www.ictdesign.dev/howto/mcp-server/).

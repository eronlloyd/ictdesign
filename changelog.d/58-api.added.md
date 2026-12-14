`ictdesign.api`: the library as plain functions over JSON, for agents, web APIs and the MCP
server to come (#58). `lookup` reads the data tables (rack and device types, assemblies,
connectors, joins, cable types, conductor sizes and materials, power presets); `assembly`,
`channel`, `rack`, `cross_connect`, `ip_plan` and `ip_check` read and check a design written as
text or plain data; `power_budget` checks an optical link; `render` returns a drawing as SVG
text. Every result carries `ok` and `problems` in the shared Problem shape, a line that does
not read pointing at its words with a hint. Inputs are capped (`MAX_TEXT_CHARS`,
`MAX_ITEMS`), and nothing touches files or the network.

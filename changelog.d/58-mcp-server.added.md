`ictdesign.mcp` and the `ictdesign-mcp` command: an MCP server over stdio, with the `mcp`
extra (`pip install "ictdesign[mcp]"`, MCP Python SDK 2.3 or later) (#58). Its twelve tools are
the functions of `ictdesign.api` (lookups, assembly, channel, rack and cross-connect checks,
power budgets, IP plans, drawings as SVG, and design documents), all read-only: nothing writes
a file, opens a connection or keeps state. Resources serve each data table, each model's JSON
Schema and a guide to the text forms; prompts plan a channel and review a rack.

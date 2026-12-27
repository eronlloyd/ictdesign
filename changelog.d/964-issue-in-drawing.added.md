`versions.for_drawing` gives what a drawing of a saved version or issue carries, so a PDF, SVG, DXF
or PNG says which issue it shows: `Embedded.version` reads it, `ictutils design` and the MCP server's
`design_from_drawing` report it, and `draw.recover` finds the issue again by the drawing's id. Floor
layouts are carried and described too (#964).

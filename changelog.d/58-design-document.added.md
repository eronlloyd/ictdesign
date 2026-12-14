`ictdesign.design`: a whole design as one versioned JSON document (format `ictdesign.design`,
with a JSON Schema), its spaces, racks, devices and cables, for the MCP server to come
(#58). Edits (`add_space`, `add_rack`, `place`, `move`, `connect`, `disconnect` and the
removals) return a new design one `revision` on; `check` reads it as the cross-connect text
`to_text` writes and returns each problem at its `path` in the document, with a hint;
`from_text` reads a cross-connect's text into a design. `api.design_edit` applies a list of
edits all or none, `api.design_check` checks one, and `api.design_from_text` starts one from
text.

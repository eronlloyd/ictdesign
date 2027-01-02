`spaces.layout_edits` edits a whole floor from data: start a layout, add any part its record holds,
change, move or remove it by its key (`rack:A01`), all or none. A new name is written everywhere the
part is named, and a part that others name isn't removed. `api.layout_edit` and `api.layout_check`
do it for plain JSON, and the MCP server has them as tools (#622). See
[Design with an agent through MCP](https://www.ictdesign.dev/howto/mcp-server/).

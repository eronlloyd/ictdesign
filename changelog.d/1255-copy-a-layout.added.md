`Layout.copy()` gives a layout that shares nothing that can change with the first one.
`dataclasses.replace` keeps the same lists, so a rack added to one layout was added to both (#1255).

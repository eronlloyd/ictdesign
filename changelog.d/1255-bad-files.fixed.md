A file that isn't valid, is nested too deep or holds a number too long to read raises the
library's own error in every reader (cases, modules, catalogs, TRACE records, part maps,
capacity plans, keynotes, logos and style expressions), instead of a `TOMLDecodeError`, a
`RecursionError` or a `TypeError`. An agent is told what is wrong with the file (#1255).

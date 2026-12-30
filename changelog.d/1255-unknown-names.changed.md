A slug or name that nothing has raises `errors.UnknownNameError` where it raised a bare `KeyError`,
such as in `spaces.cooling.limit` and `network.rail.superpod`. It is an `ICTDesignError` and still a
`KeyError`, and its message suggests the closest name and lists the others (#1255).

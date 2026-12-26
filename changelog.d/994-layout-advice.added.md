`planning.floor.advice`: which rule to change when a hall falls short of a goal. `advise` tests each
change the rule file's `try` allows, alone or several together, and says what it gains and who has to
agree. Where the goal is pods, it works out first which changes can't reach it, so they aren't searched.
`search` takes a `target_value` too, to look only for layouts that good.
A limit in a rule file can now have a `try` too (#994).

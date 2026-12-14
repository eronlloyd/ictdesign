`security.fit`: whether an opening's hardware fits it and matches the plan: a mortise lock on a
door too thin for it, a pair with nothing on its inactive leaf, an estimated clear width under the
accessible minimum, operable hardware and manual releases outside their height bands, and a
schedule entry whose width, leaves or hand differ from its `spaces.walls.WallOpening`
(`plan_handing` reads the hand from the plan's hinge and swing). Limits come from new
`[[fit_rule]]` rows, marked `needs_validation`; hardware items take a `height_mm` (#412, step 4).

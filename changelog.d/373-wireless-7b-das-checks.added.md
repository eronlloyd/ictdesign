Wireless and DAS, step 7b (#373): DAS checks from the design review. `das.intermod()` finds the
third-order PIM products of the downlink carriers that land in a carried uplink band and reach the
BDA near its noise floor, rated from each part's PIM at its per-carrier level and carried back by
the path's loss. `das.tolerance_spread_db()` and `Balance.worst_spread_db` give the most the
antenna spread can reach within the couplers' tolerance, and `check()` warns when that passes the
target. An antenna takes an `offset_db` (`ant:type:name:offset` in the text form) to sit above or
below the others on purpose, as a stairwell or elevator antenna may.

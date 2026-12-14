ODN optical return loss (#374, step 4): `network.pon.odn_return_loss()` sums every reflection
in a split plan as the OLT sees it (the whole tree, each branch behind its splitters' loss there
and back) and as each ONU sees it (its own path), from the connectors' return loss grade, the
ITU-T G.671 clause 6.6 splitter reflectance, open splitter ports and the fiber's backscatter,
and checks both against the class's minimum ORL. It uses the least losses, for the worst case;
the backscatter default (-32 dB for a long fiber) is a typical figure that needs validation.

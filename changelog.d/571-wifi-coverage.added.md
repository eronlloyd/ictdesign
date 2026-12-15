`network.wireless.wifi.coverage` predicts Wi-Fi coverage from the access points placed on a
floor layout: each radio in the band radiates its planned power through its integrated antenna
(`Radio.antenna`, a generic ceiling or upright omni) from where the access point stands, and the
result is the same `coverage.Coverage` a DAS gives, with shares, margins, calibration and heat
maps. The cell prediction behind both is now `coverage.predict`, over any `coverage.Source`s
(#571, step 5).

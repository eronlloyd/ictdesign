Analog RF over fiber links (#448, RFoF 1): `network.wireless.rfof.link()` works out the
optical leg of an active DAS or a remoted donor antenna from a transmitter and receiver class
of the new `data/rfof.toml` (Fabry-Perot, DFB at 1310 and 1550 nm, CWDM DFB, Mach-Zehnder at
1550 nm, InGaAs PIN; typical planning values marked needs validation) and the fiber between
them: the optical loss and photocurrent, the RF gain (optical loss counts twice), the noise
figure from thermal, shot and RIN noise, the input intercept and SFDR, each carrier's OMI and
the composite against a clipping limit, accumulated dispersion against a chirped laser's
tolerance, RF fading of a double sideband external link, and the return loss the laser sees.
Input and output amplifiers cascade with it; `max_length_km()` gives the longest fiber and
the requirement that sets it, `as_stage()` and `as_amp()` make it one `rf.Stage` or one
`das.Amp`, `noise_rise_db()` gives the uplink noise rise at the head-end, and `check()`
returns the library's `Problem` type.

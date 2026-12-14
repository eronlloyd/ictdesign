PON systems and loss classes (#374, step 1): `network.pon` is now a subpackage, with
`network.pon.classes` and `data/pon.toml` holding GPON classes B+ and C+ (ITU-T G.984.2
Annex A and Appendix V) and XGS-PON classes N1, N2, E1 and E2 (ITU-T G.9807.1 Annex B), each
with the attenuation range, the OLT's and the ONU's launch power, sensitivity, overload and
path penalty in both directions, the upstream band, the longest fiber and the least ODN
return loss, plus the differential distance categories (DD20, DD40). `path_class()`,
`path_classes()`, `system()` and `differential_distances()` read them; a test checks every
class's budget closes over its maximum loss. `gpon()` and `ont_losses()` keep their import
path. The XGS-PON classes are power presets too (`xgs-pon-n1`, `xgs-pon-n1-up` …), and
`optical.budget` plans at 1270 nm (the G.652.D value extended to 1260 nm) and 1577 nm.

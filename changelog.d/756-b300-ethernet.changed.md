The DGX B300 SuperPOD with 64 nodes to an SU is now `dgx-b300-ethernet`, modeled as NVIDIA
publishes it: a two-plane Spectrum-4 Ethernet fabric on SN5600 switches, each GPU with a 400GbE
port in each plane, two tiers to 16 SUs. It was `dgx-b300-ndr`, a provisional InfiniBand fabric
on 64-port switches with twice the leaves. Its leaves, spines and cables are tested against NVIDIA's
tables, and it is no longer provisional. `superpod("dgx-b300-ndr")` still works, with a
`DeprecationWarning`, until the next minor version (#756).

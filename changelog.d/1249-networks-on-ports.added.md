A device can name the `network` it belongs to, and an access switch the one its ports are on, with `port_networks` for the others
(#1249). `services` then patches devices to ports of their own network,
[`cabling.devices.check`](https://www.ictdesign.dev/reference/cabling/devices/) finds one on the wrong network, and
`check_networks` compares them with an address plan: see
[*Keep networks apart*](https://www.ictdesign.dev/howto/horizontal-cabling/#keep-networks-apart).

# The key components

A rack-scale cluster has fewer kinds of parts than it seems. This page says what each one does, why
it is there and what it asks of the room.

## The compute tray

The tray is the computer. Eighteen of them fill most of the rack, each one unit high:

```pycon
>>> from ictdesign.spaces.racks import device_type
>>> # The compute tray, from the device library
>>> tray = device_type("nvidia-gb300-compute-tray")
>>> tray.u_height
1
>>> for port in tray.interfaces:
...     print(f"{port.count} × {port.type}")
4 × 800gbase-x-osfp
2 × 400gbase-x-qsfp112
1 × 1000base-t
```

| Part | What it does |
| --- | --- |
| **4 Blackwell Ultra GPUs** | The computing |
| **2 Grace CPUs** | Run the operating system, load the data and hand it to the GPUs |
| **4 ConnectX-8 adapters** | One 800 Gb/s network port for each GPU: the compute fabric |
| **1 BlueField-3** | Two 400 Gb/s ports for storage and everything else, and a processor that guards them |
| **Local drives** | The operating system, and a cache for training data |
| **BMC** | A small computer of its own that manages the tray, even when the tray is off |
| **Cold plates** | Take the heat from the GPUs and CPUs into the water |

A tray slides out at the front. Its power, its water and its NVLink all connect at the rear by
themselves as it slides in, so there is nothing to unplug behind the rack.

## The NVLink switch trays

Nine trays in the middle of the rack hold the NVLink switches. Every GPU has a link to every switch
chip, so any two GPUs in the rack are one switch apart. The wires are a copper *spine* at the rear,
built into the rack by its maker. It isn't part of your cabling, and no one on site should have to
touch it. The switch trays do have management ports, and those are yours.

## The power shelves

Eight shelves turn the building's AC into 50 V DC on a busbar at the rear. The trays have no power
supplies of their own. [The rack and its power](rack.md) feeds them.

## The networks

![A compute tray and the networks it joins: four 800 Gb/s InfiniBand ports to the compute fabric, two 400 Gb/s Ethernet ports to the storage and in-band fabric, and two 1 Gb/s ports to the out-of-band network, with NVLink at the rear](images/tray-networks.svg)

- **NVLink** joins the GPUs of one rack. It is inside the rack.
- **Compute fabric.** The exchanges between racks, and nothing else. It is by far the largest
  network, and [the compute fabric](compute-fabric.md) designs it.
- **Ethernet fabric.** Training data in, *checkpoints* out, logins, job scheduling and software. A
  checkpoint is a saved copy of the model so far, so a job that fails can start again from there.
- **Out-of-band network.** Reaches the management computers of trays, switches and shelves. It is
  slow, simple and separate, because it is how you fix the others.

[The other networks](other-networks.md) sizes the last two.

## Switches

The compute fabric uses NVIDIA's Quantum-X800 Q3400, an InfiniBand switch four units high. The
Ethernet fabric uses the Spectrum-4 SN5600:

```pycon
>>> # The three switches, with their height and ports
>>> for slug in ("nvidia-q3400", "nvidia-sn5600", "nvidia-sn2201"):
...     switch = device_type(slug)
...     ports = switch.interfaces[0]
...     print(f"{switch.model}: {switch.u_height:g}U, {ports.count} × {ports.type}")
NVIDIA Quantum-X800 Q3400-RA: 4U, 144 × 800gbase-x-osfp
NVIDIA Spectrum-4 SN5600: 2U, 128 × 400gbase-x-osfp
NVIDIA Spectrum SN2201: 1U, 48 × 1000base-t
```

The Q3400's 144 ports sit behind 72 cages. Each cage takes a *twin-port* transceiver that carries
two 800 Gb/s links, each on its own fiber connector. A tray's cage takes a *single-port* one. They
are different parts, and [the cabling page](cabling.md) counts them apart.

## The cooling units

A coolant distribution unit (CDU) pumps water through the racks and passes its heat to the
building's water. One of this guide's stands at the end of each row, and [liquid
cooling](cooling.md) sizes them.

## The managers

- **UFM**, the Unified Fabric Manager, finds the InfiniBand switches, sets their routes and watches
  the links for errors.
- **NMX** does the same for the NVLink switches in each rack.
- **Management servers** install the trays, hold the user accounts and queue the jobs. Users log in
  here, never on a tray directly.

## Storage

All trays read the same training data and write checkpoints to the same place, so storage is a
*parallel file system*: many servers that share out each file and answer together. NVIDIA certifies
several vendors' systems. Their size, power and port counts differ, so this guide leaves them two
racks and 128 ports.

## Sources

NVIDIA's [DGX GB rack scale systems user
guide](https://docs.nvidia.com/dgx/dgxgb200-user-guide/hardware.html) and [reference architecture
for DGX GB300](https://docs.nvidia.com/pdf/dgx-spod-gb300-ra.pdf). Each device's row in
[`racks.toml`](../../../reference/data/racks.md) names its own source.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.

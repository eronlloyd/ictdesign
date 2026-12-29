---
index: 292
group: "Networks and PON"
summary: "a GPU cluster's named cables written as the workbook NVIDIA's Cable Validation Tool checks the installed fabric against."
---

# Check an installed fabric against its design

A GPU cluster has thousands of cables, and one in the wrong port slows every job that crosses
it. NVIDIA's Cable Validation Tool (CVT) finds those: it reads what each port is connected to
and compares it with a workbook of what the design says. This recipe writes that workbook from
the design itself with [`network.cvt`](../reference/network/cvt.md), so nobody types a cable
twice. It builds on [planning the fabric](ai-fabric.md).

ictdesign is independent of NVIDIA, and the workbook hasn't been loaded into a live CVT yet:
try it on a few racks first.

## Put every cable on a port

`superpod_build` takes a published cluster and gives each cable its two ports, each device its
rack and position:

```pycon
>>> from ictdesign.network.netbox import superpod_build
>>> # Every cable of a two-unit cluster, end by end
>>> build = superpod_build("dgx-gb300", 2)
>>> print(build.cables[0].a, build.cables[0].b)
('su1-r1-leaf1', 'p73') ('spine1', 'p1')
```

Your own fabric works the same way through
[`network.netbox.build`](../reference/network/netbox.md), which takes a topology and the
devices it is built from.

## Write the workbook

```pycon
>>> from ictdesign.network.cvt import workbook
>>> # One workbook, with a sheet for each part of the record
>>> w = workbook(build, data_hall="DH1")
>>> for sheet in w.sheets:
...     print(f"{sheet.name}: {len(sheet.rows)} rows")
Nodes: 328 rows
Links: 3248 rows
DC Floor Layout: 20 rows
Server Profile: 6 rows
```

A link's ports are now named as each switch's operating system names them. Leaf port `p73` is
the first port of cage 37:

```pycon
>>> # One row for each link
>>> link = w.sheet("Links").rows[0]
>>> link["Protocol"], link["A-Node"], link["A-Port"], link["Z-Node"], link["Z-Port"]
('ib', 'su1-r1-leaf1', 'sw37p1', 'spine1', 'sw1p1')
```

Three things are left out on purpose. The out-of-band network isn't something CVT checks here.
Storage and appliances whose operating system the design doesn't know are skipped with their
links. The NVLink cables inside a GB300 rack come from the rack's type, on the floor sheet:

```pycon
>>> [r["RackType"] for r in w.sheet("DC Floor Layout").rows if r["Rack"] == "SU1-R01"]
['GB300_72x1']
```

## Name the servers' ports

The design calls a server's ports `ib1` to `ib4` and `eth1` to `eth2`. The server's operating
system has its own names, which depend on the PCIe slots, so `check` asks for them:

```pycon
>>> # The names the servers give their ports are missing
>>> for problem in w.check()[:2]:
...     print(problem.message)
Give the operating system's name for server port ib1 (and its RDMA device, for InfiniBand) in nics.
Give the operating system's name for server port ib2 (and its RDMA device, for InfiniBand) in nics.
```

Read them on one server of the kind (`ip address show` lists the interfaces, `mst status -v`
the RDMA devices). The names below are made up:

```pycon
>>> from ictdesign.network.cvt import Nic
>>> # Map each port to the server's own name for it
>>> nics = {f"ib{i}": Nic(f"ibp{i}s0", f"mlx5_{i - 1}") for i in range(1, 5)}
>>> nics |= {f"eth{i}": Nic(f"enp{i}s0") for i in (1, 2)}
>>> w = workbook(build, data_hall="DH1", nics=nics)
>>> # An empty list: the workbook is complete
>>> w.check()
[]
```

`check` also finds a port on two links, a link to a device that isn't listed, and a blank the
tool won't accept.

## Save it

```python
from pathlib import Path

from ictdesign.network.cvt import workbook
from ictdesign.network.netbox import superpod_build

# Save it for a spreadsheet, and one sheet as text
w = workbook(superpod_build("dgx-gb300", 2), data_hall="DH1")
Path("fabric-cvt.xlsx").write_bytes(w.to_xlsx())
Path("fabric-links.csv").write_text(w.csv("Links"))
```

The CSV of a sheet is easy to compare between two revisions of a design.

## Check before you load it

- **Tray numbers.** A GB300 tray's `TrayIndex` counts up from the bottom of the rack, from 1.
  The guide doesn't say whether the tool starts at 0: compare one rack, and pass
  `first_tray=0` if it does.
- **Quantum-2 port names.** The QM9700 rows write cage and port as `17/1`; confirm that on a
  live switch too.
- **Credentials and addresses.** `CredentialProfile` and `IP` stay blank. Fill them in on the
  machine that runs the tool, not in a file you share.

## Learn more

- NVIDIA's [P2P file format](https://networking-docs.nvidia.com/cablevalidationtool/2.0.1/p2p-file)
  describes every column.
- [Load the same build into NetBox](../reference/network/netbox.md).

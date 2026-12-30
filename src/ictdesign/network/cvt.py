"""A GPU cluster's cables as the workbook NVIDIA's Cable Validation Tool (CVT) checks an
installed fabric against, so the design is what the installation is tested to (#925, step 1).

CVT reads a *unified topology workbook*: the nodes, the links between their ports, the racks
they stand in and the names a server gives its network ports. ``workbook`` writes it from a
``network.netbox.Build``, which already puts every cable on a named port:

>>> from ictdesign.network.netbox import superpod_build
>>> w = workbook(superpod_build("dgx-gb300", 2), data_hall="DH1")
>>> [(s.name, len(s.rows)) for s in w.sheets]
[('Nodes', 328), ('Links', 3248), ('DC Floor Layout', 20), ('Server Profile', 6)]
>>> link = w.sheet("Links").rows[0]
>>> link["Protocol"], link["A-Node"], link["A-Port"], link["Z-Node"], link["Z-Port"]
('ib', 'su1-r1-leaf1', 'sw37p1', 'spine1', 'sw1p1')

Ports are written as each switch's operating system names them (``data/cvt.toml``). A server's
ports are named by its operating system, which a design doesn't know: ``check`` lists them
until ``nics`` gives them, as ``ip address show`` and ``mst status -v`` report them on one
server of the kind:

>>> [p.kind for p in w.check()]
['nic name', 'nic name', 'nic name', 'nic name', 'nic name', 'nic name']
>>> nics = {"ib1": Nic("ibp3s0", "mlx5_0")}
>>> workbook(superpod_build("dgx-gb300", 2), nics=nics).check()[0].refs
('ib2',)

``to_xlsx`` gives the workbook's bytes, ready to load, and ``csv`` one sheet as text. NVLink
cables inside a GB200 or GB300 rack are left out: the tool works them out from the rack's type.
"""

from __future__ import annotations

import csv as _csv
import io
import re
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from xml.sax.saxutils import escape, quoteattr

from ..data import by_slug
from ..errors import ICTDesignError
from ..problems import Problem
from ..spaces.racks import DeviceType
from .netbox import Build, Cable

__all__ = ["CvtError", "Nic", "Sheet", "Workbook", "workbook"]

Value = str | int
_PROTOCOLS = {"compute": "ib", "ethernet": "ethernet"}


class CvtError(ICTDesignError):
    """A build that can't be written as a Cable Validation Tool workbook."""


@dataclass(frozen=True, slots=True)
class Nic:
    """A server's network port as its operating system names it: ``os_name``, its default
    interface name, and for an InfiniBand port ``rdma_name``, its RDMA device."""

    os_name: str
    rdma_name: str = ""


@dataclass(frozen=True, slots=True)
class Sheet:
    """One sheet of the workbook: its ``name``, its ``columns`` in order, the ``mandatory``
    ones, and its ``rows``, each a value by column (a column left out is blank)."""

    name: str
    columns: tuple[str, ...]
    mandatory: tuple[str, ...]
    rows: tuple[Mapping[str, Value], ...]


@cache
def _sheets() -> dict[str, dict]:
    return by_slug("cvt", "sheet")


@cache
def _node_os() -> dict[str, dict]:
    return by_slug("cvt", "node_os")


@cache
def _rack_types() -> dict[str, dict]:
    return by_slug("cvt", "rack_type")


@dataclass(frozen=True, slots=True)
class Workbook:
    """A unified topology workbook: its ``sheets``, in the tool's order."""

    sheets: tuple[Sheet, ...] = field(default_factory=tuple)

    def sheet(self, name: str) -> Sheet:
        """The sheet called ``name``.

        Raises
        ------
        CvtError
            The workbook has no such sheet.
        """
        for s in self.sheets:
            if s.name == name:
                return s
        raise CvtError(f"No sheet {name!r}: use {', '.join(s.name for s in self.sheets)}.")

    def check(self) -> list[Problem]:
        """What the tool would refuse or misread: a mandatory value left blank, a link to a
        node the ``Nodes`` sheet doesn't have, a port used by two links, and a server port
        whose operating system name isn't known.

        Returns
        -------
        list[Problem]
            The problems, of kind ``"blank"``, ``"node"``, ``"port used twice"`` or
            ``"nic name"``; empty when the workbook is ready to load.
        """
        out: list[Problem] = []
        for s in self.sheets:
            for i, row in enumerate(s.rows, 1):
                if s.name == "Server Profile":
                    continue
                gaps = [c for c in s.mandatory if row.get(c, "") == ""]
                if gaps:
                    message = f"{s.name} row {i} has no {', '.join(gaps)}."
                    out.append(Problem("blank", message, (s.name, i), source="cvt"))
        nodes = {r["NodeName"] for r in self.sheet("Nodes").rows}
        seen: dict[tuple[Value, Value], int] = {}
        for i, r in enumerate(self.sheet("Links").rows, 1):
            for side in ("A", "Z"):
                node, port = r[f"{side}-Node"], r[f"{side}-Port"]
                if node not in nodes:
                    message = f"Links row {i} ends on {node}, which the Nodes sheet lacks."
                    out.append(Problem("node", message, (node,), source="cvt"))
                first = seen.setdefault((node, port), i)
                if first != i:
                    message = f"{node} port {port} is on Links rows {first} and {i}."
                    out.append(Problem("port used twice", message, (node, port), source="cvt"))
        for r in self.sheet("Server Profile").rows:
            port = r["CustomNICName"]
            if not r.get("NICOSName") or (r.get("PhysicalPort") and not r.get("RDMAName")):
                message = (f"Give the operating system's name for server port {port} "
                           "(and its RDMA device, for InfiniBand) in nics.")  # fmt: skip
                out.append(Problem("nic name", message, (port,), source="cvt"))
        return out

    def csv(self, name: str) -> str:
        """The sheet called ``name`` as CSV, its header first."""
        s = self.sheet(name)
        out = io.StringIO()
        w = _csv.DictWriter(out, s.columns, restval="", lineterminator="\n")
        w.writeheader()
        w.writerows(s.rows)
        return out.getvalue()

    def to_xlsx(self) -> bytes:
        """The workbook as an ``.xlsx`` file's bytes, the same for the same workbook."""
        return _xlsx(self.sheets)


def _port(dt: DeviceType, name: str) -> str:
    """A switch interface as its operating system names it."""
    row = _node_os()[dt.slug]
    for t in dt.interfaces:
        names = t.names()
        if name in names:
            i = names.index(name)
            port = i % t.per_cage
            return row["port"].format(cage=i // t.per_cage + 1, port=port + 1, port0=port)
    raise CvtError(f"{dt.model} has no interface {name}.")


def _is_server(dt: DeviceType) -> bool:
    return dt.role is not None and "server" in dt.role.slug


_SU = re.compile(r"(?:^|-)SU(\d+)(?:-|$)", re.I)
_RAIL = re.compile(r"^ib(\d+)$")


def _su(rack: str) -> str:
    found = _SU.search(rack)
    return f"SU{found[1]}" if found else "Core"


def _rail(cable: Cable) -> Value:
    for _, port in (cable.a, cable.b):
        found = _RAIL.match(port)
        if found:
            return int(found[1])
    return ""


def workbook(build: Build, *, data_hall: str = "", fabric_id: str = "",
             nics: Mapping[str, Nic] | None = None, first_tray: int = 1,
             part_numbers: Mapping[str, str] | None = None) -> Workbook:  # fmt: skip
    """``build``'s compute and Ethernet fabrics as a unified topology workbook. The
    out-of-band network, and devices the tool can't log in to (a customer's storage, an
    appliance on the fabric), are left out with their links.

    Parameters
    ----------
    build
        The cluster, from ``network.netbox.build`` or ``superpod_build``.
    data_hall
        The data hall every rack is in.
    fabric_id
        The site's or cluster's name, for a workbook with several.
    nics
        Each server port (``ib1``, ``eth1``) as the servers' operating system names it.
    first_tray
        The index of the lowest compute tray in a rack. The tool's guide doesn't say whether
        it counts from 0 or 1: confirm it on a live rack.
    part_numbers
        Cable part numbers, by fabric (``compute``, ``ethernet``).

    Returns
    -------
    Workbook
        The workbook: run its ``check`` before loading it.

    Raises
    ------
    CvtError
        The build has no fabric the tool checks.
    """
    nics, parts = nics or {}, part_numbers or {}
    known = {d for d, dt in build.devices.items() if _is_server(dt) or dt.slug in _node_os()}
    cables = [c for c in build.cables
              if c.fabric in _PROTOCOLS and c.a[0] in known and c.b[0] in known]  # fmt: skip
    if not cables:
        raise CvtError(f"{build.name} has no compute or Ethernet links between switches and "
                       "servers the tool knows.")  # fmt: skip
    used = {end[0] for c in cables for end in (c.a, c.b)}
    ib = {end[0] for c in cables if c.fabric == "compute" for end in (c.a, c.b)}

    trays: dict[str, int] = {}
    count: dict[str, int] = {}
    for d in build.devices:
        rack = build.racks.get(d, "")
        if build.devices[d].slug in _rack_types() and rack:
            trays[d] = first_tray + count.get(rack, 0)
            count[rack] = count.get(rack, 0) + 1

    nodes: list[dict[str, Value]] = []
    for d, dt in build.devices.items():
        if d not in used:
            continue
        server = _is_server(dt)
        at = build.positions.get(d)
        nodes.append({
            "FabricID": fabric_id, "Rack": build.racks.get(d, ""),
            "Unit": int(at[0]) if at else "", "TrayIndex": trays.get(d, ""), "NodeName": d,
            "NodeType": "Host" if server else "Switch",
            "NodeOS": "linux" if server else _node_os()[dt.slug]["os"], "NodeModel": dt.model,
            "ServerProfile": dt.slug if server else "",
            # The tool's agent doesn't run on an InfiniBand host.
            "Managed": "no" if server and d in ib else "yes",
        })  # fmt: skip

    def port(end: tuple[str, str]) -> str:
        dt = build.devices[end[0]]
        return end[1] if _is_server(dt) else _port(dt, end[1])

    links: list[dict[str, Value]] = [
        {"Protocol": _PROTOCOLS[c.fabric], "Circuit-ID": i, "Rail": _rail(c),
         "A-Node": c.a[0], "A-Port": port(c.a), "Z-Node": c.b[0], "Z-Port": port(c.b),
         "Cable-PN": parts.get(c.fabric, ""), "Source-Ref": i}
        for i, c in enumerate(cables, 1)]  # fmt: skip

    floor: list[dict[str, Value]] = []
    for rack in dict.fromkeys(build.racks.get(str(n["NodeName"]), "") for n in nodes):
        if not rack:
            continue
        inside = [build.devices[d] for d in used if build.racks.get(d) == rack]
        kinds = {dt.slug for dt in inside} & set(_rack_types())
        kind = (_rack_types()[min(kinds)]["rack_type"] if kinds
                else "ServerRack" if any(map(_is_server, inside)) else "NetworkRack")  # fmt: skip
        floor.append({"DataHall": data_hall, "ScalableUnit": _su(rack), "Rack": rack,
                      "RackType": kind, "Rack Group": len(floor) + 1})  # fmt: skip

    ends = {end[1]: (c.fabric, end) for c in cables for end in (c.a, c.b)
            if _is_server(build.devices[end[0]])}  # fmt: skip
    profiles: list[dict[str, Value]] = []
    for name in sorted(ends, key=lambda n: (ends[n][0], len(n), n)):
        nic = nics.get(name, Nic(""))
        fabric = ends[name][0]
        physical = re.sub(r"\D", "", name) if fabric == "compute" else ""
        profiles.append({"CustomNICName": name, "NICOSName": nic.os_name,
                         "PhysicalPort": physical, "RDMAName": nic.rdma_name})  # fmt: skip

    rows = {"nodes": nodes, "links": links, "floor": floor, "profiles": profiles}
    return Workbook(tuple(
        Sheet(s["name"], tuple(s["columns"]), tuple(s["mandatory"]), tuple(rows[slug]))
        for slug, s in _sheets().items()))  # fmt: skip


# -- the .xlsx file: a zip of XML parts (ECMA-376), written with the standard library ---------

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_WHEN = (1980, 1, 1, 0, 0, 0)  # the zip format's first date, so the bytes never change


def _column(n: int) -> str:
    """A column's letters: 0 is A, 26 is AA."""
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _cell(ref: str, value: Value, style: int = 0) -> str:
    s = f' s="{style}"' if style else ""
    if isinstance(value, int):
        return f'<c r="{ref}"{s}><v>{value}</v></c>'
    return f'<c r="{ref}"{s} t="inlineStr"><is><t>{escape(value)}</t></is></c>'


def _sheet_xml(sheet: Sheet) -> str:
    lines = [f'{_HEAD}<worksheet xmlns="{_MAIN}"><sheetViews><sheetView workbookViewId="0">'
             '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
             "</sheetView></sheetViews><sheetData>"]  # fmt: skip
    head = "".join(_cell(f"{_column(i)}1", c, 1) for i, c in enumerate(sheet.columns))
    lines.append(f'<row r="1">{head}</row>')
    for n, row in enumerate(sheet.rows, 2):
        cells = "".join(_cell(f"{_column(i)}{n}", v) for i, c in enumerate(sheet.columns)
                        if (v := row.get(c, "")) != "")  # fmt: skip
        lines.append(f'<row r="{n}">{cells}</row>')
    lines.append("</sheetData></worksheet>")
    return "".join(lines)


def _xlsx(sheets: tuple[Sheet, ...]) -> bytes:
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    numbers = range(1, len(sheets) + 1)
    parts = {
        "[Content_Types].xml": f'{_HEAD}<Types xmlns="{_PKG}/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/>'
        f'<Override PartName="/xl/styles.xml" ContentType="{kind}.styles+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                  f'ContentType="{kind}.worksheet+xml"/>' for i in numbers)
        + "</Types>",
        "_rels/.rels": f'{_HEAD}<Relationships xmlns="{_PKG}/relationships"><Relationship '
        f'Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'{_HEAD}<workbook xmlns="{_MAIN}" xmlns:r="{_REL}"><sheets>'
        + "".join(f'<sheet name={quoteattr(s.name)} sheetId="{i}" r:id="rId{i}"/>'
                  for i, s in enumerate(sheets, 1))
        + "</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": f'{_HEAD}<Relationships xmlns="{_PKG}/relationships">'
        + "".join(f'<Relationship Id="rId{i}" Type="{_REL}/worksheet" '
                  f'Target="worksheets/sheet{i}.xml"/>' for i in numbers)
        + f'<Relationship Id="rId{len(sheets) + 1}" Type="{_REL}/styles" '
        'Target="styles.xml"/></Relationships>',
        # Style 0 is plain; style 1, the heading row's, is bold.
        "xl/styles.xml": f'{_HEAD}<styleSheet xmlns="{_MAIN}"><fonts count="2"><font>'
        '<sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/>'
        '<name val="Calibri"/></font></fonts><fills count="2"><fill>'
        '<patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/>'
        '</fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/>'
        '</cellStyleXfs><cellXfs count="2"><xf fontId="0"/><xf fontId="1" applyFont="1"/>'
        '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/>'
        "</cellStyles></styleSheet>",
    }  # fmt: skip
    for i, s in enumerate(sheets, 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = _sheet_xml(s)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in parts.items():
            info = zipfile.ZipInfo(name, _WHEN)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, text)
    return out.getvalue()

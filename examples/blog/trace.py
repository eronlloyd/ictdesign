"""The path trace for the TRACE introduction post, drawn from the sample TRACE record.

    python examples/blog/trace.py [out_dir]

Writes ``trace-path.svg``: the channel from the leaf switch's first port to the storage
server, through both patch panels and the MPO trunk, from ``docs/blog/files/row-a.trace.json``;
``trace-rack-sheet.svg``: the rack sheet of both racks, front and rear, at 1:10; and
``row-a-rack-sheet.pdf``: the whole drawing set (cover, sheet index, rack sheet, path traces
and patching schedule) on ARCH D paper.
"""

import sys
from pathlib import Path

from ictdesign.cabling import trace
from ictdesign.cabling.racksheet import rack_set, rack_sheet
from ictdesign.draw import Drawing, svg_file
from ictdesign.draw.sheets import Project

RECORD = Path(__file__).resolve().parents[2] / "docs" / "blog" / "files" / "row-a.trace.json"


def drawings() -> dict[str, Drawing]:
    """The post's images, by file name."""
    doc = trace.load(RECORD)
    return {
        "trace-path.svg": doc.path_drawing("LEAF-1 front Eth1"),
        "trace-rack-sheet.svg": rack_sheet(doc, scale="1:10").drawing,
    }


def pdf() -> bytes:
    """The row's TRACE drawing set as one PDF (needs ``ictdesign[pdf]``)."""
    doc = trace.load(RECORD)
    return rack_set(doc, project=Project("Row A storage", number="EX-0412")).pdf()


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(out / name)
    (out / "row-a-rack-sheet.pdf").write_bytes(pdf())
    print(out / "row-a-rack-sheet.pdf")

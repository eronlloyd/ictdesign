# IngeTrazo documents (`.igz`): license review

**Reviewed:** 2026-12-26, by Claude (an AI coding agent) for Eron Lloyd. This records what was done
and found. It is not a legal opinion.

| | |
| --- | --- |
| Our code | `src/ictdesign/ifc/igz.py` and `src/ictdesign/ifc/igz_library.py`, Apache-2.0 |
| The other project | [IngeTrazo](https://github.com/ingelibre/ingetrazo) 0.6.6 and later, commit `fa8f349aab49e116ed7b456d88877bf0cb1831f7`, GPL-3.0-or-later |
| Result | No code of IngeTrazo's was found in ours. Three passages that were closer than they had to be were rewritten in this review. |

## How the format was learned

IngeTrazo publishes no specification of its files. The layout of a document, the names of its keys
and the way a dynamic component is described were learned by **reading IngeTrazo's source**, mostly
`formats/igz.py`, `core/dynamic/` and `core/user_library.py`. This was not clean room work: the same
agent read the source and wrote ours.

Files we wrote were then opened with IngeTrazo's own code, run as a separate program outside this
repository, to check that they load, lay out again and act on a click.

## What is shared, and why

- **Key names and fixed values**, such as `igz_format`, `protos`, `xform`, `skp_dc_import`,
  `_lenx_formula`, `TEXTBOX` and `ANIMATE("RotZ",0,-115)`. IngeTrazo doesn't open a file without
  them. The dynamic component names come from SketchUp's files, which IngeTrazo reads.
- **Facts about the format**: meters and z up, matrices by column, lengths of dynamic components in
  inches, one file for each component and a folder for each category.

Nothing of IngeTrazo is imported, bundled or distributed, and its components, textures and pictures
are not used. The parts, shapes and colors in the files we write come from our own catalog.

## How the code was compared

1. **By program.** `scripts/shared_code.py` compares our two modules with all 1,816 Python files of
   that commit, token by token, without comments and docstrings: runs of 12 tokens or more as
   written, and of 30 or more with every name and value made alike, which finds renamed copies.
2. **By reading.** Each run it listed was read beside its counterpart, and so were the functions
   that do the same job on the two sides, whatever the program said.

To repeat it: `python scripts/shared_code.py path/to/ingetrazo src/ictdesign/ifc/igz.py
src/ictdesign/ifc/igz_library.py`

## What was found

Rewritten or removed in this review:

| Passage | Why | Now |
| --- | --- | --- |
| The tables of a box's corners, faces and edges in `igz_library.py` | The same numbers in the same order as in IngeTrazo's `tests/test_parts.py` and `tools/eraser.py` | Worked out from the box's corners |
| The text of a list of choices | One line much like `encode_options` in `core/dynamic/author.py` | Python's `urllib.parse.urlencode` |
| The record of a dynamic component | The same fields in the same order as `new_dynamic_data` in `core/dynamic/author.py` | Only the four fields that are needed |

Kept. After those changes the longest run as written is 25 tokens, the zeros and ones of an
identity matrix. The others are:

- ordinary Python: the least and greatest corner of a set of points, `setdefault(…).append`, a face
  drawn around its four corners, making a folder, walking a tree;
- the format's own key names, in `"scene"`, `"edges"`, `"faces"` and the list of the six length
  attributes;
- with names made alike, tables of text and numbers that have nothing else in common.

One method is the same on both sides: an edge is drawn soft when the faces beside it nearly line up,
compared by their normals. That is a common method in 3D graphics, and the code differs.

`ifc/igz.py` was merged into `release/0.7` before this review. It was checked the same way, and
nothing in it had to change but its description of where the format was learned.

`ifc/igz.py` has since gained the ports, bays and handles on a device (#1061). It was compared
again: the longest run as written is still the identity matrix, and the only new long run with
names made alike is a table of colors, which has other names and other values.

## If it has to change

The two modules stand alone: no other module of the library needs them, so they can be moved to a
package of their own or taken out. A plugin that runs inside IngeTrazo is a different case. It is
planned in its own repository under GPL-3.0-or-later.

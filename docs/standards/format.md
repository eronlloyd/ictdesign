# The ictdesign format 1.0

**One file for an ICT design** · Draft · December 2026 ·
[Discuss on GitHub](https://github.com/eronlloyd/ictdesign/issues/991)

The ictdesign format is how a design is kept, sent and opened again: the room, the racks and
panels standing in it, the equipment in the racks, the cables between them, the rules the
designer set and the comments reviewers left. A design is one file, `TR-1.ict`. Inside it are
plain JSON records that any program can read, each checked by a published schema.

It follows the example of OpenDocument, the open standard behind `.odt` and `.ods` files: one
file that is a zip archive of plain parts, a standard that says what each part holds, and
rules for the programs that write it and the programs that read it, so that a design belongs to
the people who made it and not to the program they used. [Annex A](#annex-a-informative-what-comes-from-opendocument)
says what was taken from it and what was not.

!!! note "Status"

    This is a draft, and the library's own standard. It claims no conformance to OpenDocument,
    ANSI/TIA or any other standard. Every rule in sections 2 to 8 is one the library follows
    today; what is agreed and not built yet is in
    [Annex B](#annex-b-informative-planned). Names may change until the format is declared
    stable. Comments and corrections are welcome on
    [issue #991](https://github.com/eronlloyd/ictdesign/issues/991).

## 1. Scope

The format holds what people decided: what the design is made of, where each thing is, what
connects to what, the rules it has to keep, and why. It can also hold earlier versions of the
design ([section 6](#6-versions)).

It does **not** hold:

- **what can be worked out again**: positions in the room, clearances measured, tray fill,
  cable routes, check results, drawings. A program computes them from the decisions, so they
  can't disagree with them;
- **catalogs**: a rack or a device is named by its type's slug, and the type's size and ports
  are in the library's reference data;
- **how a program looked**: zoom, open panels, undo history, who was signed in;
- **meshes and building models**: those stay in IFC. The library makes an IFC model
  [from a design](../howto/ifc.md).

## 2. Conformance

The words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY, in capitals, are used as RFC 2119 and
RFC 8174 define them. Each rule has an identifier, such as **P-2**, so that a review, a test or
an issue can cite it.

Four things can conform:

- **A record** conforms when it meets section 4 and its model's schema.
- **A package** conforms when it meets section 3 and each of its records conforms.
- **A writer** conforms when everything it writes conforms, and the same design always gives
  the same bytes.
- **A reader** conforms when it opens every conforming package of the schemas it knows, and
  follows the rules for readers in sections 3, 4, 6 and 8. It MAY use only some of the records,
  as long as it keeps the others.

### Terms

**Record**
:   One JSON object with a header that says what it is.

**Model**
:   The kind of a record, such as a room plan. Each has a name (`room-plan`) and a schema.

**Schema**
:   The number of a model's layout, counted per model, and the JSON Schema that describes it.

**Package**
:   The records of one design together, with any other files that belong to it.

## 3. The package

**P-1. Two forms.** A package is a zip file whose name ends in `.ict`, or a folder with the
same files. The two forms hold the same things, and a program MUST be able to turn one into the
other and back with nothing lost. The file is for keeping and sending; the folder is for git and
for editing by hand.

```text
TR-1.ict
├── mimetype                what kind of file this is
├── ictdesign.toml          the manifest: the package's schema and the design's name
├── design.ict.json         what is in the racks, and the cables
├── markups.ict.json        reviewers' markups
├── room-plan.ict.json      the room and what stands in it
└── photos/north-wall.jpg   any other file that belongs with the design
```

**P-2. Known from its content.** The first entry of the zip file SHOULD be named `mimetype`,
uncompressed, and hold exactly `application/vnd.ictdesign.package+zip`, so that a program can
tell the file by its first bytes. A writer MUST write it so. A reader MUST go by the content
and not by the file's name, and MUST refuse a package whose `mimetype` says something else. The
media type is not registered yet. The folder form has no `mimetype`.

**P-3. The manifest.** A package MUST have a file `ictdesign.toml`, in TOML 1.0, with these
keys and no others:

| Key | Value | |
| --- | --- | --- |
| `format` | `"ictdesign.package"` | required |
| `schema` | the package's schema, `1` | required |
| `name` | the design's name, one line | optional |

It doesn't list the package's files, because the archive already does and a second list could
disagree with it.

**P-4. Records.** A file whose name ends in `.ict.json` MUST be a record. A reader MUST tell
what a record is from its `format`, never from its name. A writer SHOULD name a record after its
model, as `room-plan.ict.json`, when the package has one of that model.

**P-5. Other files.** A package MAY hold any other file: a photo, a cut sheet, a survey. A
reader MUST keep the files it doesn't use.

**P-6. Nothing newer is lost.** A reader that finds a record of a model it doesn't know MUST keep
that record unchanged when it saves the package, and SHOULD tell the person it is there.

**P-7. Names.** Paths inside a package are relative, with `/` between folders. A path MUST NOT
be absolute, have an empty, `.` or `..` part, or use a control character or any of
`\ : * ? " < > |`. A part MUST NOT start or end with a space or end with a dot. Two paths MUST
NOT differ only in upper and lower case, and a path MUST NOT be both a file and a folder.

**P-8. Same design, same file.** A writer MUST write the manifest after `mimetype` and then the
other files in order of their paths, uncompressed, each dated 1980-01-01 00:00:00. A reader MUST
also read entries compressed with Deflate, in any order, so that a package put together by an
ordinary zip program opens.

**P-9. No encryption.** A package MUST NOT be encrypted. Encrypt the file itself when it needs
protection.

## 4. Records

**R-1. JSON.** A record MUST be one JSON object (RFC 8259) in UTF-8 without a byte order mark,
and MUST NOT hold `NaN` or an infinity. A writer MUST indent it by two spaces and end it with one
newline, so that it reads well in a diff.

**R-2. The header.** A record MUST have `format`, which is `ictdesign.` and the model's name, and
`schema`, a whole number from 1. A writer MUST write them first, in that order:

```json
{
  "format": "ictdesign.room-plan",
  "schema": 1,
  "name": "TR-1"
}
```

The library's other files carry the same header, so a program can tell what any of them is
before it reads further: a style file (`ictdesign.style`, in its `[style]` table), a capacity
plan (`ictdesign.capacity`), layout rules (`ictdesign.layout-rules`), provisions
(`ictdesign.provisions`), a stored drawing (`ictdesign.drawing`), the design embedded in a PDF or
SVG (`ictdesign.embedded`) and the map of where each part landed on a PDF's pages
(`ictdesign.part-map`). A reader MUST still read the headers these files had before 0.7: a style
file with no `format`, a capacity plan whose `schema` is `"ictdesign.capacity/1"`, and a part map
with `"format": "ictdesign-part-map"` and a `version`.

A [TRACE record](trace-format.md) is the one exception. TRACE is a standard of its own, with its
own version, so its record starts with `"trace"` and that version (`"trace": "0.1"`) and has no
`format` or `schema`. A program MUST tell a TRACE record by its `trace` key, and MUST NOT add
`format` or `schema` to one.

**R-3. Units in names.** A quantity MUST carry its unit at the end of its field's name, as
`width_mm` or `power_budget_w`, and the unit MUST be metric. A field with NetBox's name keeps
NetBox's meaning instead: `position` and `u_height` count rack units, a rack type's `width` is in
inches, `maximum_draw` is in watts, and `length` goes with a `length_unit`. In an `osp-records` record,
`point` and `points` are in millimeters.

**R-4. Defaults left out.** A writer MUST leave out a field that has its default value. A reader
MUST take a missing field as its default, and refuse a record that is missing a field with none.

**R-5. Unknown fields refused.** A reader MUST refuse a record with a field it doesn't know, and
name the field. Dropping it without a word would lose someone's work.

**R-6. Schemas.** Renaming or removing a field, or changing what one means, MUST raise the
model's schema by one. A new optional field doesn't. A reader MUST read every earlier schema of a
model it knows, and MUST refuse a later one, saying the latest it reads.

**R-7. Order.** A list keeps its order. Where the order means something, the model says so.

**R-8. Names tie things together.** One thing refers to another by its name, or by the slug of
its type. A record MUST NOT refer to something by its place in a list.

**R-9. No hidden inputs.** A writer MUST NOT add the time, the machine, the person's account or a
random value that nobody gave it.

[Model records](records.md) shows how the library reads and writes records, and links the JSON
Schema of each model.

## 5. What a design holds

| Part of the design | Record | What it holds |
| --- | --- | --- |
| The room | [`room-plan`](#51-the-room-room-plan) | size, doors, the racks, panels and boxes on the floor, where each stands and from what, clearances, rules to keep, guides, locks, fire-rated walls, reasons |
| The racks | [`design`](#52-the-racks-and-cables-design) | spaces, racks, the devices in them, power budgets, patching, the editions of standards it is held to |
| The review | [`markups`](#53-the-review-markups) | clouds, callouts, dimensions and comments, what each is about, replies |
| A whole floor | [`layout`](#54-a-whole-floor-layout) | a data hall, an office or any floor: its grids and keepouts, spaces, placed racks and what is in them, pathways, outlets, devices, drops and sleeves, fire-rated barriers, bonding, the entrance, enclosures, risers, containment and coordination zones |
| Repeatable infrastructure | [`module`](#54-a-whole-floor-layout) | a row, pod or prefab block, defined once and stamped many times |
| Fiber splicing | `splice-plan` | cables, splitters and trays at a closure, and which fiber is spliced to which |
| Outside plant | `osp-records` | closures, their splice plans and the cables between them |
| A campus | `campus` | the buildings, yards, streets, vaults, duct routes and cables on a site, its zero vaults, and the pairs of cables that form rings |
| Passive optical network | `odn` | feeder, splitters or taps, drops |
| Cable trays | `tray-study` | a hall's trays, cables and routes, to work out how full each tray gets |
| Network | `topology` | switches, links between them, VLANs |
| Planning | `graph` | any network of sources, paths and loads, such as power |
| Types of your own | `rack-type`, `device-type`, `port-template`, `module-type`, `assembly-type`, `cable-product`, `part-product` | a rack, device or cable that the library's catalog doesn't have, or a cable assembly, part or assembly in the lengths or packs it is sold in |
| The parts it uses | `project-parts` | the project's copy of each catalog part, the catalog's row as it was when it was taken, and the source of each value the project changed |
| An explanation | [`sequence`](#55-an-explanation-sequence) | the steps that explain a drawing of the design: a caption for each, the clauses behind it, and what the parts do |
| Things to settle | [`tracker`](#56-things-to-settle-tracker) | one list of failed checks, questions, decisions and punch items: what each is about, who has it, when it is due, and what happened to it |
| Its history | [`version`](#6-versions) | a name, a date, a purpose, and what every file held then |
| One of a thing | `rack`, `cable`, `assembly` | a rack with its types written out, one installed cable, one cable assembly |

A design needs none of these in particular. A telecommunications room usually has the first
three. The rest of this section gives the fields of those three; the others are described by
their schemas, linked from [model records](records.md#json-schemas).

**D-1. One rack, two records.** A rack in both the room plan and the design is one rack: it MUST
have the same name and the same rack type in both. The room plan says where it stands, the design
what is in it. A program that finds them different MUST say so and MUST NOT choose one silently.

### 5.1 The room: `room-plan`

A room, seen from above with north up. Things in it are placed by **statements**, as
a designer says them ("6 in from the right side of R1"), and coordinates are worked out from
those. So the record says why a thing is where it is, and moving R1 moves what stands beside it.

| Field | Holds | |
| --- | --- | --- |
| `name` | the room's name | required |
| `width_mm`, `depth_mm` | its size inside, east to west and north to south; with an `outline`, the size of the rectangle around it | required |
| `outline` | its corners in order, each east and south of that rectangle's northwest corner, in millimeters, for a room that isn't a rectangle | |
| `tiles` | its floor **tiles** | |
| `doors` | the doors, each a **door** | |
| `items` | what stands on the floor or runs over it, each an **item** | |
| `rules` | distances to keep, each a **rule** | |
| `dropped` | rules the designer dropped, kept with the reason; they are not checked | |
| `guides` | lines to place things from, like chalk lines, each a **guide** | |
| `locks` | what may not be moved, each a **lock** | |
| `fire_ratings` | the walls that are fire rated, each a **fire rating** | |
| `revision` | counts the edits, from 1 | |

A **door**:

| Field | Holds | |
| --- | --- | --- |
| `name` | its name | required |
| `wall` | the wall it is in: `north`, `south`, `east` or `west`, or the number of a wall in a room with an outline | required |
| `width_mm` | the width of the opening | required |
| `offset_mm`, `from_wall` | how far it is from a wall beside it, and which; along a numbered wall, from the end that the compass direction names | required |
| `swing` | `in` or `out` | |
| `hinge` | the side its hinges are on | |

An **item**:

| Field | Holds | |
| --- | --- | --- |
| `name` | its name | required |
| `kind` | `rack`, `panel` (electrical), `tray` (a straight run overhead) or `box` (anything else) | |
| `rack_type` | for a rack, the slug of its type, which gives its size | |
| `width_mm`, `depth_mm` | for a panel or a box, its size across the front and front to back; for a tray, `width_mm` alone | |
| `carrier` | for a tray, what it is, such as `ladder` | |
| `elevation_mm` | for a tray, the height of its bottom above the floor | |
| `facing` | the way its front faces, or the way a tray runs: `north`, `south`, `east` or `west` | |
| `system` | the system it belongs to: `telecom`, `power`, `security` or `av`; left out where that is the usual one for its kind | |
| `clearance` | the space to keep clear: the slug of a published clearance, or a distance for each side | |
| `at` | two **statements**, one side to side and one front to back; for a tray three, its two ends and one across it | |
| `reason` | why it has that clearance | |

A **statement**, which says where an edge is:

| Field | Holds | |
| --- | --- | --- |
| `edge` | `front`, `rear`, `left` or `right` of the item as seen from its front, or its `center` or `middle` line; for a guide, empty or a compass direction | required |
| `to` | what it is measured from: a wall (`north wall`, or `wall 3` in a room with an outline), the `room`, a column, row or one of its tiles (`tile AC`, `tile 05`, `tile AC05`), an item or a guide | required |
| `to_edge` | the edge of that item | |
| `distance_mm` | the distance; without one, the two are in line | |
| `reason` | why | |

A **rule** has the `item` and a `statement` with the least distance to keep. A **guide** has a
`name` and a statement, `at`. A **lock** has the `name` of an item or guide and a `reason`.
A **fire rating** has the `wall` it is about, `rating_h` in hours and a `reason`.

The **tiles** have a size, `width_mm` and `depth_mm`, and one of them, `first`, has its northwest corner
`x_mm` from the west wall and `y_mm` from the north. Columns are lettered to the east from `AA`, and
rows numbered to the south from `01`.

The walls of an `outline` are numbered from 1: wall 1 runs from the first corner to the second.

**D-2. A plan always works out.** Names of items, doors and guides MUST be unique in the room, and
use only letters, digits, dots, dashes and underscores, 40 at most. An item or guide MUST NOT be
placed from something that depends on it. A reason MUST be one line. It MAY end in `, approved by` and
who approved it; a reader that doesn't know this reads it as part of the reason. A reader MUST refuse a
room plan that breaks this rule.

A room plan can break a clearance or a rule and still be read. That is a problem to show the
designer, not a damaged file.

### 5.2 The racks and cables: `design`

| Field | Holds | |
| --- | --- | --- |
| `name` | the design's name | |
| `revision` | counts the edits, from 1 | |
| `spaces` | rooms or areas that hold racks, each a **space** | |
| `racks` | the racks, each a **rack reference** | |
| `cables` | each cable as one line, `PP-A 1-12 > SW-A 1-12` | |
| `basis` | the editions of codes and standards the design is held to, each a **pin** | |

A **space** has a `name` (required) and a `kind`, such as `telecommunications-room`.

A **rack reference**:

| Field | Holds | |
| --- | --- | --- |
| `name` | the rack's name | required |
| `rack_type` | the slug of its type | required |
| `space` | the name of the space it stands in | |
| `power_budget_w` | the power it may draw | |
| `devices` | what is in it, each a **device reference** | |

A **device reference**:

| Field | Holds | |
| --- | --- | --- |
| `device_type` | the slug of its type | required |
| `position` | the rack unit its bottom is in, or null for one that isn't on the rails | required |
| `face` | the side it is mounted on: `front` or `rear` | |
| `name` | its name | |

A cable's line is written in the grammar of
[`cabling.patching`](../reference/cabling/patching.md), which gives its ends, its media and its
color.

A **pin** ([Pin a design to an edition of a standard](../howto/editions.md)):

| Field | Holds | |
| --- | --- | --- |
| `reference` | the document's slug, such as `nfpa-70` | required |
| `edition` | the edition the design is held to | required |
| `release` | the release of its provisions the design was checked with, from 0 | |
| `fingerprint` | the SHA-256 of those provisions, `sha256:…` | |
| `reason` | why that edition | |

### 5.3 The review: `markups`

Comments left on the design itself. A markup says which part it is about by name, so a program
reads "a cloud on R2", and it moves with that part. A markup is never part of the design: closing
or deleting one changes nothing in it.

| Field | Holds | |
| --- | --- | --- |
| `markups` | the markups, each a **markup** | |
| `last` | the highest number given so far, so that a deleted one's number is not used again | |

A **markup**:

| Field | Holds | |
| --- | --- | --- |
| `number` | its number in the design, from 1 | required |
| `kind` | one point: `dot`, `text` or `stamp`; two corners: `cloud`, `rectangle`, `ellipse` or `highlight`; two ends: `line`, `arrow`, `dimension` or `callout`; three points: `angle` (a side, its corner, the other side) or `cloud-callout` (two corners, then its words); two or more: `polyline` or `pen`; three or more: `polygon`; one or more: `count` | required |
| `points_mm` | where it is in the drawing, x to the right and y down | required |
| `comment` | what it says | |
| `by` | who made it, in the words they gave | |
| `revision` | the design's revision when it was made | |
| `date` | when it was made, as ISO 8601 | |
| `rack`, `face` | the rack elevation it is on; without a rack, the drawing of the whole design | |
| `floor`, `building`, `building_id` | the floor plan it is on, the name of that building's file, and the id its model has | |
| `parts` | what it is about: each part's `kind` and what the drawing said about it | |
| `tail` | the same for what an arrow or a dimension starts on | |
| `anchors` | the part each end, or each point of a count, moves with, and where that part was | |
| `replies` | the answers, each with `by`, `text`, a `date`, and the `status` it set, if any | |
| `status` | `open`; `waiting` for its author; `done`, as whoever did the work says; `closed`, as its author agrees; or `declined` | |
| `open` | false once it is closed or declined | |
| `to` | who it is for: `agent`, `self` (a reminder) or `others` (a marked-up copy) | |
| `color`, `fill` | of its lines and its inside, as `#1257a8`; without them, the program's own | |
| `opacity` | of the fill, from 0 to 1 | |
| `weight` | how many times as heavy as usual its lines are | |
| `symbol` | what a count is of: `outlet`, `access-point`, `camera`, `card-reader`, `speaker`, `display` or `floor-box` | |
| `label` | the label of the first point of a count, ending in a number; the rest are numbered on from it | |
| `photos` | the paths of its photos in the package | |
| `ref` | its id in the file of another program that it came from; a reply has one too | |
| `checked` | true once somebody has looked at it again themselves | |
| `step`, `at_s` | for a note on an animation, the step of its [sequence](#55-an-explanation-sequence) and the moment, in seconds from the start | |
| `view_mm` | for the same, what its author was looking at: the left, top, width and height of that part of the drawing | |

An **anchor** has the `part` (its kind, then what names it) and `x_mm` and `y_mm`, the top left
corner of that part's box in the drawing. A program that finds the part somewhere else MUST move
the markup by the difference before it shows it.

Markups that came back on a PDF are not this record. The library
[reads those from the PDF](../howto/markups.md).

### 5.4 A whole floor: `layout`

A floor of any kind, from a telecommunications room to a data hall or an office, with everything
the library places on it: the fields of
[`spaces.floor.Layout`](../reference/spaces/floor.md), each as its
[schema](https://ictdesign.dev/schemas/layout-1.schema.json) describes it. A `module` record (a
row, pod or block of [`ictdesign.modules`](../reference/modules/stamps.md)) is written by the
same rules. Three things are written differently from the objects in memory, so that the
record says each thing once:

**L-1. Spaces by name.** A space MUST be written once, in `spaces`, and everything that stands
in it, nests in it or is fed from it MUST give its `name` (`"space": "TR-2"`). The names of a
layout's spaces MUST be unique. A space may name one listed after it.

**L-2. Types by slug.** A rack type, device type or module type, and a module used in another,
MUST be written as its slug. One that the library's catalog has, unchanged, is the slug alone.
Any other MUST be written once in `types`, under `rack-type`, `device-type`, `module-type` or
`module` and its slug (its model when it has none), and a reader MUST look there before the
catalog. Two different types MUST NOT share a slug. A published clearance MAY be written as its
slug; any other is written out where it is used.

**L-3. What an entry is.** Where a list or field can hold more than one kind of thing, such as
`pathway_items` (a drop, sleeve, surface raceway or pull box) or `devices` (which can hold Wi-Fi
access points), each entry MUST say what it is in `is`, such as `"is": "sleeve"`. A reader MUST
refuse an entry that doesn't, or that names a kind that can't stand there.

A splice plan in an enclosure is a whole record, with its own header (R-2). A pathway system's
style is written as a [style file](../reference/draw/styles.md) writes it. A number is written as it was
given, so `2700` and `2700.0` both read back as they were.

```json
{
  "format": "ictdesign.layout",
  "schema": 1,
  "floor": {"name": "Level 2", "outline": [[0, 0], [36000, 0], [36000, 20000], [0, 20000]]},
  "spaces": [
    {"kind": "telecommunications-room", "name": "TR-2", "outline": [[30000, 14000], [36000, 14000], [36000, 20000], [30000, 20000]]},
    {"kind": "work-area", "name": "Open office", "outline": [[0, 0], [24000, 0], [24000, 14000], [0, 14000]], "served_by": "TR-2"}
  ],
  "racks": [
    {"rack": {"rack_type": "generic-cabinet-42u-600x1070", "name": "A01"}, "x_mm": 33000, "y_mm": 15500, "space": "TR-2", "clearance": "tia-569-equipment-room"}
  ],
  "devices": [
    {"is": "access-point", "tag": "AP-1", "x_mm": 6000, "y_mm": 7600, "type": "wifi6e-tri-band"}
  ]
}
```

### 5.5 An explanation: `sequence`

The steps that explain a drawing of the design, for an animation, a set of stills or a printed
list. It names the drawing's parts, and is never part of the design: deleting it changes nothing
in any other file. A program MUST NOT drop a step because it names a part that the drawing doesn't
have, and SHOULD tell the person which step it is.

| Field | Holds | |
| --- | --- | --- |
| `name` | what it explains | |
| `steps` | the steps in order, each a **step** | |
| `hold_s` | how long the finished drawing stays before it starts again | |
| `views` | places for the camera to go back to, each a **view** | |

A **step**:

| Field | Holds | |
| --- | --- | --- |
| `name` | its name, which no other step has | required |
| `caption` | what happens, in words | |
| `actions` | what the parts do, each an **action** | |
| `cites` | what the step rests on, each with the document's `reference` and the `clause` | |
| `pause_s` | the time to read after its last action | |
| `values` | what the step's words take from the drawing's parts, each a **value** | |
| `look` | the name of the style sheet that the drawing takes from this step on; `own` for the drawing's own look | |

A **value**. `{name}` in the step's `caption`, or in the `text` of its actions, stands for it. A
program that can't work it out SHOULD tell the person which step it is:

| Field | Holds | |
| --- | --- | --- |
| `name` | its name, a word of letters, digits and `_` | required |
| `parts`, `kind`, `style`, `layer` | the parts it asks, as for an action | at least one |
| `text` | an expression over the data of each part, as in a [style file](../howto/style-files.md) | required, but for a `count` |
| `of` | `one`, what every part has; the `sum`, `min` or `max`; or the `count` of the parts | |
| `digits` | how many digits a number has after its point | |

An **action**. Each kind takes only some of these fields, and a reader MUST refuse one that has
another:

| Field | Holds | |
| --- | --- | --- |
| `do` | `show`, `hide`, `draw_in`, `slide_in`, `travel`, `flow`, `set_state`, `point_at`, `ring`, `label`, `spotlight`, `pulse`, `tour` or `zoom` | required |
| `parts` | the ids of the parts, where `*` stands for any characters | |
| `kind`, `style`, `layer` | pick parts by what the drawing says about them | |
| `start` | `after` everything before it in the step, or `with` the action before it | |
| `delay_s` | the wait before it starts | |
| `for_s`, `each_s` | how long it takes, and the time from the start of one part to the next | |
| `ease` | `linear`, `ease-in`, `ease-out` or `ease-in-out` | |
| `stay`, `stay_s` | how long a callout stays: `step`, until its step ends, or a time | |
| `text`, `side`, `color` | a callout's words, the side of the part it stands on, and its color | |
| `state` | the state a part changes to, with `text` as the state in words | |
| `path` | the way a part goes, as points with `x_mm`, `y_mm` and the `note` shown there; for a `zoom`, two opposite corners of the area to show | |
| `into_place` | whether the path ends where the part is drawn | |
| `stop_s` | how long a tour stops at a note | |
| `dx_mm`, `dy_mm` | how far from its place a part slides in | |
| `times` | how often a part pulses | |
| `reverse` | the other way along a line | |

A **view** is an area of the drawing with a `name`, which no other view has, its left top corner at
`x_mm` and `y_mm`, its `width_mm` and its `height_mm`, all required. A program that shows the camera
a view writes its two corners in the `path` of a `zoom`, so the animation plays without it.

An action needs `parts`, a `kind`, a `style` or a `layer`. Only a `zoom` can do without: it moves the
view to its parts or to the area of its `path`, and with neither back to the whole drawing. The view
stays there until the next `zoom`. A callout's `name` is an id that a later
action can give in `parts`.

### 5.6 Things to settle: `tracker`

One list of what is still to be settled in the design: what the checks found, questions, decisions
and punch items. An item says what it is about, and is never part of the design: closing one changes
nothing in any other file.

| Field | Holds | |
| --- | --- | --- |
| `items` | the items, each an **item** | |

An **item**:

| Field | Holds | |
| --- | --- | --- |
| `number` | its number in the design, from 1, which no other item has | required |
| `log` | what happened to it, the oldest first, each an **event** | required |
| `kind` | `task`, `finding` (a check raised it), `question`, `decision` or `punch` | |
| `origin` | the finding that raised it: the `rule`, what it failed `about`, the `part` of the package it was run on, and the problem's `kind` | |

An **event**, which gives only what changed:

| Field | Holds | |
| --- | --- | --- |
| `on` | when, as ISO 8601 | required |
| `by` | who, in the words they gave | required |
| `title` | the item in one line | |
| `status` | `open`; `waiting` for an answer; `done`, as whoever did the work or a check says; `closed`, as a person agrees; or `declined` | |
| `owner`, `due` | who deals with it, and the day it is due; empty to take it away | |
| `links` | everything it is about from now on, each a **link** | |
| `note` | why, or what was done | |
| `evidence` | files that show it, each a link of the kind `file` | |

A **link** has the `kind` of what it points at (`part`, `spec`, `sheet`, `rule`, `markup` or `file`),
its id there, `to`, and a `mark`. The mark of a file is the SHA-256 of its bytes. Any other mark is the
program's own: the same thing unchanged has the same mark, and an empty one says that there was no
such thing.

**D-3. A history is only added to.** An item's title, status, owner, due date and links are the last
ones its `log` gives. The first event MUST give a title and a status. A program MUST NOT change or
take out an event or an item, and MUST NOT use a number again. A program that runs checks MAY mark an
item `done`, and SHOULD leave closing it to a person.

## 6. Versions

A package holds the design as it is now, and MAY hold earlier **versions** of it, so that people
can name a state, compare it with another and go back to it without git or a second copy of the
file. A version is a **checkpoint**, which is a save someone may want to come back to, or an
**issue**, which is what was sent to someone and why.

```text
TR-1.ict
├── room-plan.ict.json                the design as it is now
└── versions/
    ├── 0001.ict.json                 one record for each version
    ├── 0002.ict.json
    └── objects/
        ├── 1f0c…a9.json              a record, as a version had it
        └── 77be…02                   any other file, as a version had it
```

A version is a `version` record:

| Field | Holds | |
| --- | --- | --- |
| `name` | its name, such as `C01`, one line of 80 characters at most | required |
| `purpose` | for an issue, one of `For review`, `For approval`, `For bid`, `For construction`, `For record` and `As requested`; a checkpoint has none | |
| `date` | when, as an ISO 8601 date, with a time or without | |
| `by` | who saved it, in the words they gave | |
| `note` | what it is, or what changed | |
| `parent` | the id of the version before it; the first has none | |
| `files` | the hash of each file of the design, by its path | |

**V-1. What a version covers.** `files` MUST name every file of the package but `mimetype`, the
manifest and those in `versions/`, and MUST NOT name one of those. `versions/` MUST NOT be used
for anything else.

**V-2. Hashes.** A hash is `sha256:` and 64 lower-case hexadecimal digits: the SHA-256 of a file's
bytes or, for a file whose name ends in `.ict.json`, of its canonical JSON (RFC 8785) in UTF-8, so
that a record laid out another way still has the same hash.

**V-3. Copies.** What a version's file held is kept in `versions/objects/`, named with the 64
digits of its hash, and `.json` after them for a record. A copy is kept once, however many versions
have it.

**V-4. The id.** The id of a version is the hash of its record. Each version MUST name the id of the
one before it as its `parent`, so that a change to any of them shows. An id is not a signature: it
shows that something changed, not who made it.

**V-5. Order.** The versions of a package are in the order of their files' names. A writer MUST
number them with four digits from `0001`. Two versions MUST NOT have the same name, whatever the
case of its letters.

**V-6. A version never changes.** A program MUST NOT change or delete a version. A mistake in an
issue is put right by another issue. Saving a version MUST NOT change the files of the design.

**V-7. Opening one.** A program MUST check the hash of every file of a version it opens, and MUST
refuse the version when a copy is missing or its hash is another.

**V-8. Going back.** A program that puts an earlier version back MUST save what isn't in a version
yet first, and then MUST save the restored state as a new version.

**V-9. Dates and people.** A date and a name are what the person saving the version gives. A
program that fills them in for that person MUST let them change both.

**V-10. A drawing of a version.** A drawing that carries records of a version, and the `version`
record with them, shows that version. A writer MUST NOT put a version beside a record that it does
not hold. The id of such a drawing is the id of the version, whichever of its records it carries.

[Keep versions of a design in its file](../howto/design-versions.md) shows how the library and
`ictutils` do this, and [Put a design in its drawing file](../howto/smart-drawings.md) how a
drawing carries one.

## 7. An example

A room, its racks and one comment, made into a package and read back:

```python
from ictdesign import package
from ictdesign.design import Design, add_rack, connect, place
from ictdesign.markups.design import Anchor, DesignMarkup, DesignMarkups
from ictdesign.spaces.placing import from_text

# A room, written as plain text
room = from_text("""
room TR-1, 12 ft x 10 ft
door D1, south wall, 36 in, 12 in from west wall
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  rear 24 in from north wall
  left 30 in from west wall, because the ladder comes down here
""")

# A rack with two panels, and a cord for each of 12 ports
racks = add_rack(Design("TR-1"), "R1", "generic-2-post-45u")
racks = place(racks, "R1", "patch-panel-24-1u", 45, name="PP-A")
racks = place(racks, "R1", "patch-panel-24-1u", 43, name="PP-B")
racks = connect(racks, "PP-A 1-12 > PP-B 1-12")

# A comment pinned to the rack, so it moves with it
comment = DesignMarkup(
    1,
    "dot",
    ((1000, 800),),
    comment="Room for a second rack here?",
    by="Sam",
    parts=({"kind": "item", "name": "R1"},),
    anchors=(Anchor(("item", "R1"), 762, 609.6),),
)

# Put all three in one file, then read it back
design = package.package("TR-1", room, racks, DesignMarkups((comment,)))
package.save(design, "TR-1.ict")

opened = package.load("TR-1.ict")
assert opened == design
assert opened.only("room-plan").item("R1").at[1].reason == "the ladder comes down here"
```

Every part of it reads without the library. This is one of the statements that place the rack,
from `room-plan.ict.json`:

```python
import json
import zipfile

# The file is a zip archive of JSON: look inside
with zipfile.ZipFile("TR-1.ict") as z:
    plan = json.loads(z.read("room-plan.ict.json"))
assert plan["items"][0]["at"][1] == {
    "edge": "left",
    "to": "west wall",
    "distance_mm": 762.0,
    "reason": "the ladder comes down here",
}
```

`ictutils unpack TR-1.ict` turns the file into a folder, and `ictutils pack TR-1` turns the folder
back into the file. [`package`](../reference/package.md) is the module behind both.

## 8. Security

A package comes from someone else, so a reader treats it as untrusted.

**S-1.** A reader MUST refuse a package with a path that breaks P-7, before it writes anything.

**S-2.** A reader MUST limit how much a package may unpack to, how many files it may hold and how
deep a record may nest, and refuse one over the limit. The library's limits are 64 MiB, 10,000
files and 64 levels.

**S-3.** A reader MUST build only the models it knows, and MUST NOT run anything from a package.

**S-4.** In the folder form, a reader MUST refuse a symbolic link.

**S-5.** Text in a record can say anything. A program that shows it on a page MUST show it as text.

**S-6.** A writer MUST NOT put a password, a token or a signed address in a record.

## Annex A (informative): what comes from OpenDocument

OpenDocument is published by OASIS, as an
[introduction](https://docs.oasis-open.org/office/OpenDocument/v1.3/OpenDocument-v1.3-part1-introduction.html),
a part on [packages](https://docs.oasis-open.org/office/OpenDocument/v1.3/os/part2-packages/OpenDocument-v1.3-os-part2-packages.html),
a part on the content of documents and one on spreadsheet formulas. This standard keeps its
division between the package and what is in it.

| OpenDocument | Here | |
| --- | --- | --- |
| A zip archive of plain parts | the same | A design opens without the program that made it |
| `mimetype` first and uncompressed | the same (P-2) | A program can tell the file by its first bytes |
| `META-INF/manifest.xml` lists every file | `ictdesign.toml` has the schema and the name | The archive already lists its files |
| Content, styles, metadata and settings in parts of their own | the room, the racks and the review in records of their own | A program can use one and keep the others |
| XML and RELAX NG | JSON and JSON Schema | What the library, its API and agents already read |
| Producers and consumers conform, not only files | writers and readers (section 2) | |
| Settings such as the zoom are in the file | left out | They are the program's, and would change the file when the design hasn't |
| Versions are left to the programs, which each keep whole copies | versions in the standard, each file kept once (section 6) | Any program can open them |
| Encryption and signatures in the package | left out | |
| No rule for the same bytes | the same design gives the same file (P-8) | Files can be compared by their bytes |

## Annex B (informative): planned

These are agreed or proposed, and not part of the format yet. A program must not rely on them.
[Issue #991](https://github.com/eronlloyd/ictdesign/issues/991) tracks them.

| What | When |
| --- | --- |
| Fields starting with `x-` for other programs' own data, kept by every reader | 0.7 |
| Which program and version wrote a record | 0.7 |
| Keys that name an element for good, the same as its IFC GlobalId is made from | 0.7 |
| A folder of test files that a program in any language can prove itself against | 0.7 |
| Layers owned by different people, composed in the order the manifest lists | 0.8 |

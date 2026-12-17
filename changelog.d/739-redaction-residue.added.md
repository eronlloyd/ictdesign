`check_integrity` finds more of what a viewer's redactions and snapshots leave: an applied
redaction's box in a form of its own with nothing under it (`redaction-applied`), text removed
from the page that is still in the document's metadata, XMP, bookmarks, attachments or markups
(`redaction-residue`, with the clean copy), and copies pasted inside markups not yet flattened,
such as Snapshot stamps. `tamper` adds redactions of the title block that leave the project
name in the document's Title, and Snapshot stamp pastes.

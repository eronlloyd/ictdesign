"""PON distribution networks (``Odn``) from lines of text, and back.

A plan is written from the OLT out, one line per splitter or ONT, each after the one it hangs
from::

    odn "Elm Street", olt OLT-1 at "CO 1"
    fdh-1, 1:32, from OLT-1, 3 km, fdh at "FDH 1"
    tap-1, 10/90, from fdh-1, 400 m, excess 0.5 dB, closure
    t1, 1:4, from tap-1 port 0, 0 m, terminal
    ont-1, ont, from t1, 60 m

A line is its name, what it is, ``from`` the node it hangs on, and the fiber to it, then any
options. What it is: a balanced split (``1:32``, ``2:16``), an unbalanced splitter or tap by
its percentages (``10/90``, ``5/15/80``) or ``ont``. ``port N`` after the parent names its
output, which an unbalanced parent needs. Lengths take ``m``, ``km`` or ``ft``. The options are
``extended`` (G.671 extended reach), ``excess 0.5 dB`` (an unbalanced splitter's data sheet
excess loss), ``losses 10.4/0.9 dB`` (its loss per output instead), and the kind of site
(``fdh``, ``cabinet``, ``closure``, ``terminal``, ``telecom-room``, ``premises``) with ``at
"SITE"`` for the site's name. The header line, ``odn [NAME], olt NAME [at "SITE"]``, is
optional; blank lines, lines starting with ``#`` and ``|`` between lines work as in the other
text forms (``cabling.splicing``).

>>> odn = parse('''
... fdh-1, 1:8, from olt, 2 km
... ont-1, ont, from fdh-1, 300 m
... ''')
>>> odn.spare_legs()
{'fdh-1': 7}
>>> print(describe(odn))
fdh-1, 1:8, from olt, 2000 m
ont-1, ont, from fdh-1, 300 m

Problems point at the words they are about:

>>> print(diagnose('''
... fdh-1, 1:8, from olt, 2 km
... ont-1, ont, from fhd-1, 300 m
... ''')[0])
Line 2: “fhd-1” is not the OLT or a splitter above this line. Did you mean fdh-1?
  ont-1, ont, from fhd-1, 300 m
              ^^^^^^^^^^
"""

import re

from ...lines import LineError, fields, strip, suggest, unquote
from .classes import PonError
from .odn import SITE_KINDS, Odn

_BALANCED = re.compile(r"^(\d+)\s*:\s*(\d+)$")
_RATIOS = re.compile(r"^\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)+$")
_FROM = re.compile(r"^from\s+(\"[^\"]*\"|\S+)(?:\s+port\s+(\d+))?$", re.IGNORECASE)
_LENGTH = re.compile(r"^(\d+(?:\.\d+)?)\s*(m|km|ft)$", re.IGNORECASE)
_EXCESS = re.compile(r"^excess\s+(\d+(?:\.\d+)?)\s*db$", re.IGNORECASE)
_LOSSES = re.compile(r"^losses\s+(\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)+)\s*db$", re.IGNORECASE)
_SITE = re.compile(r"^(?:(\S+)\s+)?at\s+(\"[^\"]*\"|\S+)$", re.IGNORECASE)
_HEADER_OLT = re.compile(r"^olt\s+(\"[^\"]*\"|\S+)(?:\s+at\s+(\"[^\"]*\"|\S+))?$", re.IGNORECASE)
_BARE = re.compile(r"^[^,|\"#\s]+$")
_TO_M = {"m": 1.0, "km": 1000.0, "ft": 0.3048}


def _pieces(text: str) -> list[tuple[int, str]]:
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        start, quoted = 0, False
        for i, ch in enumerate(line):
            if ch == '"':
                quoted = not quoted
            elif ch == "|" and not quoted:
                out.append(line[start:i].strip())
                start = i + 1
        out.append(line[start:].strip())
    return list(enumerate((p for p in out if p), 1))


def _error(n: int, e: LineError) -> LineError:
    out = LineError(f"Line {n}: {e.message}", e.text, e.span, e.hint)
    out.line = n  # type: ignore[attr-defined]
    return out


def _quoted(value: str) -> str:
    return value if _BARE.match(value) else f'"{value}"'


def _header(text: str) -> Odn:
    parts = fields(text)
    name = unquote(strip(text, parts[0].start + len("odn"), parts[0].end).text)
    olt, site = "olt", ""
    for f in parts[1:]:
        m = _HEADER_OLT.match(f.text)
        if not m:
            raise LineError(f"“{f.text}” is not the OLT.", text, (f.start, f.end),
                            'Write it as: olt OLT-1 at "CO 1"')  # fmt: skip
        olt, site = unquote(m.group(1)), unquote(m.group(2) or "")
    return Odn(olt, site=site, name=name)


def _leg(text: str, odn: Odn) -> None:
    parts = fields(text)
    if len(parts) < 4:
        raise LineError("A line names the part, what it is, where it hangs from and the "
                        "fiber to it.", text, None,
                        "Write it as: fdh-1, 1:32, from olt, 3 km")  # fmt: skip
    name_w, what, frm, length = parts[:4]
    name = unquote(name_w.text)
    m = _FROM.match(frm.text)
    if not m:
        raise LineError(f"“{frm.text}” is not where the part hangs from.", text,
                        (frm.start, frm.end),
                        "Write it as: from fdh-1, or from tap-1 port 0")  # fmt: skip
    parent, port = unquote(m.group(1)), (int(m.group(2)) if m.group(2) else None)
    if parent not in odn._outputs:
        known = [str(k) for k in odn._outputs]
        raise LineError(f"“{parent}” is not the OLT or a splitter above this line.", text,
                        (frm.start, frm.end), suggest(parent, known))  # fmt: skip
    lm = _LENGTH.match(length.text)
    if not lm:
        raise LineError(f"“{length.text}” is not a length.", text, (length.start, length.end),
                        "Write it as: 300 m, 2.5 km or 1000 ft")  # fmt: skip
    length_m = float(lm.group(1)) * _TO_M[lm.group(2).lower()]
    opts: dict = {}
    for f in parts[4:]:
        word = f.text.lower()
        if word == "extended":
            opts["reach"] = "extended"
        elif e := _EXCESS.match(f.text):
            opts["excess_loss_db"] = float(e.group(1))
        elif e := _LOSSES.match(f.text):
            opts["port_loss_db"] = [float(x) for x in e.group(1).split("/")]
        elif word in SITE_KINDS:
            opts["kind"] = word
        elif e := _SITE.match(f.text):
            if e.group(1):
                if e.group(1).lower() not in SITE_KINDS:
                    raise LineError(f"“{e.group(1)}” is not a kind of site.", text,
                                    (f.start, f.end), suggest(e.group(1), SITE_KINDS)
                                    or f"Use one of {', '.join(SITE_KINDS)}.")  # fmt: skip
                opts["kind"] = e.group(1).lower()
            opts["site"] = unquote(e.group(2))
        else:
            raise LineError(f"“{f.text}” is not an option.", text, (f.start, f.end),
                            "The options are extended, excess N dB, losses A/B dB, a kind "
                            'of site and at "SITE".')  # fmt: skip
    kind_text = what.text.lower()
    try:
        if kind_text == "ont":
            if set(opts) - {"kind", "site"}:
                raise LineError("An ONT takes only a kind of site and a site.", text,
                                (parts[4].start, parts[-1].end))  # fmt: skip
            odn.ont(name, parent, length_m=length_m, port=port, **opts)
        elif _BALANCED.match(what.text):
            if set(opts) & {"excess_loss_db", "port_loss_db"}:
                raise LineError("A balanced splitter loses what G.671 allows; excess and "
                                "losses are for unbalanced splitters and taps.", text,
                                (what.start, what.end))  # fmt: skip
            split = ":".join(x.strip() for x in what.text.split(":"))
            odn.splitter(name, parent, split=split, length_m=length_m, port=port, **opts)
        elif _RATIOS.match(what.text):
            if "reach" in opts:
                raise LineError("Extended reach is a G.671 limit for balanced splitters.",
                                text, (what.start, what.end))  # fmt: skip
            ratios = [float(x) for x in what.text.split("/")]
            odn.splitter(name, parent, ratios=ratios, length_m=length_m, port=port, **opts)
        else:
            raise LineError(f"“{what.text}” is not a part.", text, (what.start, what.end),
                            "Write a split (1:32), the ratios of a tap (10/90) "
                            "or ont.")  # fmt: skip
    except PonError as e:
        hint = ""
        if "data sheet" in str(e):
            hint = "Add: excess 0.5 dB (from the data sheet)"
        raise LineError(str(e), text, None, hint) from None


def _read(text: str) -> tuple[Odn, list[LineError]]:
    pieces = _pieces(text)
    errors: list[LineError] = []
    odn = Odn()
    if pieces and re.match(r"^odn\b", pieces[0][1], re.IGNORECASE):
        n, t = pieces[0]
        try:
            odn = _header(t)
        except (LineError, PonError) as e:
            errors.append(_error(n, e if isinstance(e, LineError) else LineError(str(e), t)))
        pieces = pieces[1:]
    failed: set[str] = set()
    for n, t in pieces:
        m = _FROM.match(fields(t)[2].text) if len(fields(t)) > 2 else None
        if m and unquote(m.group(1)) in failed:
            failed.add(unquote(fields(t)[0].text))  # its parent already failed: say it once
            continue
        try:
            if re.match(r"^odn\b", t, re.IGNORECASE):
                raise LineError("Name the ODN on its first line only.", t, (0, len(t)))
            _leg(t, odn)
        except LineError as e:
            failed.add(unquote(fields(t)[0].text))
            errors.append(_error(n, e))
    if not errors and not odn.steps:
        errors.append(LineError("An ODN has at least one splitter or ONT.",
                                hint="Add one: fdh-1, 1:32, from olt, 3 km"))  # fmt: skip
    return odn, errors


def diagnose(text: str) -> list[LineError]:
    """Every problem with an ODN's text, each a ``LineError`` with its ``line`` (from 1,
    counting the lines that hold something), its words and a hint; empty when it is good. A
    line whose parent has a problem is not reported again.

    Parameters
    ----------
    text
        The ODN's text.

    Returns
    -------
    list[LineError]
        Every problem found.
    """
    return _read(text)[1]


def parse(text: str) -> Odn:
    """The ODN the text describes (see the module docs). Raises ``LineError`` for its first
    problem.

    Parameters
    ----------
    text
        The ODN's text.

    Returns
    -------
    Odn
        The ODN, ready for the analyses of ``network.pon``.

    Raises
    ------
    LineError
        A line does not read, or a part cannot be built.
    """
    odn, errors = _read(text)
    if errors:
        raise errors[0]
    return odn


def _num(x: float) -> str:
    return f"{x:g}"


def describe(odn: Odn) -> str:
    """The text of an ODN, one line per splitter and ONT in the order added, which ``parse``
    reads back to the same ODN.

    Parameters
    ----------
    odn
        The ODN.

    Returns
    -------
    str
        Its text.
    """
    lines = []
    if odn.name or odn.olt != "olt" or odn.site:
        head = "odn" + (f" {_quoted(odn.name)}" if odn.name else "")
        head += f", olt {_quoted(odn.olt)}" + (f" at {_quoted(odn.site)}" if odn.site else "")
        lines.append(head)
    outputs: dict[str, int] = {odn.olt: 1}
    used: dict[str, set[int]] = {odn.olt: set()}
    unbalanced: set[str] = set()
    for s in odn.steps:
        parent, port = s["parent"], s["port"]
        auto = min((p for p in range(outputs[parent]) if p not in used[parent]), default=None)
        frm = f"from {_quoted(parent)}"
        if parent in unbalanced or port != auto:
            frm += f" port {port}"
        used[parent].add(port)
        if s["role"] == "ont":
            what = "ont"
        elif "split" in s:
            what = s["split"]
            outputs[s["name"]] = int(s["split"].split(":")[1])
        else:
            what = "/".join(_num(r) for r in s["ratios"])
            outputs[s["name"]] = len(s["ratios"])
            unbalanced.add(s["name"])
        if s["role"] == "splitter":
            used[s["name"]] = set()
        parts = [_quoted(s["name"]), what, frm, f"{_num(s['length_m'])} m"]
        if s.get("reach") == "extended":
            parts.append("extended")
        if "port_loss_db" in s:
            parts.append("losses " + "/".join(_num(x) for x in s["port_loss_db"]) + " dB")
        elif "excess_loss_db" in s:
            parts.append(f"excess {_num(s['excess_loss_db'])} dB")
        default = "premises" if s["role"] == "ont" else "fdh"
        kind = s.get("kind", default)
        if s.get("site"):
            parts.append(f"{kind} at {_quoted(s['site'])}")
        elif kind != default:
            parts.append(kind)
        lines.append(", ".join(parts))
    return "\n".join(lines)


__all__ = ["describe", "diagnose", "parse"]

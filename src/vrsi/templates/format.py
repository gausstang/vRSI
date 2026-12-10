"""The template file format ``vrsi-template/1``: one sectioned CSV file per template.

A template says how one kind of RSI loop is connected and shown: which adapters
report it (``[sources]``, ``[params]``) and how its diagram is drawn (``[stages]``,
``[edges]``, ``[tiles]``, ``[labels]``, ``[icons]``). It is data only. It holds no
code, no formula and nothing about one machine.

``[alerts]`` holds the rules of the template's author: when the dashboard marks a
stage or an arrow. vRSI ships no rule of its own and its built-in templates have none.
A rule compares one number read from the records with a fixed value and names how it
is shown; it does not act on the loop.

The file is plain CSV. A row whose first cell is ``[name]`` starts a section, the
next row is that section's header, the rows after it are its data::

    [template]
    key,value
    format,vrsi-template/1
    id,my-loop
    name,t_name

    [sources]
    source,adapter,via,required,observes,roles
    loop,record-api,api,yes,artifact eval decision,

Reading is strict: an unknown section, an unknown column, a reference to something
the file does not define, or a cell that a spreadsheet would run as a formula makes
the whole file invalid. :func:`parse` either returns a :class:`Template` or raises
:class:`TemplateError` with every problem it found.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from .. import icons
from ..core.schema import (
    ADAPTER_VIA,
    ENVELOPE,
    MODEL_ROLES,
    NAME,
    OBSERVABLE_TYPES,
    RECORD_TYPES,
    TEMPLATE_ID,
    Enum,
    Int,
    Num,
    Obj,
    Str,
    StrMap,
    T,
)
from ..i18n import LANGUAGES

__all__ = ["Template", "TemplateError", "parse", "FORMAT", "SECTIONS", "METRICS", "EDGE_KINDS",
           "PARAM_TYPES", "FAMILIES", "STATUSES", "STAGE_TYPES", "MAX_BYTES", "ALERT_ON", "ALERT_LEVELS",
           "ALERT_OPS"]

FORMAT = "vrsi-template/1"
#: Sections in the order they are written, each with its columns in order.
SECTIONS: Dict[str, Tuple[str, ...]] = {
    "template": ("key", "value"),
    "sources": ("source", "adapter", "via", "required", "observes", "roles"),
    "params": ("source", "param", "type", "required", "default"),
    "stages": ("stage", "label", "record_type", "where", "expected", "icon", "x", "y", "group"),
    "edges": ("from", "to", "kind", "label"),
    "tiles": ("stage", "metric", "field", "unit", "order"),
    "labels": ("key",) + LANGUAGES,
    "icons": ("icon", "path"),
    "alerts": ("alert", "label", "level", "on", "stage", "from", "to", "metric", "field", "is", "op", "value"),
}
#: Sections added after templates were first recorded by hash. One without rows leaves the
#: hash of a template as it was, so the versions that runs already name stay found.
ADDED_SECTIONS = ("alerts",)
#: Keys of the ``[template]`` section: name -> required.
META_KEYS = {"format": True, "id": True, "name": True, "family": False, "status": False,
             "tested_with": False}
#: What a loop of the template changes; the families of the built-in catalogue.
FAMILIES = ("prompt", "program", "skill", "agent", "weights", "generic")
#: ``verified``: the template was run against the framework version in ``tested_with``.
STATUSES = ("verified", "experimental")
#: Numbers a diagram box may show. All are plain facts of the records the box holds.
METRICS = ("count", "latest", "mean", "min", "max", "sum")
EDGE_KINDS = ("flow", "feedback", "about")
#: Record types a diagram box may hold: what a loop reports, plus the two vRSI writes itself.
STAGE_TYPES = tuple(OBSERVABLE_TYPES) + ("stats", "read")
PARAM_TYPES = ("str", "int", "float", "bool", "path")
#: What a rule of ``[alerts]`` reads. ``stage``: a number of a stage, as a tile shows it
#: (``metric``, ``field``). ``move``: how often the log went from stage ``from`` to stage
#: ``to``. ``quiet``: seconds since the latest record of the run, or of ``stage``.
#: ``streak``: how many of the latest records of ``stage`` in a row have the text
#: ``is`` in ``field`` (``!text``: anything but that text).
ALERT_ON = ("stage", "move", "quiet", "streak")
#: How a rule that holds is shown. The author of the template chooses; vRSI attaches no meaning.
ALERT_LEVELS = ("info", "warn", "alarm")
#: Comparison of the number read with ``value``. Words, since a cell must not start with ``=``.
ALERT_OPS = ("lt", "le", "gt", "ge", "eq", "ne")
#: The cells each kind of rule uses besides ``alert``, ``label``, ``level``, ``on``, ``op`` and
#: ``value``: required ones, then optional ones. Every other cell must be empty.
_ALERT_CELLS: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...]]] = {
    "stage": (("stage", "metric"), ("field",)),
    "move": (("from", "to"), ()),
    "quiet": ((), ("stage",)),
    "streak": (("stage", "field", "is"), ()),
}
MAX_BYTES = 1 << 20
MAX_ROWS = {"stages": 500, "edges": 2000}
MAX_ROWS_DEFAULT = 5000
MAX_CELL = 2000

_ID = re.compile(TEMPLATE_ID)
_ADAPTER = re.compile(NAME)
_SECTION = re.compile(r"\[([a-z]+)\]")
_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_FIELD = re.compile(r"[a-z][a-z0-9_]{0,31}(\.[A-Za-z0-9_.-]{1,64})?")
# A spreadsheet runs a cell that starts with one of these as a formula (OWASP, CSV injection);
# the last four are the full-width forms. Cells are stripped of surrounding white space first,
# so a leading tab or carriage return cannot hide one.
_FORMULA_START = ("=", "+", "-", "@", "\uff1d", "\uff0b", "\uff0d", "\uff20")
# Columns whose cells are numbers and may therefore start with a minus sign.
_NUMERIC_COLUMNS = {("stages", "x"), ("stages", "y"), ("tiles", "order"), ("params", "default"),
                    ("alerts", "value")}


class TemplateError(ValueError):
    """A template file is not valid. ``problems`` lists every finding as
    ``(section, row, column, message)``; *row* counts the section's data rows from 1
    and is 0 for a finding about the section as a whole."""

    def __init__(self, problems: Sequence[Tuple[str, int, str, str]]) -> None:
        self.problems = list(problems)
        super().__init__("; ".join(_where(*p[:3]) + p[3] for p in self.problems))


def _where(section: str, row: int, column: str) -> str:
    out = "[%s]" % section if section else ""
    if row:
        out += " row %d" % row
    if column:
        out += " %s" % column
    return out + ": " if out else ""


class Template:
    """One parsed, valid template. ``meta`` is the ``[template]`` section as a dict;
    the other sections are lists of ``{column: cell}`` dicts in file order."""

    def __init__(self, sections: Dict[str, List[Dict[str, str]]]) -> None:
        self.meta: Dict[str, str] = {r["key"]: r["value"] for r in sections["template"]}
        self.sources = sections["sources"]
        self.params = sections["params"]
        self.stages = sections["stages"]
        self.edges = sections["edges"]
        self.tiles = sections["tiles"]
        self.labels = sections["labels"]
        self.icons = sections["icons"]
        self.alerts = sections["alerts"]
        self._sections = sections

    @property
    def id(self) -> str:
        return self.meta["id"]

    def with_id(self, template_id: str) -> "Template":
        """A copy of this template under another identifier."""
        sections = dict(self._sections)
        sections["template"] = [dict(r, value=template_id) if r["key"] == "id" else r
                                for r in sections["template"]]
        return parse(Template(sections).text())

    def label(self, key: str, lang: str = "en") -> str:
        """The text of label *key* in *lang*, in English when that language is empty."""
        for row in self.labels:
            if row["key"] == key:
                return row.get(lang) or row["en"]
        raise KeyError(key)

    def text(self) -> str:
        """The template as CSV text: fixed section and column order, ``\\n`` line ends."""
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\n")
        for name, columns in SECTIONS.items():
            rows = self._sections[name]
            if not rows:
                continue
            if out.tell():
                out.write("\n")
            w.writerow(["[%s]" % name])
            w.writerow(columns)
            for row in rows:
                w.writerow([row[c] for c in columns])
        return out.getvalue()

    @property
    def hash(self) -> str:
        """SHA-256 of the canonical text: sections and columns in fixed order, the rows
        of every section sorted. Saving the file again in a spreadsheet (other
        delimiter, quoting, byte order mark, row order) does not change it. A rule in
        ``[alerts]`` is part of it: a template with other rules is another version."""
        h = hashlib.sha256()
        for name, columns in SECTIONS.items():
            if name in ADDED_SECTIONS and not self._sections[name]:
                continue
            h.update(("[%s]\n" % name).encode())
            for cells in sorted(tuple(row[c] for c in columns) for row in self._sections[name]):
                h.update("\x1f".join(cells).encode("utf-8") + b"\n")
        return h.hexdigest()


# -- reading -----------------------------------------------------------------------------
def _delimiter(text: str) -> str:
    """Comma, semicolon or tab: whichever the first header row (``key,value``) uses.

    Spreadsheets in locales with a decimal comma save CSV with semicolons.
    """
    for line in text.splitlines():
        line = line.strip()
        if line and not _SECTION.fullmatch(line.strip(",;\t")):
            return max(",;\t", key=line.count)
    return ","


def _rows(text: str) -> Iterator[List[str]]:
    for row in csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text)):
        while row and not row[-1].strip():  # padding a spreadsheet adds to make rows equally long
            row.pop()
        if row:
            yield [c.strip() for c in row]


def _split(text: str, problems: List[Tuple[str, int, str, str]]) -> Dict[str, List[Dict[str, str]]]:
    """Cut the rows into sections and check shape: known sections, exact headers, row limits."""
    sections: Dict[str, List[Dict[str, str]]] = {name: [] for name in SECTIONS}
    seen: List[str] = []
    name: Optional[str] = None
    header_due = False
    readable = False  # the current section is known and its header was right
    for row in _rows(text):
        m = _SECTION.fullmatch(row[0]) if len(row) == 1 else None
        if m:
            name, header_due = m.group(1), True
            readable = name in SECTIONS and name not in seen
            if name not in SECTIONS:
                problems.append((name, 0, "", "unknown section"))
            elif name in seen:
                problems.append((name, 0, "", "section appears twice"))
            seen.append(name)
            continue
        if name is None:
            problems.append(("", 0, "", "text before the first [section] line"))
            return sections
        if not readable:
            continue
        columns = SECTIONS[name]
        if header_due:
            header_due = False
            if tuple(row) != columns:
                problems.append((name, 0, "", "header must be exactly: %s" % ",".join(columns)))
                readable = False
            continue
        n = len(sections[name]) + 1
        if len(row) > len(columns):
            problems.append((name, n, "", "more cells than columns"))
            continue
        limit = MAX_ROWS.get(name, MAX_ROWS_DEFAULT)
        if n > limit:
            problems.append((name, 0, "", "more than %d rows" % limit))
            readable = False
            continue
        cells = dict(zip(columns, row + [""] * (len(columns) - len(row))))
        for column, cell in cells.items():
            if len(cell) > MAX_CELL:
                problems.append((name, n, column, "longer than %d characters" % MAX_CELL))
            elif cell.startswith(_FORMULA_START) and not (
                    (name, column) in _NUMERIC_COLUMNS and _NUMBER.fullmatch(cell)):
                problems.append((name, n, column, "starts with a character a spreadsheet treats as a formula"))
        sections[name].append(cells)
    return sections


def _field_type(record_type: str, field: str) -> Optional[T]:
    """Schema type of *field* of *record_type*: a top-level field, or ``map.key`` one level down."""
    fields = dict(ENVELOPE)
    fields.update(RECORD_TYPES[record_type])
    head, _, key = field.partition(".")
    if head not in fields:
        return None
    typ = fields[head][0]
    if not key:
        return typ
    if isinstance(typ, StrMap):
        return typ.value
    if isinstance(typ, Obj) and key in typ.fields:
        return typ.fields[key][0]
    return None


def _check(s: Dict[str, List[Dict[str, str]]], problems: List[Tuple[str, int, str, str]]) -> None:
    """Check the content of the sections: values, closed lists and references."""
    def bad(section: str, row: int, column: str, message: str) -> None:
        problems.append((section, row, column, message))

    def ids(section: str, column: str) -> List[str]:
        out: List[str] = []
        for i, row in enumerate(s[section], 1):
            if not _ID.fullmatch(row[column]):
                bad(section, i, column, "must be lower-case letters, digits, _ or -, starting with a letter")
            elif row[column] in out:
                bad(section, i, column, "%r is defined twice" % row[column])
            out.append(row[column])
        return out

    def one_of(section: str, i: int, column: str, value: str, allowed: Sequence[str]) -> None:
        if value not in allowed:
            bad(section, i, column, "%r is not one of: %s" % (value, ", ".join(allowed)))

    used_labels: List[Tuple[str, int, str, str]] = []

    # [template]
    meta: Dict[str, str] = {}
    for i, row in enumerate(s["template"], 1):
        if row["key"] not in META_KEYS:
            bad("template", i, "key", "unknown key %r" % row["key"])
        elif row["key"] in meta:
            bad("template", i, "key", "%r appears twice" % row["key"])
        meta[row["key"]] = row["value"]
    for key, required in META_KEYS.items():
        if required and not meta.get(key):
            bad("template", 0, "", "missing key %r" % key)
    if meta.get("format") and meta["format"] != FORMAT:
        bad("template", 0, "", "format is %r; this version reads %s" % (meta["format"], FORMAT))
    if meta.get("id") and not _ID.fullmatch(meta["id"]):
        bad("template", 0, "", "id must be lower-case letters, digits, _ or -, starting with a letter")
    if meta.get("family"):
        one_of("template", 0, "family", meta["family"], FAMILIES)
    if meta.get("status"):
        one_of("template", 0, "status", meta["status"], STATUSES)
    if meta.get("name"):
        used_labels.append(("template", 0, "name", meta["name"]))

    # [sources] and [params]
    sources = ids("sources", "source")
    if not s["sources"]:
        bad("sources", 0, "", "a template needs at least one source")
    for i, row in enumerate(s["sources"], 1):
        if not _ADAPTER.fullmatch(row["adapter"]):
            bad("sources", i, "adapter", "not a valid adapter name")
        one_of("sources", i, "via", row["via"], ADAPTER_VIA)
        one_of("sources", i, "required", row["required"], ("yes", "no"))
        observes = row["observes"].split()
        if not observes:
            bad("sources", i, "observes", "name at least one record type")
        for t in observes:
            one_of("sources", i, "observes", t, OBSERVABLE_TYPES)
        for role in row["roles"].split():
            one_of("sources", i, "roles", role, MODEL_ROLES)
        if row["roles"] and "model_call" not in observes:
            bad("sources", i, "roles", "roles need model_call in observes")
    seen_params: List[Tuple[str, str]] = []
    for i, row in enumerate(s["params"], 1):
        if row["source"] not in sources:
            bad("params", i, "source", "no source %r" % row["source"])
        if not _ID.fullmatch(row["param"]):
            bad("params", i, "param", "must be lower-case letters, digits, _ or -, starting with a letter")
        elif (row["source"], row["param"]) in seen_params:
            bad("params", i, "param", "%r is defined twice for this source" % row["param"])
        seen_params.append((row["source"], row["param"]))
        one_of("params", i, "type", row["type"], PARAM_TYPES)
        one_of("params", i, "required", row["required"], ("yes", "no"))
        if row["type"] == "path" and row["default"]:
            bad("params", i, "default", "a path has no default: it belongs to one machine, not to the template")
        elif row["default"] and not _default_fits(row["type"], row["default"]):
            bad("params", i, "default", "%r is not a %s" % (row["default"], row["type"]))

    # [icons]
    own_icons = ids("icons", "icon")
    for i, row in enumerate(s["icons"], 1):
        if not row["path"]:
            bad("icons", i, "path", "missing path of the image file")
        elif "://" in row["path"]:
            bad("icons", i, "path", "must be a file path, not a network address")

    # [stages], [edges], [tiles]
    stages = ids("stages", "stage")
    stage_type: Dict[str, str] = {}
    for i, row in enumerate(s["stages"], 1):
        used_labels.append(("stages", i, "label", row["label"]))
        if row["record_type"] not in STAGE_TYPES:
            one_of("stages", i, "record_type", row["record_type"], STAGE_TYPES)
        else:
            stage_type[row["stage"]] = row["record_type"]
            for cond in filter(None, row["where"].split(";")):
                field, eq, value = cond.partition("=")
                typ = _field_type(row["record_type"], field) if _FIELD.fullmatch(field) else None
                if not eq or not value:
                    bad("stages", i, "where", "%r is not field=value" % cond)
                elif not isinstance(typ, (Enum, Str)):
                    bad("stages", i, "where", "%r is not a text field of %s" % (field, row["record_type"]))
                elif isinstance(typ, Enum) and value not in typ.values:
                    bad("stages", i, "where", "%r is not a value of %s: %s" % (value, field, ", ".join(typ.values)))
        one_of("stages", i, "expected", row["expected"], ("yes", "optional"))
        if row["expected"] == "yes" and row["record_type"] in OBSERVABLE_TYPES and not any(
                row["record_type"] in src["observes"].split() for src in s["sources"]):
            bad("stages", i, "expected", "no source reports %s, so the stage cannot be expected" % row["record_type"])
        if row["icon"] and row["icon"] not in own_icons and row["icon"] not in icons.names():
            bad("stages", i, "icon", "no icon %r: define it in [icons] or use a built-in one (%s)"
                % (row["icon"], ", ".join(icons.names())))
        for axis in ("x", "y"):
            if not _NUMBER.fullmatch(row[axis]):
                bad("stages", i, axis, "must be a number")
        if row["group"] and not _ID.fullmatch(row["group"]):
            bad("stages", i, "group", "must be lower-case letters, digits, _ or -, starting with a letter")
    for i, row in enumerate(s["edges"], 1):
        for end in ("from", "to"):
            if row[end] not in stages:
                bad("edges", i, end, "no stage %r" % row[end])
        one_of("edges", i, "kind", row["kind"], EDGE_KINDS)
        if row["label"]:
            used_labels.append(("edges", i, "label", row["label"]))
    for i, row in enumerate(s["tiles"], 1):
        one_of("tiles", i, "metric", row["metric"], METRICS)
        if row["stage"] not in stages:
            bad("tiles", i, "stage", "no stage %r" % row["stage"])
        elif row["metric"] == "count":
            if row["field"]:
                bad("tiles", i, "field", "count takes no field")
        elif row["stage"] in stage_type:
            typ = _field_type(stage_type[row["stage"]], row["field"]) if _FIELD.fullmatch(row["field"]) else None
            if not isinstance(typ, (Int, Num)):
                bad("tiles", i, "field", "%r is not a number field of %s" % (row["field"], stage_type[row["stage"]]))
        if row["unit"]:
            used_labels.append(("tiles", i, "unit", row["unit"]))
        if row["order"] and not row["order"].isdigit():
            bad("tiles", i, "order", "must be a whole number")

    # [alerts]
    ids("alerts", "alert")
    for i, row in enumerate(s["alerts"], 1):
        used_labels.append(("alerts", i, "label", row["label"]))
        one_of("alerts", i, "level", row["level"], ALERT_LEVELS)
        one_of("alerts", i, "op", row["op"], ALERT_OPS)
        if not _NUMBER.fullmatch(row["value"]):
            bad("alerts", i, "value", "must be a number")
        if row["on"] not in ALERT_ON:
            one_of("alerts", i, "on", row["on"], ALERT_ON)
            continue
        needs, may = _ALERT_CELLS[row["on"]]
        for column in ("stage", "from", "to", "metric", "field", "is"):
            if column in needs and not row[column]:
                bad("alerts", i, column, "a rule on %s needs it" % row["on"])
            elif row[column] and column not in needs + may:
                bad("alerts", i, column, "a rule on %s does not use it" % row["on"])
        for column in ("stage", "from", "to"):
            if row[column] and row[column] not in stages:
                bad("alerts", i, column, "no stage %r" % row[column])
        typ = (_field_type(stage_type[row["stage"]], row["field"])
               if row["stage"] in stage_type and _FIELD.fullmatch(row["field"]) else None)
        if row["on"] == "stage":
            one_of("alerts", i, "metric", row["metric"], METRICS)
            if row["metric"] == "count":
                if row["field"]:
                    bad("alerts", i, "field", "count takes no field")
            elif row["stage"] in stage_type and not isinstance(typ, (Int, Num)):
                bad("alerts", i, "field", "%r is not a number field of %s" % (row["field"], stage_type[row["stage"]]))
        elif row["on"] == "streak" and row["stage"] in stage_type and not isinstance(typ, (Enum, Str)):
            bad("alerts", i, "field", "%r is not a text field of %s" % (row["field"], stage_type[row["stage"]]))

    # [labels]
    labels = ids("labels", "key")
    for i, row in enumerate(s["labels"], 1):
        if not row["en"]:
            bad("labels", i, "en", "the English text is required; other languages fall back to it")
    for section, i, column, key in used_labels:
        if key not in labels:
            bad(section, i, column, "no label %r in [labels]" % key)


def _default_fits(typ: str, value: str) -> bool:
    if typ == "int":
        return bool(re.fullmatch(r"-?[0-9]+", value))
    if typ == "float":
        return bool(_NUMBER.fullmatch(value))
    if typ == "bool":
        return value in ("yes", "no")
    return True


def parse(data: Any) -> Template:
    """Parse and validate a template from ``str`` or ``bytes`` (UTF-8, with or without a
    byte order mark). Raises :class:`TemplateError` listing every problem."""
    raw = data if isinstance(data, bytes) else str(data).encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise TemplateError([("", 0, "", "file is larger than %d bytes" % MAX_BYTES)])
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TemplateError([("", 0, "", "file is not UTF-8 text")]) from None
    problems: List[Tuple[str, int, str, str]] = []
    try:
        sections = _split(text, problems)
    except csv.Error as exc:
        raise TemplateError([("", 0, "", "not readable as CSV: %s" % exc)]) from None
    if not problems:
        _check(sections, problems)
    if problems:
        raise TemplateError(problems)
    return Template(sections)

"""Metrics of a store: numbers only, in one flat table.

This is the only form in which data of a store leaves a sub-node for a centre
node, and the form the dashboards export. A row holds a count or a number
computed from number fields of records. It never holds content of a record: no
artifact hash, no item identifier, no host or user name, no label text.

Columns (:data:`COLUMNS`): ``store`` (the store's random identifier), ``snapshot``
(sequence number the numbers are read up to), ``run``, ``template`` (identifier of
the template the run was set up with, else empty), ``stage`` (a stage of that
template; without a template the record type), ``metric`` (one of :data:`METRICS`:
``count`` or one of the template's tile metrics; ``verified`` for the store's row),
``field`` (the number field a tile reads), ``value`` and ``of`` (how many records
had the field).

This module is the table alone (write it, read it back strictly) and imports no
other part of vRSI: the centre node uses it without any code that reads a store.
Reading the numbers from a store is :func:`vrsi.metrics.snapshot.snapshot`.
"""

from __future__ import annotations

import csv
import io
import math
import re
from typing import Any, Dict, List

__all__ = ["to_csv", "from_csv", "spreadsheet_safe", "TableError", "MIN_INTERVAL", "FORMAT", "COLUMNS", "METRICS",
           "MAX_ROWS", "MAX_TEXT"]

FORMAT = "vrsi-metrics/1"
COLUMNS = ("store", "snapshot", "run", "template", "stage", "metric", "field", "value", "of")
#: ``verified`` and the tile metrics of a template (:data:`vrsi.templates.format.METRICS`).
METRICS = ("verified", "count", "latest", "mean", "min", "max", "sum")
#: Most rows :func:`from_csv` accepts in one table.
MAX_ROWS = 50000
#: Longest name (run, template, stage, field) :func:`from_csv` accepts.
MAX_TEXT = 128
#: Shortest time, in seconds, between two tables of one store: a sub-node sends no faster
#: and a centre node accepts no faster.
MIN_INTERVAL = 5
_STORE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class TableError(ValueError):
    """The text is not a metrics table."""


def spreadsheet_safe(cell: Any) -> Any:
    """*cell* as it goes into a file a person opens in a spreadsheet program. A text that
    begins with ``=``, ``+``, ``-``, ``@``, a tab or a carriage return would be read there as
    a formula, so it gets an apostrophe in front; numbers and other texts are unchanged."""
    return "'" + cell if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@", "\t", "\r") else cell


def to_csv(rows: List[Dict[str, Any]], spreadsheet: bool = False) -> str:
    """*rows* as CSV text with the header :data:`COLUMNS`; an absent value is an empty cell.

    With *spreadsheet* the names pass through :func:`spreadsheet_safe`: the form for a file
    that is exported for people. Without it the names are written as they are: the form a
    sub-node sends and :func:`from_csv` reads back."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(COLUMNS)
    for r in rows:
        cells = ["" if r[c] is None else r[c] for c in COLUMNS]
        w.writerow([spreadsheet_safe(c) for c in cells] if spreadsheet else cells)
    return out.getvalue()


def _number(text: str, where: str, whole: bool) -> Any:
    if text == "":
        return None
    try:
        value = int(text) if whole else float(text)
    except ValueError:
        raise TableError("%s: %r is not a number" % (where, text[:40])) from None
    if not math.isfinite(value) or (whole and value < 0):
        raise TableError("%s: %r is out of range" % (where, text[:40]))
    if not whole and value == int(value) and "." not in text and "e" not in text.lower():
        return int(value)  # a count stays a whole number
    return value


def from_csv(text: str) -> List[Dict[str, Any]]:
    """The rows of a metrics table written by :func:`to_csv`, checked cell by cell.

    The table must be of one store and one snapshot. Raises :class:`TableError` for
    another header, a cell that is not what its column holds, a name longer than
    :data:`MAX_TEXT` or with control characters, an unknown metric, or more than
    :data:`MAX_ROWS` rows. This is what a centre node accepts from a sub-node, so a
    table cannot carry anything but short names and numbers.
    """
    try:
        lines = list(csv.reader(io.StringIO(text.lstrip("\ufeff"), newline="")))
    except csv.Error as exc:  # a NUL character (before Python 3.11), a cell beyond csv's size limit
        raise TableError("not CSV: %s" % exc) from None
    if not lines or tuple(lines[0]) != COLUMNS:
        raise TableError("the first line must be %s" % ",".join(COLUMNS))
    if len(lines) - 1 > MAX_ROWS:
        raise TableError("more than %d rows" % MAX_ROWS)
    rows: List[Dict[str, Any]] = []
    for n, cells in enumerate(lines[1:], 2):
        where = "line %d" % n
        if len(cells) != len(COLUMNS):
            raise TableError("%s: %d cells, expected %d" % (where, len(cells), len(COLUMNS)))
        row: Dict[str, Any] = dict(zip(COLUMNS, cells))
        if not _STORE.fullmatch(row["store"]):
            raise TableError("%s: store is not a store identifier" % where)
        for name in ("run", "template", "stage", "field"):
            if len(row[name]) > MAX_TEXT or any(ord(ch) < 32 or ord(ch) == 127 for ch in row[name]):
                raise TableError("%s: %s is too long or has control characters" % (where, name))
        if row["metric"] not in METRICS:
            raise TableError("%s: unknown metric %r" % (where, row["metric"][:40]))
        row["snapshot"] = _number(row["snapshot"], where, whole=True)
        row["value"] = _number(row["value"], where, whole=False)
        row["of"] = _number(row["of"], where, whole=True)
        if row["snapshot"] is None:
            raise TableError("%s: snapshot is empty" % where)
        if rows and (row["store"], row["snapshot"]) != (rows[0]["store"], rows[0]["snapshot"]):
            raise TableError("%s: a table holds one store at one snapshot" % where)
        rows.append(row)
    if not rows:
        raise TableError("no rows")
    return rows

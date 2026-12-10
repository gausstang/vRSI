"""Scalar training logs in JSONL or CSV files as ``train_log`` records.

Many training tools write their own log instead of a Hugging Face trainer state:
one line or row per logging step with the step number and the numbers logged at
it (loss, learning rate ...). This reader imports such a file without knowing the
tool. A tool that logs in another form (Megatron-LM's text log, TensorBoard event
files) is covered once its numbers are exported to one of the two formats.

* JSONL: one JSON object per line.
* CSV: a header row, then one row per step. ``.tsv`` files are read with tabs.

The step is read from one column (``step`` unless told otherwise) and must be a
whole number of at least 0. Every other column whose value is a number becomes a
metric. Text values, empty cells and nested values are left out; lines without a
usable step are skipped and counted, never guessed. ``NaN`` and infinite values
are kept by name, as everywhere in vRSI.
"""

from __future__ import annotations

import csv
import json
import math
import os
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from . import peft as _peft

__all__ = ["read_scalars", "record_scalars", "FORMATS", "MAX_METRICS", "ADAPTER_NAME", "OBSERVES"]

FORMATS = ("jsonl", "csv", "tsv")
#: Most numbers one ``train_log`` record holds (the format's limit).
MAX_METRICS = 64
#: Name and reach this importer declares in the ``adapter`` record.
ADAPTER_NAME = "scalar-log"
OBSERVES = ("train", "train_log")

Row = Tuple[int, Optional[float], Dict[str, Any]]


def _format_of(path: str, fmt: Optional[str]) -> str:
    got = fmt or os.path.splitext(path)[1].lstrip(".").lower()
    if got not in FORMATS:
        raise ValueError("cannot tell the format of %s: give one of %s" % (os.path.basename(path), ", ".join(FORMATS)))
    return got


def _cell(text: Any) -> Any:
    """A CSV cell as a number when it is written as one, else unchanged (text)."""
    if not isinstance(text, str) or "_" in text:  # Python would read "1_000" as 1000; a log does not mean that
        return text
    for parse in (int, float):
        try:
            return parse(text)
        except ValueError:
            continue
    return text


def _entries(path: str, fmt: str) -> Iterator[Optional[Dict[str, Any]]]:
    """The lines of *path* as dicts; ``None`` for a line that is not an object or a full row."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        if fmt == "jsonl":
            for line in fh:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    obj = None
                yield obj if isinstance(obj, dict) else None
        else:
            reader = csv.DictReader(fh, delimiter="\t" if fmt == "tsv" else ",", restkey="", restval=None)
            for row in reader:
                # ``restkey`` holds surplus cells and ``restval`` fills missing ones: both mean
                # the row does not match the header, so its numbers cannot be trusted to their columns.
                if "" in row or None in row.values():
                    yield None
                else:
                    yield {k: _cell(v) for k, v in row.items()}


def _whole(v: Any) -> Optional[int]:
    """*v* as a step number: an int, or a float without a fraction, of at least 0."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return int(v) if v >= 0 and v == int(v) else None


def read_scalars(path: str, *, fmt: Optional[str] = None, step: str = "step", epoch: Optional[str] = None,
                 columns: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Read a scalar log. Returns ``{"rows": [(step, epoch, metrics)], "skipped": count,
    "format": name}``.

    *fmt* is ``jsonl``, ``csv`` or ``tsv`` (default: by the file extension), *step*
    and *epoch* name the columns holding the step and the epoch, *columns* limits
    the metrics to the named columns (default: every column with a number). Metric
    names are made valid with :func:`vrsi.adapters.peft.metric_key`. ``skipped``
    counts the lines without a usable step. Raises ``ValueError`` when the format
    is unknown, when a line holds more than :data:`MAX_METRICS` numbers, or when
    two columns of a line get the same metric name.
    """
    fmt = _format_of(path, fmt)
    wanted = set(columns) if columns is not None else None
    rows: List[Row] = []
    skipped = 0
    for n, entry in enumerate(_entries(path, fmt), 1):
        at = _whole(entry.get(step)) if entry is not None else None
        if entry is None or at is None:
            skipped += 1
            continue
        metrics: Dict[str, Any] = {}
        for name, value in entry.items():
            if name in (step, epoch) or (wanted is not None and name not in wanted):
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            key = _peft.metric_key(name)
            if key in metrics:
                raise ValueError("entry %d: two columns become the metric name %r" % (n, key))
            metrics[key] = value
        if len(metrics) > MAX_METRICS:
            raise ValueError("entry %d holds %d numbers, more than the %d one record takes: "
                             "choose the columns to import" % (n, len(metrics), MAX_METRICS))
        ep = entry.get(epoch) if epoch else None
        ok = isinstance(ep, (int, float)) and not isinstance(ep, bool) and math.isfinite(ep) and ep >= 0
        rows.append((at, ep if ok else None, metrics))
    return {"rows": rows, "skipped": skipped, "format": fmt}


def record_scalars(rec: Any, path: str, *, train: Optional[str] = None, fmt: Optional[str] = None,
                   step: str = "step", epoch: Optional[str] = None, columns: Optional[Sequence[str]] = None,
                   trainer: Optional[str] = None, base: Optional[str] = None,
                   base_model: Optional[str] = None, label: Optional[str] = None) -> Dict[str, Any]:
    """Import a scalar log file into the store of recorder *rec*, marked as imported.

    With *train* (the id of a ``train`` record of this run) the numbers are added to
    that training; ``ValueError`` when the run has no such record. Without it a new
    ``train`` record is written first, holding what the caller states: *trainer* (the
    tool's name), *base* (artifact id of the base weights), *base_model*, *label*.
    The file itself says nothing about the training's settings. Reading options as
    in :func:`read_scalars`. Returns ``{"train": id, "logs": records written,
    "skipped": lines skipped, "new": whether the train record is new}``.
    """
    got = read_scalars(path, fmt=fmt, step=step, epoch=epoch, columns=columns)
    rec.declare_adapter(ADAPTER_NAME, via="files", observes=OBSERVES)
    new = train is None
    if train is None:
        train = rec.train(base=base, base_model=_peft.model_name(base_model),
                          trainer={"name": trainer} if trainer else None, label=label, src="imp")
    elif not any(t["id"] == train for t in rec.view.trains.get(rec.run, [])):
        raise ValueError("run %s has no train record %s" % (rec.run, train))
    out: Dict[str, Any] = {"train": train, "logs": 0, "skipped": got["skipped"], "new": new}
    if train is None:
        return out
    for at, ep, metrics in got["rows"]:
        if metrics:
            rec.train_log(train, at, metrics, epoch=ep, src="imp")
            out["logs"] += 1
    return out

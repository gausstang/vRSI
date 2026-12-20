"""Experiment logs of autoresearch-style loops as ``artifact``, ``eval`` and ``decision`` records.

An autoresearch loop lets a coding agent change a program, run one benchmark, and
keep the change when the number got better. Two log files are read:

* ``results.tsv`` as ``program.md`` of karpathy/autoresearch tells the agent to
  write it: a header row, then one row per experiment with the columns ``commit``,
  the metric (``val_bpb``), ``memory_gb``, ``status`` (``keep``, ``discard`` or
  ``crash``) and ``description``.
* ``.auto/log.jsonl`` of pi-autoresearch: ``config`` lines (metric name and
  direction; a config line starts a new baseline segment unless it says
  ``resetBaseline: false``), one line per run (``run``, ``commit``, ``metric``,
  ``status``, ``confidence`` ...), and ``ignore``/``unignore`` lines.

What is written, all marked as imported:

* One ``artifact`` of kind ``code`` per experiment. The log does not hold the code,
  so the artifact id is the hash of a name, not of the code: of the commit id where
  the row has a commit of its own, else of the run's name and number. The label says
  which. The parent is the experiment kept last before the row; the log does not
  state it, so ``parents`` is marked as inferred.
* One item index per baseline segment with a single item, and one ``eval`` per row
  that holds a measurement: the one number the benchmark gave. A crashed run has no
  measurement (its ``0`` in the file is a placeholder) and gets no ``eval``.
* One ``decision`` per row: ``keep`` is recorded as accept, every other status as
  reject, with the status in the reason. The comparison behind a decision is the
  recorded pair of single measurements, so its ``n`` is 1.

Not read: memory use, timing, secondary metrics, hook lines, and the free text of a
row unless the caller asks for the description. pi-autoresearch's ``confidence`` is
its own number; it is copied into the decision's reason and named as such.

Nothing here imports or runs the loop. Written against ``program.md`` of
karpathy/autoresearch (2026-12-20) and the source of pi-autoresearch 2.4.0.
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

__all__ = ["read_autoresearch", "record_autoresearch", "FORMATS", "STATUSES", "ADAPTER_NAME", "OBSERVES", "GATE"]

FORMATS = ("tsv", "jsonl")
#: The statuses the two tools write. ``keep`` is the only one that advances the loop.
STATUSES = ("keep", "discard", "crash", "checks_failed")
#: Name and reach this importer declares in the ``adapter`` record.
ADAPTER_NAME = "autoresearch-log"
OBSERVES = ("artifact", "eval", "decision")
#: Gate name of the imported decisions: the status the loop wrote into its log.
GATE = "autoresearch-status"
_TSV_COLUMNS = ("commit", "status", "description")
_NAME_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")
_LABEL_MAX = 200


def _format_of(path: str, fmt: Optional[str]) -> str:
    got = fmt or os.path.splitext(path)[1].lstrip(".").lower()
    if got not in FORMATS:
        raise ValueError("cannot tell the format of %s: give one of %s" % (os.path.basename(path), ", ".join(FORMATS)))
    return got


def _metric_name(name: str) -> str:
    """*name* as a vRSI metric name: characters the format does not allow become ``_``."""
    got = re.sub(r"[^A-Za-z0-9._:/@+-]", "_", name)[:128]
    return got if _NAME_OK.fullmatch(got) else "metric"


def _finite(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def _row(run: int, commit: Any, value: Optional[float], status: str, description: Any, segment: int,
         metric: str, lower: bool) -> Dict[str, Any]:
    return {"run": run, "commit": commit.strip() if isinstance(commit, str) else "",
            # a crash has no measurement, whatever number stands in its place in the file
            "value": None if status == "crash" else value, "status": status,
            "description": description.strip() if isinstance(description, str) else "",
            "segment": segment, "metric": metric, "lower": lower, "confidence": None, "ignored": False}


def _read_tsv(path: str, metric: Optional[str], higher_is_better: bool) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    skipped = 0
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
        header = [c.strip() for c in next(reader, [])]
        missing = [c for c in _TSV_COLUMNS if c not in header]
        if missing:
            raise ValueError("%s has no column %s in its header row" % (os.path.basename(path), ", ".join(missing)))
        column = metric or next((c for c in header if c and c not in _TSV_COLUMNS), "")
        if column not in header:
            raise ValueError("%s has no column %s (it has: %s)"
                             % (os.path.basename(path), column or "for the metric", ", ".join(header)))
        name = _metric_name(column)
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue
            if len(cells) != len(header):
                skipped += 1  # the row does not match the header: its cells cannot be trusted to their columns
                continue
            entry = dict(zip(header, cells))
            status = entry["status"].strip()
            try:
                value = _finite(float(entry[column]))
            except ValueError:
                value = None
            if status not in STATUSES or (value is None and status != "crash"):
                skipped += 1
                continue
            rows.append(_row(len(rows) + 1, entry["commit"], value, status, entry["description"], 0,
                             name, not higher_is_better))
    return {"rows": rows, "skipped": skipped, "left_out": {}}


def _objects(path: str) -> Iterator[Optional[Dict[str, Any]]]:
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                obj = None
            yield obj if isinstance(obj, dict) else None


def _read_jsonl(path: str) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    by_run: Dict[int, Dict[str, Any]] = {}
    skipped = hooks = 0
    secondary: Dict[str, None] = {}
    segment, name, lower = 0, "metric", True  # pi-autoresearch's own defaults before any config line
    for entry in _objects(path):
        if entry is None:
            skipped += 1
        elif entry.get("type") == "config":
            if isinstance(entry.get("metricName"), str):
                name = entry["metricName"]
            if entry.get("bestDirection") in ("lower", "higher"):
                lower = entry["bestDirection"] == "lower"
            if entry.get("resetBaseline") is not False and rows:
                segment += 1
        elif entry.get("type") in ("ignore", "unignore"):
            target = by_run.get(entry["run"]) if isinstance(entry.get("run"), int) else None
            if target is None:
                skipped += 1
            else:
                target["ignored"] = entry["type"] == "ignore"
        elif entry.get("type") == "hook":
            hooks += 1
        else:
            run, status = entry.get("run"), entry.get("status")
            value = _finite(entry.get("metric"))
            if isinstance(run, bool) or not isinstance(run, int) or run in by_run \
                    or status not in STATUSES or (value is None and status != "crash"):
                skipped += 1
                continue
            # a run line of a newer version names its own metric and direction; an older one relies on the config
            own = entry.get("metricName")
            own_lower = entry["direction"] == "lower" if entry.get("direction") in ("lower", "higher") else lower
            row = _row(run, entry.get("commit"), value, status, entry.get("description"), segment,
                       _metric_name(own if isinstance(own, str) else name), own_lower)
            row["confidence"] = _finite(entry.get("confidence"))
            if isinstance(entry.get("metrics"), dict):
                secondary.update((str(k), None) for k in entry["metrics"])
            rows.append(row)
            by_run[run] = row
    left_out: Dict[str, Any] = {}
    if hooks:
        left_out["hook lines"] = hooks
    if secondary:
        left_out["secondary metrics"] = sorted(secondary)
    return {"rows": rows, "skipped": skipped, "left_out": left_out}


def read_autoresearch(path: str, *, fmt: Optional[str] = None, metric: Optional[str] = None,
                      higher_is_better: bool = False) -> Dict[str, Any]:
    """Read an autoresearch log. Returns ``{"format": name, "rows": [row], "metrics":
    [metric declarations], "skipped": count, "left_out": {what: count or names}}``.

    *fmt* is ``tsv`` (``results.tsv`` of karpathy/autoresearch) or ``jsonl``
    (``.auto/log.jsonl`` of pi-autoresearch); default: by the file extension. For a
    TSV file *metric* names the column holding the number (default: the first column
    that is not ``commit``, ``status`` or ``description``) and *higher_is_better*
    says that a higher number is the better one; the file says neither. A JSONL file
    states both itself, so the two options are refused for it.

    A row is ``{"run", "commit", "value", "status", "description", "segment",
    "metric", "lower", "confidence", "ignored"}``; ``value`` is ``None`` for a
    crashed run. ``metrics`` is what a recorder must declare (``Recorder(...,
    metrics=...)``) so that comparisons count the right direction as a gain.
    ``skipped`` counts the lines that are not a usable entry: wrong number of cells,
    unknown status, no finite number, a run number seen before. Raises ``ValueError``
    when the file has no usable row or gives one metric name two directions.
    """
    fmt = _format_of(path, fmt)
    if fmt == "jsonl" and (metric is not None or higher_is_better):
        raise ValueError("a pi-autoresearch log names its metric and direction itself")
    got = _read_tsv(path, metric, higher_is_better) if fmt == "tsv" else _read_jsonl(path)
    if not got["rows"]:
        raise ValueError("%s holds no autoresearch experiment" % os.path.basename(path))
    lower: Dict[str, bool] = {}
    for row in got["rows"]:
        if lower.setdefault(row["metric"], row["lower"]) != row["lower"]:
            raise ValueError("metric %s is lower-is-better in one part of the log and higher-is-better "
                             "in another: import the parts as separate files" % row["metric"])
    got["format"] = fmt
    got["metrics"] = [{"name": n, "lower_is_better": lib, "score_type": "continuous"} for n, lib in lower.items()]
    return got


def _identity(rec: Any, row: Dict[str, Any], fmt: str) -> Tuple[str, str]:
    """The text an artifact id is the hash of, and the artifact's label.

    pi-autoresearch commits only what it keeps: the commit in any other row is the
    commit the attempt started from, not the attempt. karpathy/autoresearch commits
    every experiment before it runs. A row without a commit of its own is named by
    the run and its number instead.
    """
    if row["commit"] and (fmt == "tsv" or row["status"] == "keep"):
        return "autoresearch/commit %s" % row["commit"], "commit %s" % row["commit"]
    return ("autoresearch/%s/run %d" % (rec.run, row["run"]),
            "run %d (no commit of its own in the log)" % row["run"])


def record_autoresearch(rec: Any, got: Dict[str, Any], *, descriptions: bool = False) -> Dict[str, Any]:
    """Write what :func:`read_autoresearch` returned into the store of recorder *rec*.

    The run of *rec* must declare the metrics in ``got["metrics"]``; ``ValueError``
    otherwise, before anything is written. With *descriptions* the description of a
    row (free text the agent wrote) is added to the artifact's label; by default it
    is not stored. Returns ``{"rows": count, "artifacts": count, "evals": count,
    "accepted": count, "rejected": count, "compared": decisions with a recorded
    comparison}``.
    """
    declared = {m["name"]: m for m in rec.view.runs.get(rec.run, {}).get("metrics", [])}
    for m in got["metrics"]:
        if declared.get(m["name"], {}).get("lower_is_better") is not m["lower_is_better"]:
            raise ValueError("run %s does not declare metric %s as %s: create the recorder with the "
                             "metrics that read_autoresearch returned"
                             % (rec.run, m["name"], "lower-is-better" if m["lower_is_better"] else "higher-is-better"))
    rec.declare_adapter(ADAPTER_NAME, via="files", observes=OBSERVES)
    tool = "autoresearch" if got["format"] == "tsv" else "pi-autoresearch"
    out = {"rows": len(got["rows"]), "artifacts": 0, "evals": 0, "accepted": 0, "rejected": 0, "compared": 0}
    seen: Dict[str, None] = {}
    kept: Optional[str] = None
    for row in got["rows"]:
        text, label = _identity(rec, row, got["format"])
        if descriptions and row["description"]:
            label = ("%s: %s" % (label, row["description"]))[:_LABEL_MAX]
        parents = [kept] if kept is not None else []
        art = rec.artifact(text, kind="code", parents=parents, label=label, src="imp",
                           inferred=["parents"] if parents else ())
        # a row that measured the kept code again names the artifact already recorded: nothing to compare it with
        base = None if art == kept else kept
        if art not in seen:
            seen[art] = None
            out["artifacts"] += 1
        if row["value"] is not None:
            index = rec.item_index("dev", ["%s segment %d" % (row["metric"], row["segment"])], public=True, src="imp")
            rec.eval(art, index, [row["value"]], metric=row["metric"],
                     evaluator="%s/%s" % (tool, row["metric"]), src="imp")
            out["evals"] += 1
        reason = "run %d: %s" % (row["run"], row["status"])
        if row["confidence"] is not None:
            reason += "; confidence %.2f as computed by pi-autoresearch" % row["confidence"]
        if row["ignored"]:
            reason += "; later marked as ignored in the log"
        before = len(rec.view.stats)
        verdict = "accept" if row["status"] == "keep" else "reject"
        rec.decide(art, verdict, base=base, metric=row["metric"], gate=GATE, reason=reason, src="imp")
        out["compared"] += len(rec.view.stats) - before
        out["accepted" if verdict == "accept" else "rejected"] += 1
        if verdict == "accept":
            kept = art
    return out

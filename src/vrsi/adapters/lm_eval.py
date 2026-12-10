"""Per-sample result files of lm-evaluation-harness as ``eval`` records.

``lm_eval --log_samples --output_path DIR`` writes, per task, a file
``samples_<task>_<time>.jsonl`` with one line per document and filter. A line
holds the document, the prompts and the model's answers, and for each metric of
the task the document's value. This reader takes from a line only: ``doc_id``,
``filter``, the metric names and the metric values that are single numbers. The
document, the prompts and the answers are never read into the log.

What is written, all marked as imported: one item index for the documents of
the file (item id ``<task>:<doc_id>``) and one ``eval`` record per metric and
filter.

* A metric keeps its name under the filter ``none`` (lm-eval's name for "no
  filter"); under any other filter it is recorded as ``<metric>@<filter>``.
* A metric whose value is always 0 or 1 is recorded as passed or failed per
  document, any other as a score per document. ``scores=True`` keeps every
  metric as scores.
* A value that is not a single finite number (``bleu`` holds a pair of texts,
  ``perplexity`` a pair of numbers) cannot be a per-document result: the document
  has no result for that metric, and a metric without any number is left out and
  named in the result.

Nothing here imports ``lm_eval``. Checked against files written by lm-eval 0.4.13.
"""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Set

__all__ = ["read_samples", "record_samples", "task_of", "ADAPTER_NAME", "OBSERVES", "NO_FILTER"]

#: Name and reach this importer declares in the ``adapter`` record.
ADAPTER_NAME = "lm-eval-samples"
OBSERVES = ("eval",)
#: The filter name lm-eval gives results that went through no filter.
NO_FILTER = "none"
_FILE = re.compile(r"samples_(.+)_[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9-]+(\.[0-9]+)?\.jsonl")


def task_of(path: str) -> Optional[str]:
    """The task name in a file name of the form lm-eval writes, else ``None``."""
    m = _FILE.fullmatch(os.path.basename(path))
    return m.group(1) if m else None


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def read_samples(path: str) -> Dict[str, Any]:
    """Read a samples file. Returns ``{"docs": [doc ids in file order], "filters":
    {filter: {metric: {doc id: number}}}, "left_out": [(filter, metric)], "skipped": count}``.

    ``left_out`` names the metrics that have no single number for any document,
    ``skipped`` counts the lines that are not a sample (no ``doc_id``, no metric
    list, or not a JSON object). Raises ``ValueError`` when a document appears
    twice under one filter or the file has no sample.
    """
    docs: List[str] = []
    seen: Dict[str, Set[str]] = {}
    filters: Dict[str, Dict[str, Dict[str, Any]]] = {}
    skipped = 0
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                obj = None
            doc = obj.get("doc_id") if isinstance(obj, dict) else None
            names = obj.get("metrics") if isinstance(obj, dict) else None
            if isinstance(doc, bool) or not isinstance(doc, (int, str)) or not isinstance(names, list):
                skipped += 1
                continue
            doc_id = str(doc)
            flt = obj.get("filter") if isinstance(obj.get("filter"), str) else NO_FILTER
            if doc_id in seen.setdefault(flt, set()):
                raise ValueError("line %d: document %s appears twice under filter %s" % (n, doc_id, flt))
            seen[flt].add(doc_id)
            if all(doc_id not in s for f, s in seen.items() if f != flt):
                docs.append(doc_id)
            for name in names:
                values = filters.setdefault(flt, {}).setdefault(str(name), {})
                if _number(obj.get(name)):
                    values[doc_id] = obj[name]
    if not docs:
        raise ValueError("%s holds no lm-eval sample" % os.path.basename(path))
    left_out = [(f, m) for f, metrics in filters.items() for m, values in metrics.items() if not values]
    for f, m in left_out:
        del filters[f][m]
    return {"docs": docs, "filters": filters, "left_out": left_out, "skipped": skipped}


def record_samples(rec: Any, path: str, *, artifact: str, split: str, task: Optional[str] = None,
                   filters: Optional[Sequence[str]] = None, scores: bool = False) -> Dict[str, Any]:
    """Import a samples file into the store of recorder *rec*, marked as imported.

    *artifact* is the id of the evaluated candidate (the weights or adapter), which
    must be recorded in this run already; *split* the split these
    documents count as in this run (the file cannot tell whether they were used for
    selection). *task* names the task when the file name does not; *filters* limits
    the import to the named filters. Returns ``{"task": name, "items": count,
    "evals": [{"id", "metric", "filter", "n", "binary"}], "left_out": [(filter,
    metric)], "skipped": count}``. Raises ``ValueError`` when the task name is
    unknown, the run has no such artifact or a named filter is not in the file.
    """
    task = task or task_of(path)
    if not task:
        raise ValueError("the file name does not say the task: give it")
    if (rec.run, artifact) not in rec.view.artifacts:
        raise ValueError("run %s has no artifact %s: record or import the evaluated weights first" % (rec.run, artifact))
    got = read_samples(path)
    missing = [f for f in filters or () if f not in got["filters"]]
    if missing:
        raise ValueError("no filter %s in the file (it has: %s)"
                         % (", ".join(missing), ", ".join(sorted(got["filters"]))))
    rec.declare_adapter(ADAPTER_NAME, via="files", observes=OBSERVES)
    index = rec.item_index(split, ["%s:%s" % (task, d) for d in got["docs"]], src="imp")
    out: Dict[str, Any] = {"task": task, "items": len(got["docs"]), "evals": [],
                           "left_out": got["left_out"], "skipped": got["skipped"]}
    for flt, metrics in got["filters"].items():
        if filters is not None and flt not in filters:
            continue
        for metric, values in metrics.items():
            binary = not scores and all(v in (0, 1) for v in values.values())
            results = {"%s:%s" % (task, d): (bool(v) if binary else float(v)) for d, v in values.items()}
            name = metric if flt == NO_FILTER else "%s@%s" % (metric, flt)
            eval_id = rec.eval(artifact, index, results, metric=name, evaluator="lm-eval/%s" % task, src="imp")
            out["evals"].append({"id": eval_id, "metric": name, "filter": flt, "n": len(values), "binary": binary})
    return out

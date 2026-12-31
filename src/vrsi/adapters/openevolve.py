"""Reader for a checkpoint of an OpenEvolve run, and for its evolution trace.

OpenEvolve writes ``checkpoints/checkpoint_<N>/`` every few iterations:
``programs/<id>.json`` for every program in its population at that moment (``id``,
``code``, ``parent_id``, ``generation``, ``iteration_found`` and ``metrics``, the
numbers its evaluator returned) and ``metadata.json`` with ``best_program_id``.
A program that the population limit removed is no longer in the checkpoint.

With ``evolution_trace.enabled`` OpenEvolve also appends one line per iteration to
``evolution_trace.jsonl``: parent id, child id and the metrics of both, with the
code only where the run asked for it. Read next to the checkpoint, it adds the
programs the checkpoint no longer holds.

:func:`read_openevolve` returns the shape :func:`vrsi.adapters.programs.record_programs`
writes. One metric is read, ``combined_score`` unless another is named: OpenEvolve
ranks by it and a higher value is better. For another metric the files do not say
which direction is better.

A program whose evaluation failed (OpenEvolve stores ``{"error": 0.0}`` for it, with
``"timeout": true`` when it ran out of time) gets no number: it is returned with
``failed``, the outcome and, where ``artifacts_json`` names it, the kind of error.

Not read: prompts, model responses, change descriptions, evaluator artifacts (but
the kind of error), embeddings, islands and the feature grid, token use and times.

Nothing here imports or runs OpenEvolve. Run against OpenEvolve 0.4.1.
"""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any, Dict, Iterator, List, Optional

from ..core.schema import NAME

__all__ = ["read_openevolve", "ADAPTER_NAME", "FRAMEWORK", "DEFAULT_METRIC"]

#: Name this importer declares in the ``adapter`` record.
ADAPTER_NAME = "openevolve-checkpoint"
FRAMEWORK = "openevolve"
DEFAULT_METRIC = "combined_score"


def _value(metrics: Any, metric: str) -> Dict[str, float]:
    v = metrics.get(metric) if isinstance(metrics, dict) else None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return {}
    return {metric: float(v)}


def _failed(metrics: Any, metric: str, artifacts: Any = None) -> Optional[Dict[str, str]]:
    """How the evaluation of a program failed, when its numbers say it did; else ``None``.

    OpenEvolve stores ``{"error": 0.0}`` for a program whose evaluation raised, and adds
    ``"timeout": true`` when it ran out of time. ``artifacts_json`` may name the kind of
    error (``error_type``: the exception's class name, or ``crash``, ``memory_limit`` ...).
    """
    if not isinstance(metrics, dict) or "error" not in metrics or _value(metrics, metric):
        return None
    out = {"outcome": "timeout" if metrics.get("timeout") is True else "error"}
    try:
        kind = json.loads(artifacts).get("error_type") if isinstance(artifacts, str) else None
    except (ValueError, AttributeError):
        kind = None
    if isinstance(kind, str) and kind != "timeout" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]{0,127}", kind):
        out["error"] = kind
    return out


def _names(metrics: Any) -> List[str]:
    return [str(k) for k in metrics] if isinstance(metrics, dict) else []


def _id(v: Any) -> Optional[str]:
    return v if isinstance(v, str) and v != "" else None


def _whole(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _objects(path: str) -> Iterator[Any]:
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    yield json.loads(line)
                except ValueError:
                    yield None


def read_openevolve(checkpoint: str, *, trace: Optional[str] = None, metric: str = DEFAULT_METRIC,
                    lower_is_better: bool = False) -> Dict[str, Any]:
    """Read a checkpoint directory and, when given, the run's ``evolution_trace.jsonl``. Nothing is written.

    Besides the shape for :func:`~vrsi.adapters.programs.record_programs` the result
    holds ``skipped`` (files and trace lines that are not a usable program) and
    ``from_trace`` (programs only the trace knows).
    """
    if not re.fullmatch(NAME, metric):
        raise ValueError("%r cannot be a metric name in the store" % metric)
    programs_dir = os.path.join(checkpoint, "programs")
    if not os.path.isdir(programs_dir):
        raise ValueError("%s holds no programs directory; give a checkpoint_<N> directory" % checkpoint)
    found: Dict[str, Dict[str, Any]] = {}
    seen_metrics: Dict[str, None] = {}
    skipped = 0
    for name in sorted(os.listdir(programs_dir)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(programs_dir, name), encoding="utf-8") as f:
                p = json.load(f)
        except ValueError:
            p = None
        if not isinstance(p, dict) or _id(p.get("id")) is None or not isinstance(p.get("code"), str):
            skipped += 1
            continue
        seen_metrics.update(dict.fromkeys(_names(p.get("metrics"))))
        iteration = _whole(p.get("iteration_found"))
        found[p["id"]] = {"id": p["id"], "code": p["code"], "parent": _id(p.get("parent_id")),
                          "gen": _whole(p.get("generation")), "order": float(iteration or 0),
                          "values": _value(p.get("metrics"), metric),
                          "failed": _failed(p.get("metrics"), metric, p.get("artifacts_json"))}
    in_checkpoint = len(found)
    for line in _objects(trace) if trace is not None else ():
        child = _id(line.get("child_id")) if isinstance(line, dict) else None
        iteration = _whole(line.get("iteration")) if isinstance(line, dict) else None
        if child is None or iteration is None:
            skipped += 1
            continue
        parent = _id(line.get("parent_id"))
        seen_metrics.update(dict.fromkeys(_names(line.get("child_metrics")) + _names(line.get("parent_metrics"))))
        if parent is not None and parent not in found:
            # known only as a parent: placed just before its first child; its own parent is not in the line
            code = line.get("parent_code")
            found[parent] = {"id": parent, "code": code if isinstance(code, str) else None, "parent": None,
                             "gen": None, "order": iteration - 0.5,
                             "values": _value(line.get("parent_metrics"), metric),
                             "failed": _failed(line.get("parent_metrics"), metric)}
        if child not in found:
            code = line.get("child_code")
            found[child] = {"id": child, "code": code if isinstance(code, str) else None, "parent": parent,
                            "gen": _whole(line.get("generation")), "order": float(iteration),
                            "values": _value(line.get("child_metrics"), metric),
                            "failed": _failed(line.get("child_metrics"), metric)}
    if not found:
        raise ValueError("%s holds no usable program" % programs_dir)
    if not any(p["values"] for p in found.values()):
        raise ValueError("no program has a number for the metric %r; the files hold: %s"
                         % (metric, ", ".join(sorted(seen_metrics)) or "no metrics"))
    best = None
    try:
        with open(os.path.join(checkpoint, "metadata.json"), encoding="utf-8") as f:
            meta = json.load(f)
        best = _id(meta.get("best_program_id")) if isinstance(meta, dict) else None
    except (OSError, ValueError):
        pass  # a checkpoint without readable metadata still holds its programs; no best program is recorded
    return {"framework": FRAMEWORK, "adapter": ADAPTER_NAME,
            "programs": sorted(found.values(), key=lambda p: (p["order"], p["id"])),
            "metrics": [{"name": metric, "lower_is_better": lower_is_better, "score_type": "continuous"}],
            "main": metric, "best": best, "skipped": skipped, "from_trace": len(found) - in_checkpoint}

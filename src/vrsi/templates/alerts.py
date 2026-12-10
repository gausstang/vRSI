"""The rules of a template's ``[alerts]`` section, read against the records of one run.

A rule is written by the author of the template, not by vRSI. It names one number
that is read from the records, a comparison and a fixed value. :func:`evaluate` reads
the number and says whether the comparison holds. That is all: a rule is shown, it
never stops, gates or changes the loop, and vRSI adds no rule of its own.
"""

from __future__ import annotations

import operator
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from ..core.ids import parse_ts
from .format import Template
from .values import field_of, measure, stage_records

__all__ = ["evaluate", "RECENT"]

#: How many of the latest records behind a rule's number are named, for looking them up.
RECENT = 5

_OPS: Dict[str, Callable[[float, float], bool]] = {
    "lt": operator.lt, "le": operator.le, "gt": operator.gt, "ge": operator.ge,
    "eq": operator.eq, "ne": operator.ne}


def _streak(recs: List[Dict[str, Any]], field: str, wanted: str) -> List[Dict[str, Any]]:
    """The latest records of *recs* in a row whose *field* is *wanted* (``!text``: is not *text*)."""
    negate = wanted.startswith("!")
    text = wanted[1:] if negate else wanted
    run: List[Dict[str, Any]] = []
    for rec in reversed(recs):
        if (field_of(rec, field) == text) == negate:
            break
        run.append(rec)
    return run


def evaluate(template: Template, records: List[Dict[str, Any]], moves: Mapping[Tuple[str, str], int],
             now_ns: Optional[int] = None) -> List[Dict[str, Any]]:
    """Every rule of *template* with the number it reads from *records* (the records of
    one run in log order) and *moves* (how often the log went from one stage to another).

    Returns one entry per rule in file order: the rule's cells (``value`` as a number)
    plus ``observed`` (the number read; ``None`` when there is none, for example a mean
    over no records), ``holds`` (whether ``observed op value`` is true; ``None`` when
    nothing was observed) and ``recent`` (ids of the latest records behind the number,
    newest first). A ``quiet`` rule needs the time of reading, *now_ns*; without it the
    rule is not evaluated (``observed`` is ``None``).
    """
    held = stage_records(template, records)
    out = []
    for rule in template.alerts:
        observed: Optional[float] = None
        behind: List[Dict[str, Any]] = []
        recs = held[rule["stage"]] if rule["stage"] else records
        if rule["on"] == "stage":
            observed, _ = measure(rule["metric"], rule["field"], recs)
            behind = recs[::-1]
        elif rule["on"] == "move":
            observed = moves.get((rule["from"], rule["to"]), 0)
        elif rule["on"] == "streak":
            behind = _streak(recs, rule["field"], rule["is"])
            observed = len(behind)
        elif now_ns is not None and recs:  # quiet: seconds since the latest record
            observed = max(0.0, (now_ns - parse_ts(recs[-1]["ts"])) / 1e9)
            behind = recs[:-2:-1]
        entry: Dict[str, Any] = dict(rule, value=float(rule["value"]), observed=observed,
                                     holds=None if observed is None else _OPS[rule["op"]](observed, float(rule["value"])),
                                     recent=[r["id"] for r in behind[:RECENT]])
        out.append(entry)
    return out

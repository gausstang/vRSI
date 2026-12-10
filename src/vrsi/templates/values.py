"""The numbers of a template's diagram, read from records.

Every number is a plain fact of the records a stage holds: how many there are and,
for a tile, the latest, smallest, largest, sum or mean of one number field. Nothing
is estimated or filled in: a tile without any value is ``None``.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from .format import Template

__all__ = ["stage_values", "stages_of", "stage_records", "measure", "field_of", "RECENT"]

#: How many of a stage's latest records are named, for looking them up.
RECENT = 5


def field_of(rec: Dict[str, Any], field: str) -> Any:
    """Value of *field* in *rec*: a top-level field, or ``map.key`` one level down."""
    head, _, key = field.partition(".")
    value = rec.get(head)
    if key:
        return value.get(key) if isinstance(value, dict) else None
    return value


def _matches(rec: Dict[str, Any], record_type: str, where: str) -> bool:
    if rec.get("t") != record_type:
        return False
    for cond in filter(None, where.split(";")):
        field, _, value = cond.partition("=")
        if field_of(rec, field) != value:
            return False
    return True


def stages_of(template: Template, rec: Dict[str, Any]) -> List[str]:
    """The stages of *template* that hold *rec*, in file order: every stage whose record
    type and ``where`` the record matches. Empty when no stage holds it."""
    return [row["stage"] for row in template.stages if _matches(rec, row["record_type"], row["where"])]


def _metric(metric: str, numbers: List[float]) -> Optional[float]:
    if not numbers:
        return None
    if metric == "latest":
        return numbers[-1]
    if metric == "mean":
        return sum(numbers) / len(numbers)
    if metric == "min":
        return min(numbers)
    if metric == "max":
        return max(numbers)
    return sum(numbers)


def stage_records(template: Template, records: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """The records each stage of *template* holds, in log order. A record belongs to
    every stage whose type and ``where`` it matches."""
    held: Dict[str, List[Dict[str, Any]]] = {row["stage"]: [] for row in template.stages}
    for rec in records:
        for stage in stages_of(template, rec):
            held[stage].append(rec)
    return held


def measure(metric: str, field: str, recs: List[Dict[str, Any]]) -> Tuple[Optional[float], int]:
    """``(value, of)``: *metric* over *field* of *recs* and how many of them had a number
    there. ``count`` is the number of records. No number: ``None``, never 0."""
    if metric == "count":
        return len(recs), len(recs)
    numbers = [v for v in (field_of(r, field) for r in recs)
               if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return _metric(metric, numbers), len(numbers)


def stage_values(template: Template, records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Per stage of *template*, in file order: ``stage``, ``records`` (how many of
    *records* the stage holds), ``recent`` (ids of its latest records, newest first) and
    ``tiles``, each tile row plus ``value`` and ``of``
    (how many records had the field). *records* are the records of one run in log
    order. A record belongs to every stage whose type and ``where`` it matches."""
    held = stage_records(template, records)
    out = []
    for row in template.stages:
        recs = held[row["stage"]]
        tiles = []
        for tile in sorted((t for t in template.tiles if t["stage"] == row["stage"]),
                           key=lambda t: int(t["order"] or 0)):
            entry: Dict[str, Any] = dict(tile)
            entry["value"], entry["of"] = measure(tile["metric"], tile["field"], recs)
            tiles.append(entry)
        out.append({"stage": row["stage"], "records": len(recs), "tiles": tiles,
                    "recent": [r["id"] for r in recs[:-RECENT - 1:-1]]})
    return out

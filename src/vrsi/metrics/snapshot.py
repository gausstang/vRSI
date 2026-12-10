"""Read the metrics of a store (:func:`snapshot`). The table itself is :mod:`vrsi.metrics`."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..core.trace import LogIndex
from ..core.view import View
from ..templates import default_library, load_version, stage_values
from . import FORMAT

__all__ = ["snapshot"]


def snapshot(store: Any, library: Optional[str] = None) -> Dict[str, Any]:
    """The metrics of *store* now: ``{"format", "store", "snapshot", "rows"}``.

    Each row is a dict with the keys of :data:`COLUMNS`. The first row says whether
    the store verifies (``verified``: 1 or 0). A run set up from a template whose
    recorded version is on this machine (*library*: the user's templates) gets the
    rows of that template's stages and tiles; any other run gets one count per
    record type. A tile without a value has ``value`` ``None``.
    """
    view = View.load(store)
    index = LogIndex(store)
    base = {"store": store.store_id, "snapshot": view.snapshot}
    root = library or default_library()

    def row(run: str, template: str, stage: str, metric: str, field: str, value: Any, of: Any) -> Dict[str, Any]:
        return dict(base, run=run, template=template, stage=stage, metric=metric, field=field, value=value, of=of)

    rows: List[Dict[str, Any]] = [row("", "", "", "verified", "", int(store.verify().ok), None)]
    by_run: Dict[str, List[Dict[str, Any]]] = {run: [] for run in view.runs}
    for loc in index.loc.values():
        rec = loc["rec"]
        if rec.get("run") in by_run and rec["seq"] < view.snapshot:
            by_run[rec["run"]].append(rec)
    for run in sorted(by_run):
        held = view.templates.get(run)
        tpl = load_version(held[-1]["template"], held[-1]["hash"], root) if held else None
        if tpl is None:
            counts: Dict[str, int] = {}
            for rec in by_run[run]:
                counts[rec["t"]] = counts.get(rec["t"], 0) + 1
            rows += [row(run, held[-1]["template"] if held else "", t, "count", "", n, None)
                     for t, n in sorted(counts.items())]
            continue
        for got in stage_values(tpl, by_run[run]):
            rows.append(row(run, tpl.id, got["stage"], "count", "", got["records"], None))
            rows += [row(run, tpl.id, got["stage"], t["metric"], t["field"], t["value"], t["of"])
                     for t in got["tiles"] if t["metric"] != "count"]
    return {"format": FORMAT, "store": store.store_id, "snapshot": view.snapshot, "rows": rows}

"""The same item across evaluations: what each evaluation recorded for it, in log order.

An ``eval`` record holds one result per item of its item index. This module lines
those results up by item id, so that the course of one item (wrong, then right;
right, then wrong; ...) can be read off the recorded results. Nothing is judged
here: a path names the first and the last recorded result of an item and whether
the results in between differ. Every column is one ``eval`` record and carries its
id, so each cell can be traced to the line of the log it was read from.

An evaluation may say that it is a later attempt at the same items (``attempt``,
``after``) and what the system was shown in between (``feedback``). Where the writer
recorded that, a column carries it and the comparison with the attempt it follows;
where it did not, a repeated evaluation of the same candidate is only marked as such.
"""
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .bitset import Bitset
from .view import EvalResult, View

__all__ = ["item_tracks", "PATHS", "MAX_EVALS", "MAX_ITEMS"]

#: Paths of an item whose results are all binary, by first and last recorded result.
PATHS = ("wrong_right", "right_wrong", "right_back", "wrong_back", "right", "wrong", "none")
#: Evaluations (columns) and items (rows) listed unless the caller asks for more.
MAX_EVALS = 40
MAX_ITEMS = 200

#: Row key: (item id, how many times the id occurred earlier in the same index).
_Key = Tuple[str, int]


def _keys(index: Dict[str, Any]) -> List[_Key]:
    seen: Dict[str, int] = {}
    out = []
    for item in index["items"]:
        out.append((item, seen.get(item, 0)))
        seen[item] = seen.get(item, 0) + 1
    return out


def _cells(e: EvalResult) -> List[Any]:
    """One recorded value per position: 1/0 (binary), successes out of k (counts), the score;
    ``None`` where the record's mask leaves the item out."""
    if e.kind == "binary":
        vals: Sequence[Any] = [1 if b else 0 for b in e.as_floats()]
    else:
        vals = e.rec["counts"] if e.kind == "counts" else e.as_floats()
    return [v if p else None for v, p in zip(vals, e.present().to_bools())]


def _path(results: Sequence[Any]) -> str:
    seen = [r for r in results if r is not None]
    if not seen:
        return "none"
    first, last = seen[0], seen[-1]
    if first != last:
        return "wrong_right" if last else "right_wrong"
    if any(r != first for r in seen):
        return "right_back" if first else "wrong_back"
    return "right" if first else "wrong"


def item_tracks(view: View, run: str, split: str, metric: str, *, lineage: Optional[str] = None,
                path: Optional[str] = None, item: Optional[str] = None,
                max_evals: int = MAX_EVALS, max_items: int = MAX_ITEMS) -> Dict[str, Any]:
    """Results of every item of *split* under *metric*, one column per ``eval`` record.

    Columns are the run's evaluations in log order (the latest *max_evals*; 0 = all).
    With *lineage* only the evaluations of that artifact and of its ancestors are taken.
    Rows are the items of the item indexes those evaluations name, matched by item id,
    in order of first appearance. *path* and *item* (an item id or the start of one)
    choose which rows are listed; the counts always cover every row. At most *max_items*
    rows are listed (0 = all).

    Raises ``ValueError`` for an unknown *path*, a *lineage* the run has no artifact for,
    or a negative limit.
    """
    if max_evals < 0 or max_items < 0:
        raise ValueError("the number of evaluations and of items must be 0 or more")
    if path is not None and path not in PATHS:
        raise ValueError("path must be one of: %s" % ", ".join(PATHS))
    keep = None
    if lineage is not None:
        if (run, lineage) not in view.artifacts:
            raise ValueError("no artifact %s in run %s" % (lineage, run))
        keep = {lineage, *view.ancestors(run, lineage)}
    found = [e for (r, h), evs in view.evals.items() if r == run and (keep is None or h in keep)
             for e in evs if e.rec["split"] == split and e.rec["metric"] == metric]
    found.sort(key=lambda e: e.rec["seq"])
    evals = [e for e in found if e.rec["index"] in view.indexes]
    shown = evals[-max_evals:] if max_evals else evals
    verdicts = {d["artifact"]: d["verdict"] for d in view.decisions.get(run, [])}

    rows: Dict[_Key, List[Any]] = {}
    keys_of: Dict[str, List[_Key]] = {}
    shown_to: Dict[_Key, List[List[Any]]] = {}  # row -> [column, hash of what it was shown or None]
    col_of = {e.rec["id"]: col for col, e in enumerate(shown)}
    columns = []
    for col, e in enumerate(shown):
        rec = e.rec
        if rec["index"] not in keys_of:
            keys_of[rec["index"]] = _keys(view.indexes[rec["index"]])
        cells = _cells(e)
        for key, value in zip(keys_of[rec["index"]], cells):
            rows.setdefault(key, [None] * len(shown))[col] = value
        art = view.artifacts.get((run, rec["artifact"]), {})
        column = {"id": rec["id"], "seq": rec["seq"], "ts": rec["ts"], "src": rec["src"],
                  "artifact": rec["artifact"], "index": rec["index"], "kind": e.kind, "k": e.k,
                  "evaluated": e.present().count(), "mean": rec["mean"], "evaluator": rec["evaluator"],
                  "again": col > 0 and shown[col - 1].rec["artifact"] == rec["artifact"]}
        feedback = rec.get("feedback", {})
        for name, value in (("label", art.get("label")), ("seed", e.seed),
                            ("verdict", verdicts.get(rec["artifact"])), ("attempt", rec.get("attempt")),
                            ("after", rec.get("after")), ("feedback", feedback.get("kind"))):
            if value is not None:  # absent stays absent, as in the records
                column[name] = value
        if "items" in feedback:  # which items were shown something, and the hash of it where recorded
            marked = Bitset.decode(feedback["items"], e.n).indices()
            hints = feedback.get("hints") or [None] * len(marked)
            for pos, hint in zip(marked, hints):
                shown_to.setdefault(keys_of[rec["index"]][pos], []).append([col, hint])
        columns.append(column)

    def change(a: int, b: int) -> Dict[str, Any]:
        """Items with a result in columns *a* and *b*, how many are higher or lower in *b*, and
        whether the two evaluations name different evaluators (shown as a warning, nothing else)."""
        pairs = [(r[a], r[b]) for r in rows.values() if r[a] is not None and r[b] is not None]
        if shown[a].kind == "counts" or shown[b].kind == "counts":
            # successes out of k compare as shares, so that different k stay comparable
            pairs = [(x / shown[a].k, y / shown[b].k) for x, y in pairs]
        return {"both": len(pairs), "up": sum(1 for x, y in pairs if y > x),
                "down": sum(1 for x, y in pairs if y < x),
                "evaluator_differs": shown[a].rec["evaluator"] != shown[b].rec["evaluator"]}

    binary = bool(shown) and all(e.kind == "binary" for e in shown)
    steps = [change(col - 1, col) for col in range(1, len(shown))]
    for col, column in enumerate(columns):
        prev = col_of.get(column.get("after", ""))
        if prev is not None and prev < col:  # the attempt this one follows is among the columns
            column["since"] = dict(change(prev, col), col=prev)

    counts = {p: 0 for p in PATHS} if binary else None
    listed: List[Dict[str, Any]] = []
    matching = 0
    for pos, ((item_id, nth), results) in enumerate(rows.items()):
        row: Dict[str, Any] = {"pos": pos, "item": item_id, "results": results,
                               "evaluated": sum(1 for r in results if r is not None)}
        if nth:
            row["nth"] = nth  # the id occurs more than once in its index
        if (item_id, nth) in shown_to:
            row["shown"] = shown_to[(item_id, nth)]
        if counts is not None:
            row["path"] = _path(results)
            counts[row["path"]] += 1
        if path is not None and row.get("path") != path:
            continue
        if item is not None and not item_id.startswith(item):
            continue
        matching += 1
        if not max_items or len(listed) < max_items:
            listed.append(row)

    return {"run": run, "split": split, "metric": metric, "lineage": lineage,
            "lower_is_better": view.lower_is_better(run, metric),
            "evals": columns, "evals_total": len(evals), "no_index": len(found) - len(evals),
            "steps": steps, "paths": counts,
            "items": listed, "items_total": len(rows), "items_matching": matching}

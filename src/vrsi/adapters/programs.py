"""Programs of an evolutionary code search as ``artifact``, ``eval`` and ``decision`` records.

OpenEvolve and ShinkaEvolve keep what their search produced as a set of programs:
each with an id, its code, the id of its parent and the numbers its evaluation
returned for the whole program. The readers in :mod:`vrsi.adapters.openevolve` and
:mod:`vrsi.adapters.shinka` bring their files into one shape; this module writes
that shape, all marked as imported:

* One ``artifact`` of kind ``code`` per program. The id is the SHA-256 of the
  code. Where the files name a program but do not hold its code, the id is the
  hash of a name and the label says so. Two programs with the same code are one
  artifact. The parent is the one the framework wrote down.
* One item index with a single item, and per program one ``eval`` per metric: the
  number the framework stored. These frameworks keep one number per program and
  metric, not a result per test case, so every comparison between two programs
  rests on one measurement per side.
* One ``decision`` for the program the framework tracks as its best, against the
  oldest ancestor of it that the files hold.

Nothing here imports or runs a framework.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ..core.ids import content_hash

__all__ = ["record_programs", "OBSERVES", "ITEM"]

OBSERVES = ("artifact", "eval", "decision")
#: The one item of the index: the frameworks store one number for a whole evaluation.
ITEM = "evaluation"
_LABEL_MAX = 200


def record_programs(rec: Any, got: Dict[str, Any]) -> Dict[str, int]:
    """Write what a reader returned into the store of recorder *rec*.

    *got* holds ``framework`` (its name), ``adapter`` (the name to declare),
    ``programs`` (parents before children; each with ``id``, ``code`` or ``None``,
    ``parent`` or ``None``, ``gen`` or ``None`` and ``values``, a map from metric
    to number or boolean), ``main`` (the metric the framework ranks by) and
    ``best`` (the id of the program it tracks as best, or ``None``). The run of
    *rec* must declare the metrics of ``got["metrics"]``. Returns the counts written.
    """
    framework = got["framework"]
    rec.declare_adapter(got["adapter"], via="files", observes=OBSERVES)
    index = rec.item_index("dev", [ITEM], public=True, src="imp")
    out = {"programs": len(got["programs"]), "artifacts": 0, "evals": 0, "decisions": 0, "by_id_only": 0,
           "parent_missing": 0}
    arts: Dict[str, str] = {}
    parent_of: Dict[str, Optional[str]] = {}
    for p in got["programs"]:
        if p["code"] is not None:
            content, label = p["code"], "%s program %s" % (framework, p["id"])
        else:
            content = "%s/program %s" % (framework, p["id"])
            label = "%s program %s (hash of this name; its code is not in the files)" % (framework, p["id"])
            out["by_id_only"] += 1
        own = content_hash(content.encode("utf-8"))
        parent = arts.get(p["parent"]) if p["parent"] is not None else None
        out["parent_missing"] += p["parent"] is not None and parent is None
        if own not in parent_of:
            # a child whose code equals its parent's is the same artifact and has no parent of its own to name
            parent_of[own] = parent if parent != own else None
            rec.artifact(content, kind="code", parents=[parent_of[own]] if parent_of[own] else [], gen=p["gen"],
                         label=label[:_LABEL_MAX], src="imp")
            out["artifacts"] += 1
        arts[p["id"]] = own
        for metric, value in p["values"].items():
            rec.eval(own, index, [value], metric=metric, evaluator=framework, src="imp")
            out["evals"] += 1
    best = arts.get(got["best"]) if got["best"] is not None else None
    if best is not None:
        oldest = best
        while parent_of[oldest] is not None:
            oldest = parent_of[oldest]  # type: ignore[assignment]  # checked on the line above
        rec.decide(best, "accept", base=oldest if oldest != best else None, metric=got["main"],
                   gate="%s-best-program" % framework,
                   reason="the program %s tracks as the best of the run (%s)" % (framework, got["best"]), src="imp")
        out["decisions"] = 1
    return out

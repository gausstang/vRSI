"""Programs of an evolutionary code search as ``artifact``, ``eval`` and ``decision`` records.

OpenEvolve and ShinkaEvolve keep what their search produced as a set of programs:
each with an id, its code, the id of its parent and the numbers its evaluation
returned for the whole program. The readers in :mod:`vrsi.adapters.openevolve` and
:mod:`vrsi.adapters.shinka` bring their files into one shape; this module writes
that shape, all marked as imported:

* One ``artifact`` of kind ``code`` per program. The id is the SHA-256 of the
  code. Where the files name a program but do not hold its code, the id is the
  hash of a name and the label says so. Two programs with the same code are one
  artifact. The parent is the one the framework wrote down. Programs the framework
  showed the model next to the parent (``shown``, where a reader returns it) become
  the artifact's ``shown`` list, as far as they are recorded already.
* One item index with a single item, and per program one ``eval`` per metric: the
  number the framework stored. These frameworks keep one number per program and
  metric, not a result per test case, so every comparison between two programs
  rests on one measurement per side.
  A program whose evaluation failed gets one ``eval`` of the main metric with
  its ``outcome`` (and the kind of error, where the files name it) and no number.
* One ``decision`` for the program the framework tracks as its best, against the
  oldest ancestor of it that the files hold; one more each time that program
  changes, when the files are read again while the run goes on.

The log itself says what is already recorded: a measurement of a program is written
only when the run does not yet hold as many measurements of that code and metric as
the files give. Reading the same files again therefore writes nothing new, and a
reader that stopped can start again without a file of its own (``vrsi watch``).

Nothing here imports or runs a framework.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Optional, Set, Tuple

from ..core.ids import content_hash

__all__ = ["record_programs", "ProgramWriter", "OBSERVES", "ITEM"]

OBSERVES = ("artifact", "eval", "decision")
#: The one item of the index: the frameworks store one number for a whole evaluation.
ITEM = "evaluation"
_LABEL_MAX = 200
_EMPTY = {"programs": 0, "artifacts": 0, "evals": 0, "failed": 0, "decisions": 0, "by_id_only": 0,
          "parent_missing": 0}


class ProgramWriter:
    """Writes the programs of one framework into the run of recorder *rec*, as often as they are read.

    Created once per reading session: it declares the adapter, the item index, and
    learns from the log what the run already holds (how many measurements of each
    code and metric, the last program recorded as the framework's best). Each call of
    :meth:`add` then writes only what is new. *reason* is the text of a best-program
    decision; ``%s`` stands for the framework's name and then the program's id.
    """

    def __init__(self, rec: Any, framework: str, adapter: str, *,
                 reason: str = "the program %s tracks as the best of the run (%s)") -> None:
        self.rec, self.framework, self.reason = rec, framework, reason
        self.gate = "%s-best-program" % framework
        rec.declare_adapter(adapter, via="files", observes=OBSERVES)
        self.index = rec.item_index("dev", [ITEM], public=True)
        view = rec.view
        #: measurements already in the log that the next programs read are matched against
        self._held: "Counter[Tuple[str, str]]" = Counter()
        self._held_failed: "Counter[Tuple[str, str]]" = Counter((f["artifact"], f["metric"])
                                                               for f in view.failed.get(rec.run, []))
        self._known: Set[str] = set()
        for (run, h), evals in view.evals.items():
            if run == rec.run:
                self._held.update((h, e.rec["metric"]) for e in evals)
        for (run, h) in view.artifacts:
            if run == rec.run:
                self._known.add(h)
        mine = [d for d in view.decisions.get(rec.run, []) if d.get("gate") == self.gate]
        self._best: Optional[str] = mine[-1]["artifact"] if mine else None
        self._arts: Dict[str, str] = {}  # program id -> artifact id
        self._parent_of: Dict[str, Optional[str]] = {}  # artifact id -> parent artifact id
        self._done: Set[Tuple[str, Optional[str]]] = set()  # (program id, metric; None = its failure) handled

    def add(self, got: Dict[str, Any]) -> Dict[str, int]:
        """Write what is new in *got*, the shape a reader returns (see :func:`record_programs`).

        Returns the counts written by this call; ``programs`` and ``by_id_only`` count
        programs seen for the first time in this session.
        """
        out = dict(_EMPTY)
        for p in got["programs"]:
            first = p["id"] not in self._arts
            if p["code"] is not None:
                content, label = p["code"], "%s program %s" % (self.framework, p["id"])
            else:
                content = "%s/program %s" % (self.framework, p["id"])
                label = "%s program %s (hash of this name; its code is not in the files)" % (self.framework, p["id"])
            own = self._arts.get(p["id"]) or content_hash(content.encode("utf-8"))
            if first:
                out["programs"] += 1
                out["by_id_only"] += p["code"] is None
                parent = self._arts.get(p["parent"]) if p["parent"] is not None else None
                out["parent_missing"] += p["parent"] is not None and parent is None
                if own not in self._parent_of:
                    # a child whose code equals its parent's is the same artifact and has no parent of its own to name
                    self._parent_of[own] = parent if parent != own else None
                if own not in self._known:
                    held = self._parent_of[own]
                    shown = []
                    for other in p.get("shown", ()):
                        h = self._arts.get(other)
                        if h is not None and h not in (own, held) and h not in shown:
                            shown.append(h)
                    self.rec.artifact(content, kind="code", parents=[held] if held else [], gen=p["gen"],
                                      label=label[:_LABEL_MAX], shown=shown[:64])
                    self._known.add(own)
                    out["artifacts"] += 1
                self._arts[p["id"]] = own
            for metric, value in p["values"].items():
                if (p["id"], metric) in self._done:
                    continue
                self._done.add((p["id"], metric))
                if self._held[(own, metric)] > 0:
                    self._held[(own, metric)] -= 1  # this measurement is already in the log
                    continue
                self.rec.eval(own, self.index, [value], metric=metric, evaluator=self.framework)
                out["evals"] += 1
            failed = p.get("failed")
            if failed and (p["id"], None) not in self._done:
                self._done.add((p["id"], None))
                if self._held_failed[(own, got["main"])] > 0:
                    self._held_failed[(own, got["main"])] -= 1  # this failure is already in the log
                else:
                    self.rec.eval(own, self.index, None, metric=got["main"], evaluator=self.framework,
                                  outcome=failed["outcome"], error=failed.get("error"))
                    out["failed"] += 1
        best = self._arts.get(got["best"]) if got["best"] is not None else None
        if best is not None and best != self._best:
            oldest = best
            while self._parent_of.get(oldest) is not None:
                oldest = self._parent_of[oldest]  # type: ignore[assignment]  # checked on the line above
            self.rec.decide(best, "accept", base=oldest if oldest != best else None, metric=got["main"],
                            gate=self.gate, reason=self.reason % (self.framework, got["best"]))
            self._best = best
            out["decisions"] = 1
        return out


def record_programs(rec: Any, got: Dict[str, Any]) -> Dict[str, int]:
    """Write what a reader returned into the store of recorder *rec*.

    *got* holds ``framework`` (its name), ``adapter`` (the name to declare),
    ``programs`` (parents before children; each with ``id``, ``code`` or ``None``,
    ``parent`` or ``None``, ``gen`` or ``None``, ``values``, a map from metric
    to number or boolean, and optionally ``shown``, ids of programs shown next
    to the parent, and ``failed``, ``{"outcome": ..., "error": ...}`` when its
    evaluation failed before a number), ``main`` (the metric the framework ranks by) and
    ``best`` (the id of the program it tracks as best, or ``None``). The run of
    *rec* must declare the metrics of ``got["metrics"]``. Records carry the
    recorder's own provenance (``imp`` for a recorder created with ``source="imp"``).
    Returns the counts written; measurements and decisions the run already holds
    are not written again.
    """
    return ProgramWriter(rec, got["framework"], got["adapter"]).add(got)

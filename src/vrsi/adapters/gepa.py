"""A running GEPA optimisation as ``artifact``, ``eval`` and ``decision`` records.

GEPA (``gepa.optimize``, ``optimize_anything``, DSPy's GEPA) calls the objects in
its ``callbacks`` list at each step of the search. :class:`GepaAdapter` is such an
object::

    from vrsi.adapters.gepa import GepaAdapter

    with GepaAdapter("./vrsi-store", run="gepa-1") as adapter:
        result = gepa.optimize(..., callbacks=[adapter])

It only listens. GEPA catches whatever a callback raises, and the adapter base
class counts a failure and goes on, so a recording problem never changes the
search. What is written while the search runs:

* One ``artifact`` per candidate and per proposal, **also for a proposal GEPA
  rejects**: its id is the SHA-256 of the candidate's canonical JSON (component
  name -> text), the same id ``tools/replay/import_gepa_state.py`` gives a kept
  candidate. The text itself is never stored. GEPA's state file does not keep a
  rejected proposal's text; recorded live, its hash is in the log.
* Per proposal: the scores of the parent and of the proposal on the same
  minibatch, item by item (split ``search``), and GEPA's decision with the reason
  GEPA gave.
* Per candidate GEPA adds to its pool: its score on every validation item it was
  evaluated on (split ``dev``).
* Per merge GEPA attempts: the merged candidate with both parents and the decision.
* At the end: GEPA's choice of the best candidate against the seed, with every
  other candidate that was scored on the validation set as the family of that
  selection, and a ``run_end`` record: outcome ``done``, the best candidate, and
  the metric calls and iterations GEPA used. When an error ends the search
  (GEPA's ``on_error`` with ``will_continue`` false), ``run_end`` says ``error``
  with the exception's class name.

The scores and ids of an iteration are read from GEPA's own record of it
(``state.full_program_trace``) when the iteration ends, so one iteration with
several proposals is recorded proposal by proposal without guessing which event
belongs to which.

Not recorded: prompts, model outputs, trajectories, the reflective dataset, the
budget (GEPA's events do not hold it; pass ``budget=`` with the recorder options
to record the one you gave GEPA), a minibatch evaluation that led to no proposal, and the minibatch scores
of a merge. Nothing here imports ``gepa``. Run against GEPA 0.1.4.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from ..core.ids import content_hash
from ..core.recorder import Recorder
from ..core.schema import ARTIFACT_KINDS
from ..sdk import Adapter

__all__ = ["GepaAdapter", "candidate_content", "METRIC", "GATE", "SELECT"]

#: GEPA's score of one example: a number, higher is better.
METRIC = "score"
#: Gate name of the decision on one proposal or merge: GEPA's acceptance and selection.
GATE = "gepa-acceptance"
#: Gate name of the decision that records the candidate GEPA returns as best.
SELECT = "best-of-run"
_REASON_MAX = 500


def candidate_content(candidate: Mapping[str, str]) -> str:
    """The text a candidate's artifact id is the hash of: its canonical JSON."""
    return json.dumps(dict(candidate), sort_keys=True, ensure_ascii=False)


def _first_of_each(ids: Sequence[Any], *score_lists: Sequence[float]) -> Tuple[List[Any], List[List[float]]]:
    """GEPA may draw the same example twice in one minibatch; an item index holds an
    item once, so the first occurrence is kept, as in the importer of the state file."""
    keep = [pos for pos, item in enumerate(ids) if item not in ids[:pos]]
    return [ids[p] for p in keep], [[float(scores[p]) for p in keep] for scores in score_lists]


class GepaAdapter(Adapter):
    """Callback object for GEPA's ``callbacks`` list. See the module text.

    ``target`` and the recorder options are those of :class:`vrsi.sdk.Adapter`.
    ``kind`` is the artifact kind of the candidates (``prompt`` unless the search
    optimises something else, for example ``code`` or ``skill``). ``public_ids``
    stores the ids of training and validation examples in clear; by default they
    are stored as keyed hashes, like all item ids.
    """

    name = "gepa"
    via = "callback"
    observes = ("artifact", "eval", "decision", "run_end")

    def __init__(self, target: Union[str, Recorder], *, kind: str = "prompt", public_ids: Optional[bool] = None,
                 strict: bool = False, **options: Any) -> None:
        if kind not in ARTIFACT_KINDS:
            raise ValueError("kind must be one of %s" % ARTIFACT_KINDS)
        self.kind = kind
        self.public_ids = public_ids
        if not isinstance(target, Recorder):
            options.setdefault("metrics", [{"name": METRIC, "lower_is_better": False, "score_type": "continuous"}])
        super().__init__(target, strict=strict, **options)
        self._arts: Dict[int, str] = {}  # GEPA's candidate index -> artifact id
        self._val_ids: List[Any] = []  # validation ids seen so far, in the order of the item index
        self._scored: List[str] = []  # artifacts with a validation evaluation, oldest first
        self._in_iteration = False
        self._reset()

    def _reset(self) -> None:
        self._proposals: List[Dict[str, str]] = []
        self._rejections: List[str] = []
        self._pending: List[Mapping[str, Any]] = []
        self._merge: Optional[Mapping[str, Any]] = None
        self._merge_reason: Optional[str] = None

    # -- what GEPA calls ---------------------------------------------------------------
    def on_optimization_start(self, event: Mapping[str, Any]) -> None:
        self._candidate(0, event["seed_candidate"], (), 0)

    def on_iteration_start(self, event: Mapping[str, Any]) -> None:
        self._in_iteration = True
        self._reset()

    def on_proposal_end(self, event: Mapping[str, Any]) -> None:
        self._proposals.append(dict(event["new_instructions"]))

    def on_candidate_rejected(self, event: Mapping[str, Any]) -> None:
        self._rejections.append(str(event["reason"]))

    def on_merge_attempted(self, event: Mapping[str, Any]) -> None:
        self._merge = event

    def on_merge_rejected(self, event: Mapping[str, Any]) -> None:
        self._merge_reason = str(event["reason"])

    def on_valset_evaluated(self, event: Mapping[str, Any]) -> None:
        if self._in_iteration:
            # written when the iteration ends, after the decision that led to this evaluation
            self._pending.append(event)
        else:
            self._valset(event)

    def on_iteration_end(self, event: Mapping[str, Any]) -> None:
        self._in_iteration = False
        try:
            self._iteration(int(event["iteration"]), event["state"])
        finally:
            pending, self._pending = self._pending, []
            for done in pending:
                self._valset(done)

    def on_error(self, event: Mapping[str, Any]) -> None:
        if not event["will_continue"]:  # GEPA raises it next: the search ends here
            self._recorder().end("error", error=event["exception"])

    def on_optimization_end(self, event: Mapping[str, Any]) -> None:
        rec = self._recorder()
        best, seed = self._arts.get(int(event["best_candidate_idx"])), self._arts.get(0)
        used = {k: v for k, v in (("evals", event.get("total_metric_calls")),
                                  ("iterations", event.get("total_iterations")))
                if isinstance(v, int) and not isinstance(v, bool) and v >= 0}
        rec.end("done", best=best, used=used)
        if best is None or seed is None or best == seed:
            return
        others = [a for a in self._scored if a != seed]
        rec.decide(best, "accept", base=seed, metric=METRIC, gate=SELECT,
                   reason="best validation mean of %d candidates" % len(self._scored),
                   family="%s/%s" % (rec.run, SELECT), members=others)

    # -- writing -----------------------------------------------------------------------
    def _recorder(self) -> Recorder:
        assert self.rec is not None  # a hook is not called without a recorder
        return self.rec

    def _candidate(self, idx: int, candidate: Mapping[str, str], parents: Sequence[Any], gen: int) -> str:
        """Record candidate *idx* of GEPA's pool (once) and return its artifact id."""
        known = [self._arts[p] for p in parents if p in self._arts]
        art: str = self._recorder().artifact(candidate_content(candidate), kind=self.kind, parents=known,
                                             op=("merge" if len(known) > 1 else "reflect") if known else None,
                                             gen=gen, label="candidate %d" % idx)
        self._arts[idx] = art
        return art

    def _from_state(self, state: Any, idx: int) -> str:
        """The artifact of candidate *idx*, read from GEPA's state when no event of this
        process introduced it (a search resumed from a saved state)."""
        if idx not in self._arts:
            parents = [p for p in state.parent_program_for_candidate[idx] if p is not None]
            for p in parents:
                self._from_state(state, p)
            self._candidate(idx, state.program_candidates[idx], parents, 0)
        return self._arts[idx]

    def _valset(self, event: Mapping[str, Any]) -> None:
        rec = self._recorder()
        idx = int(event["candidate_idx"])
        art = self._candidate(idx, event["candidate"], event["parent_ids"], int(event["iteration"]))
        scores = event["scores_by_val_id"]
        if not scores:
            return
        self._val_ids.extend(i for i in scores if i not in self._val_ids)
        index = rec.item_index("dev", ["val:%s" % i for i in self._val_ids], public=self.public_ids)
        rec.eval(art, index, {"val:%s" % i: float(s) for i, s in scores.items()}, metric=METRIC,
                 evaluator="gepa-valset")
        if art not in self._scored:
            self._scored.append(art)

    def _iteration(self, iteration: int, state: Any) -> None:
        rec = self._recorder()
        trace = state.full_program_trace[-1]
        added = {content_hash(candidate_content(state.program_candidates[j])): int(j)
                 for j in trace.get("new_program_indices", ())}
        if self._merge is not None:
            self._merged(iteration, state, self._merge, added)
        # GEPA before its per-task trace wrote one proposal per iteration under these keys
        tasks = trace.get("tasks") or [{"parent_idx": trace.get("selected_program_candidate"),
                                        "subsample_ids": trace.get("subsample_ids"),
                                        "subsample_scores": trace.get("subsample_scores"),
                                        "new_subsample_scores": trace.get("new_subsample_scores")}]
        proposed = [t for t in tasks if t.get("new_subsample_scores") is not None]
        if len(proposed) != len(self._proposals):
            raise RuntimeError("iteration %d: GEPA's trace holds %d evaluated proposals, %d were announced: "
                               "nothing of the iteration is recorded" % (iteration, len(proposed), len(self._proposals)))
        rejected = [t for t in zip(proposed, self._proposals)
                    if content_hash(self._child(state, *t)) not in added]
        # one rejection event per proposal that was not added, in the same order; otherwise no reason is attached
        reasons = dict(zip((id(t[0]) for t in rejected), self._rejections)) if len(rejected) == len(self._rejections) else {}
        for number, (task, texts) in enumerate(zip(proposed, self._proposals)):
            parent = self._from_state(state, int(task["parent_idx"]))
            ids, (old, new) = _first_of_each(list(task["subsample_ids"]), task["subsample_scores"],
                                             task["new_subsample_scores"])
            search = rec.item_index("search", ["train:%s" % i for i in ids], public=self.public_ids)
            rec.eval(parent, search, old, metric=METRIC, evaluator="gepa-minibatch", seed=iteration)
            content = self._child(state, task, texts)
            child = rec.artifact(content, kind=self.kind, parents=[parent], op="reflect", gen=iteration,
                                 label="iteration %d proposal %d" % (iteration, number + 1))
            rec.eval(child, search, new, metric=METRIC, evaluator="gepa-minibatch", seed=iteration)
            index = added.pop(content_hash(content), None)
            if index is not None:
                reason = "iteration %d: added as candidate %d" % (iteration, index)
            else:
                reason = ("iteration %d: %s" % (iteration, reasons.get(id(task), "not added")))[:_REASON_MAX]
            # a proposal with the parent's own text is the parent's artifact: there is nothing to compare it with
            rec.decide(child, "accept" if index is not None else "reject", base=parent if child != parent else None,
                       metric=METRIC, gate=GATE, reason=reason)

    @staticmethod
    def _child(state: Any, task: Mapping[str, Any], texts: Mapping[str, str]) -> str:
        candidate = dict(state.program_candidates[int(task["parent_idx"])])
        candidate.update(texts)
        return candidate_content(candidate)

    def _merged(self, iteration: int, state: Any, event: Mapping[str, Any], added: Dict[str, int]) -> None:
        rec = self._recorder()
        parents = [self._from_state(state, int(p)) for p in event["parent_ids"]]
        content = candidate_content(event["merged_candidate"])
        merged = rec.artifact(content, kind=self.kind, parents=parents, op="merge", gen=iteration,
                              label="iteration %d merge" % iteration)
        index = added.pop(content_hash(content), None)
        if index is not None:
            reason = "iteration %d: merge added as candidate %d" % (iteration, index)
        else:
            reason = ("iteration %d: %s" % (iteration, self._merge_reason or "merge not added"))[:_REASON_MAX]
        rec.decide(merged, "accept" if index is not None else "reject", gate=GATE, reason=reason)

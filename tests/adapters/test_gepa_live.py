"""The GEPA callback adapter: against a real ``gepa.optimize`` run when GEPA is installed, and
against hand-made events for what a real run does not reach."""
import hashlib
import types

import pytest

from vrsi import Recorder, Store
from vrsi.adapters.gepa import GATE, METRIC, SELECT, GepaAdapter, candidate_content
from vrsi.core.ids import content_hash
from vrsi.core.view import View
from vrsi.sdk.testing import check_adapter
from vrsi.templates.resolve import BUILTIN


def _records(path, *types_):
    return [r for r in Store(path).records() if r["t"] in types_]


def _art(candidate):
    return content_hash(candidate_content(candidate))


# ------------------------------------------------------------------ a real GEPA run, no language model

def _score(text, item):
    h = hashlib.sha256(("%s|%s" % (text, item)).encode()).digest()
    return 1.0 if h[0] < 64 + 40 * min(len(text.split()), 4) else 0.0


def _toy_adapter():
    from gepa.core.adapter import EvaluationBatch

    class Toy:
        def __init__(self):
            self.round = 0
            self.propose_new_texts = self._propose

        def evaluate(self, batch, candidate, capture_traces=False):
            scores = [_score(" ".join(candidate[c] for c in sorted(candidate)), item) for item in batch]
            traces = [{"item": i, "score": s} for i, s in zip(batch, scores)] if capture_traces else None
            return EvaluationBatch(outputs=list(scores), scores=scores, trajectories=traces)

        def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
            return {c: [dict(t) for t in eval_batch.trajectories] for c in components_to_update}

        def _propose(self, candidate, reflective_dataset, components_to_update):
            self.round += 1
            return {c: candidate[c] + " step%d" % self.round for c in components_to_update}
    return Toy()


def _optimize(adapter, budget=200, seed_candidate=None, **options):
    import gepa
    result = gepa.optimize(seed_candidate=seed_candidate or {"instructions": "answer"}, trainset=list(range(40)),
                           valset=list(range(100, 130)), adapter=_toy_adapter(), max_metric_calls=budget,
                           reflection_minibatch_size=4, callbacks=[adapter] if adapter is not None else None,
                           seed=0, display_progress_bar=False, **options)
    return {"candidates": result.candidates, "parents": result.parents, "val": result.val_aggregate_scores,
            "subscores": result.val_subscores, "best": result.best_idx}


def _check_against_gepa(store_path, got):
    """Every number GEPA returns is in the store, under the id of the candidate's text."""
    assert Store(store_path).verify().ok
    view = View.load(Store(store_path))
    arts = [_art(c) for c in got["candidates"]]
    recorded = {r["hash"]: r for r in _records(store_path, "artifact")}
    order = list(got["subscores"][0])  # the validation ids in the order of the item index
    for idx, art in enumerate(arts):
        # two candidates of GEPA's pool with the same text are one artifact with two evaluations
        evals = view.evals_for("toy", art, split="dev", metric=METRIC)
        assert len(evals) == arts.count(art)
        for ev in evals:
            assert ev.rec["evaluator"] == "gepa-valset" and ev.rec["mean"] == pytest.approx(got["val"][idx])
            assert ev.values == [got["subscores"][idx][i] for i in order]
        # an artifact keeps the lineage it was first recorded with; GEPA's parents are among the recorded ones
        parents = {arts[p] for p in got["parents"][idx] if p is not None}
        assert set(recorded[art]["parents"]) <= parents or len(parents) > 1
    decisions = _records(store_path, "decision")
    added = [d for d in decisions if d["gate"] == GATE and d["verdict"] == "accept"]
    assert len(added) == len(got["candidates"]) - 1 and {d["artifact"] for d in added} == set(arts[1:])
    final = [d for d in decisions if d["gate"] == SELECT]
    assert [(d["artifact"], d["base"], d["verdict"]) for d in final] == [(arts[got["best"]], arts[0], "accept")]
    assert final[0]["family_size"] == len(set(arts)) - 1
    return decisions


def test_real_gepa_run_one_proposal_per_iteration(store_path):
    pytest.importorskip("gepa")
    with GepaAdapter(store_path, run="toy", strict=True, public_ids=True) as adapter:
        got = _optimize(adapter)
        assert adapter.errors == 0
    assert len(got["candidates"]) > 2
    decisions = _check_against_gepa(store_path, got)
    rejected = [d for d in decisions if d["verdict"] == "reject"]
    assert rejected and all("not better than old score" in d["reason"] for d in rejected)
    # a rejected proposal has its own artifact: the hash of its text, which GEPA's state file does not keep
    known = {_art(c) for c in got["candidates"]}
    assert all(d["artifact"] not in known for d in rejected)
    # each decision on a proposal rests on the paired minibatch scores of parent and proposal
    stats = {s["id"]: s for s in _records(store_path, "stats")}
    assert all(stats[d["stats"]]["split"] == "search" and stats[d["stats"]]["n"] == 4
               for d in decisions if d["gate"] == GATE)
    assert _records(store_path, "run")[0]["metrics"] == [
        {"name": "score", "lower_is_better": False, "score_type": "continuous"}]
    (end,) = _records(store_path, "run_end")  # GEPA's end event: the best candidate and what the search used
    assert end["outcome"] == "done" and end["best"] == _art(got["candidates"][got["best"]])
    assert end["used"]["evals"] > 0 and end["used"]["iterations"] > 0
    text = "\n".join(str(r) for r in Store(store_path).records())
    assert "step1" not in text and "answer" not in text  # candidate texts never enter the log


def test_real_gepa_run_several_proposals_and_selection(store_path):
    pytest.importorskip("gepa")
    from gepa.strategies.proposal_sampling import SameParentSampling
    from gepa.strategies.proposal_selection import BestImprovement
    with GepaAdapter(store_path, run="toy", strict=True) as adapter:
        got = _optimize(adapter, budget=400, sampling_strategy=SameParentSampling(3),
                        selection_strategy=BestImprovement())
        assert adapter.errors == 0
    decisions = _check_against_gepa(store_path, got)
    reasons = [d["reason"] for d in decisions if d["verdict"] == "reject"]
    assert any("was not selected by the selection strategy" in r for r in reasons)
    labels = [r["label"] for r in _records(store_path, "artifact")]
    assert "iteration 1 proposal 2" in labels  # three proposals of one iteration, each recorded
    assert all(i.startswith("hmac:") for r in _records(store_path, "item_index") for i in r["items"])


def test_real_gepa_run_with_merges(store_path):
    pytest.importorskip("gepa")
    with GepaAdapter(store_path, run="toy", strict=True, public_ids=True) as adapter:
        got = _optimize(adapter, budget=600, seed_candidate={"a": "x", "b": "y"}, use_merge=True)
        assert adapter.errors == 0
    assert any(len(p) == 2 for p in got["parents"])  # GEPA merged at least once
    decisions = _check_against_gepa(store_path, got)
    merges = [d for d in decisions if "merge added as candidate" in d["reason"]]
    assert merges and all("base" not in d and "stats" not in d for d in merges)
    assert any(r.get("op") == "merge" and len(r["parents"]) == 2 for r in _records(store_path, "artifact"))


def test_real_gepa_run_keeps_the_adapter_contract():
    pytest.importorskip("gepa")

    def expect(got):
        # one accept per candidate GEPA added to its pool, and one for the best candidate it returns
        return {"verdicts": {"accept": len(got["candidates"]) - 1 + (got["best"] != 0)}}

    report = check_adapter(GepaAdapter, lambda adapter: _optimize(adapter, budget=160), expect=expect,
                           options={"run": "toy"})
    report.assert_ok()
    assert report["numbers_match"].ok and report["no_network"].ok and report["survives_write_failure"].ok


# ------------------------------------------------------------------ hand-made events

def _state(candidates, parents, trace):
    return types.SimpleNamespace(program_candidates=candidates, parent_program_for_candidate=parents,
                                 full_program_trace=[trace])


def _valset(idx, candidate, scores, parents=(), iteration=0):
    return {"iteration": iteration, "candidate_idx": idx, "candidate": candidate, "scores_by_val_id": scores,
            "parent_ids": list(parents)}


SEED = {"p": "seed"}


def _started(store_path, **options):
    adapter = GepaAdapter(store_path, run="g", strict=True, public_ids=True, **options)
    adapter.on_optimization_start({"seed_candidate": SEED})
    adapter.on_valset_evaluated(_valset(0, SEED, {"a": 1.0, "b": 0.0}))
    return adapter


def test_older_trace_duplicate_items_and_a_proposal_equal_to_its_parent(store_path):
    adapter = _started(store_path)
    adapter.on_iteration_start({"iteration": 1})
    adapter.on_proposal_end({"new_instructions": {"p": "seed"}})  # the proposer returned the parent's text
    adapter.on_candidate_rejected({"reason": "x" * 600})
    # GEPA before its per-task trace: one proposal under the top-level keys; item 7 was drawn twice
    trace = {"selected_program_candidate": 0, "subsample_ids": [7, 8, 7], "subsample_scores": [1.0, 0.0, 1.0],
             "new_subsample_scores": [0.0, 1.0, 0.5]}
    adapter.on_iteration_end({"iteration": 1, "state": _state([SEED], [[None]], trace)})
    adapter.close()
    assert adapter.errors == 0 and Store(store_path).verify().ok
    (search,) = [r for r in _records(store_path, "item_index") if r["split"] == "search"]
    assert search["items"] == ["train:7", "train:8"]
    evals = [e for e in _records(store_path, "eval") if e["split"] == "search"]
    assert [e["scores"] for e in evals] == [[1.0, 0.0], [0.0, 1.0]] and {e["artifact"] for e in evals} == {_art(SEED)}
    (decision,) = _records(store_path, "decision")
    assert decision["artifact"] == _art(SEED) and "base" not in decision and decision["verdict"] == "reject"
    assert decision["reason"] == ("iteration 1: " + "x" * 600)[:500]
    assert len(_records(store_path, "artifact")) == 1


def test_iteration_whose_trace_and_events_disagree_is_not_recorded(store_path):
    adapter = GepaAdapter(store_path, run="g", public_ids=True)
    adapter.on_optimization_start({"seed_candidate": SEED})
    adapter.on_iteration_start({"iteration": 1})
    adapter.on_proposal_end({"new_instructions": {"p": "one"}})
    adapter.on_proposal_end({"new_instructions": {"p": "two"}})
    adapter.on_valset_evaluated(_valset(1, {"p": "one"}, {"a": 1.0}, [0], 1))
    tasks = [{"parent_idx": 0, "subsample_ids": [1], "subsample_scores": [0.0], "new_subsample_scores": [1.0]}]
    adapter.on_iteration_end({"iteration": 1, "state": _state([SEED, {"p": "one"}], [[None], [0]], {"tasks": tasks})})
    assert adapter.errors == 1  # counted, and the loop is not disturbed
    adapter.close()
    assert _records(store_path, "decision") == []
    # the validation evaluation GEPA reported is still written
    (ev,) = _records(store_path, "eval")
    assert ev["artifact"] == _art({"p": "one"}) and ev["split"] == "dev"


def test_resumed_search_rejections_without_reason_and_rejected_merge(store_path):
    old = [SEED, {"p": "kept"}, {"p": "other"}]
    parents = [[None], [0], [0]]
    adapter = GepaAdapter(store_path, run="g", strict=True, public_ids=True, kind="code")
    adapter.on_optimization_start({"seed_candidate": SEED})
    adapter.on_iteration_start({"iteration": 5})
    adapter.on_proposal_end({"new_instructions": {"p": "a"}})
    adapter.on_proposal_end({"new_instructions": {"p": "b"}})
    adapter.on_candidate_rejected({"reason": "only one reason for two rejected proposals"})
    adapter.on_candidate_rejected({"reason": "and one more than there are rejected proposals"})
    adapter.on_candidate_rejected({"reason": "third"})
    adapter.on_merge_attempted({"parent_ids": [1, 2], "merged_candidate": {"p": "merged"}})
    adapter.on_merge_rejected({"reason": "Merged score 1.0 worse than both parents [2.0, 2.0]"})
    adapter.on_valset_evaluated(_valset(3, {"p": "b"}, {}, [1], 5))  # GEPA evaluated no validation item
    tasks = [{"parent_idx": 1, "subsample_ids": [1, 2], "subsample_scores": [0.0, 1.0], "new_subsample_scores": [0.0, 0.0]},
             {"parent_idx": 1, "subsample_ids": [3, 4]},  # no proposal came of this task
             {"parent_idx": 1, "subsample_ids": [5, 6], "subsample_scores": [0.0, 0.0], "new_subsample_scores": [1.0, 1.0]}]
    state = _state(old + [{"p": "b"}], parents + [[1]], {"tasks": tasks, "new_program_indices": [3]})
    adapter.on_iteration_end({"iteration": 5, "state": state})
    adapter.on_optimization_end({"best_candidate_idx": 0})  # the seed stays best: no selection to record
    adapter.close()
    assert adapter.errors == 0 and Store(store_path).verify().ok
    arts = {r["label"]: r for r in _records(store_path, "artifact")}
    assert set(arts) == {"candidate 0", "candidate 1", "candidate 2", "iteration 5 merge",
                         "iteration 5 proposal 1", "iteration 5 proposal 2"}
    assert {r["kind"] for r in arts.values()} == {"code"}
    # candidates 1 and 2 come from GEPA's state: no event of this process introduced them
    assert arts["candidate 1"]["parents"] == [_art(SEED)] and arts["candidate 1"]["hash"] == _art(old[1])
    assert arts["iteration 5 merge"]["parents"] == [_art(old[1]), _art(old[2])] and arts["iteration 5 merge"]["op"] == "merge"
    decisions = {d["artifact"]: d for d in _records(store_path, "decision")}
    assert decisions[_art({"p": "merged"})]["reason"] == "iteration 5: Merged score 1.0 worse than both parents [2.0, 2.0]"
    assert decisions[_art({"p": "merged"})]["verdict"] == "reject"
    assert decisions[_art({"p": "a"})]["reason"] == "iteration 5: not added"  # reasons could not be matched: none attached
    assert decisions[_art({"p": "b"})]["reason"] == "iteration 5: added as candidate 3"
    assert not [e for e in _records(store_path, "eval") if e["split"] == "dev"]


def test_merge_without_reason_and_growing_validation_set(store_path):
    adapter = _started(store_path)
    adapter.on_iteration_start({"iteration": 1})
    adapter.on_merge_attempted({"parent_ids": [0], "merged_candidate": {"p": "m"}})
    adapter.on_iteration_end({"iteration": 1, "state": _state([SEED], [[None]], {})})
    adapter.on_valset_evaluated(_valset(1, {"p": "late"}, {"b": 1.0, "c": 1.0}, [0], 2))  # item c is new
    adapter.on_optimization_end({"best_candidate_idx": 1})
    adapter.on_optimization_end({"best_candidate_idx": 9})  # an index nothing was recorded for: no decision
    adapter.close()
    assert adapter.errors == 0
    reasons = [d["reason"] for d in _records(store_path, "decision")]
    assert reasons == ["iteration 1: merge not added", "best validation mean of 2 candidates"]
    dev = [r["items"] for r in _records(store_path, "item_index") if r["split"] == "dev"]
    assert dev == [["val:a", "val:b"], ["val:a", "val:b", "val:c"]]
    late = _records(store_path, "eval")[-1]
    assert late["n"] == 3 and "mask" in late and late["mean"] == 1.0  # two of the three items have a score


def test_construction(store_path):
    with pytest.raises(ValueError, match="kind must be one of"):
        GepaAdapter(store_path, kind="poem")
    with Recorder(store_path, run="shared") as rec:
        adapter = GepaAdapter(rec, strict=True)
        adapter.on_optimization_start({"seed_candidate": SEED})
        adapter.close()  # a shared recorder stays open for its owner
        rec.flush()
    assert [r["hash"] for r in _records(store_path, "artifact")] == [_art(SEED)]
    assert "metrics" not in _records(store_path, "run")[0]  # a shared recorder's run is declared by its owner


def test_listed_as_a_builtin_adapter(store_path):
    assert BUILTIN["gepa"] == {"via": "callback", "make": GepaAdapter}
    with Recorder(store_path, run="t") as rec:
        made = BUILTIN["gepa"]["make"](rec)  # what a template's attach() does with a built-in callback adapter
        assert isinstance(made, GepaAdapter) and made.rec is rec


def test_the_end_of_the_search_is_recorded(store_path):
    adapter = _started(store_path)
    adapter.on_valset_evaluated(_valset(1, {"p": "late"}, {"a": 1.0}, [0], 2))
    adapter.on_optimization_end({"best_candidate_idx": 1, "total_iterations": 7, "total_metric_calls": 120})
    adapter.close()
    (end,) = _records(store_path, "run_end")
    assert end == dict(end, outcome="done", best=_art({"p": "late"}), used={"evals": 120, "iterations": 7})
    other = store_path + "-error"
    adapter = GepaAdapter(other, run="g", strict=True, budget={"evals": 500})
    adapter.on_error({"iteration": 3, "exception": ValueError("a message"), "will_continue": True})
    adapter.on_error({"iteration": 4, "exception": KeyError("x"), "will_continue": False})
    adapter.close()
    assert [(e["outcome"], e.get("error")) for e in _records(other, "run_end")] == [("error", "KeyError")]
    assert _records(other, "run")[0]["budget"] == {"evals": 500}

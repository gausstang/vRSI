import json
import logging
import os

import pytest

from vrsi import Recorder, Store
from vrsi.core.store import StoreLocked


def test_full_flow(rec, store_path):
    dev = rec.item_index("dev", ["a", "b", "c", "d"])
    assert dev.items[0].startswith("hmac:")  # pseudonymised by default
    again = rec.item_index("dev", ["a", "b", "c", "d"])
    assert again.id == dev.id  # same content -> same index
    dev2 = rec.item_index("dev", ["a", "b"])
    assert dev2.ver == 2
    pub = rec.item_index("search", ["q1", "q2"], public=True)
    assert pub.items == ["q1", "q2"]
    a = rec.artifact("v1", kind="prompt")
    assert rec.artifact("v1", kind="prompt") == a  # deduplicated
    b = rec.artifact("v2", kind="prompt", parents=[a], op="edit", gen=1, label="second")
    rec.eval(a, dev, [True, False, False, True], metric="acc")
    rec.eval(b, dev, {"a": True, "b": True, "c": False}, metric="acc")  # partial -> mask
    rec.eval(b, pub, [0.5, 0.25], metric="loss")
    rec.eval(a, dev, [2, 0, 1, 3], metric="pass", k=3)
    rec.model_call("OpenAI", "gpt-x", response={"model": "gpt-x-2", "usage": {"prompt_tokens": 3,
                   "completion_tokens": 4}, "choices": [{"finish_reason": "stop"}]},
                   params={"temperature": 0.1, "irrelevant": 1}, role="proposer", artifact=b)
    rec.decide(b, "accept", base=a, metric="acc", reason="looks better")
    rec.close()
    st = Store(store_path)
    assert st.verify().ok
    recs = list(st.records())
    ev = [r for r in recs if r["t"] == "eval"]
    assert "mask" in ev[1] and "scores" in ev[2] and ev[3]["counts"] == [2, 0, 1, 3]
    mc = [r for r in recs if r["t"] == "model_call"][0]
    assert mc["provider"] == "openai" and mc["tok"] == {"in": 3, "out": 4} and mc["params"] == {"temperature": 0.1}
    raw = open(os.path.join(store_path, "log", "000001.jsonl"), encoding="utf-8").read()
    for secret in ('"a"', '"v1"', '"v2"'):
        assert secret not in raw  # raw item ids and contents never logged


def test_errors_and_guards(store_path):
    with pytest.raises(ValueError):
        Recorder(store_path, mode="observe", reuse=["contrast"])
    with pytest.raises(ValueError):
        Recorder(store_path, mode="reuse", reuse=["nope"])
    r = Recorder(store_path, run="x")
    with pytest.raises(RuntimeError):
        r.reuse
    idx = r.item_index("dev", ["a", "b"])
    with pytest.raises(ValueError):
        r.eval(r.artifact("z"), idx, [True], metric="acc")
    with pytest.raises(KeyError):
        r.eval(r.artifact("z"), idx, {"zz": True}, metric="acc")
    with pytest.raises(ValueError):
        r.item_index("dev", ["a", "a"])
    with pytest.raises(ValueError):
        r.artifact()
    r.close()
    with pytest.raises(ValueError):
        Recorder(store_path, run="x", mode="reuse", reuse=["contrast"]).close()


def test_reopen_run(store_path):
    r = Recorder(store_path, run="x")
    a = r.artifact("z")
    r.close()
    r = Recorder(store_path, run="x")
    assert r.artifact("z") == a
    r.close()
    st = Store(store_path)
    assert sum(1 for x in st.records(types=("run",))) == 1
    assert sum(1 for x in st.records(types=("artifact",))) == 1


def test_non_strict_never_raises(store_path, caplog):
    r = Recorder(store_path, strict=False)
    idx = r.item_index("dev", ["a"])
    with caplog.at_level(logging.ERROR, logger="vrsi"):
        r.eval("sha256:" + "0" * 64, idx, [float("nan")], metric="acc")
    assert r.errors == 1
    r.close()


def test_evaluator_decorator_is_lossless(store_path):
    r = Recorder(store_path)
    idx = r.item_index("dev", ["a", "b", "c"])

    @r.evaluator(idx, metric="acc", name="exact-match")
    def evaluate(prompt):
        return [True, prompt.endswith("!"), False]

    @r.evaluator(idx, metric="acc")
    def broken(prompt):
        return "not results"

    assert evaluate("hi!") == [True, True, False]
    assert broken("x") == "not results"  # recording failed, result unchanged
    assert r.errors == 1
    r.close()
    evs = list(Store(store_path).records(types=("eval",)))
    assert len(evs) == 1 and evs[0]["evaluator"] == "exact-match" and "secs" in evs[0]["cost"]


def test_background_mode(store_path):
    r = Recorder(store_path, background=True)
    idx = r.item_index("dev", ["a", "b"])
    a = r.artifact("a")
    b = r.artifact("b", parents=[a])
    r.eval(a, idx, [False, False], metric="acc")
    r.eval(b, idx, [True, True], metric="acc")
    ps = r.compare(b, a, metric="acc")
    assert ps.n01 == 2
    r.close()
    assert Store(store_path).verify().ok


def test_private_artifact(store_path):
    r = Recorder(store_path)
    h = r.artifact("user memory: alice likes tea", kind="memory", private=True)
    assert h.startswith("hmac:")
    r.close()
    art = list(Store(store_path).records(types=("artifact",)))[0]
    assert art["pd"] == "pseudo"


def test_encrypted_recorder(store_path):
    from vrsi.security import crypto
    if not crypto.available():
        pytest.skip("cryptography not usable")
    r = Recorder(store_path, encrypt=True, passphrase="pw")
    r.artifact("x")
    r.close()
    with pytest.raises(Exception):
        Recorder(store_path, passphrase="wrong")
    r = Recorder(store_path, passphrase="pw")
    r.close()
    assert Store(store_path, b"pw").verify().ok


@pytest.mark.skipif(not hasattr(os, "fork"), reason="os.fork is not available on this system")
@pytest.mark.parametrize("strict", [False, True])
def test_recorder_used_in_forked_child_writes_nothing(tmp_path, strict):
    path = str(tmp_path / "s")
    rec = Recorder(path, run="r", strict=strict)
    rec.artifact("p0", kind="prompt")
    pid = os.fork()
    if pid == 0:  # pragma: no cover - runs in the child, which never returns to pytest
        code = 1
        try:
            try:
                rec.artifact("child", kind="prompt")
            except StoreLocked:
                code = 0 if strict else 2
            else:
                code = 0 if (not strict and rec.errors == 1) else 3
            rec.close()
        finally:
            os._exit(code)
    assert os.waitpid(pid, 0)[1] == 0
    rec.artifact("p1", kind="prompt")
    rec.close()
    assert Store(path).verify().ok
    assert len([r for r in Store(path).records() if r["t"] == "artifact"]) == 2


def test_artifact_lists_what_the_proposer_was_shown(tmp_path):
    store = str(tmp_path / "s")
    with Recorder(store, run="r") as rec:
        a = rec.artifact("first", kind="code")
        b = rec.artifact("second", kind="code", parents=[a])
        secret = rec.artifact("from a person", kind="memory", private=True)
        c = rec.artifact("third", kind="code", parents=[b], shown=[a])
        d = rec.artifact("fourth", kind="code", parents=[c], shown=[secret, a])
        rec.artifact("fifth", kind="code", parents=[d])
    arts = {x["hash"]: x for x in Store(store).records() if x["t"] == "artifact"}
    assert (arts[c]["shown"], arts[c]["pd"]) == ([a], "none")
    assert (arts[d]["shown"], arts[d]["pd"]) == ([secret, a], "pseudo")  # a keyed hash among them
    assert all("shown" not in arts[h] for h in (a, b, secret)) and len(arts) == 6
    assert Store(store).verify().ok


def test_an_evaluation_that_failed_before_a_score(store_path):
    from vrsi.core.view import View
    r = Recorder(store_path, run="r", metrics=[{"name": "acc"}])
    idx = r.item_index("dev", ["a", "b"])
    base = r.artifact("base", kind="code")
    cand = r.artifact("cand", kind="code", parents=[base])
    r.eval(base, idx, [True, False], metric="acc")
    r.eval(cand, idx, None, metric="acc", outcome="timeout", error=TimeoutError("took 30 s"), cost={"secs": 30.0})
    r.eval(cand, idx, None, metric="acc", outcome="infra")
    r.eval(cand, idx, [True, True], metric="acc", outcome="ok", attempt=2)
    for bad, msg in ((dict(results=[True, True], outcome="error"), "exactly when"),
                     (dict(results=None), "exactly when"), (dict(results=None, outcome="crash"), "one of"),
                     (dict(results=[True, True], error="ValueError"), "needs an outcome"),
                     (dict(results=None, outcome="error", error="took 30 s"), "not a message")):
        res = bad.pop("results")
        with pytest.raises(ValueError, match=msg):
            r.eval(cand, idx, res, metric="acc", **bad)
    r.decide(cand, "accept", base=base, metric="acc")  # the comparison rests on the scored evaluations only
    r.close()
    evs = list(Store(store_path).records(types=("eval",)))
    assert [(e.get("outcome"), e.get("error"), "mean" in e) for e in evs] == [
        (None, None, True), ("timeout", "TimeoutError", False), ("infra", None, False), (None, None, True)]
    assert b"took 30 s" not in b"".join(json.dumps(e).encode() for e in Store(store_path).records())
    view = View.load(Store(store_path))
    assert [f["outcome"] for f in view.failed["r"]] == ["timeout", "infra"]
    assert [e.rec["mean"] for e in view.evals_for("r", cand)] == [1.0]
    assert Store(store_path).verify().ok


def test_evaluator_decorator_records_an_exception_and_raises_it(store_path):
    r = Recorder(store_path)
    idx = r.item_index("dev", ["a"])

    @r.evaluator(idx, metric="acc", name="runner")
    def evaluate(code):
        if code == "slow":
            raise TimeoutError("over the limit")
        raise ZeroDivisionError("division by zero")

    with pytest.raises(ZeroDivisionError, match="division by zero"):
        evaluate("bad")
    with pytest.raises(TimeoutError):
        evaluate("slow")
    assert r.errors == 0
    r.close()
    evs = list(Store(store_path).records(types=("eval",)))
    assert [(e["outcome"], e["error"], e["evaluator"], "secs" in e["cost"]) for e in evs] == [
        ("error", "ZeroDivisionError", "runner", True), ("timeout", "TimeoutError", "runner", True)]


def test_budget_and_end_of_a_run(tmp_path):
    from vrsi.core.trace import LogIndex, trace
    from vrsi.core.view import View
    p = str(tmp_path / "s")
    with Recorder(p, run="r", budget={"usd": 5.0, "evals": 100}) as rec:
        best = rec.artifact("best one", kind="prompt")
        with pytest.raises(ValueError):
            rec.end("crashed")
        with pytest.raises(ValueError):
            rec.end("done", error=ValueError("x"))  # an error class goes only with outcome 'error'
        rec.end("budget", best=best, used={"usd": 5.0, "evals": 61})
        rec.end("error", error=RuntimeError("the message is never stored"))  # resumed, then ended again
    store = Store(p)
    assert store.verify().ok
    (run,) = [r for r in store.records() if r["t"] == "run"]
    assert run["budget"] == {"usd": 5.0, "evals": 100}
    ends = [r for r in store.records() if r["t"] == "run_end"]
    assert [(e["outcome"], e.get("error"), e.get("best")) for e in ends] == [
        ("budget", None, best), ("error", "RuntimeError", None)]
    assert "the message" not in json.dumps(list(store.records()))
    view = View.load(store)
    assert view.run_ends["r"]["outcome"] == "error"  # the last end counts
    node = trace(view, LogIndex(store), [ends[0]["id"]])["nodes"][ends[0]["id"]]
    assert [i["role"] for i in node["inputs"]] == ["best"] and not node["not_recorded"]


def test_closing_the_recorder_does_not_end_the_run(tmp_path):
    p = str(tmp_path / "s")
    with Recorder(p, run="r"):
        pass
    assert not [r for r in Store(p).records() if r["t"] == "run_end"]

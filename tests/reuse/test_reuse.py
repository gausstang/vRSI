import random
import time

from vrsi import Recorder, Store
from vrsi.core.view import View


def _setup(rec):
    rng = random.Random(4)
    S = rec.item_index("search", ["s%d" % i for i in range(20)], public=True)
    D = rec.item_index("dev", ["d%d" % i for i in range(100)])
    H = rec.item_index("holdout", ["h%d" % i for i in range(50)])
    a = rec.artifact("a")
    b = rec.artifact("b", parents=[a])
    base_s = [i % 2 == 0 for i in range(20)]
    rec.eval(a, S, base_s, metric="acc")
    rec.eval(b, S, [True] * 10 + base_s[10:], metric="acc")
    base_d = [rng.random() < 0.5 for _ in range(100)]
    rec.eval(a, D, base_d, metric="acc")
    rec.eval(b, D, [x or rng.random() < 0.5 for x in base_d], metric="acc")
    base_h = [rng.random() < 0.5 for _ in range(50)]
    rec.eval(a, H, base_h, metric="acc")
    rec.eval(b, H, [x or rng.random() < 0.6 for x in base_h], metric="acc")
    return a, b, base_s


def test_contrast_split_rules(rec):
    a, b, base_s = _setup(rec)
    s = rec.reuse.contrast(a, b, split="search", metric="acc")
    assert s.ok and s.value["fixed"] == [1, 3, 5, 7, 9] and s.value["broken"] == []
    assert s.value["fixed_ids"] == ["s1", "s3", "s5", "s7", "s9"]
    d = rec.reuse.contrast(a, b, split="dev", metric="acc")
    assert d.ok and "fixed_ids" not in d.value
    h = rec.reuse.contrast(a, b, split="holdout", metric="acc")
    assert h.outcome == "denied" and h.value is None
    assert rec.reuse.eval_cache(b, split="holdout", metric="acc").outcome == "denied"


def test_eval_cache_and_parent_select_deterministic(rec):
    a, b, _ = _setup(rec)
    c = rec.reuse.eval_cache(b, split="search", metric="acc")
    assert c.ok and c.value["n"] == 20 and len(c.value["solved"]) == 15
    assert rec.reuse.eval_cache("sha256:" + "f" * 64, split="search", metric="acc").value is None
    snap = rec.store.snapshot()
    p1 = rec.reuse.parent_select(split="search", metric="acc", seed=3, snapshot=snap)
    p2 = rec.reuse.parent_select(split="search", metric="acc", seed=3, snapshot=snap)
    assert p1.ok and p1.value == p2.value and p1.snapshot == p2.snapshot == snap


def test_holdout_gate_budget(rec):
    a, b, _ = _setup(rec)
    g1 = rec.reuse.holdout_gate(b, base=a, metric="acc")
    assert g1.ok and set(g1.value) == {"pass"} and g1.budget_left == 1
    g2 = rec.reuse.holdout_gate(b, base=a, metric="acc")
    assert g2.ok and g2.budget_left == 0
    g3 = rec.reuse.holdout_gate(b, base=a, metric="acc")
    assert g3.outcome == "budget_exhausted" and g3.value is None


def test_regression_guard_and_advise(rec):
    a, b, _ = _setup(rec)
    rec.decide(a, "accept", by="rsi")
    c = rec.artifact("c", parents=[b])
    D = [i for i in rec._indexes.values() if i.split == "dev"][0]
    rec.eval(c, D, [False] * 100, metric="acc")
    g = rec.reuse.regression_guard(c, split="dev", metric="acc")
    assert g.ok and g.value["ancestors"] == [a] and g.value["n_broken"] == g.value["n_reference"] > 0
    adv = rec.reuse.advise(c, parent=b, metric="acc", split="dev")
    assert adv.ok and adv.value["broken"] and "evidence" in adv.value
    assert "never_solved" in adv.value


def test_reads_are_logged_and_replayable(rec, store_path):
    a, b, _ = _setup(rec)
    rec.reuse.contrast(a, b, split="search", metric="acc")
    rec.reuse.contrast(a, b, split="holdout", metric="acc")
    rec.close()
    reads = list(Store(store_path).records(types=("read",)))
    assert [r["outcome"] for r in reads] == ["ok", "denied"]
    assert reads[0]["result"].startswith("sha256:") and "result" not in reads[1]
    # replay: same snapshot -> same answer hash
    v = View.load(Store(store_path), until=reads[0]["snapshot"])
    pairs = v.pair_evals("t1", a, b, "search", "acc")
    assert pairs


def test_timeout_falls_back(rec, monkeypatch):
    a, b, _ = _setup(rec)
    rec.reuse.timeout = 0.05
    import vrsi.reuse.client as ru
    orig = ru.View.pair_evals

    def slow(self, *args, **kw):
        time.sleep(0.3)
        return orig(self, *args, **kw)
    monkeypatch.setattr(ru.View, "pair_evals", slow)
    adv = rec.reuse.contrast(a, b, split="search", metric="acc")
    assert adv.outcome == "timeout" and adv.value is None and not adv
    time.sleep(0.35)


def test_errors_fail_open(rec, monkeypatch):
    a, b, _ = _setup(rec)
    import vrsi.reuse.client as ru
    monkeypatch.setattr(ru.View, "pair_evals", lambda *a, **k: 1 / 0)
    adv = rec.reuse.contrast(a, b, split="search", metric="acc")
    assert adv.outcome == "error"


def test_feature_switches(store_path):
    r = Recorder(store_path, mode="reuse", reuse=["contrast"])
    a = r.artifact("a")
    assert r.reuse.parent_select(metric="acc").outcome == "denied"
    assert r.reuse.contrast(a, a, metric="acc").ok
    r.close()

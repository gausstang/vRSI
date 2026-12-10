import random

import pytest

from vrsi import Recorder


def _items(n):
    return ["i%d" % i for i in range(n)]


def _better(base, rng, p_fix=0.4, p_break=0.0):
    return [(x and rng.random() >= p_break) or (not x and rng.random() < p_fix) for x in base]


@pytest.fixture
def setup(store_path):
    r = Recorder(store_path, run="e", holdout_budget=2, metrics=[{"name": "acc"}])
    rng = random.Random(0)
    S = r.item_index("search", _items(40))
    D = r.item_index("dev", _items(300))
    H = r.item_index("holdout", _items(200))
    a = r.artifact("A")
    b = r.artifact("B", parents=[a])
    return r, rng, S, D, H, a, b


def test_levels_progress(setup):
    r, rng, S, D, H, a, b = setup
    assert r.evidence(b, base=a, metric="acc").level is None
    base_s = [rng.random() < 0.5 for _ in range(40)]
    r.eval(a, S, base_s, metric="acc")
    r.eval(b, S, _better(base_s, rng), metric="acc")
    ev = r.evidence(b, base=a, metric="acc")
    assert ev.level == "E1" and "E2" in ev.reasons[0]
    base_d = [rng.random() < 0.5 for _ in range(300)]
    r.eval(a, D, base_d, metric="acc", seed=1)
    r.eval(b, D, _better(base_d, rng), metric="acc", seed=1)
    ev = r.evidence(b, base=a, metric="acc")
    assert ev.level == "E2" and ev.p < 0.05 and ev.ci[0] > 0 and ev.log_e > 0
    assert "E3" in ev.reasons[0]
    r.eval(a, D, base_d, metric="acc", seed=2)
    r.eval(b, D, _better(base_d, rng), metric="acc", seed=2)
    ev = r.evidence(b, base=a, metric="acc")
    assert ev.level == "E3" and ev.n == 600
    base_h = [rng.random() < 0.5 for _ in range(200)]
    r.eval(a, H, base_h, metric="acc")
    r.eval(b, H, _better(base_h, rng), metric="acc")
    ev = r.evidence(b, base=a, metric="acc")
    assert ev.level == "E4", ev.reasons
    r.close()


def test_no_gain_stays_low(setup):
    r, rng, S, D, H, a, b = setup
    base = [rng.random() < 0.5 for _ in range(300)]
    r.eval(a, D, base, metric="acc", seed=1)
    r.eval(b, D, base, metric="acc", seed=1)
    ev = r.evidence(b, base=a, metric="acc")
    assert ev.level == "E0" and ev.effect == 0
    r.close()


def test_holdout_overuse_caps_at_e3(setup):
    r, rng, S, D, H, a, b = setup
    base_d = [rng.random() < 0.5 for _ in range(300)]
    base_h = [rng.random() < 0.5 for _ in range(200)]
    r.eval(a, D, base_d, metric="acc", seed=1)
    r.eval(a, D, base_d, metric="acc", seed=2)
    r.eval(a, H, base_h, metric="acc")
    for k in range(3):  # three other candidates probe the holdout first
        c = r.artifact("C%d" % k, parents=[a])
        r.eval(c, H, base_h, metric="acc")
    for s in (1, 2):
        r.eval(b, D, _better(base_d, rng), metric="acc", seed=s)
    r.eval(b, H, _better(base_h, rng), metric="acc")
    ev = r.evidence(b, base=a, metric="acc")
    assert ev.level == "E3" and "beyond budget" in ev.reasons[0]
    r.close()


def test_lower_is_better_continuous(store_path):
    r = Recorder(store_path, metrics=[{"name": "loss", "lower_is_better": True, "score_type": "continuous"}])
    rng = random.Random(1)
    D = r.item_index("dev", _items(200))
    a, b = r.artifact("a"), r.artifact("b")
    base = [rng.uniform(1, 2) for _ in range(200)]
    r.eval(a, D, base, metric="loss", seed=1)
    r.eval(b, D, [x - 0.1 + rng.gauss(0, 0.05) for x in base], metric="loss", seed=1)
    ev = r.evidence(b, base=a, metric="loss")
    assert ev.level == "E2" and ev.effect > 0.05
    r.close()


def test_minibatch_gain_contradicted_by_dev(store_path):
    r = Recorder(store_path, run="c", metrics=[{"name": "acc"}])
    S = r.item_index("search", _items(3))
    D = r.item_index("dev", _items(50))
    a = r.artifact("A")
    b = r.artifact("B", parents=[a])
    r.eval(a, S, [False, False, True], metric="acc")
    r.eval(b, S, [True, False, True], metric="acc")
    assert r.evidence(b, base=a, metric="acc").level == "E1"
    r.eval(a, D, [i < 30 for i in range(50)], metric="acc")
    r.eval(b, D, [i < 20 for i in range(50)], metric="acc")
    ev = r.evidence(b, base=a, metric="acc")
    assert ev.level == "E0" and ev.contradicted and ev.split == "dev" and ev.effect < 0
    assert "contradicted" in ev.reasons[0] and ev.to_dict()["contradicted"] is True
    assert r.decide(b, "accept", base=a, metric="acc") is None
    assert "evidence" not in r.view.decisions[r.run][-1]


def test_exact_metric_single_instance(store_path):
    r = Recorder(store_path, run="x", metrics=[{"name": "s", "score_type": "continuous", "exact": True}])
    D = r.item_index("dev", ["only"])
    a = r.artifact("A")
    b = r.artifact("B", parents=[a])
    c = r.artifact("C", parents=[a])
    r.eval(a, D, [1.5], metric="s")
    r.eval(b, D, [2.0], metric="s")
    r.eval(c, D, [1.5], metric="s")
    r.decide(b, "accept", base=a, metric="s", family="f", members=[b, c])
    ev = r.evidence(b, base=a, metric="s")
    assert ev.level == "E2" and ev.exact and ev.p is None and ev.p_adj is None
    assert "exact" in ev.reasons[0]
    assert r.evidence(c, base=a, metric="s").level == "E0"
    # the same data without the declaration cannot pass E1
    r.close()
    r2 = Recorder(store_path, run="y", metrics=[{"name": "s", "score_type": "continuous"}])
    D2 = r2.item_index("dev", ["only"])
    a2, b2 = r2.artifact("A"), r2.artifact("B")
    r2.eval(a2, D2, [1.5], metric="s")
    r2.eval(b2, D2, [2.0], metric="s")
    assert r2.evidence(b2, base=a2, metric="s").level == "E1"

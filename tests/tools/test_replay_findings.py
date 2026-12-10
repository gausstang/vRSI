"""Regression tests for issues found by replaying the paper 1.0 runs (tools/replay/)."""
import random

import pytest

from vrsi import Recorder
from vrsi.core.stats import bh, sign_test


def test_bh_matches_reference_and_family_size():
    p = [0.001, 0.02, 0.04, 0.3, 1.0]
    assert list(bh(p, 0.10)) == [0, 1, 2]
    # proposals that produced no candidate count as p = 1 and enlarge the family
    assert list(bh([0.015, 0.03], 0.10)) == [0, 1]
    assert list(bh([0.015, 0.03], 0.10, family_size=8)) == []
    assert list(bh([0.012, 0.03], 0.10, family_size=8)) == [0]
    with pytest.raises(ValueError):
        bh([0.1, 0.2], family_size=1)
    assert list(bh([], 0.1)) == []


def test_bh_equals_rsi_agent_gate():
    # reference implementation from rsi-agent agent_rsi/gate.py (paper 1.0)
    def ref(pvals, q):
        k = len(pvals)
        order = sorted(range(k), key=lambda i: pvals[i])
        cut = 0
        for rank, i in enumerate(order, 1):
            if pvals[i] <= rank / k * q:
                cut = rank
        return sorted(order[:cut])
    rng = random.Random(7)
    for _ in range(2000):
        n = rng.randint(1, 9)
        ps = [sign_test(rng.randint(0, 20), rng.randint(0, 30)) for _ in range(n)]
        assert list(bh(ps, 0.1)) == ref(ps, 0.1)


def test_decision_stats_describe_one_index(store_path):
    """A candidate re-evaluated on a new item draw: the stats record of the decision must
    hold the comparison on the index it names, not replicates merged across draws."""
    r = Recorder(store_path, run="d", metrics=[{"name": "acc"}])
    a = r.artifact("A")
    b = r.artifact("B", parents=[a])
    rng = random.Random(1)
    last = None
    for seed in (1, 2):
        idx = r.item_index("dev", ["s%d_i%d" % (seed, i) for i in range(200)])
        base = [rng.random() < 0.5 for _ in range(200)]
        cand = [x or rng.random() < 0.3 for x in base]
        r.eval(a, idx, base, metric="acc", seed=seed)
        r.eval(b, idx, cand, metric="acc", seed=seed)
        last = (idx, base, cand)
    r.decide(b, "accept", base=a, metric="acc")
    assert r.evidence(b, base=a, metric="acc").level == "E3"
    v = r.view
    dec = v.decisions["d"][-1]
    st = v.stats[dec["stats"]]
    idx, base, cand = last
    assert st["index"] == idx.id
    assert st["n01"] == sum(1 for x, y in zip(base, cand) if y and not x)
    assert st["n10"] == 0 and st["n"] == 200
    assert len(st["evals"]) == 2  # the base evaluation and the candidate evaluation
    r.close()


def test_bh_adjust_agrees_with_bh():
    from vrsi.core.stats import bh_adjust
    rng = random.Random(3)
    for _ in range(2000):
        n = rng.randint(1, 9)
        size = n + rng.randint(0, 3)
        ps = [sign_test(rng.randint(0, 20), rng.randint(0, 30)) for _ in range(n)]
        adj = bh_adjust(ps, size)
        for q in (0.05, 0.1):
            assert [i for i in range(n) if adj[i] <= q] == list(bh(ps, q, family_size=size))
        assert all(a >= p for a, p in zip(adj, ps))


def _round(r, rng, idx_name, n_cands, fix):
    idx = r.item_index("dev", ["%s_%d" % (idx_name, i) for i in range(200)])
    base = [rng.random() < 0.5 for _ in range(200)]
    return idx, base, [[x or rng.random() < f for x in base] for f in fix[:n_cands]]


def test_family_lowers_evidence_and_is_recorded(store_path):
    r = Recorder(store_path, run="f", metrics=[{"name": "acc"}], interpret=True)
    a = r.artifact("A")
    idx = r.item_index("dev", ["q%d" % i for i in range(200)])
    base = [i % 2 == 0 for i in range(200)]
    r.eval(a, idx, base, metric="acc", seed=1)
    # candidate 0 fixes 6 items and breaks 1: one-sided sign test p = 8/128 = 0.0625
    c0 = list(base)
    for i in (1, 3, 5, 7, 9, 11):
        c0[i] = True
    c0[0] = False
    arts = []
    for j, c in enumerate([c0, base, base]):
        h = r.artifact("C%d" % j, parents=[a])
        r.eval(h, idx, c, metric="acc", seed=1)
        arts.append(h)
    single = r.evidence(arts[0], base=a, metric="acc", alpha=0.1)
    assert single.level == "E2" and single.p == 0.0625
    ev = r.decide(arts[0], "reject", base=a, metric="acc", alpha=0.1,
                  family="r1", members=arts, family_size=8)
    assert ev.p_adj == 0.5 and ev.level == "E1" and "multiplicity" in ev.reasons[-1]
    dec = r.view.decisions["f"][-1]
    assert dec["family"] == "r1" and dec["family_size"] == 8 and dec["p_adj"] == 0.5
    assert dec["evidence"] == "E1"
    with pytest.raises(ValueError):
        r.decide(arts[0], "reject", base=a, metric="acc", family="r1", members=arts, family_size=2)
    r.close()


def test_family_of_one_equals_single_test(store_path):
    r = Recorder(store_path, run="g", metrics=[{"name": "acc"}])
    rng = random.Random(9)
    a = r.artifact("A")
    idx, base, cands = _round(r, rng, "r1", 1, [0.4])
    r.eval(a, idx, base, metric="acc", seed=1)
    b = r.artifact("B", parents=[a])
    r.eval(b, idx, cands[0], metric="acc", seed=1)
    assert r.decide(b, "accept", base=a, metric="acc", family="r1") is None
    ev = r.evidence(b, base=a, metric="acc", p_adj=r.view.decisions["g"][-1]["p_adj"])
    assert ev.level == "E2" and abs(ev.p_adj - ev.p) < 1e-15
    r.close()

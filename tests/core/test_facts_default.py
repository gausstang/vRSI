"""vRSI records and shows facts; evidence levels are an opt-in interpretation."""

import json
import re

from vrsi import Recorder, Store
from vrsi.cli.main import INTERP_NOTE
from vrsi.core.facts import INTERPRETATION_NOTE, facts_for
from vrsi.core.view import View
from vrsi.dashboard.server import render_report
from vrsi.dashboard.summary import overview, summarize

LEVEL = re.compile(r'"E[0-4]"')


def _loop(path, **kw):
    """Dev gain selected on dev (+15 of 100), holdout flat (20 gained, 22 lost)."""
    with Recorder(path, run="r", metrics=[{"name": "acc"}], **kw) as rec:
        dev = rec.item_index("dev", ["d%d" % i for i in range(100)])
        hold = rec.item_index("holdout", ["h%d" % i for i in range(150)])
        start = rec.artifact("start", kind="prompt")
        best = rec.artifact("best", kind="prompt", parents=[start])
        rec.eval(start, dev, [i < 42 for i in range(100)], metric="acc")
        rec.eval(best, dev, [i < 66 and not 33 <= i < 42 for i in range(100)], metric="acc")
        rec.eval(start, hold, [i < 62 for i in range(150)], metric="acc")
        rec.eval(best, hold, [22 <= i < 82 for i in range(150)], metric="acc")
        rec.decide(best, "accept", base=start, metric="acc", family="s1", members=[best])
    return start, best


def test_log_holds_no_evidence_level_by_default(store_path, tmp_path):
    _loop(store_path)
    decs = list(Store(store_path).records(types=("decision",)))
    assert decs and all("evidence" not in d for d in decs)
    assert all("stats" in d and "p_adj" in d for d in decs)  # the facts are still recorded
    other = str(tmp_path / "on")
    _loop(other, interpret=True)
    assert [d["evidence"] for d in Store(other).records(types=("decision",))] == ["E2"]


def test_summary_default_is_facts_only_with_splits_side_by_side(store_path):
    start, best = _loop(store_path)
    st = Store(store_path)
    s, o = summarize(st), overview(st)
    text = json.dumps([s, o])
    assert "evidence" not in text and "interpretation" not in text and "weak" not in text
    assert not LEVEL.search(text)
    row = s["decisions"][0]
    dev, hold = row["by_split"]["dev"], row["by_split"]["holdout"]
    assert (dev["n"], dev["gained"], dev["lost"]) == (100, 24, 9) and abs(dev["effect"] - 0.15) < 1e-12
    assert (hold["n"], hold["gained"], hold["lost"]) == (150, 20, 22) and hold["effect"] < 0
    assert dev["p"] < 0.01 < 0.5 < hold["p"]
    cmp = s["start_vs_latest"]
    assert (cmp["start"], cmp["latest"]) == (start, best)
    assert [(f["split"], f["paired"], f["gained"], f["lost"]) for f in cmp["splits"]] == [
        ("dev", True, 24, 9), ("holdout", True, 20, 22)]
    assert (cmp["splits"][0]["base_mean"], cmp["splits"][0]["cand_mean"]) == (0.42, 0.57)
    g = o["groups"][0]
    assert (g["accepts"], g["rejects"], g["holds"]) == (1, 0, 0) and "accept_levels" not in g


def test_interpretation_is_opt_in_and_labelled(store_path):
    _loop(store_path)
    st = Store(store_path)
    s, o = summarize(st, interpret=True), overview(st, interpret=True)
    assert s["interpretation"] == o["interpretation"] and s["interpretation"]["by"] == "vrsi"
    assert s["interpretation"]["note"] == INTERPRETATION_NOTE == INTERP_NOTE
    row = s["decisions"][0]
    assert row["evidence"] == "E2" and "evidence_recorded" not in row  # computed, not stored
    assert row["by_split"]["holdout"]["lost"] == 22  # the facts stay next to it
    assert o["totals"]["accept_levels"]["E2"] == 1 and o["weak_below"] == "E2"


def test_start_vs_latest_without_accept_or_pair(store_path):
    with Recorder(store_path, run="r", metrics=[{"name": "acc"}]) as rec:
        dev = rec.item_index("dev", ["a", "b"])
        a = rec.artifact("a", kind="prompt")
        rec.eval(a, dev, [True, False], metric="acc")
    cmp = summarize(Store(store_path))["start_vs_latest"]
    assert cmp["latest"] is None
    assert len(cmp["splits"][0].pop("evals")) == 1 and cmp["splits"][0].pop("src") == ["obs"]
    assert cmp["splits"] == [{"split": "dev", "paired": False, "base_mean": 0.5, "cand_mean": None,
                              "n_base": 2, "n_cand": None}]


def test_facts_for_and_recorder_facts(store_path):
    start, best = _loop(store_path)
    v = View.load(Store(store_path))
    f = facts_for(v, "r", best, start, "acc")
    assert [x["split"] for x in f["splits"]] == ["dev", "holdout"] and "level" not in json.dumps(f)
    r = Recorder(store_path, run="r")
    assert r.facts(best, base=start, metric="acc")["splits"] == f["splits"]
    r.close()


def test_report_carries_levels_only_on_request(store_path):
    _loop(store_path)
    st = Store(store_path)

    def payload(html):
        return json.loads(re.search(r'id="vrsi-data">(.*?)</script>', html, re.S).group(1).replace("<\\/", "</"))

    plain = render_report(st)
    assert "data-default-interpret" not in plain.split("<body>")[0]
    p = payload(plain)
    assert "interpretation" not in p["overview"] and "interpretation" not in p["summary"]
    assert not LEVEL.search(json.dumps(p))
    full = render_report(st, interpret=True)
    assert 'data-default-interpret="1"' in full.split("<body>")[0]
    assert payload(full)["summary"]["decisions"][0]["evidence"] == "E2"

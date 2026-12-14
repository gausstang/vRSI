"""A paired comparison of two evaluations whose ``evaluator`` fields differ is shown with a warning.

The warning is display only: the statistics, the recorded decision and the ``stats`` record are the
same as when both evaluations name one evaluator.
"""
import json

import pytest

from vrsi import Recorder, Store
from vrsi.cli.main import main
from vrsi.core.facts import facts_for
from vrsi.core.items import item_tracks
from vrsi.core.view import View
from vrsi.dashboard.server import render_report
from vrsi.dashboard.summary import summarize
from vrsi.interpret.evidence import evidence_for

B = [False, False, True, True, False, True, False, False]
C = [True, True, True, False, True, True, True, False]


def _loop(path, base_judge, cand_judge):
    with Recorder(path, run="r", metrics=[{"name": "acc"}]) as r:
        ix = r.item_index("dev", ["q%d" % i for i in range(8)], public=True)
        base = r.artifact("base", kind="prompt")
        r.eval(base, ix, B, metric="acc", evaluator=base_judge)
        cand = r.artifact("cand", kind="prompt", parents=[base])
        r.eval(cand, ix, C, metric="acc", evaluator=cand_judge)
        r.decide(cand, "accept", base=base, metric="acc")
    return path, base, cand


@pytest.fixture
def mixed(tmp_path):
    return _loop(str(tmp_path / "mixed"), "judge-v1", "judge-v2")


@pytest.fixture
def same(tmp_path):
    return _loop(str(tmp_path / "same"), "judge-v1", "judge-v1")


def _stats(path):
    st = Store(path)
    return [{k: v for k, v in rec.items() if k in ("n", "n01", "n10", "sum_d", "sum_d2", "split", "log_e")}
            for rec in st.records(types=("stats",))]


def test_facts_name_both_evaluators(mixed, same):
    for path, differs, judges in ((mixed[0], True, ["judge-v1", "judge-v2"]), (same[0], False, ["judge-v1"] * 2)):
        _p, base, cand = mixed if path == mixed[0] else same
        f = facts_for(View.load(Store(path)), "r", cand, base, "acc")["splits"][0]
        assert f["evaluators"] == judges and f["evaluator_differs"] is differs


def test_warning_changes_no_number_and_no_decision(mixed, same):
    views = [View.load(Store(p)) for p, _b, _c in (mixed, same)]
    facts = [facts_for(v, "r", c, b, "acc")["splits"][0] for v, (_p, b, c) in zip(views, (mixed, same))]
    keep = ("n", "base_mean", "cand_mean", "effect", "gained", "lost", "p", "ci", "pairs")
    assert [{k: f[k] for k in keep} for f in facts] == [{k: facts[1][k] for k in keep}] * 2
    assert _stats(mixed[0]) == _stats(same[0]) and _stats(mixed[0])
    assert [v.decisions["r"][0]["verdict"] for v in views] == ["accept", "accept"]
    levels = [evidence_for(v, "r", c, b, "acc").level for v, (_p, b, c) in zip(views, (mixed, same))]
    assert levels[0] == levels[1]


def test_compare_warns_on_stderr_and_keeps_stdout_json(mixed, same, capsys):
    path, base, cand = mixed
    assert main(["compare", path, "--cand", cand, "--base", base, "--metric", "acc"]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)["splits"][0]["evaluator_differs"] is True
    assert out.err.strip() == ("warning: split dev: the base and the candidate were scored by different evaluators "
                               "(base: judge-v1, candidate: judge-v2); the numbers are computed from the records "
                               "as they are")
    path, base, cand = same
    assert main(["compare", path, "--cand", cand, "--base", base, "--metric", "acc"]) == 0
    assert capsys.readouterr().err == ""


def test_items_mark_the_comparison(mixed, same, capsys):
    t = item_tracks(View.load(Store(mixed[0])), "r", "dev", "acc")
    assert [e["evaluator"] for e in t["evals"]] == ["judge-v1", "judge-v2"]
    assert t["steps"][0]["evaluator_differs"] is True
    assert main(["items", mixed[0], "--metric", "acc"]) == 0
    out = capsys.readouterr().out
    assert "evaluator judge-v2" in out
    assert "      warning: scored by a different evaluator than #1 (judge-v1); the comparison is shown as recorded" in out
    assert main(["items", same[0], "--metric", "acc"]) == 0
    assert "different evaluator" not in capsys.readouterr().out


def test_items_warn_on_the_attempt_it_follows(tmp_path, capsys):
    path = str(tmp_path / "s")
    with Recorder(path, run="r", metrics=[{"name": "acc"}]) as r:
        ix = r.item_index("dev", ["a", "b", "c"], public=True)
        m = r.artifact("m", kind="weights")
        first = r.eval(m, ix, [True, False, False], metric="acc", attempt=1, evaluator="exact-match")
        r.eval(m, ix, [True, True, False], metric="acc", attempt=2, after=first, evaluator="llm-judge")
    t = item_tracks(View.load(Store(path)), "r", "dev", "acc")
    assert t["evals"][1]["since"]["evaluator_differs"] is True
    assert main(["items", path, "--metric", "acc"]) == 0
    assert "than #1 (exact-match)" in capsys.readouterr().out


def test_dashboard_data_and_report_carry_the_flag(mixed):
    st = Store(mixed[0])
    s = summarize(st, "r", "dev", "acc")
    assert s["decisions"][0]["by_split"]["dev"]["evaluator_differs"] is True
    assert s["start_vs_latest"]["splits"][0]["evaluators"] == ["judge-v1", "judge-v2"]
    assert s["items"]["steps"][0]["evaluator_differs"] is True
    html = render_report(st, "r", "dev", "acc")
    for box in ("cmp-evwarn", "decisions-evwarn", "items-evwarn"):  # the page has a place for each warning
        assert 'id="%s"' % box in html

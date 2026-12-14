"""The same item across evaluations (:mod:`vrsi.core.items`), its command and its place in the summary."""
import json

import pytest

from vrsi import Recorder, Store
from vrsi.cli.main import main
from vrsi.core.ids import content_hash
from vrsi.core.items import PATHS, item_tracks
from vrsi.core.trace import LogIndex, trace
from vrsi.core.view import View
from vrsi.dashboard.server import render_report
from vrsi.dashboard.summary import summarize

B = [bool(int(c)) for c in "00011100"]
C = [bool(int(c)) for c in "11010101"]


@pytest.fixture
def loop(store_path):
    """base evaluated twice (the second time on three items only), then a child, accepted."""
    with Recorder(store_path, run="r", metrics=[{"name": "acc"}]) as r:
        ix = r.item_index("dev", ["q%d" % i for i in range(8)], public=True)
        base = r.artifact("base", kind="prompt")
        ids = [r.eval(base, ix, B, metric="acc"),
               r.eval(base, ix, {"q0": True, "q1": False, "q3": False}, metric="acc")]
        cand = r.artifact("cand", kind="prompt", parents=[base], label="child")
        ids.append(r.eval(cand, ix, C, metric="acc"))
        r.decide(cand, "accept", base=base)
        other = r.artifact("other", kind="prompt")  # not an ancestor of anything
        ids.append(r.eval(other, ix, [True] * 8, metric="acc"))
    return store_path, base, cand, ids


def test_rows_follow_the_recorded_results(loop):
    path, base, cand, ids = loop
    t = item_tracks(View.load(Store(path)), "r", "dev", "acc", lineage=cand)
    assert [e["id"] for e in t["evals"]] == ids[:3] and t["evals_total"] == 3
    assert [e["again"] for e in t["evals"]] == [False, True, False]
    assert "verdict" not in t["evals"][0] and t["evals"][2]["verdict"] == "accept"
    assert t["evals"][2]["label"] == "child" and t["evals"][1]["evaluated"] == 3
    rows = {r["item"]: r for r in t["items"]}
    assert rows["q0"]["results"] == [0, 1, 1] and rows["q0"]["path"] == "wrong_right"
    assert rows["q2"]["results"] == [0, None, 0] and rows["q2"]["path"] == "wrong"
    assert rows["q3"]["results"] == [1, 0, 1] and rows["q3"]["path"] == "right_back"
    assert rows["q4"]["path"] == "right_wrong" and rows["q5"]["path"] == "right"
    assert t["paths"] == {"wrong_right": 3, "right_wrong": 1, "right_back": 1, "wrong_back": 0,
                          "right": 1, "wrong": 2, "none": 0}
    assert sum(t["paths"].values()) == t["items_total"] == 8 and set(t["paths"]) == set(PATHS)
    # between two evaluations: only the items both have a result for
    assert t["steps"] == [{"both": 3, "up": 1, "down": 1, "evaluator_differs": False},
                          {"both": 3, "up": 2, "down": 0, "evaluator_differs": False}]


def test_every_column_is_one_log_line(loop):
    path, _base, _cand, ids = loop
    st = Store(path)
    view = View.load(st)
    t = item_tracks(view, "r", "dev", "acc")
    assert [e["id"] for e in t["evals"]] == ids
    nodes = trace(view, LogIndex(st), ids)["nodes"]
    for e in t["evals"]:
        assert nodes[e["id"]]["seq"] == e["seq"] and nodes[e["id"]]["check"]["ok"]


def test_filters_and_limits(loop):
    path, base, _cand, ids = loop
    view = View.load(Store(path))
    t = item_tracks(view, "r", "dev", "acc", lineage=base, path="wrong_right")
    assert [r["item"] for r in t["items"]] == ["q0"] and t["items_matching"] == 1 and t["items_total"] == 8
    t = item_tracks(view, "r", "dev", "acc", item="q3", max_evals=2)
    assert [e["id"] for e in t["evals"]] == ids[2:] and t["evals_total"] == 4
    assert [r["results"] for r in t["items"]] == [[1, 1]]
    t = item_tracks(view, "r", "dev", "acc", max_items=3)
    assert len(t["items"]) == 3 and t["items_matching"] == 8
    assert len(item_tracks(view, "r", "dev", "acc", max_items=0, max_evals=0)["items"]) == 8
    assert item_tracks(view, "r", "holdout", "acc")["evals"] == []
    for bad in ({"path": "better"}, {"lineage": "sha256:" + "0" * 64}, {"max_evals": -1}, {"max_items": -1}):
        with pytest.raises(ValueError):
            item_tracks(view, "r", "dev", "acc", **bad)


def test_items_are_matched_by_id_across_indexes(store_path):
    with Recorder(store_path, run="r", metrics=[{"name": "acc"}]) as r:
        a = r.artifact("a", kind="prompt")
        first = r.item_index("dev", ["x", "y", "w"], public=True)
        r.eval(a, first, [False, True, True], metric="acc")
        r.eval(a, r.item_index("dev", ["z", "x"], public=True), [True, True], metric="acc")
    view = View.load(Store(store_path))
    # the Recorder refuses a repeated id, the format does not: a log from another writer may hold one
    view.indexes[first.id]["items"][2] = "x"
    t = item_tracks(view, "r", "dev", "acc")
    rows = [(r["item"], r.get("nth"), r["results"], r["path"]) for r in t["items"]]
    assert rows == [("x", None, [0, 1], "wrong_right"), ("y", None, [1, None], "right"),
                    ("x", 1, [1, None], "right"), ("z", None, [None, 1], "right")]
    assert t["steps"] == [{"both": 1, "up": 1, "down": 0, "evaluator_differs": False}]


def test_counts_and_scores_are_shown_as_recorded_without_groups(store_path):
    with Recorder(store_path, run="r", metrics=[{"name": "m"}]) as r:
        ix = r.item_index("dev", ["a", "b", "c"], public=True)
        art = r.artifact("a", kind="prompt")
        r.eval(art, ix, [1, 4, 2], metric="m", k=4)
        r.eval(art, ix, [2, 2, 1], metric="m", k=2)   # 2/2 > 1/4, 2/2 = 4/4, 1/2 = 2/4
        r.eval(art, ix, [0.5, 0.25, 0.5], metric="m")
    t = item_tracks(View.load(Store(store_path)), "r", "dev", "m")
    assert [e["kind"] for e in t["evals"]] == ["counts", "counts", "scores"] and t["paths"] is None
    assert [r["results"] for r in t["items"]] == [[1, 2, 0.5], [4, 2, 0.25], [2, 1, 0.5]]
    assert all("path" not in r for r in t["items"])
    assert t["steps"] == [{"both": 3, "up": 1, "down": 0, "evaluator_differs": False},
                          {"both": 3, "up": 0, "down": 2, "evaluator_differs": False}]


def test_command(loop, capsys):
    path, base, cand, ids = loop
    assert main(["items", path, "--metric", "acc", "--lineage", cand]) == 0
    out = capsys.readouterr().out
    assert "evaluations, oldest first (3 of 3 recorded):" in out and ids[1] in out
    assert "same candidate as the evaluation before  against #1: 1 up, 1 down, of 3 in both" in out
    assert "      3  wrong first, right last  [wrong_right]" in out
    assert "      3  q3  1 0 1  right first and last, wrong in between" in out
    assert "      2  q2  0 . 0  wrong every time" in out
    assert main(["items", path, "--metric", "acc", "--path", "right_wrong", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["items_matching"] == len(data["items"]) and all(r["path"] == "right_wrong" for r in data["items"])
    assert main(["items", path, "--metric", "acc", "--split", "holdout"]) == 0
    assert "no evaluation recorded for this split and metric" in capsys.readouterr().out
    assert main(["items", path, "--metric", "acc", "--lineage", "sha256:00"]) == 3
    assert main(["items", path, "--metric", "acc", "--evals", "-1"]) == 3
    assert "0 or more" in capsys.readouterr().err


def test_summary_and_offline_report_carry_the_view(loop):
    path, _base, _cand, ids = loop
    st = Store(path)
    s = summarize(st, "r", "dev", "acc")
    assert [e["id"] for e in s["items"]["evals"]] == ids and s["items"]["paths"]["wrong_right"] == 5
    html = render_report(st, "r", "dev", "acc")
    data = json.loads(html.split('id="vrsi-data">')[1].split("</script>")[0].replace("<\\/", "</"))
    assert data["summary"]["items"] == json.loads(json.dumps(s["items"]))
    assert set(ids) <= set(data["trace"]["nodes"])  # each column opens offline


# ------------------------------------------------------------ a later attempt after feedback
@pytest.fixture
def retry(store_path):
    """One model answers four items, is shown a hint on two of the three it got wrong, and answers those three again."""
    with Recorder(store_path, run="r", metrics=[{"name": "acc"}]) as r:
        ix = r.item_index("dev", ["a", "b", "c", "d"], public=True)
        m = r.artifact("m", kind="weights")
        first = r.eval(m, ix, [True, False, False, False], metric="acc", attempt=1)
        second = r.eval(m, ix, {"b": True, "c": False, "d": True}, metric="acc", attempt=2, after=first,
                        feedback="hint", hints={"c": "try x", "b": "look at y"})
    return store_path, first, second


def test_a_later_attempt_is_shown_with_what_preceded_it(retry):
    path, first, second = retry
    st = Store(path)
    view = View.load(st)
    t = item_tracks(view, "r", "dev", "acc")
    one, two = t["evals"]
    assert one["attempt"] == 1 and "after" not in one and "feedback" not in one and "since" not in one
    assert (two["attempt"], two["after"], two["feedback"]) == (2, first, "hint")
    assert two["since"] == {"col": 0, "both": 3, "up": 2, "down": 0, "evaluator_differs": False}
    rows = {r["item"]: r for r in t["items"]}
    assert "shown" not in rows["a"] and "shown" not in rows["d"]  # d answered again without a hint
    assert rows["b"]["shown"] == [[1, content_hash(b"look at y")]]
    assert rows["c"]["shown"] == [[1, content_hash(b"try x")]] and rows["c"]["path"] == "wrong"
    assert rows["b"]["path"] == "wrong_right"
    # the attempt it follows is one step away in the trace
    node = trace(view, LogIndex(st), [second])["nodes"][second]
    assert ("previous_attempt", first) in [(i["role"], i["id"]) for i in node["inputs"]]
    # cut off from the attempt it follows: the fact stays, the comparison is not made up
    only = item_tracks(view, "r", "dev", "acc", max_evals=1)["evals"][0]
    assert only["after"] == first and "since" not in only


def test_command_shows_attempts(retry, capsys):
    path, _first, _second = retry
    assert main(["items", path, "--metric", "acc"]) == 0
    out = capsys.readouterr().out
    assert "attempt 2  shown before it: hint  since the attempt it follows, #1: 2 up, 0 down, of 3 in both" in out
    assert "      1  b  0 1*  wrong first, right last" in out and "      3  d  0 1  wrong first, right last" in out


def test_private_hints_and_hints_without_content(store_path):
    with Recorder(store_path, run="r", metrics=[{"name": "acc"}]) as r:
        ix = r.item_index("dev", ["a", "b"], public=True)
        m = r.artifact("m", kind="weights")
        first = r.eval(m, ix, [False, False], metric="acc")
        r.eval(m, ix, [True, False], metric="acc", attempt=2, after=first, feedback="error",
               hints={"a": b"Traceback of a user"}, private_hints=True)
        r.eval(m, ix, [True, True], metric="acc", attempt=3, feedback="verdict")  # kind only, no items named
        with pytest.raises(ValueError):
            r.eval(m, ix, [True, True], metric="acc", attempt=2, hints={"a": "x"})
        with pytest.raises(KeyError):
            r.eval(m, ix, [True, True], metric="acc", attempt=2, feedback="hint", hints={"zz": "x"})
    st = Store(store_path)
    assert st.verify().ok
    recs = [x for x in st.records(types=("eval",))]
    assert recs[1]["pd"] == "pseudo" and recs[1]["feedback"]["hints"][0].startswith("hmac:")
    assert recs[2]["feedback"] == {"kind": "verdict"} and recs[2]["pd"] == "none"
    t = item_tracks(View.load(st), "r", "dev", "acc")
    assert [e.get("feedback") for e in t["evals"]] == [None, "error", "verdict"]
    assert [r.get("shown") for r in t["items"]] == [[[1, recs[1]["feedback"]["hints"][0]]], None]

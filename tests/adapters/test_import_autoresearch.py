"""Importer for the experiment logs of autoresearch-style loops: ``results.tsv`` of
karpathy/autoresearch and ``.auto/log.jsonl`` of pi-autoresearch."""
import json
import os

import pytest

from vrsi import Recorder, Store
from vrsi.adapters import autoresearch
from vrsi.cli.main import main
from vrsi.core.ids import content_hash
from vrsi.core.view import View
from vrsi.sdk import declared
from vrsi.templates.resolve import BUILTIN

DATA = os.path.join(os.path.dirname(__file__), "data", "autoresearch")
TSV = os.path.join(DATA, "results.tsv")
JSONL = os.path.join(DATA, "log.jsonl")
HEADER = "commit\tval_bpb\tmemory_gb\tstatus\tdescription\n"


def _records(path, *types_):
    return [r for r in Store(path).records() if r["t"] in types_]


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return str(path)


def _commit(name):
    return content_hash(("autoresearch/commit %s" % name).encode())


def _import(store_path, path, run, **options):
    got = autoresearch.read_autoresearch(path, **options)
    with Recorder(store_path, run=run, source="imp", metrics=got["metrics"]) as rec:
        return got, autoresearch.record_autoresearch(rec, got)


# ------------------------------------------------------------------ results.tsv (karpathy/autoresearch)

def test_read_results_tsv():
    got = autoresearch.read_autoresearch(TSV)
    assert got["format"] == "tsv" and got["skipped"] == 0 and got["left_out"] == {}
    assert got["metrics"] == [{"name": "val_bpb", "lower_is_better": True, "score_type": "continuous"}]
    assert [(r["run"], r["commit"], r["value"], r["status"]) for r in got["rows"]] == [
        (1, "a1b2c3d", 0.9979, "keep"), (2, "b2c3d4e", 0.9932, "keep"),
        (3, "c3d4e5f", 1.005, "discard"), (4, "d4e5f6g", None, "crash")]  # a crash has no measurement
    assert got["rows"][1]["description"] == "increase LR to 0.04"
    assert all(r["segment"] == 0 and r["confidence"] is None and not r["ignored"] for r in got["rows"])


def test_results_tsv_of_a_real_session(store_path):
    # written by karpathy/autoresearch (commit 228791fb) driven by opencode 2.6.7, 2026-12-22
    path = os.path.join(DATA, "results_5070ti.tsv")
    with open(path, encoding="utf-8") as fh:
        raw = [line.rstrip("\n").split("\t") for line in fh][1:]
    assert len(raw) == 5 and all(len(cells) == 5 for cells in raw)
    got, out = _import(store_path, path, "ar")
    assert (got["skipped"], out) == (0, {"rows": 5, "artifacts": 5, "evals": 5, "accepted": 3, "rejected": 2,
                                         "compared": 4})
    assert Store(store_path).verify().ok
    evals = {e["artifact"]: e["scores"] for e in _records(store_path, "eval")}
    verdicts = {d["artifact"]: d["verdict"] for d in _records(store_path, "decision")}
    for commit, value, _memory, status, _text in raw:
        assert evals[_commit(commit)] == [float(value)]
        assert verdicts[_commit(commit)] == ("accept" if status == "keep" else "reject")
    # each experiment is compared with the one kept last before it: 2**16 and the larger batch both with 996b81f
    assert [x["parents"] for x in _records(store_path, "artifact")] == [
        [], [_commit("5d5ac55")], [_commit("fa0f56a")], [_commit("996b81f")], [_commit("996b81f")]]


def test_read_tsv_skips_what_is_not_an_experiment(tmp_path):
    rows = ["a1\t1.5\t1.0\tkeep\tbase", "a2\tfast\t1.0\tkeep\tno number", "a3\t1.4\t1.0\tmaybe\tunknown status",
            "a4\t1.3\tkeep\ttoo few cells", "", "a5\tnan\t1.0\tdiscard\tnot finite", "a6\toom\t0.0\tcrash\tno number needed",
            'a7\t1.2\t1.0\tdiscard\ta "quoted" word']
    got = autoresearch.read_autoresearch(_write(tmp_path / "results.tsv", HEADER + "\n".join(rows) + "\n"))
    assert [(r["run"], r["commit"], r["value"]) for r in got["rows"]] == [(1, "a1", 1.5), (2, "a6", None), (3, "a7", 1.2)]
    assert got["skipped"] == 4 and got["rows"][2]["description"] == 'a "quoted" word'


def test_read_tsv_metric_column_and_direction(tmp_path):
    path = _write(tmp_path / "r.tsv", "commit\tscore\taccuracy\tstatus\tdescription\nc1\t3\t0.5\tkeep\tbase\n")
    assert autoresearch.read_autoresearch(path)["metrics"][0] == {
        "name": "score", "lower_is_better": True, "score_type": "continuous"}
    got = autoresearch.read_autoresearch(path, metric="accuracy", higher_is_better=True)
    assert got["metrics"][0]["name"] == "accuracy" and got["metrics"][0]["lower_is_better"] is False
    assert got["rows"][0]["value"] == 0.5
    with pytest.raises(ValueError, match="no column f1"):
        autoresearch.read_autoresearch(path, metric="f1")
    odd = _write(tmp_path / "odd.tsv", "commit\tval loss (µ)\tstatus\tdescription\nc1\t3\tkeep\tbase\n")
    assert autoresearch.read_autoresearch(odd)["metrics"][0]["name"] == "val_loss____"
    strange = _write(tmp_path / "strange.tsv", "commit\t(µ)\tstatus\tdescription\nc1\t3\tkeep\tbase\n")
    assert autoresearch.read_autoresearch(strange)["metrics"][0]["name"] == "metric"  # no valid name can be made of it


def test_read_refuses(tmp_path):
    with pytest.raises(ValueError, match="cannot tell the format"):
        autoresearch.read_autoresearch(_write(tmp_path / "results.txt", HEADER))
    with pytest.raises(ValueError, match="no column status, description"):
        autoresearch.read_autoresearch(_write(tmp_path / "a.tsv", "commit\tval_bpb\nc1\t1.0\n"))
    with pytest.raises(ValueError, match="no column for the metric"):
        autoresearch.read_autoresearch(_write(tmp_path / "b.tsv", "commit\tstatus\tdescription\nc1\tkeep\tx\n"))
    with pytest.raises(ValueError, match="no autoresearch experiment"):
        autoresearch.read_autoresearch(_write(tmp_path / "c.tsv", HEADER))
    with pytest.raises(ValueError, match="no column commit"):
        autoresearch.read_autoresearch(_write(tmp_path / "d.tsv", ""))
    with pytest.raises(ValueError, match="names its metric and direction itself"):
        autoresearch.read_autoresearch(JSONL, metric="total_ms")
    with pytest.raises(ValueError, match="names its metric and direction itself"):
        autoresearch.read_autoresearch(JSONL, higher_is_better=True)


def test_record_results_tsv(store_path):
    got, out = _import(store_path, TSV, "ar")
    assert out == {"rows": 4, "artifacts": 4, "evals": 3, "accepted": 2, "rejected": 2, "compared": 2}
    assert Store(store_path).verify().ok
    assert {r["src"] for r in _records(store_path, "artifact", "item_index", "eval", "decision", "stats")} == {"imp"}
    a, b, c, d = (_commit(n) for n in ("a1b2c3d", "b2c3d4e", "c3d4e5f", "d4e5f6g"))
    arts = _records(store_path, "artifact")
    assert [x["hash"] for x in arts] == [a, b, c, d] and {x["kind"] for x in arts} == {"code"}
    # the parent is the experiment kept last before the row; the file does not state it
    assert [x["parents"] for x in arts] == [[], [a], [b], [b]]
    assert [x.get("inferred") for x in arts] == [None, ["parents"], ["parents"], ["parents"]]
    assert [x["label"] for x in arts] == ["commit a1b2c3d", "commit b2c3d4e", "commit c3d4e5f", "commit d4e5f6g"]
    (index,) = _records(store_path, "item_index")
    assert (index["split"], index["n"], index["items"]) == ("dev", 1, ["val_bpb segment 0"])
    evals = _records(store_path, "eval")
    assert [(e["artifact"], e["scores"], e["n"]) for e in evals] == [(a, [0.9979], 1), (b, [0.9932], 1), (c, [1.005], 1)]
    assert {e["evaluator"] for e in evals} == {"autoresearch/val_bpb"} and {e["metric"] for e in evals} == {"val_bpb"}
    decisions = _records(store_path, "decision")
    assert [(x["artifact"], x["verdict"], x.get("base"), x["reason"]) for x in decisions] == [
        (a, "accept", None, "run 1: keep"), (b, "accept", a, "run 2: keep"),
        (c, "reject", b, "run 3: discard"), (d, "reject", b, "run 4: crash")]
    assert {x["gate"] for x in decisions} == {autoresearch.GATE} and {x["by"] for x in decisions} == {"rsi"}
    assert ["stats" in x for x in decisions] == [False, True, True, False]  # no measurement of a crash to compare
    stats = _records(store_path, "stats")
    assert [(s["base"], s["cand"], s["n"]) for s in stats] == [(a, b, 1), (b, c, 1)]
    view = View.load(Store(store_path))
    assert view.lower_is_better("ar", "val_bpb")
    # val_bpb fell from a to b: a gain, because the metric is declared lower-is-better
    assert stats[0]["sum_d"] == pytest.approx(0.0047) and stats[1]["sum_d"] == pytest.approx(-0.0118)
    said = declared(view, "ar")
    assert [x["name"] for x in said["adapters"]] == ["autoresearch-log"] and said["adapters"][0]["via"] == "files"
    assert sorted(said["observes"]) == ["artifact", "decision", "eval"]
    assert got["skipped"] == 0


def test_descriptions_are_stored_only_on_request(store_path, tmp_path):
    _import(store_path, TSV, "plain")
    assert not any("LR" in json.dumps(r) for r in Store(store_path).records())
    got = autoresearch.read_autoresearch(_write(tmp_path / "r.tsv", HEADER + "c1\t1.0\t1.0\tkeep\t" + "x" * 300 + "\n"
                                                + "c2\t0.9\t1.0\tkeep\t\n"))
    with Recorder(store_path, run="told", source="imp", metrics=got["metrics"]) as rec:
        autoresearch.record_autoresearch(rec, got, descriptions=True)
    labels = [r["label"] for r in _records(store_path, "artifact") if r["run"] == "told"]
    assert labels == [("commit c1: " + "x" * 300)[:200], "commit c2"]  # cut to the label's limit; nothing to add


def test_record_needs_the_metrics_declared(store_path):
    got = autoresearch.read_autoresearch(TSV)
    with Recorder(store_path, run="undeclared", source="imp") as rec:
        with pytest.raises(ValueError, match="does not declare metric val_bpb as lower-is-better"):
            autoresearch.record_autoresearch(rec, got)
    wrong = [{"name": "val_bpb", "lower_is_better": False, "score_type": "continuous"}]
    with Recorder(store_path, run="wrong", source="imp", metrics=wrong) as rec:
        with pytest.raises(ValueError, match="does not declare metric val_bpb"):
            autoresearch.record_autoresearch(rec, got)
    assert _records(store_path, "artifact", "adapter", "eval", "decision") == []  # refused before anything is written


# ------------------------------------------------------------------ .auto/log.jsonl (pi-autoresearch)

def test_read_log_jsonl():
    got = autoresearch.read_autoresearch(JSONL)
    assert got["format"] == "jsonl" and got["skipped"] == 0
    assert got["left_out"] == {"hook lines": 1, "secondary metrics": ["compile_ms"]}
    assert got["metrics"] == [{"name": "total_ms", "lower_is_better": True, "score_type": "continuous"},
                              {"name": "ops_per_s", "lower_is_better": False, "score_type": "continuous"}]
    assert [(r["run"], r["commit"], r["value"], r["status"], r["segment"]) for r in got["rows"]] == [
        (1, "1a2b3c4", 40.7, "keep", 0), (2, "2b3c4d5", 38.2, "keep", 0), (3, "2b3c4d5", 42.1, "discard", 0),
        (4, "2b3c4d5", None, "crash", 0), (5, "2b3c4d5", 37.9, "checks_failed", 0), (6, "2b3c4d5", 38.4, "keep", 0),
        # a config line with resetBaseline false does not start a new segment; the next config line does
        (7, "3c4d5e6", 33.5, "keep", 0), (8, "3c4d5e6", 1510.0, "keep", 1), (9, "3c4d5e6", 1498.5, "discard", 1)]
    assert [r["confidence"] for r in got["rows"]] == [None, None, 1.47, 1.47, 1.47, 1.31, 2.92, None, None]
    assert [r["run"] for r in got["rows"] if r["ignored"]] == [2]  # run 7 was ignored, then taken back


def test_read_jsonl_older_lines_defaults_and_skips(tmp_path):
    lines = ['{"run": 1, "commit": "c1", "metric": 5, "status": "keep"}',  # before any config line: pi's defaults
             '{"type": "config", "metricName": "score", "bestDirection": "higher"}',
             '{"run": 2, "commit": "c2", "metric": 7.5, "status": "keep", "description": 7}',
             '{"run": 2, "commit": "c3", "metric": 8, "status": "keep"}', '{"run": true, "metric": 8, "status": "keep"}',
             '{"run": 3, "metric": "8", "status": "keep"}', '{"run": 4, "metric": 8}', '{"type": "ignore", "run": 99}',
             '{"type": "unignore", "run": "2"}', '[1]', 'x', '',
             '{"run": 5, "commit": 5, "metric": NaN, "status": "crash", "confidence": "high", "metrics": []}']
    got = autoresearch.read_autoresearch(_write(tmp_path / "log.jsonl", "\n".join(lines) + "\n"))
    assert [(r["run"], r["commit"], r["value"], r["metric"], r["lower"], r["segment"]) for r in got["rows"]] == [
        (1, "c1", 5.0, "metric", True, 0), (2, "c2", 7.5, "score", False, 1), (5, "", None, "score", False, 1)]
    assert got["skipped"] == 8 and got["left_out"] == {}
    assert got["rows"][1]["description"] == "" and got["rows"][2]["confidence"] is None
    conflict = ['{"type": "config", "metricName": "m", "bestDirection": "lower"}', '{"run": 1, "metric": 1, "status": "keep"}',
                '{"type": "config", "metricName": "m", "bestDirection": "higher"}', '{"run": 2, "metric": 2, "status": "keep"}']
    with pytest.raises(ValueError, match="lower-is-better in one part of the log and higher-is-better in another"):
        autoresearch.read_autoresearch(_write(tmp_path / "conflict.jsonl", "\n".join(conflict)))
    first = ['{"type": "config", "metricName": "m"}', '{"type": "config"}',
             '{"run": 1, "metric": 1, "status": "keep"}']  # config lines before the first run start no later segment
    assert autoresearch.read_autoresearch(_write(tmp_path / "first.jsonl", "\n".join(first)))["rows"][0]["segment"] == 0


def test_record_log_jsonl(store_path):
    _got, out = _import(store_path, JSONL, "pi")
    assert out == {"rows": 9, "artifacts": 7, "evals": 8, "accepted": 5, "rejected": 4, "compared": 5}
    assert Store(store_path).verify().ok
    c1, c2, c3 = (_commit(n) for n in ("1a2b3c4", "2b3c4d5", "3c4d5e6"))
    r3, r4, r5, r9 = (content_hash(("autoresearch/pi/run %d" % n).encode()) for n in (3, 4, 5, 9))
    arts = _records(store_path, "artifact")
    # pi-autoresearch commits only what it keeps: the commit in a row that was not kept is the one
    # the attempt started from, so such a row is named by its run number
    assert [x["hash"] for x in arts] == [c1, c2, r3, r4, r5, c3, r9]
    assert [x["parents"] for x in arts] == [[], [c1], [c2], [c2], [c2], [c2], [c3]]
    assert arts[2]["label"] == "run 3 (no commit of its own in the log)" and arts[5]["label"] == "commit 3c4d5e6"
    indexes = _records(store_path, "item_index")
    assert [i["items"] for i in indexes] == [["total_ms segment 0"], ["ops_per_s segment 1"]]
    evals = _records(store_path, "eval")
    assert [(e["artifact"], e["metric"], e["scores"]) for e in evals] == [
        (c1, "total_ms", [40.7]), (c2, "total_ms", [38.2]), (r3, "total_ms", [42.1]), (r5, "total_ms", [37.9]),
        (c2, "total_ms", [38.4]),  # run 6 measured the kept commit again: a second evaluation of the same artifact
        (c3, "total_ms", [33.5]), (c3, "ops_per_s", [1510.0]), (r9, "ops_per_s", [1498.5])]
    assert {e["evaluator"] for e in evals} == {"pi-autoresearch/total_ms", "pi-autoresearch/ops_per_s"}
    decisions = _records(store_path, "decision")
    assert [(x["artifact"], x["verdict"], x.get("base"), "stats" in x) for x in decisions] == [
        (c1, "accept", None, False), (c2, "accept", c1, True), (r3, "reject", c2, True), (r4, "reject", c2, False),
        (r5, "reject", c2, True), (c2, "accept", None, False), (c3, "accept", c2, True),
        (c3, "accept", None, False), (r9, "reject", c3, True)]
    assert [x["reason"] for x in decisions] == [
        "run 1: keep", "run 2: keep; later marked as ignored in the log",
        "run 3: discard; confidence 1.47 as computed by pi-autoresearch",
        "run 4: crash; confidence 1.47 as computed by pi-autoresearch",
        "run 5: checks_failed; confidence 1.47 as computed by pi-autoresearch",
        "run 6: keep; confidence 1.31 as computed by pi-autoresearch",
        "run 7: keep; confidence 2.92 as computed by pi-autoresearch", "run 8: keep", "run 9: discard"]
    stats = _records(store_path, "stats")
    assert [(s["base"], s["cand"], s["metric"]) for s in stats] == [
        (c1, c2, "total_ms"), (c2, r3, "total_ms"), (c2, r5, "total_ms"), (c2, c3, "total_ms"), (c3, r9, "ops_per_s")]
    # nothing of the descriptions, the reasons the agent gave or the timing enters the log
    text = "\n".join(json.dumps(r) for r in Store(store_path).records())
    assert not any(word in text for word in ("partition", "busy", "mistake", "runSeconds", "compile_ms", "checks.sh"))


# ------------------------------------------------------------------ command line

def test_cli_import_autoresearch(store_path, tmp_path, capsys):
    assert main(["import-autoresearch", store_path, TSV, "--run", "ar"]) == 0
    out = capsys.readouterr().out
    assert "4 experiments: 4 artifacts, 3 measurements, 2 kept, 2 not kept" in out
    assert "2 decisions have a recorded comparison; each rests on one measurement per side" in out
    assert "skipped" not in out and "not imported" not in out
    assert main(["import-autoresearch", store_path, JSONL, "--run", "pi", "--descriptions"]) == 0
    out = capsys.readouterr().out
    assert "9 experiments: 7 artifacts, 8 measurements, 5 kept, 4 not kept" in out
    assert "not imported: hook lines (1)" in out and "not imported: secondary metrics (compile_ms)" in out
    assert any(r.get("label") == "commit 3c4d5e6: median-of-three pivot" for r in _records(store_path, "artifact"))
    path = _write(tmp_path / "scores", "commit\tacc\tstatus\tdescription\nc1\t0.5\tkeep\tbase\nc2\t0.6\tkeep\tb\nx\n")
    assert main(["import-autoresearch", store_path, path, "--run", "up", "--format", "tsv", "--metric", "acc",
                 "--higher-is-better"]) == 0
    assert "1 lines skipped: not a usable experiment entry" in capsys.readouterr().out
    assert not View.load(Store(store_path)).lower_is_better("up", "acc")
    assert main(["verify", store_path]) == 0
    capsys.readouterr()
    assert main(["import-autoresearch", store_path, path, "--run", "none"]) == 3  # format not given, no extension
    assert main(["import-autoresearch", store_path, JSONL, "--run", "pi2", "--metric", "total_ms"]) == 3
    # a run that exists already without the metric declared is refused, and nothing is added to it
    assert main(["import-autoresearch", store_path, JSONL, "--run", "ar"]) == 3
    assert "run" in capsys.readouterr().err
    assert len([r for r in _records(store_path, "artifact") if r["run"] == "ar"]) == 4


def test_listed_as_a_builtin_adapter():
    assert BUILTIN[autoresearch.ADAPTER_NAME]["command"].startswith("vrsi import-autoresearch ")
    assert set(autoresearch.OBSERVES) == {"artifact", "eval", "decision"}

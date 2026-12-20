"""Importer for a PenguinHarness ``scoreboard.yaml``."""
import os

import pytest

from vrsi import Recorder, Store
from vrsi.adapters import penguin
from vrsi.cli.main import main
from vrsi.core.ids import content_hash
from vrsi.core.view import View
from vrsi.sdk import declared
from vrsi.templates.resolve import BUILTIN

pytest.importorskip("yaml")

SHIPPED = os.path.join(os.path.dirname(__file__), "data", "penguin", "scoreboard.yaml")
MODEL = "deepseek/deepseek-v4-pro@medium"
RUN = "{score: %s, cost: null, duration_ms: 10, session_id: s}"


def _records(path, *types_):
    return [r for r in Store(path).records() if r["t"] in types_]


def _entry(version=1, runs=((50, 70), (60,)), case_scores=None, score=None, agent="a1", model="m1", extra=""):
    """One evaluation in the file's form. Averages default to the true ones."""
    case_scores = case_scores or [sum(r) / len(r) for r in runs]
    score = sum(case_scores) / len(case_scores) if score is None else score
    cases = "".join(
        "      - {case: CASE-%d, score: %s, cost: null, duration_ms: 10, runs: [%s]}\n"
        % (i + 1, case_scores[i], ", ".join(RUN % s for s in r)) for i, r in enumerate(runs))
    agent_line = "    agent_id: %s\n" % agent if agent is not None else ""
    return ("  - time: 2026-07-14T09:30:00Z\n%s    version: %s\n    provider: p\n    model_id: %s\n"
            "    thinking_level: low\n    score: %s\n    cost: null\n    duration_ms: 10\n%s    cases:\n%s"
            % (agent_line, version, model, score, extra, cases))


def _file(tmp_path, *entries, name="scoreboard.yaml"):
    path = tmp_path / name
    path.write_text("evaluations:\n" + "".join(entries), encoding="utf-8")
    return str(path)


def _import(store_path, path, run="r", split="dev", **options):
    got = penguin.read_scoreboard(path, **options)
    with Recorder(store_path, run=run, source="imp", metrics=penguin.METRICS) as rec:
        return got, penguin.record_scoreboard(rec, got, split=split)


def _art(agent, version):
    return content_hash(("penguinharness/%s/version %s" % (agent, version)).encode())


# ------------------------------------------------------------------ the scoreboard PenguinHarness ships

def test_read_the_shipped_scoreboard():
    got = penguin.read_scoreboard(SHIPPED)
    assert (got["agent"], got["model"], got["skipped"], got["other"]) == ("default_agent", MODEL, 0, 0)
    assert [e["version"] for e in got["evaluations"]] == ["1", "2", "3"]
    first = got["evaluations"][0]["cases"]
    assert first == [{"case": "CASE-001-file-summary", "stored": 60.0, "runs": [50.0, 70.0]},
                     {"case": "CASE-002-data-cleanup", "stored": 60.0, "runs": [60.0, 60.0]}]
    assert got["differ"] == {"cases": 0, "evaluations": 0}  # its averages are the averages of its runs


def test_shipped_scoreboard_in_the_store(tmp_path):
    store = str(tmp_path / "s")
    got, out = _import(store, SHIPPED)
    assert out == {"evaluations": 3, "artifacts": 3, "evals": 6, "runs": 12}
    view = View.load(Store(store))
    assert Store(store).verify().ok
    v1, v2, v3 = (_art("default_agent", v) for v in (1, 2, 3))
    arts = _records(store, "artifact")
    assert [(a["hash"], a["kind"], a["parents"], a.get("inferred"), a["src"]) for a in arts] == [
        (v1, "other", [], None, "imp"), (v2, "other", [v1], ["parents"], "imp"), (v3, "other", [v2], ["parents"], "imp")]
    assert arts[1]["label"] == "default_agent version 2 (hash of this name; the scoreboard holds no content)"
    index, = _records(store, "item_index")
    assert (index["items"], index["split"], index["pd"]) == (
        ["CASE-001-file-summary", "CASE-002-data-cleanup"], "dev", "none")
    evals = _records(store, "eval")
    assert [(e["artifact"], e["seed"], e["scores"]) for e in evals] == [
        (v1, 1, [50.0, 60.0]), (v1, 2, [70.0, 60.0]), (v2, 1, [70.0, 70.0]), (v2, 2, [80.0, 80.0]),
        (v3, 1, [80.0, 90.0]), (v3, 2, [90.0, 80.0])]
    assert {(e["evaluator"], e["metric"], e["src"], e["k"]) for e in evals} == {("penguinharness " + MODEL, "score", "imp", 1)}
    # the evaluation averages of the file (60, 75, 85) come back out of the run scores
    for art, stored in ((v1, 60.0), (v2, 75.0), (v3, 85.0)):
        means = [e.rec["mean"] for e in view.evals_for("r", art, "dev", "score")]
        assert sum(means) / len(means) == stored
    assert not _records(store, "decision", "stats")
    told = declared(view, "r")
    assert (told["observes"], [(a["name"], a["via"]) for a in told["adapters"]]) == (
        ["artifact", "eval"], [("penguinharness-scoreboard", "files")])
    # run 1 of a version is compared with run 1 of the other, run 2 with run 2
    pairs = view.pair_evals("r", v1, v2, "dev", "score")
    assert [(b.seed, c.seed) for b, c in pairs] == [(1, 1), (2, 2)]


def test_importing_twice_adds_no_artifact_or_index(tmp_path):
    store = str(tmp_path / "s")
    _import(store, SHIPPED)
    _, out = _import(store, SHIPPED)
    assert out["artifacts"] == 3 and len(_records(store, "artifact")) == 3
    assert len(_records(store, "item_index")) == 1 and len(_records(store, "eval")) == 12


def test_cli(tmp_path, capsys):
    store = str(tmp_path / "s")
    assert main(["import-penguin", store, SHIPPED, "--run", "demo", "--split", "holdout"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "3 evaluations of default_agent on %s: 3 versions, 6 measurements holding 12 run scores" % MODEL,
        "averages in the file that differ from the average of the scores they stand for: "
        "0 of 6 cases, 0 of 3 evaluations"]
    assert {e["split"] for e in _records(store, "eval")} == {"holdout"}
    assert main(["verify", store]) == 0
    assert BUILTIN["penguinharness-scoreboard"] == {
        "via": "files", "command": "vrsi import-penguin {store} FILE --run {run}"}


# ------------------------------------------------------------------ shapes built by hand

def test_runs_of_unequal_length_and_a_version_evaluated_again(tmp_path):
    path = _file(tmp_path, _entry(1), _entry("1.1.0", runs=((80,), (90,))), _entry(1, runs=((40,), (60,))),
                 _entry(3, runs=((10,),)))
    store = str(tmp_path / "s")
    got, out = _import(store, path)
    assert out == {"evaluations": 4, "artifacts": 3, "evals": 5, "runs": 8}
    v1, label, v3 = _art("a1", 1), _art("a1", "1.1.0"), _art("a1", 3)
    assert [(a["hash"], a["parents"]) for a in _records(store, "artifact")] == [
        (v1, []), (label, [v1]), (v3, [v1])]  # version 3 follows the second evaluation of version 1
    evals = _records(store, "eval")
    # run 2 exists for CASE-1 only: the measurement holds that case and leaves the other out
    assert (evals[1]["seed"], evals[1]["n"], evals[1]["mean"]) == (2, 2, 70.0) and "mask" in evals[1]
    assert "mask" not in evals[0] and evals[0]["scores"] == [50.0, 60.0]
    indexes = _records(store, "item_index")
    assert [i["items"] for i in indexes] == [["CASE-1", "CASE-2"], ["CASE-1"]]
    assert evals[-1]["index"] == indexes[1]["id"]


def test_averages_that_are_not_the_average_are_counted(tmp_path):
    path = _file(
        tmp_path,
        _entry(1, runs=((50, 70), (60,)), case_scores=[65, 60]),        # 60 is the average of 50 and 70
        _entry(2, runs=((50, 70), (60,)), score=90),                    # 60 is the average of 60 and 60
        _entry(3, runs=((10, 10, 15),), case_scores=[11.67]),           # 11.666... rounded as prescribed
        _entry(4, runs=((10, 10, 15),), case_scores=[11.66], score=11.66))
    got = penguin.read_scoreboard(path)
    assert got["differ"] == {"cases": 2, "evaluations": 1}
    assert len(got["evaluations"]) == 4  # counted, and imported all the same


def test_several_agents_or_models_need_a_choice(tmp_path):
    path = _file(tmp_path, _entry(1), _entry(2, agent="a2"), _entry(3, agent=None), _entry(4, model="m2"))
    with pytest.raises(ValueError, match="several agents; choose one with --agent: -, a1, a2"):
        penguin.read_scoreboard(path)
    with pytest.raises(ValueError, match="several model settings; choose one with --model: p/m1@low, p/m2@low"):
        penguin.read_scoreboard(path, agent="a1")
    with pytest.raises(ValueError, match="agent 'zz' is not in the scoreboard; it holds: -, a1, a2"):
        penguin.read_scoreboard(path, agent="zz")
    got = penguin.read_scoreboard(path, agent="a1", model="p/m2@low")
    assert ([e["version"] for e in got["evaluations"]], got["other"]) == (["4"], 3)
    got = penguin.read_scoreboard(path, agent="-")
    assert ([e["version"] for e in got["evaluations"]], got["agent"]) == (["3"], "-")
    store = str(tmp_path / "s")
    assert main(["import-penguin", store, path, "--run", "r", "--agent", "-"]) == 0
    assert _records(store, "artifact")[0]["hash"] == _art("-", 3)


@pytest.mark.parametrize("bad", [
    "  - nonsense\n",
    _entry(0),                                                         # a build number starts at 1
    _entry(1.5),
    _entry("true"),                                                    # YAML reads a boolean, not a label
    _entry(1, score=101),
    _entry(1).replace("    provider: p\n", ""),
    _entry(1).replace("time: 2026-07-14T09:30:00Z", "time: ''"),
    _entry(1).replace("    duration_ms: 10\n    cases", "    duration_ms: 1.5\n    cases"),
    _entry(1).replace("    cost: null\n    duration_ms: 10\n    cases", "    cost: -1\n    duration_ms: 10\n    cases"),
    _entry(1).split("    cases:")[0] + "    cases: []\n",
    _entry(1).split("    cases:")[0] + "    cases:\n      - text\n",
    _entry(1).replace("case: CASE-2", "case: CASE-1"),                 # one case listed twice
    _entry(1).replace("case: CASE-2, score", "case: CASE-2, max_score: 100, score"),
    _entry(1).replace("runs: [%s]" % (RUN % 60), "runs: []"),
    _entry(1).replace("runs: [%s]" % (RUN % 60), "runs: [text]"),
    _entry(1).replace(RUN % 60, "{score: yes, cost: null, duration_ms: 10, session_id: s}"),
    _entry(1).replace(RUN % 60, "{score: 60, cost: null, duration_ms: 10}"),
    _entry(1).replace(RUN % 60, "{score: .nan, cost: null, duration_ms: 10, session_id: s}"),
])
def test_an_entry_out_of_shape_is_skipped_on_its_own(tmp_path, bad, capsys):
    path = _file(tmp_path, bad, _entry(2))
    got = penguin.read_scoreboard(path)
    assert ([e["version"] for e in got["evaluations"]], got["skipped"]) == (["2"], 1)
    assert main(["import-penguin", str(tmp_path / "s"), path, "--run", "r"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "1 entries skipped: out of shape"


def test_other_entries_are_reported_by_the_cli(tmp_path, capsys):
    path = _file(tmp_path, _entry(1), _entry(2, model="m2"))
    assert main(["import-penguin", str(tmp_path / "s"), path, "--run", "r", "--model", "p/m1@low"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "1 entries not imported: another agent or model setting"


def test_a_date_without_a_time_is_a_time_too(tmp_path):
    path = _file(tmp_path, _entry(1).replace("2026-07-14T09:30:00Z", "2026-07-14"))
    assert len(penguin.read_scoreboard(path)["evaluations"]) == 1


def test_files_that_cannot_be_used_write_nothing(tmp_path):
    store = str(tmp_path / "s")
    cases = [("evaluations: [1\n", "is not YAML"), ("evaluations: []\n", "holds no usable evaluation"),
             ("- 1\n", "no list named evaluations"), ("other: 1\n", "no list named evaluations")]
    for i, (text, message) in enumerate(cases):
        path = tmp_path / ("f%d.yaml" % i)
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            penguin.read_scoreboard(str(path))
        assert main(["import-penguin", store, str(path), "--run", "r"]) != 0
    assert not os.path.exists(store) or not list(Store(store).records())


def test_without_pyyaml_the_message_names_the_extra(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "yaml", None)
    with pytest.raises(RuntimeError, match=r"needs PyYAML: pip install 'vrsi\[yaml\]'"):
        penguin.read_scoreboard(SHIPPED)

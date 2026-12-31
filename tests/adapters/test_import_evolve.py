"""Importers for the programs of an OpenEvolve checkpoint and of a ShinkaEvolve database.

The files under ``data/openevolve`` and ``data/shinka`` were written by real runs of the
two frameworks on a toy task (see ``data/README.md``)."""
import json
import os
import shutil
import sqlite3

import pytest

from vrsi import Recorder, Store
from vrsi.adapters import openevolve, programs, shinka
from vrsi.cli.main import main
from vrsi.core.ids import content_hash
from vrsi.core.view import View
from vrsi.sdk import declared
from vrsi.templates.resolve import BUILTIN

DATA = os.path.join(os.path.dirname(__file__), "data")
CHECKPOINT = os.path.join(DATA, "openevolve", "checkpoint_12")
TRACE = os.path.join(DATA, "openevolve", "evolution_trace.jsonl")
DATABASE = os.path.join(DATA, "shinka", "programs.sqlite")
OE_BEST = "0579cd22-7c70-4fbd-80a9-87c35c91297f"
OE_FIRST = "4fa3d62a-ad0c-4432-a817-dbe43ff4ed87"
SH_BEST = "93df7649-fdc1-4e34-abc2-862ab8fd6806"


def _records(path, *types_):
    return [r for r in Store(path).records() if r["t"] in types_]


def _code(n):
    return content_hash(("# EVOLVE-BLOCK-START\ndef f():\n    return %d\n# EVOLVE-BLOCK-END\n" % n).encode())


def _write(store_path, got, run="r"):
    with Recorder(store_path, run=run, source="imp", metrics=got["metrics"]) as rec:
        return programs.record_programs(rec, got)


def _by_artifact(store_path, metric):
    """artifact id -> the stored numbers of its evaluations of *metric*, in order."""
    out = {}
    for e in _records(store_path, "eval"):
        if e["metric"] == metric:
            out.setdefault(e["artifact"], []).append(e["scores"][0] if "scores" in e else e["mean"])
    return out


# ------------------------------------------------------------------ OpenEvolve 0.4.1, a real run

def test_read_the_checkpoint_of_a_real_run():
    got = openevolve.read_openevolve(CHECKPOINT)
    assert (got["framework"], got["adapter"], got["main"], got["best"]) == (
        "openevolve", "openevolve-checkpoint", "combined_score", OE_BEST)
    assert got["metrics"] == [{"name": "combined_score", "lower_is_better": False, "score_type": "continuous"}]
    # the run made 13 programs; the population limit of 6 left these in the checkpoint
    assert [(p["id"][:8], (p["parent"] or "-")[:8], p["gen"], p["values"]["combined_score"]) for p in got["programs"]] == [
        ("4fa3d62a", "-", 0, 0.1), ("4ac497c8", "4fa3d62a", 1, 0.4), ("58f5f43f", "4fa3d62a", 1, 0.2),
        ("8589da71", "0abdfc42", 4, 0.4), ("6b1dec91", "4fa3d62a", 1, 0.0), ("0579cd22", "9cb12262", 4, 0.6)]
    assert all(p["code"].startswith("# EVOLVE-BLOCK-START") for p in got["programs"])
    assert (got["skipped"], got["from_trace"]) == (0, 0)


def test_checkpoint_in_the_store(tmp_path):
    store = str(tmp_path / "s")
    out = _write(store, openevolve.read_openevolve(CHECKPOINT))
    # two of the six programs return 4: one artifact; two name a parent the checkpoint no longer holds
    assert out == {"programs": 6, "artifacts": 5, "evals": 6, "failed": 0, "decisions": 1, "by_id_only": 0, "parent_missing": 2}
    assert Store(store).verify().ok
    arts = {a["hash"]: a for a in _records(store, "artifact")}
    assert set(arts) == {_code(n) for n in (1, 4, 2, 0, 6)}
    assert {(a["kind"], a["src"]) for a in arts.values()} == {("code", "imp")}
    assert (arts[_code(1)]["parents"], arts[_code(1)]["gen"]) == ([], 0)
    assert arts[_code(4)]["parents"] == [_code(1)]
    assert arts[_code(4)]["label"] == "openevolve program 4ac497c8-4f50-40a7-84eb-e7b64e2ab9c8"
    assert arts[_code(6)]["parents"] == []  # its parent is not in the checkpoint
    index, = _records(store, "item_index")
    assert (index["items"], index["pd"]) == (["evaluation"], "none")
    assert _by_artifact(store, "combined_score") == {
        _code(1): [0.1], _code(4): [0.4, 0.4], _code(2): [0.2], _code(0): [0.0], _code(6): [0.6]}
    decision, = _records(store, "decision")
    assert (decision["artifact"], decision["verdict"], decision["gate"], decision.get("base")) == (
        _code(6), "accept", "openevolve-best-program", None)  # no ancestor of the best program is in the checkpoint
    assert decision["reason"] == "the program openevolve tracks as the best of the run (%s)" % OE_BEST
    told = declared(View.load(Store(store)), "r")
    assert (sorted(told["observes"]), [a["name"] for a in told["adapters"]]) == (
        ["artifact", "decision", "eval"], ["openevolve-checkpoint"])


def test_the_trace_adds_the_programs_the_checkpoint_lost(tmp_path):
    got = openevolve.read_openevolve(CHECKPOINT, trace=TRACE)
    assert (len(got["programs"]), got["from_trace"], got["skipped"]) == (13, 7, 0)
    order = [p["id"] for p in got["programs"]]
    assert order[0] == OE_FIRST
    for p in got["programs"]:  # every parent comes before its child
        assert p["parent"] is None or order.index(p["parent"]) < order.index(p["id"])
    lost = [p for p in got["programs"] if p["code"] is None]
    assert len(lost) == 7 and all(p["values"] for p in lost)  # this run's trace holds their scores, not their code
    store = str(tmp_path / "s")
    out = _write(store, got)
    assert out == {"programs": 13, "artifacts": 12, "evals": 13, "failed": 0, "decisions": 1, "by_id_only": 7,
                   "parent_missing": 0}
    arts = {a["hash"]: a for a in _records(store, "artifact")}
    parent = content_hash(b"openevolve/program 9cb12262-" + got["programs"][-1]["parent"][9:].encode())
    assert arts[_code(6)]["parents"] == [parent]
    assert arts[parent]["label"].endswith("(hash of this name; its code is not in the files)")
    decision, = _records(store, "decision")
    assert (decision["artifact"], decision["base"]) == (_code(6), _code(1))  # the line of descent reaches the first program
    stats, = _records(store, "stats")
    assert (stats["cand"], stats["base"]) == (_code(6), _code(1))
    assert (stats["n"], stats["sum_d"]) == (1, 0.5)  # one number per side: 0.6 against 0.1


def test_cli_openevolve(tmp_path, capsys):
    store = str(tmp_path / "s")
    assert main(["import-openevolve", store, CHECKPOINT, "--run", "demo"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "6 programs: 5 artifacts, 6 measurements, 1 decisions; 0 known by id only (no code in the files)",
        "2 programs name a parent that is not in the files"]
    assert main(["import-openevolve", store, CHECKPOINT, "--run", "full", "--trace", TRACE]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "13 programs: 12 artifacts, 13 measurements, 1 decisions; 7 known by id only (no code in the files)"]
    assert main(["import-openevolve", store, CHECKPOINT, "--run", "v", "--metric", "value", "--lower-is-better"]) == 0
    view = View.load(Store(store))
    assert view.lower_is_better("v", "value") and not view.lower_is_better("demo", "combined_score")
    assert main(["verify", store]) == 0
    assert BUILTIN["openevolve-checkpoint"] == {
        "via": "files", "command": "vrsi import-openevolve {store} CHECKPOINT --run {run}"}
    assert BUILTIN["shinkaevolve-db"] == {
        "via": "files", "command": "vrsi import-shinka {store} programs.sqlite --run {run}"}


def _checkpoint(tmp_path, files, metadata='{"best_program_id": "a"}'):
    root = tmp_path / "checkpoint_1"
    (root / "programs").mkdir(parents=True)
    for name, text in files.items():
        (root / "programs" / name).write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
    if metadata is not None:
        (root / "metadata.json").write_text(metadata, encoding="utf-8")
    return str(root)


def _program(id_, parent=None, score=0.5, code=None, **more):
    return dict({"id": id_, "code": code or "code of " + id_, "parent_id": parent, "generation": 1,
                 "iteration_found": 1, "metrics": {"combined_score": score}}, **more)


def test_openevolve_files_out_of_shape(tmp_path):
    path = _checkpoint(tmp_path, {
        "a.json": _program("a", iteration_found=0, generation=0), "b.json": _program("b", "a", score=True),
        "c.json": _program("c", "a", score=float("nan")), "d.json": _program("d", "a", metrics=None),
        "e.json": "not json", "f.json": [1], "g.json": {"id": "g"}, "h.json": {"id": "", "code": "x"},
        "notes.txt": "ignored"})
    got = openevolve.read_openevolve(path)
    assert ([p["id"] for p in got["programs"]], got["skipped"]) == (["a", "b", "c", "d"], 4)
    assert [p["values"] for p in got["programs"]] == [{"combined_score": 0.5}, {}, {}, {}]  # a flag or NaN is no score
    out = _write(str(tmp_path / "s"), got)
    assert (out["artifacts"], out["evals"], out["decisions"]) == (4, 1, 1)


def test_openevolve_trace_lines_out_of_shape(tmp_path):
    path = _checkpoint(tmp_path, {"a.json": _program("a", iteration_found=0)})
    trace = tmp_path / "trace.jsonl"
    lines = [
        {"iteration": 3, "parent_id": "p", "child_id": "x", "parent_metrics": {"combined_score": 0.2},
         "child_metrics": {"combined_score": 0.3}, "parent_code": "code of p", "child_code": "code of x", "generation": 2},
        {"iteration": 4, "parent_id": "x", "child_id": "a", "child_metrics": {"combined_score": 9}},  # already known
        {"iteration": 5, "child_id": "y", "child_metrics": {"combined_score": 0.1}},                   # no parent named
        {"iteration": "6", "child_id": "z"}, {"child_id": "", "iteration": 7}, [1]]
    trace.write_text("\n".join(json.dumps(x) for x in lines) + "\n\nnot json\n", encoding="utf-8")
    got = openevolve.read_openevolve(path, trace=str(trace))
    assert [(p["id"], p["parent"], p["code"], p["gen"]) for p in got["programs"]] == [
        ("a", None, "code of a", 1), ("p", None, "code of p", None), ("x", "p", "code of x", 2), ("y", None, None, None)]
    assert (got["skipped"], got["from_trace"]) == (4, 3)
    assert got["programs"][0]["values"] == {"combined_score": 0.5}  # the checkpoint's own record stands


def test_openevolve_inputs_that_cannot_be_used(tmp_path, capsys):
    with pytest.raises(ValueError, match="cannot be a metric name"):
        openevolve.read_openevolve(CHECKPOINT, metric="no spaces")
    with pytest.raises(ValueError, match="holds no programs directory; give a checkpoint_<N> directory"):
        openevolve.read_openevolve(os.path.dirname(CHECKPOINT))
    with pytest.raises(ValueError, match="no program has a number for the metric 'speed'; the files hold: combined_score, value"):
        openevolve.read_openevolve(CHECKPOINT, metric="speed")
    empty = _checkpoint(tmp_path, {"a.json": "{}"})
    with pytest.raises(ValueError, match="holds no usable program"):
        openevolve.read_openevolve(empty)
    store = str(tmp_path / "s")
    assert main(["import-openevolve", store, empty, "--run", "r"]) != 0
    assert not os.path.exists(store) or not list(Store(store).records())


@pytest.mark.parametrize("metadata", [None, "not json", "[1]", '{"best_program_id": "gone"}', "{}"])
def test_openevolve_without_a_usable_best_program_no_decision(tmp_path, metadata, capsys):
    path = _checkpoint(tmp_path, {"a.json": _program("a"), "b.json": "{"}, metadata=metadata)
    store = str(tmp_path / "s")
    assert main(["import-openevolve", store, path, "--run", "r"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "1 programs: 1 artifacts, 1 measurements, 0 decisions; 0 known by id only (no code in the files)",
        "1 entries skipped: not a usable program"]
    assert not _records(store, "decision")


def test_a_child_with_its_parents_code_is_the_same_artifact(tmp_path):
    path = _checkpoint(tmp_path, {"a.json": _program("a", iteration_found=0, code="same"),
                                  "b.json": _program("b", "a", score=0.7, code="same")},
                       metadata='{"best_program_id": "b"}')
    store = str(tmp_path / "s")
    out = _write(store, openevolve.read_openevolve(path))
    assert (out["artifacts"], out["evals"], out["parent_missing"]) == (1, 2, 0)
    artifact, = _records(store, "artifact")
    assert artifact["parents"] == []
    decision, = _records(store, "decision")
    assert "base" not in decision


# ------------------------------------------------------------------ ShinkaEvolve 0.0.8, a real run

def test_read_the_database_of_a_real_run():
    got = shinka.read_shinka(DATABASE)
    assert (got["framework"], got["adapter"], got["main"], got["best"]) == (
        "shinkaevolve", "shinkaevolve-db", "combined_score", SH_BEST)
    assert (len(got["programs"]), got["copies"], got["skipped"]) == (11, 1, 0)
    rows = [(p["gen"], p["values"].get("combined_score"), p["values"].get("correct")) for p in got["programs"]]
    assert rows == [(0, None, None), (0, 0.1, True), (1, 0.2, True), (2, 0.4, True), (3, 0.3, False), (4, 0.2, True),
                    (5, 0.5, True), (6, 0.0, True), (7, 0.5, True), (8, 0.5, True), (9, 0.6, True)]
    assert got["programs"][0]["values"] == {}  # the copy of the first program for the second island
    assert [m["score_type"] for m in got["metrics"]] == ["continuous", "binary"]


def test_database_in_the_store(tmp_path):
    store = str(tmp_path / "s")
    out = _write(store, shinka.read_shinka(DATABASE))
    assert out == {"programs": 11, "artifacts": 7, "evals": 20, "failed": 0, "decisions": 1, "by_id_only": 0, "parent_missing": 0}
    assert Store(store).verify().ok
    code = {a["hash"]: a for a in _records(store, "artifact")}
    assert len(code) == 7 and {a["kind"] for a in code.values()} == {"code"}
    scores = _by_artifact(store, "combined_score")
    assert sorted(v for values in scores.values() for v in values) == [0.0, 0.1, 0.2, 0.2, 0.3, 0.4, 0.5, 0.5, 0.5, 0.6]
    correct = [e for e in _records(store, "eval") if e["metric"] == "correct"]
    assert len(correct) == 10 and all("bits" in e for e in correct)
    assert sum(e["mean"] for e in correct) == 9  # the program that returns 3 failed the task's validation
    decision, = _records(store, "decision")
    best = [a for a in code.values() if a["label"].endswith(SH_BEST)][0]
    first = [a for a in code.values() if a["parents"] == []][0]
    assert (decision["artifact"], decision["base"], decision["gate"]) == (
        best["hash"], first["hash"], "shinkaevolve-best-program")
    assert best["gen"] == 9 and first["gen"] == 0
    # the copy of the first program is the first program: no second artifact, and what was made from the
    # copy descends from the first program
    assert sum(1 for a in code.values() if a["parents"] == []) == 1
    assert all(p in code for a in code.values() for p in a["parents"])


def test_shinka_programs_shown_next_to_the_parent(tmp_path):
    got = shinka.read_shinka(DATABASE)
    by_gen = {p["gen"]: p for p in got["programs"] if p["values"]}
    assert by_gen[1]["shown"] == []
    assert len(by_gen[3]["shown"]) == 2  # one from the archive, one of the best programs (top-k)
    store = str(tmp_path / "s")
    _write(store, got)
    arts = {a["hash"]: a for a in _records(store, "artifact")}
    shown = {a["gen"]: a.get("shown", []) for a in arts.values()}
    assert [len(shown[g]) for g in sorted(shown)] == [0, 0, 1, 2, 1, 2, 1]
    for a in arts.values():  # only recorded artifacts, never itself or its parent
        assert all(h in arts and h != a["hash"] and h not in a["parents"] for h in a.get("shown", []))
    # program e3e2254f (generation 8) was shown a6a142bf, whose code equals its own parent's: one artifact,
    # so it is not listed again; the island copy of the first program is the first program
    first = [a["hash"] for a in arts.values() if a["gen"] == 0][0]
    assert first in shown[2] and first in shown[3]
    assert Store(store).verify().ok


def test_shinka_inspirations_out_of_shape_or_missing(tmp_path):
    path = _database(tmp_path, [
        "UPDATE programs SET archive_inspiration_ids = 'not json' WHERE generation = 2",
        "UPDATE programs SET top_k_inspiration_ids = '{\"a\": 1}' WHERE generation = 3",
        "UPDATE programs SET archive_inspiration_ids = '[1, \"\", \"unknown\"]' WHERE generation = 6"])
    got = {p["gen"]: p["shown"] for p in shinka.read_shinka(path)["programs"] if p["values"]}
    assert got[2] == [] and len(got[3]) == 1 and got[6][0] == "unknown"
    out = _write(str(tmp_path / "s"), shinka.read_shinka(path))
    assert out["artifacts"] == 7  # a program id that is not recorded is left out of shown
    (tmp_path / "old").mkdir()
    old = _database(tmp_path / "old", [  # without the two columns; DROP COLUMN needs SQLite 3.35
        "CREATE TABLE p AS SELECT id, code, parent_id, generation, timestamp, combined_score, correct, metadata "
        "FROM programs", "DROP TABLE programs", "ALTER TABLE p RENAME TO programs"])
    assert all(p["shown"] == [] for p in shinka.read_shinka(old)["programs"])


def test_cli_shinka(tmp_path, capsys):
    store = str(tmp_path / "s")
    assert main(["import-shinka", store, DATABASE, "--run", "demo"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "11 programs: 7 artifacts, 20 measurements, 1 decisions; 0 known by id only (no code in the files)"]
    assert main(["verify", store]) == 0
    # the database itself is opened read-only
    before = os.path.getmtime(DATABASE)
    shinka.read_shinka(DATABASE)
    assert os.path.getmtime(DATABASE) == before


def _database(tmp_path, change):
    path = str(tmp_path / "programs.sqlite")
    shutil.copy(DATABASE, path)
    conn = sqlite3.connect(path)
    for statement in change:
        conn.execute(statement)
    conn.commit()
    conn.close()
    return path


def test_shinka_rows_out_of_shape(tmp_path):
    path = _database(tmp_path, [
        "UPDATE programs SET combined_score = NULL WHERE generation = 1",
        "UPDATE programs SET metadata = 'not json' WHERE generation = 2",
        "UPDATE programs SET metadata = NULL, generation = -1 WHERE generation = 3",
        "UPDATE programs SET id = x'00' WHERE generation = 4",
        "UPDATE programs SET parent_id = '' WHERE generation = 5",
        "DELETE FROM metadata_store WHERE key = 'best_program_id'"])
    got = shinka.read_shinka(path)
    assert (len(got["programs"]), got["skipped"], got["best"]) == (10, 1, None)
    by_gen = {p["gen"]: p for p in got["programs"] if p["gen"] not in (0, None)}
    assert by_gen[1]["values"] == {"correct": True} and by_gen[2]["values"] == {"combined_score": 0.4, "correct": True}
    assert by_gen[5]["parent"] is None
    assert [p["values"] for p in got["programs"] if p["gen"] is None] == [{"combined_score": 0.3, "correct": False}]
    out = _write(str(tmp_path / "s"), got)
    assert out["decisions"] == 0


def test_shinka_files_that_cannot_be_used(tmp_path, capsys):
    text = tmp_path / "notes.sqlite"
    text.write_text("this is not a database, only text that is long enough to be read as a header", encoding="utf-8")
    with pytest.raises(ValueError, match="is not a ShinkaEvolve program database"):
        shinka.read_shinka(str(text))
    with pytest.raises(ValueError, match="cannot be opened"):
        shinka.read_shinka(str(tmp_path / "missing" / "programs.sqlite"))
    other = str(tmp_path / "other.sqlite")
    conn = sqlite3.connect(other)
    conn.execute("CREATE TABLE programs (id TEXT, code TEXT)")
    conn.commit()
    conn.close()
    with pytest.raises(ValueError, match="no programs table with the columns parent_id, generation"):
        shinka.read_shinka(other)
    with pytest.raises(ValueError, match="is not a ShinkaEvolve program database"):
        shinka.read_shinka(_database(tmp_path, ["DROP TABLE metadata_store"]))
    empty = _database(tmp_path, ["DELETE FROM programs"])
    with pytest.raises(ValueError, match="holds no usable program"):
        shinka.read_shinka(empty)
    store = str(tmp_path / "s")
    assert main(["import-shinka", store, empty, "--run", "r"]) != 0
    assert not os.path.exists(store) or not list(Store(store).records())


# ------------------------------------------------------------------ evaluations that failed before a score

def test_openevolve_failed_evaluations(tmp_path):
    # what OpenEvolve 0.4.1 stores: {"error": 0.0} when evaluate() raised, plus "timeout": true when it ran out of
    # time; artifacts_json names the kind of error where artifacts are on
    path = _checkpoint(tmp_path, {
        "a.json": _program("a", iteration_found=0, generation=0),
        "b.json": _program("b", "a", metrics={"error": 0.0, "timeout": True},
                           artifacts_json=json.dumps({"timeout": True, "error_type": "timeout"})),
        "c.json": _program("c", "a", metrics={"error": 0.0},
                           artifacts_json=json.dumps({"error_type": "ZeroDivisionError", "stderr": "division by zero"})),
        "d.json": _program("d", "a", metrics={"error": 0.0}, artifacts_json=json.dumps({"error_type": "a message!"})),
        "e.json": _program("e", "a", metrics={"error": 0.0}, artifacts_json="not json"),
        "f.json": _program("f", "a", metrics={"combined_score": 0.7, "error": 0.0})})  # it has its number: not failed
    got = openevolve.read_openevolve(path)
    assert [p["failed"] for p in got["programs"]] == [
        None, {"outcome": "timeout"}, {"outcome": "error", "error": "ZeroDivisionError"}, {"outcome": "error"},
        {"outcome": "error"}, None]
    store = str(tmp_path / "s")
    out = _write(store, got)
    assert (out["evals"], out["failed"]) == (2, 4)
    failed = [e for e in _records(store, "eval") if "outcome" in e]
    assert [(e["outcome"], e.get("error"), e["metric"]) for e in failed] == [
        ("timeout", None, "combined_score"), ("error", "ZeroDivisionError", "combined_score"),
        ("error", None, "combined_score"), ("error", None, "combined_score")]
    assert all("mean" not in e and "scores" not in e for e in failed)
    for root, _dirs, names in os.walk(store):  # the error message never reaches the store
        for name in names:
            with open(os.path.join(root, name), "rb") as f:
                assert b"division by zero" not in f.read()
    again = _write(store, got)  # read again: nothing new, failures included
    assert (again["artifacts"], again["evals"], again["failed"], again["decisions"]) == (0, 0, 0, 0)
    view = View.load(Store(store))
    assert len(view.failed["r"]) == 4 and sum(len(v) for v in view.evals.values()) == 2
    assert Store(store).verify().ok


def test_openevolve_failed_evaluation_in_the_trace(tmp_path):
    path = _checkpoint(tmp_path, {"a.json": _program("a", iteration_found=0)})
    trace = tmp_path / "trace.jsonl"
    trace.write_text(json.dumps({"iteration": 2, "parent_id": "a", "child_id": "x", "child_code": "code of x",
                                 "child_metrics": {"error": 0.0, "timeout": True}}) + "\n", encoding="utf-8")
    got = openevolve.read_openevolve(path, trace=str(trace))
    assert [(p["id"], p["values"], p["failed"]) for p in got["programs"]] == [
        ("a", {"combined_score": 0.5}, None), ("x", {}, {"outcome": "timeout"})]


def test_shinka_failed_evaluations(tmp_path):
    # recent ShinkaEvolve marks a program whose evaluation failed with metadata evaluation_failed; its 0.0 and
    # false are then no result
    path = _database(tmp_path, [
        "UPDATE programs SET metadata = json_set(metadata, '$.evaluation_failed', json('true')), "
        "combined_score = 0.0, correct = 0 WHERE generation = 3"])
    got = shinka.read_shinka(path)
    by_gen = {p["gen"]: p for p in got["programs"] if p["values"] or p["failed"]}
    assert (by_gen[3]["values"], by_gen[3]["failed"]) == ({}, {"outcome": "error"})
    assert all(p["failed"] is None for g, p in by_gen.items() if g != 3)
    store = str(tmp_path / "s")
    out = _write(store, got)
    assert (out["evals"], out["failed"]) == (18, 1)
    failed = [e for e in _records(store, "eval") if "outcome" in e]
    assert [(e["outcome"], e["metric"], "error" in e) for e in failed] == [("error", "combined_score", False)]
    assert _write(store, got)["failed"] == 0

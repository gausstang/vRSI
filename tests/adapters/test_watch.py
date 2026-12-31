"""``vrsi watch``: following the files of a running OpenEvolve or ShinkaEvolve loop from a separate process.

The runs are simulated by writing the files the frameworks write, one step after another; the
ShinkaEvolve database is the one of the real run under ``data/shinka`` (see ``data/README.md``)."""
import json
import logging
import os
import shutil
import signal
import sqlite3
import sys
import threading

import pytest

from vrsi import Recorder, Store
from vrsi.adapters import openevolve, programs, shinka
from vrsi.adapters.watch import SOURCES, OpenEvolveSource, ShinkaSource, Watcher
from vrsi.cli.main import main
from vrsi.core.ids import content_hash
from vrsi.core.view import View
from vrsi.sdk import declared

DATABASE = os.path.join(os.path.dirname(__file__), "data", "shinka", "programs.sqlite")


def _records(path, *types_):
    return [r for r in Store(path).records() if r["t"] in types_]


def _program(id_, parent=None, score=0.5, code=None, **more):
    return dict({"id": id_, "code": code or "code of " + id_, "parent_id": parent, "generation": 1,
                 "iteration_found": 1, "metrics": {"combined_score": score}}, **more)


def _save(out, n, files, best="a", metadata=True):
    """Write ``checkpoints/checkpoint_<n>`` as OpenEvolve does: programs first, metadata.json last."""
    root = out / "checkpoints" / ("checkpoint_%d" % n)
    (root / "programs").mkdir(parents=True)
    for p in files:
        (root / "programs" / (p["id"] + ".json")).write_text(json.dumps(p), encoding="utf-8")
    if metadata:
        (root / "metadata.json").write_text(json.dumps({"best_program_id": best}), encoding="utf-8")


def _watcher(store, source, run="r"):
    rec = Recorder(store, run=run, source="obs", metrics=source.metrics)
    return rec, Watcher(rec, source, interval=0.01)


def _code(id_):
    return content_hash(("code of " + id_).encode())


A = _program("a", iteration_found=0, generation=0, score=0.1)
B = _program("b", "a", score=0.3, iteration_found=2)
C = _program("c", "b", score=0.5, iteration_found=4)


def test_openevolve_programs_a_later_checkpoint_drops_are_kept(tmp_path):
    out, store = tmp_path / "out", str(tmp_path / "s")
    rec, w = _watcher(store, OpenEvolveSource(str(out)))
    assert w.poll() == {}  # nothing written yet by the framework
    _save(out, 3, [A, B], best="b")
    assert w.poll() == {"programs": 2, "artifacts": 2, "evals": 2, "failed": 0, "decisions": 1, "by_id_only": 0,
                        "parent_missing": 0}
    assert w.poll()["evals"] == 0  # the same files again: nothing new
    _save(out, 6, [A, C], best="c")  # the population limit dropped b
    assert w.poll() == {"programs": 1, "artifacts": 1, "evals": 1, "failed": 0, "decisions": 1, "by_id_only": 0,
                        "parent_missing": 0}
    rec.close()
    assert Store(store).verify().ok
    arts = {a["hash"]: a for a in _records(store, "artifact")}
    assert arts[_code("c")]["parents"] == [_code("b")]  # b is still known, though checkpoint_6 lost it
    assert {a["src"] for a in _records(store, "artifact", "eval", "decision")} == {"obs"}
    first, second = _records(store, "decision")
    assert (first["artifact"], first["base"], second["artifact"], second["base"]) == (
        _code("b"), _code("a"), _code("c"), _code("a"))
    assert second["reason"] == "the program openevolve tracks as the best at this moment (c)"
    told = declared(View.load(Store(store)), "r")
    assert [(a["name"], a["via"]) for a in told["adapters"]] == [("openevolve-checkpoint", "files")]
    assert w.totals["polls"] == 4


def test_openevolve_checkpoint_still_being_written_waits(tmp_path, caplog):
    out, store = tmp_path / "out", str(tmp_path / "s")
    rec, w = _watcher(store, OpenEvolveSource(str(out)))
    _save(out, 3, [A], metadata=False)
    assert w.poll() == {}
    (out / "checkpoints" / "checkpoint_3" / "metadata.json").write_text('{"best_program_id": "a"}', encoding="utf-8")
    assert w.poll()["programs"] == 1
    _save(out, 6, [B], metadata=False)  # never finished: the framework stopped while writing it
    _save(out, 9, [B, C], best="c")
    (out / "checkpoints" / "notes").mkdir()
    with caplog.at_level(logging.WARNING, logger="vrsi.adapters.watch"):
        assert w.poll()["programs"] == 2
    assert "checkpoint_6 left out: no complete metadata.json, and a later checkpoint exists" in caplog.text
    _save(out, 12, [_program("bad", metrics=None)])  # no program with a number: left out, with a warning
    with caplog.at_level(logging.WARNING, logger="vrsi.adapters.watch"):
        assert w.poll() == {"programs": 0, "artifacts": 0, "evals": 0, "failed": 0, "decisions": 0, "by_id_only": 0,
                            "parent_missing": 0}
    assert "checkpoint_12 left out: no program has a number" in caplog.text
    rec.close()


def test_openevolve_trace_programs_after_the_newest_checkpoint_wait_for_their_code(tmp_path):
    out, store = tmp_path / "out", str(tmp_path / "s")
    rec, w = _watcher(store, OpenEvolveSource(str(out)))
    _save(out, 2, [A, B], best="b")
    lines = [{"iteration": 4, "parent_id": "b", "child_id": "c", "child_metrics": {"combined_score": 0.5}},
             {"iteration": 1, "parent_id": "a", "child_id": "gone", "child_metrics": {"combined_score": 0.0}}]
    (out / "evolution_trace.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    got = w.poll()  # 'gone' (iteration 1) was dropped before checkpoint_2: by the hash of its name
    assert (got["programs"], got["by_id_only"]) == (3, 1)
    assert _code("c") not in {a["hash"] for a in _records(store, "artifact")}  # c waits: iteration 4 > 2
    _save(out, 4, [A, B, C], best="c")
    assert w.poll()["programs"] == 1
    rec.close()
    arts = {a["hash"]: a for a in _records(store, "artifact")}
    assert arts[_code("c")]["label"] == "openevolve program c"  # recorded with its code, not by name
    assert arts[content_hash(b"openevolve/program gone")]["parents"] == [_code("a")]


def test_a_watcher_started_again_writes_only_what_is_new(tmp_path):
    out, store = tmp_path / "out", str(tmp_path / "s")
    same = _program("d", "a", score=0.1, code="code of a", iteration_found=1)  # the same code as a: a second measurement
    _save(out, 3, [A, same, B], best="b")
    rec, w = _watcher(store, OpenEvolveSource(str(out)))
    assert w.poll()["evals"] == 3
    rec.close()
    _save(out, 6, [A, same, B, C], best="c")
    rec, w = _watcher(store, OpenEvolveSource(str(out)))
    assert w.poll() == {"programs": 4, "artifacts": 1, "evals": 1, "failed": 0, "decisions": 1, "by_id_only": 0,
                        "parent_missing": 0}
    rec.close()
    rec, w = _watcher(store, OpenEvolveSource(str(out)))
    assert w.poll()["evals"] + w.totals["decisions"] == 0
    rec.close()
    scores = sorted(e["scores"][0] for e in _records(store, "eval"))
    assert scores == [0.1, 0.1, 0.3, 0.5]
    assert len(_records(store, "decision")) == 2
    assert Store(store).verify().ok


def test_importing_the_same_files_again_writes_nothing(tmp_path):
    store = str(tmp_path / "s")
    got = shinka.read_shinka(DATABASE)
    for expected in (20, 0):
        with Recorder(store, run="r", source="imp", metrics=got["metrics"]) as rec:
            out = programs.record_programs(rec, got)
        assert (out["evals"], out["decisions"]) == (expected, 1 if expected else 0)


def test_shinka_rows_added_while_the_run_goes_on(tmp_path):
    path, store = str(tmp_path / "programs.sqlite"), str(tmp_path / "s")
    rec, w = _watcher(store, ShinkaSource(path))
    assert w.poll() == {}  # the run has not created its database yet
    shutil.copy(DATABASE, path)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=DELETE")
    late = conn.execute("SELECT * FROM programs WHERE generation >= 8").fetchall()
    best = conn.execute("SELECT value FROM metadata_store WHERE key = 'best_program_id'").fetchone()[0]
    conn.execute("DELETE FROM programs WHERE generation >= 8")
    conn.execute("UPDATE metadata_store SET value = (SELECT id FROM programs WHERE generation = 6) "
                 "WHERE key = 'best_program_id'")
    conn.commit()
    first = w.poll()
    assert (first["programs"], first["decisions"]) == (9, 1)
    marks = ",".join("?" * len(late[0]))
    conn.executemany("INSERT INTO programs VALUES (%s)" % marks, late)
    conn.execute("UPDATE metadata_store SET value = ? WHERE key = 'best_program_id'", (best,))
    conn.commit()
    conn.close()
    second = w.poll()
    assert (second["programs"], second["decisions"]) == (2, 1)
    rec.close()
    with Recorder(str(tmp_path / "once"), run="r", source="imp", metrics=shinka.METRICS) as other:
        once = programs.record_programs(other, shinka.read_shinka(path))
    assert first["evals"] + second["evals"] == once["evals"] == 20
    assert first["artifacts"] + second["artifacts"] == once["artifacts"]
    shown = [sorted(a.get("shown", [])) for a in Store(store).records() if a["t"] == "artifact"]
    assert shown == [sorted(a.get("shown", [])) for a in Store(str(tmp_path / "once")).records() if a["t"] == "artifact"]
    assert sum(map(len, shown)) == 7  # the inspirations are written while the run goes on, as by an import


def test_shinka_database_not_usable_yet_waits(tmp_path):
    path = tmp_path / "programs.sqlite"
    path.write_text("not a database yet, but long enough to be read as a header by sqlite", encoding="utf-8")
    assert ShinkaSource(str(path)).read() is None


def test_run_until_stopped(tmp_path):
    out, store = tmp_path / "out", str(tmp_path / "s")
    _save(out, 3, [A, B], best="b")
    rec, w = _watcher(store, OpenEvolveSource(str(out)))
    seen = []
    w.run(polls=3, report=seen.append)
    assert w.totals["polls"] == 3 and len(seen) == 1  # only a poll that wrote something is reported
    stopper = threading.Timer(0.05, w.stop)
    stopper.start()
    w.run()  # returns once stop() is called from the other thread
    stopper.join()
    rec.close()
    with pytest.raises(ValueError, match="interval must be more than 0 seconds"):
        Watcher(rec, OpenEvolveSource(str(out)), interval=0)


def test_cli_watch(tmp_path, capsys):
    out, store = tmp_path / "out", str(tmp_path / "s")
    _save(out, 3, [A, B, _program("x", "lost", iteration_found=1)], best="b")
    assert main(["watch", store, "openevolve", str(out), "--run", "r", "--once"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "1 reads of the files, 3 programs seen: 3 artifacts, 3 measurements, 1 decisions written",
        "1 programs name a parent that is not in the files"]
    lines = [{"iteration": 1, "parent_id": "a", "child_id": "byname", "child_metrics": {"combined_score": 0.2}}]
    (out / "evolution_trace.jsonl").write_text(json.dumps(lines[0]) + "\n", encoding="utf-8")
    _save(out, 6, [A], best="a")
    assert main(["watch", store, "openevolve", str(out), "--run", "r", "--once"]) == 0
    assert "1 programs known by id only (no code in the files)" in capsys.readouterr().out
    assert main(["watch", store, "openevolve", str(tmp_path / "none"), "--run", "e", "--once"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "1 reads of the files, 0 programs seen: 0 artifacts, 0 measurements, 0 decisions written",
        "no usable program in the files yet"]
    assert main(["watch", store, "shinka", DATABASE, "--run", "s", "--once"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "1 reads of the files, 11 programs seen: 7 artifacts, 20 measurements, 1 decisions written"]
    assert main(["watch", store, "shinka", DATABASE, "--run", "s", "--once", "--metric", "x"]) == 2
    assert "apply to openevolve only" in capsys.readouterr().err
    assert main(["watch", store, "openevolve", str(out), "--run", "v", "--once", "--metric", "value",
                 "--lower-is-better"]) == 0
    assert View.load(Store(store)).lower_is_better("v", "value")
    assert main(["watch", store, "openevolve", str(out), "--run", "r", "--interval", "0"]) == 3
    assert main(["verify", store]) == 0
    assert set(SOURCES) == {"openevolve", "shinka"}


@pytest.mark.skipif(sys.platform == "win32", reason="sends SIGTERM to its own process")
def test_cli_watch_stops_on_a_signal_and_gives_the_handlers_back(tmp_path, capsys, caplog):
    out, store = tmp_path / "out", str(tmp_path / "s")
    _save(out, 3, [A, B], best="b")
    before = signal.getsignal(signal.SIGTERM)
    timer = threading.Timer(0.3, os.kill, (os.getpid(), signal.SIGTERM))
    timer.start()
    with caplog.at_level(logging.INFO, logger="vrsi.cli.watch"):
        assert main(["watch", store, "openevolve", str(out), "--run", "r", "--interval", "0.05"]) == 0
    timer.join()
    assert signal.getsignal(signal.SIGTERM) is before
    assert "watching %s every 0.05 s; stop with Ctrl+C" % out in caplog.text
    assert ("written: 2 artifacts, 2 measurements, 0 failed evaluations, 1 decisions "
            "(2 programs seen for the first time)") in caplog.text
    assert capsys.readouterr().out.splitlines()[0].endswith(
        "reads of the files, 2 programs seen: 2 artifacts, 2 measurements, 1 decisions written")
    assert Store(store).verify().ok


def test_the_reader_of_one_checkpoint_is_unchanged(tmp_path):
    out = tmp_path / "out"
    _save(out, 3, [A, B], best="b")
    got = openevolve.read_openevolve(str(out / "checkpoints" / "checkpoint_3"))
    assert [p["id"] for p in got["programs"]] == ["a", "b"]


def test_openevolve_failed_evaluation_written_once_while_the_run_goes_on(tmp_path):
    out, store = tmp_path / "out", str(tmp_path / "s")
    rec, w = _watcher(store, OpenEvolveSource(str(out)))
    broken = _program("x", "a", metrics={"error": 0.0, "timeout": True}, iteration_found=1)
    _save(out, 3, [A, broken])
    assert (w.poll()["evals"], w.totals["failed"]) == (1, 1)
    _save(out, 6, [A, broken, B])  # the failed program is in the next checkpoint again
    assert (w.poll()["failed"], w.totals["failed"]) == (0, 1)
    rec.close()
    rec, w = _watcher(store, OpenEvolveSource(str(out)))  # started again: the log says the failure is there
    assert w.poll()["failed"] == 0
    rec.close()
    failed = [e for e in _records(store, "eval") if "outcome" in e]
    assert [(e["artifact"], e["outcome"], e["src"]) for e in failed] == [(_code("x"), "timeout", "obs")]

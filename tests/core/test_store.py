import hashlib
import json
import os
import threading

import pytest

from conftest import FakeClock
from vrsi.core.canonical import canonical_bytes
from vrsi.core.schema import ValidationError
from vrsi.core.store import BackgroundWriter, LogWriter, Store, StoreError, StoreLocked


def _art(i):
    return {"hash": "sha256:" + hashlib.sha256(str(i).encode()).hexdigest(), "kind": "prompt", "parents": []}


def _fill(path, n=5, **kw):
    st = Store.create(path)
    with LogWriter(st, clock_ns=FakeClock(), **kw) as w:
        w.append("run", {"mode": "observe"}, run="r")
        for i in range(n):
            w.append("artifact", _art(i), run="r")
    return Store(path)


def _lines(st, seg=1):
    with open(st.segment_path(seg), "rb") as fh:
        return fh.read().split(b"\n")[:-1]


def _write_lines(st, lines, seg=1):
    with open(st.segment_path(seg), "wb") as fh:
        fh.write(b"\n".join(lines) + b"\n")


def test_roundtrip_and_verify(store_path):
    st = _fill(store_path)
    recs = list(st.records())
    assert [r["t"] for r in recs] == ["seg", "run"] + ["artifact"] * 5 + ["checkpoint"]
    assert [r["seq"] for r in recs] == list(range(8))
    rep = st.verify()
    assert rep.ok, rep.errors
    assert rep.records == 8 and not rep.warnings


def test_lines_are_canonical_and_chained(store_path):
    st = _fill(store_path)
    prev = "0" * 64
    for raw in _lines(st):
        obj = json.loads(raw)
        assert canonical_bytes(obj) == raw
        assert obj["prev"] == prev
        prev = hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize("mutation", ["flip", "delete", "swap", "reformat", "append_forged"])
def test_tamper_detected(store_path, mutation):
    st = _fill(store_path)
    lines = _lines(st)
    if mutation == "flip":
        lines[3] = lines[3].replace(b'"prompt"', b'"config"')
    elif mutation == "delete":
        del lines[3]
    elif mutation == "swap":
        lines[3], lines[4] = lines[4], lines[3]
    elif mutation == "reformat":
        lines[3] = json.dumps(json.loads(lines[3]), indent=1).replace("\n", "").encode()
    elif mutation == "append_forged":
        lines.append(lines[-2])
    _write_lines(st, lines)
    rep = Store(store_path).verify()
    assert not rep.ok


def test_truncated_closed_segment_detected_by_sidecar(store_path):
    st = _fill(store_path)
    lines = _lines(st)
    _write_lines(st, lines[:-1])  # drop checkpoint
    assert not Store(store_path).verify().ok


def test_rotation_and_cross_segment_chain(store_path):
    st = Store.create(store_path)
    with LogWriter(st, segment_max_bytes=600) as w:
        w.append("run", {"mode": "observe"}, run="r")
        for i in range(20):
            w.append("artifact", _art(i), run="r")
    st = Store(store_path)
    assert len(st.segments()) > 3
    rep = st.verify()
    assert rep.ok, rep.errors
    # removing a middle segment breaks the chain
    os.remove(st.segment_path(2))
    assert not Store(store_path).verify().ok


def test_resume_opens_new_segment(store_path):
    _fill(store_path, n=2)
    st = Store(store_path)
    with LogWriter(st) as w:
        w.append("artifact", _art(99), run="r")
    st = Store(store_path)
    assert st.segments() == [1, 2]
    assert st.verify().ok
    assert st.snapshot() == len(list(st.records()))


def test_torn_tail_is_repaired_and_recorded(store_path):
    st = Store.create(store_path)
    w = LogWriter(st)
    w.append("run", {"mode": "observe"}, run="r")
    w._fh.write(b'{"partial":')  # simulate crash mid-write
    w._fh.flush()
    w._flock.release()  # process "died"
    st = Store(store_path)
    assert not st.verify().ok  # torn tail visible before repair
    with LogWriter(st):
        pass
    st = Store(store_path)
    rep = st.verify()
    assert rep.ok, rep.errors
    seg2 = [r for r in st.records() if r["t"] == "seg"][1]
    assert seg2["torn"]["bytes"] == len(b'{"partial":')
    assert any("closed without checkpoint" in x for x in rep.warnings)


def test_single_writer_lock(store_path):
    st = Store.create(store_path)
    w = LogWriter(st)
    try:
        with pytest.raises(StoreLocked):
            LogWriter(Store(store_path))
    finally:
        w.close()
    LogWriter(Store(store_path)).close()


needs_fork = pytest.mark.skipif(not hasattr(os, "fork"), reason="os.fork is not available on this system")


def _in_forked_child(fn):
    """Run *fn* in a child made with os.fork; return its exit code (0 = fn returned True)."""
    pid = os.fork()
    if pid == 0:  # pragma: no cover - runs in the child, which never returns to pytest
        code = 1
        try:
            code = 0 if fn() else 2
        except BaseException:
            code = 3
        finally:
            os._exit(code)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) if hasattr(os, "waitstatus_to_exitcode") \
        else os.waitpid(pid, 0)[1] >> 8


@needs_fork
def test_forked_child_cannot_write_through_inherited_writer(store_path):
    w = LogWriter(Store.create(store_path))
    w.append("artifact", _art(0), run="r")

    def child():
        try:
            w.append("artifact", _art(1), run="r")
        except StoreLocked as exc:
            refused = "cannot write through" in str(exc)
        else:
            return False
        try:
            w.rotate()
        except StoreLocked:
            pass
        else:
            return False
        w.close()  # the child's copy: writes nothing and keeps the parent's lock
        return refused

    assert _in_forked_child(child) == 0
    with pytest.raises(StoreLocked):  # the child did not release the parent's lock
        LogWriter(Store(store_path))
    w.append("artifact", _art(2), run="r")
    w.close()
    rep = Store(store_path).verify()
    assert rep.ok, rep.errors
    assert [r["t"] for r in Store(store_path).records()] == ["seg", "artifact", "artifact", "checkpoint"]


@needs_fork
@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded:DeprecationWarning")
def test_forked_child_cannot_queue_through_inherited_background_writer(store_path):
    bg = BackgroundWriter(LogWriter(Store.create(store_path)))
    bg.append("artifact", _art(0), run="r")
    bg.flush()

    def child():
        for call in (lambda: bg.append("artifact", _art(1), run="r"),
                     lambda: bg.append_wait("artifact", _art(1), run="r"),
                     bg.wait):  # would wait forever: the writer thread is the parent's
            try:
                call()
            except StoreLocked:
                continue
            return False
        bg.close()
        return True

    assert _in_forked_child(child) == 0
    bg.append("artifact", _art(2), run="r")
    bg.close()
    rep = Store(store_path).verify()
    assert rep.ok, rep.errors
    assert len([r for r in Store(store_path).records() if r["t"] == "artifact"]) == 2


def test_validation_rejects_bad_records(store_path):
    st = Store.create(store_path)
    with LogWriter(st) as w:
        with pytest.raises(ValidationError):
            w.append("artifact", {"hash": "nothex", "kind": "prompt", "parents": []}, run="r")
        with pytest.raises(ValidationError):
            w.append("artifact", dict(_art(1), extra=1), run="r")
        with pytest.raises(ValidationError):
            w.append("eval", {"artifact": _art(1)["hash"], "evaluator": "e", "split": "dev",
                              "index": "01a24eff-d896-756c-a6f4-bfe497db9d46", "metric": "acc",
                              "n": 3, "k": 1, "bits": "BQ==", "scores": [1.0, 0, 0], "mean": 0.5}, run="r")
        with pytest.raises(ValueError):
            w.append("seg", {}, run="r")
        with pytest.raises(ValidationError):
            w.append("artifact", dict(_art(1), size=2 ** 60), run="r")
        w.append("artifact", _art(1), run="r")
    assert Store(store_path).verify().ok


def test_snapshot_until(store_path):
    st = _fill(store_path)
    assert [r["seq"] for r in st.records(until=3)] == [0, 1, 2]
    assert [r["seq"] for r in st.records(since=5)] == [5, 6, 7]
    assert len(list(st.records(types=("artifact",)))) == 5


def test_background_writer(store_path):
    st = Store.create(store_path)
    bg = BackgroundWriter(LogWriter(st))
    threads = [threading.Thread(target=lambda k=k: [bg.append("artifact", _art(k * 100 + i), run="r")
                                                     for i in range(50)]) for k in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    bg.flush()
    bg.close()
    st = Store(store_path)
    assert st.verify().ok
    assert len(list(st.records(types=("artifact",)))) == 200


def test_background_writer_reports_errors(store_path):
    bg = BackgroundWriter(LogWriter(Store.create(store_path)))
    bg.append("artifact", {"hash": "bad", "kind": "prompt", "parents": []}, run="r")
    with pytest.raises(ValidationError):
        bg.flush()
    bg.close()


def test_store_create_guards(tmp_path):
    p = tmp_path / "x"
    p.mkdir()
    (p / "file.txt").write_text("hi")
    with pytest.raises(StoreError):
        Store.create(str(p))
    with pytest.raises(StoreError):
        Store(str(tmp_path / "nope"))
    s = Store.create(str(tmp_path / "s"))
    with pytest.raises(StoreError):
        Store.create(str(tmp_path / "s"), exist_ok=False)
    assert os.path.exists(os.path.join(s.root, ".gitignore"))


def test_fsync_always(store_path):
    _fill(store_path, fsync="always")
    assert Store(store_path).verify().ok

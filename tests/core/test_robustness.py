"""Fault injection, corruption fuzzing, crash recovery and concurrency.

Every test here reproduces a defect found by the robustness audit of 0.1.0, or
pins a property the audit checked by brute force (see docs/testing.md).
"""

import errno
import json
import logging
import os
import random
import shutil
import subprocess
import sys
import threading
import time

import pytest

from conftest import needs_crypto
from vrsi import Recorder
from vrsi.core.store import BackgroundWriter, LogWriter, Store, StoreError, StoreLocked, _FileLock, _last_complete_line
from vrsi.core.view import View
from vrsi.dashboard.summary import summarize


def small_run(path, **kw):
    r = Recorder(path, run="r1", metrics=[{"name": "acc"}], context="off", **kw)
    idx = r.item_index("dev", ["i%d" % i for i in range(20)], public=True)
    a = r.artifact("base", kind="prompt")
    b = r.artifact("cand", kind="prompt", parents=[a])
    r.eval(a, idx, [i % 2 == 0 for i in range(20)], metric="acc")
    r.eval(b, idx, [i % 3 != 0 for i in range(20)], metric="acc")
    r.decide(b, "accept", base=a, metric="acc")
    return r


# ---------------------------------------------------------------- damaged files

@pytest.mark.parametrize("content", [b"{not json", b"\xff\xfe", b"[1]", b'{"format":"vrsi/0.1"}',
                                     b'{"format":"vrsi/0.1","store":"s","enc":5}'])
def test_damaged_manifest_is_a_store_error(store_path, content):
    small_run(store_path).close()
    with open(os.path.join(store_path, "vrsi.json"), "wb") as fh:
        fh.write(content)
    with pytest.raises(StoreError, match="manifest"):
        Store(store_path)


@pytest.mark.parametrize("content", [b"xx", b"\xff", b"[]", b""])
def test_damaged_sidecar_is_reported_not_raised(store_path, content):
    small_run(store_path).close()
    with open(os.path.join(store_path, "log", "000001.ckpt"), "wb") as fh:
        fh.write(content)
    rep = Store(store_path).verify()
    assert not rep.ok and "sidecar is damaged" in rep.errors[0]


@pytest.mark.parametrize("field,value", [("seg", 7), ("bytes", 1), ("next_seq", 0), ("lines", 1), ("last", "0" * 64)])
def test_every_sidecar_field_is_checked(store_path, field, value):
    small_run(store_path).close()
    path = os.path.join(store_path, "log", "000001.ckpt")
    with open(path) as fh:
        ck = json.load(fh)
    ck[field] = value
    with open(path, "w") as fh:
        json.dump(ck, fh)
    assert not Store(store_path).verify().ok


def test_shallow_verify_accepts_a_clean_closed_store(store_path):
    small_run(store_path).close()
    st = Store(store_path)
    assert st.verify(deep=False).errors == []
    assert st.verify(deep=True).errors == []


def test_readers_name_the_damaged_line(store_path):
    small_run(store_path).close()
    seg = os.path.join(store_path, "log", "000001.jsonl")
    with open(seg, "rb") as fh:
        lines = fh.read().split(b"\n")
    lines[3] = lines[3][:40] + b"\xff\xfe" + lines[3][42:]
    with open(seg, "wb") as fh:
        fh.write(b"\n".join(lines))
    st = Store(store_path)
    with pytest.raises(StoreError, match=r"000001\.jsonl line 4 is damaged"):
        list(st.records())
    with pytest.raises(StoreError, match=r"000001\.jsonl is damaged at byte"):
        View.load(st)
    with pytest.raises(StoreError):
        summarize(st)
    assert not st.verify().ok  # and verification reports it without raising


def test_view_rejects_a_record_that_lacks_required_fields(store_path):
    """Readable JSON that is not a valid record: a located StoreError, not a KeyError."""
    small_run(store_path).close()
    seg = os.path.join(store_path, "log", "000001.jsonl")
    with open(seg, "rb") as fh:
        lines = fh.read().split(b"\n")
    for i, raw in enumerate(lines):
        if b'"t":"eval"' in raw:
            obj = json.loads(raw)
            del obj["n"]
            lines[i] = json.dumps(obj).encode()
            break
    with open(seg, "wb") as fh:
        fh.write(b"\n".join(lines))
    with pytest.raises(StoreError, match="is damaged"):
        View.load(Store(store_path))


def _mutate(rng, data):
    data = bytearray(data)
    kind = rng.choice(["flip", "del", "ins", "trunc", "dupline", "swapline", "dropline"])
    if kind == "flip":
        data[rng.randrange(len(data))] ^= 1 << rng.randrange(8)
    elif kind == "del":
        i = rng.randrange(len(data))
        del data[i:i + rng.randint(1, 20)]
    elif kind == "ins":
        i = rng.randrange(len(data))
        data[i:i] = bytes(rng.randrange(256) for _ in range(rng.randint(1, 8)))
    elif kind == "trunc":
        data = data[:rng.randrange(len(data))]
    else:
        lines = bytes(data).split(b"\n")
        i = rng.randrange(max(1, len(lines) - 2))
        if kind == "dupline":
            lines.insert(i, lines[i])
        elif kind == "swapline" and len(lines) > i + 1:
            lines[i], lines[i + 1] = lines[i + 1], lines[i]
        elif kind == "dropline":
            del lines[i]
        data = bytearray(b"\n".join(lines))
    return bytes(data)


def test_fuzz_every_log_change_is_detected_and_nothing_crashes(tmp_path):
    """300 random corruptions of the log, sidecars and manifest.

    Verification must flag every change to a log file, and no reader may fail
    with anything but StoreError.
    """
    logging.disable(logging.CRITICAL)
    try:
        src = str(tmp_path / "src")
        r = small_run(src)
        r._writer.rotate()
        r.artifact("tail", kind="code")
        r.close()
    finally:
        logging.disable(logging.NOTSET)
    files = ["vrsi.json", "log/000001.jsonl", "log/000001.ckpt", "log/000002.jsonl", "log/000002.ckpt"]
    rng = random.Random(20261208)
    for it in range(300):
        dst = str(tmp_path / ("m%d" % it))
        shutil.copytree(src, dst)
        name = rng.choice(files)
        target = os.path.join(dst, *name.split("/"))
        with open(target, "rb") as fh:
            before = fh.read()
        after = _mutate(rng, before)
        if after == before:
            continue
        with open(target, "wb") as fh:
            fh.write(after)
        try:
            st = Store(dst)
        except StoreError:
            assert name == "vrsi.json"
            continue
        rep = st.verify()  # must not raise
        if name.endswith(".jsonl"):
            assert not rep.ok, "undetected change in %s (iteration %d)" % (name, it)
        for reader in (lambda: list(st.records()), lambda: View.load(st), lambda: summarize(st),
                       lambda: st.head()):
            try:
                reader()
            except StoreError:
                pass
        shutil.rmtree(dst)


# ---------------------------------------------------------------- failed writes

class _FailingFile:
    """Writes *keep* bytes of the next line, then fails like a full disk."""

    def __init__(self, real, keep):
        self.real, self.keep, self.armed = real, keep, True

    def write(self, data):
        if self.armed:
            self.armed = False
            self.real.write(bytes(data[:self.keep]))
            raise OSError(errno.ENOSPC, "No space left on device")
        return self.real.write(data)

    def __getattr__(self, name):
        return getattr(self.real, name)


def test_failed_write_leaves_no_partial_line(store_path):
    r = small_run(store_path)
    w = r._writer
    w._fh = _FailingFile(w._fh, keep=10)
    with pytest.raises(StoreError, match="could not write"):
        r.artifact("x1", kind="prompt")
    r.artifact("x2", kind="prompt")  # the partial line was cut off again; recording continues
    r.close()
    st = Store(store_path)
    assert st.verify().errors == []
    labels = [a["hash"] for a in st.records(types=("artifact",))]
    assert len(labels) == 3  # base, cand, x2: the failed one is not in the log


def test_writer_stops_when_a_failed_write_cannot_be_undone(store_path, monkeypatch):
    r = small_run(store_path)
    w = r._writer
    w._fh = _FailingFile(w._fh, keep=10)

    def no_truncate(fd, length):
        raise OSError(errno.EIO, "I/O error")
    monkeypatch.setattr(os, "ftruncate", no_truncate)
    with pytest.raises(StoreError, match="could not write"):
        r.artifact("x1", kind="prompt")
    with pytest.raises(StoreError, match="stopped after a failed write"):
        r.artifact("x2", kind="prompt")
    monkeypatch.undo()
    r.close()
    # the torn tail is repaired, and recorded, when the store is opened for writing again
    r2 = Recorder(store_path, run="r1", context="off")
    r2.close()
    st = Store(store_path)
    assert st.verify().errors == []
    assert any("torn" in s for s in st.records(types=("seg",)))


def test_failed_start_does_not_keep_the_store_locked(store_path):
    small_run(store_path).close()
    with pytest.raises(ValueError, match="already exists"):
        Recorder(store_path, run="r1", mode="reuse", reuse=["eval_cache"], context="off")
    Recorder(store_path, run="r2", context="off").close()  # would raise StoreLocked before the fix
    assert Store(store_path).verify().ok


def test_second_writer_is_refused(store_path):
    r = small_run(store_path)
    with pytest.raises(StoreLocked):
        LogWriter(Store(store_path))
    r.close()


# ---------------------------------------------------------------- crash recovery

_CHILD = r"""
import sys
from vrsi import Recorder
r = Recorder(sys.argv[1], run="r", context="off", fsync=sys.argv[2])
idx = r.item_index("dev", ["i%d" % i for i in range(64)], public=True)
print("ready", flush=True)
j = 0
while True:
    a = r.artifact("c%s-%d" % (sys.argv[3], j), kind="prompt")
    r.eval(a, idx, [(i * j) % 3 == 0 for i in range(64)], metric="acc")
    j += 1
"""


def _wait_until_unlocked(store_path, seconds=10.0):
    """Windows releases the file lock of a killed process a moment after the process is gone
    (the delay "depends upon available system resources", says its documentation)."""
    lock = _FileLock(os.path.join(store_path, ".lock"))
    deadline = time.monotonic() + seconds
    while True:
        try:
            lock.acquire()
        except StoreLocked:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.05)
        else:
            lock.release()
            return


def _only_a_torn_tail(errors, seg):
    """True when *errors* report nothing but an unfinished last line of segment *seg*."""
    head = "%06d:" % seg
    return 0 < len(errors) <= 2 and errors[0].startswith(head + " torn tail") \
        and all(e.startswith(head) and "not valid JSON" in e for e in errors[1:])


@pytest.mark.parametrize("fsync", ["segment", "always", "never"])
def test_killed_writer_leaves_a_verifiable_store(store_path, fsync):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    torn = 0
    for cycle in range(3):
        proc = subprocess.Popen([sys.executable, "-c", _CHILD, store_path, fsync, str(cycle)],
                                stdout=subprocess.PIPE, env=env)
        assert proc.stdout.readline().strip() == b"ready"
        threading.Event().wait(0.05)
        proc.kill()
        proc.wait()
        proc.stdout.close()
        _wait_until_unlocked(store_path)
        st = Store(store_path)
        # A kill normally falls between two lines. It can also cut the line being written
        # (Linux ends a write to a file at a page boundary when the process is killed); the
        # only trace allowed is then an unfinished last line, which the next writer removes.
        errors = st.verify().errors
        assert errors == [] or _only_a_torn_tail(errors, st.segments()[-1]), errors
        cut = bool(errors)
        if cycle == 1:  # and a line cut in half, as after a power loss
            with open(st.segment_path(st.segments()[-1]), "ab") as fh:
                fh.write(b'{"artifact":"sha256:abc","t":"ev')
            cut = True
        torn += cut
    Recorder(store_path, run="r", context="off").close()
    st = Store(store_path)
    rep = st.verify()
    assert rep.errors == []
    assert sum(1 for s in st.records(types=("seg",)) if "torn" in s) == torn
    assert rep.records > 10


# ---------------------------------------------------------------- background mode

def test_background_and_direct_mode_write_the_same_records(tmp_path):
    kinds = {}
    for mode, background in (("direct", False), ("background", True)):
        path = str(tmp_path / mode)
        small_run(path, background=background).close()
        st = Store(path)
        assert st.verify().errors == []
        recs = list(st.records())
        kinds[mode] = [(r["t"], sorted(k for k in r if k not in ("id", "ts", "tns", "prev"))) for r in recs]
        dec = [r for r in recs if r["t"] == "decision"][0]
        stats = [r for r in recs if r["t"] == "stats"][0]
        assert dec["stats"] == stats["id"]  # the decision names its stats record in both modes
    assert kinds["direct"] == kinds["background"]


def test_background_mode_does_not_rescan_the_log(store_path, monkeypatch):
    """Recording used to re-read the whole log on every decision (quadratic time)."""
    r = Recorder(store_path, run="r", metrics=[{"name": "acc"}], context="off", background=True)

    def no_scan(*a, **k):
        raise AssertionError("the log was read during recording")
    monkeypatch.setattr(Store, "records", no_scan)
    monkeypatch.setattr(Store, "read_from", no_scan)
    monkeypatch.setattr(Store, "iter_lines", no_scan)
    idx = r.item_index("dev", ["a", "b", "c"], public=True)
    base = r.artifact("base", kind="prompt")
    r.eval(base, idx, [True, False, False], metric="acc")
    for j in range(5):
        c = r.artifact("c%d" % j, kind="prompt", parents=[base])
        r.eval(c, idx, [True, True, j % 2 == 0], metric="acc")
        r.decide(c, "reject", base=base, metric="acc")
        assert r.view.stats[r.view.decisions[r.run][-1]["stats"]]["n"] == 3
    monkeypatch.undo()
    r.close()
    assert Store(store_path).verify().errors == []


def test_background_errors_do_not_reach_a_non_strict_loop(store_path, caplog):
    r = Recorder(store_path, run="r", background=True, strict=False, context="off")
    with caplog.at_level(logging.CRITICAL, logger="vrsi"):
        r.artifact("a", kind="prompt", gen=-5)  # fails validation in the writer thread
        idx = r.item_index("dev", ["a", "b"], public=True)
        good = r.artifact("b", kind="prompt")
        r.eval(good, idx, [True, False], metric="acc")
        r.decide(good, "accept")
        r.close()
    assert r.errors == 1
    st = Store(store_path)
    assert st.verify().errors == []
    assert [a["size"] for a in st.records(types=("artifact",))] == [1]


def test_background_errors_reach_a_strict_loop(store_path):
    r = Recorder(store_path, run="r", background=True, context="off")
    r.artifact("a", kind="prompt", gen=-5)
    with pytest.raises(ValueError, match="gen"):
        r.flush()
    assert r.errors == 1
    r.close()


def test_background_append_after_close_raises(store_path):
    r = Recorder(store_path, run="r", background=True, context="off")
    r.close()
    with pytest.raises(StoreError, match="closed"):
        r.artifact("late", kind="prompt")
    r.close()  # closing twice is harmless


def test_background_writer_records_the_body_as_it_was_queued(store_path):
    st = Store.create(store_path)
    w = LogWriter(st)
    bg = BackgroundWriter(w)
    body = {"hash": "sha256:" + "0" * 64, "kind": "prompt", "parents": []}
    with w._lock:  # hold the writer so that the record is still queued when the caller changes it
        bg.append("artifact", body, run="r")
        body["kind"] = "code"
        body["parents"].append("sha256:" + "1" * 64)
    bg.close()
    (rec,) = Store(store_path).records(types=("artifact",))
    assert rec["kind"] == "prompt" and rec["parents"] == []


def test_dropped_records_are_counted(store_path):
    st = Store.create(store_path)
    w = LogWriter(st)
    bg = BackgroundWriter(w, maxsize=1, on_full="drop")
    body = {"hash": "sha256:" + "0" * 64, "kind": "prompt", "parents": []}
    with w._lock:
        for _ in range(50):
            bg.append("artifact", body, run="r")
    bg.close()
    written = len(list(Store(store_path).records(types=("artifact",))))
    assert bg.dropped > 0 and written + bg.dropped == 50


# ---------------------------------------------------------------- threads

@pytest.mark.parametrize("background", [False, True])
def test_recorder_shared_by_threads(store_path, background):
    r = Recorder(store_path, run="r", context="off", background=background)
    idx = r.item_index("dev", ["i%d" % i for i in range(16)], public=True)
    errors = []

    def work(k):
        try:
            for j in range(40):
                a = r.artifact("c%d-%d" % (k, j), kind="prompt")
                r.artifact("shared-%d" % j, kind="prompt")  # the same artifact from every thread
                r.eval(a, idx, [(i + j + k) % 2 == 0 for i in range(16)], metric="acc")
                if j % 10 == 0:
                    r.item_index("dev", ["z%d-%d" % (k, j), "y"], public=True)
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(repr(exc))

    threads = [threading.Thread(target=work, args=(k,)) for k in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    r.close()
    assert errors == []
    st = Store(store_path)
    assert st.verify().errors == []
    versions = [x["ver"] for x in st.records(types=("item_index",))]
    assert sorted(versions) == list(range(1, len(versions) + 1))  # no version written twice
    hashes = [a["hash"] for a in st.records(types=("artifact",))]
    assert len(hashes) == len(set(hashes)) == 6 * 40 + 40  # shared artifacts recorded once


# ---------------------------------------------------------------- incremental reads

def test_view_update_reads_only_what_is_new(store_path, monkeypatch):
    r = small_run(store_path)
    st = Store(store_path)
    view = View.load(st)
    seen = dict(view.counts)
    opened = []
    real = Store.decode_line

    def counting(self, seg, raw, decrypt=True):
        opened.append(seg)
        return real(self, seg, raw, decrypt)
    monkeypatch.setattr(Store, "decode_line", counting)
    view.update(st)
    assert opened == []  # nothing new, nothing decoded
    c = r.artifact("another", kind="prompt")
    view.update(st)
    assert len(opened) == 1 and c in view.order["r1"]
    r.close()
    view.update(st)
    monkeypatch.undo()
    fresh = View.load(st)
    assert view.counts == fresh.counts and view.snapshot == fresh.snapshot
    assert view.counts["artifact"] == seen["artifact"] + 1


def test_view_until_is_a_stable_snapshot(store_path):
    r = small_run(store_path)
    st = Store(store_path)
    snap = st.snapshot()
    r.artifact("later", kind="prompt")
    r.close()
    v = View.load(st, until=snap)
    assert v.snapshot == snap and len(v.order["r1"]) == 2
    v.update(st)  # continues exactly where it stopped
    assert len(v.order["r1"]) == 3 and v.counts == View.load(st).counts


@pytest.mark.parametrize("block", [1, 2, 3, 7, 64, 65536])
def test_last_complete_line_reads_from_the_end(tmp_path, block):
    path = str(tmp_path / "f")
    cases = [(b"", None), (b"torn", None), (b"\n", b""), (b"a\n", b"a"), (b"a\nbb\n", b"bb"),
             (b"a\nbb\ntorn", b"bb"), (b"a\n\n", b""), (b"x" * 200 + b"\n" + b"y" * 300 + b"\nzz", b"y" * 300)]
    for data, want in cases:
        with open(path, "wb") as fh:
            fh.write(data)
        assert _last_complete_line(path, block) == want, (data[:20], block)


def test_head_matches_a_full_scan(store_path):
    r = small_run(store_path)
    st = Store(store_path)
    last = [raw for _, _, raw in st.iter_lines()][-1]
    seq, digest = st.head()
    assert seq == json.loads(last)["seq"] + 1
    import hashlib
    assert digest == hashlib.sha256(last).hexdigest()
    r.close()


# ---------------------------------------------------------------- dashboard on a damaged store

def test_dashboard_shows_a_damaged_store_as_failed_verification(store_path):
    """It used to answer 500 with only an exception name, hiding what was wrong."""
    import urllib.error
    import urllib.request

    from conftest import fetch
    from vrsi.dashboard.server import make_server
    small_run(store_path).close()
    seg = os.path.join(store_path, "log", "000001.jsonl")
    with open(seg, "rb") as fh:
        data = fh.read()
    with open(seg, "wb") as fh:
        fh.write(data[:300] + b"\xff\xfe{{" + data[304:])
    srv = make_server(Store(store_path), "127.0.0.1", 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    try:
        for path in ("/api/v1/summary", "/api/v1/overview"):
            with fetch(srv, base + path) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            assert body["verify"]["ok"] is False and body["verify"]["errors"]
            assert body["runs"] == [] and "damaged" in body["unreadable"]
        with pytest.raises(urllib.error.HTTPError) as err:
            fetch(srv, base + "/api/v1/trace?id=0")
        assert err.value.code == 409
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join()


def test_records_since_skips_earlier_segments_and_returns_the_same(store_path, monkeypatch):
    r = small_run(store_path)
    for j in range(4):
        r._writer.rotate()
        r.artifact("seg-%d" % j, kind="prompt")
    r.close()
    st = Store(store_path)
    everything = list(st.records())
    total = len(everything)
    for since in range(total + 1):
        assert [x["seq"] for x in st.records(since=since)] == list(range(since, total))
    assert st._segments_from(0) == st.segments()
    assert st._segments_from(total - 1) == st.segments()[-1:]
    # a segment whose first line cannot be read is never skipped over
    with open(st.segment_path(3), "r+b") as fh:
        fh.write(b"\xff")
    assert st._segments_from(total - 1) == st.segments()[1:]


@needs_crypto
def test_failed_write_in_an_encrypted_store_ends_the_segment(store_path):
    """After a write that failed, the next record must not be encrypted with the same key
    and sequence number: the first one may have reached the disk before it was cut off."""
    key = b"k" * 32
    r = Recorder(store_path, run="r1", encrypt=True, passphrase=key, context="off")
    r.artifact("x0", kind="prompt")
    w = r._writer
    w._fh = _FailingFile(w._fh, keep=10)
    with pytest.raises(StoreError, match="could not write"):
        r.artifact("x1", kind="prompt")
    with pytest.raises(StoreError, match="stopped after a failed write"):
        r.artifact("x2", kind="prompt")
    r.close()
    segments = Store(store_path).segments()
    with Recorder(store_path, run="r1", passphrase=key, context="off") as again:
        again.artifact("x2", kind="prompt")
    after = Store(store_path)
    after.unlock(key)
    assert after.segments()[-1] == segments[-1] + 1  # a new segment, so a new key
    assert after.verify().errors == []


def test_encryption_asked_for_an_unencrypted_store_is_refused(store_path):
    Recorder(store_path, run="r1").close()
    with pytest.raises(ValueError, match="created unencrypted"):
        Recorder(store_path, run="r2", encrypt=True, passphrase="pw")
    Recorder(store_path, run="r3").close()  # the refusal left the store unlocked and usable


def _replace_line(store_path, seg_file, index, line):
    path = os.path.join(store_path, "log", seg_file)
    with open(path, "rb") as fh:
        lines = fh.read().split(b"\n")
    lines[index] = line
    with open(path, "wb") as fh:
        fh.write(b"\n".join(lines))


@pytest.mark.parametrize("line", [b'{"t":[]}', b'{"t":{}}', b"[]", b"3", b"\xff"])
def test_verify_reports_a_line_of_the_wrong_shape(store_path, line):
    from vrsi.core.store import verify_store
    rec = Recorder(store_path, run="r1")
    rec.artifact("a")
    rec.close()
    _replace_line(store_path, "000001.jsonl", 2, line)
    report = verify_store(Store(store_path))
    assert report.errors


@needs_crypto
@pytest.mark.parametrize("line", [b'{"t":"enc"}',
                                  b'{"ct":"!!!","kid":"k","prev":"' + b"0" * 64 + b'","seq":2,"t":"enc","v":"0.1"}'])
def test_verify_reports_a_damaged_encrypted_line(store_path, line):
    from vrsi.core.store import verify_store
    rec = Recorder(store_path, run="r1", encrypt=True, passphrase="pw")
    rec.artifact("a")
    rec.close()
    _replace_line(store_path, "000001.jsonl", 2, line)
    report = verify_store(Store(store_path, b"pw"))
    assert report.errors
    with pytest.raises(StoreError):
        View.load(Store(store_path, b"pw"))

"""Metrics: numbers only, one flat table, nothing of a record's content."""
import csv
import io
import json

from vrsi import Recorder, Store, attach
from vrsi.cli.main import main
from vrsi.core.trace import LogIndex
from vrsi.metrics import COLUMNS, FORMAT, to_csv
from vrsi.metrics.snapshot import snapshot


def build(path):
    with attach("generic", path, run="with-template") as got:
        rec = got.rec
        dev = rec.item_index("dev", ["secret-item-1", "secret-item-2"])
        a = rec.artifact("prompt text that must stay on the node", kind="prompt", label="private label")
        rec.eval(a, dev, [True, False], metric="acc")
        rec.decide(a, "accept", by="human", reason="private reason")
    with Recorder(path, run="plain") as rec:
        rec.artifact("x", kind="prompt")
        rec.artifact("y", kind="prompt")
    return Store(path)


def test_rows_per_run_with_and_without_template(tmp_path):
    st = build(str(tmp_path / "s"))
    snap = snapshot(st)
    assert snap["format"] == FORMAT and snap["store"] == st.store_id
    rows = snap["rows"]
    assert all(set(r) == set(COLUMNS) for r in rows)
    assert (rows[0]["metric"], rows[0]["value"], rows[0]["run"]) == ("verified", 1, "")
    got = {(r["run"], r["stage"], r["metric"], r["field"]): (r["value"], r["of"]) for r in rows[1:]}
    assert got[("with-template", "candidate", "count", "")] == (1, None)
    assert got[("with-template", "evaluate", "mean", "mean")] == (0.5, 1)
    assert got[("with-template", "propose", "mean", "latency_ms")] == (None, 0)  # no value: empty, not 0
    assert got[("with-template", "accepted", "count", "")] == (1, None)
    assert got[("plain", "artifact", "count", "")] == (2, None)  # no template: one count per record type
    assert {r["template"] for r in rows if r["run"] == "with-template"} == {"generic"}
    assert {r["template"] for r in rows if r["run"] == "plain"} == {""}


def test_no_content_of_any_record_leaves(tmp_path):
    st = build(str(tmp_path / "s"))
    text = to_csv(snapshot(st)["rows"]) + json.dumps(snapshot(st))
    for loc in LogIndex(st).loc.values():
        rec = loc["rec"]
        for key in ("id", "hash", "artifact", "index", "prev", "label", "reason", "host", "pkey"):
            value = rec.get(key)
            if isinstance(value, str) and len(value) > 8:
                assert value not in text, (rec["t"], key)
    for needle in ("secret-item", "private", "hmac:", "sha256:"):
        assert needle not in text


def test_template_version_not_on_this_machine_falls_back_to_record_types(tmp_path):
    path = str(tmp_path / "s")
    with Recorder(path, run="r") as rec:
        rec.declare_template("elsewhere", "0" * 64)
        rec.artifact("x", kind="prompt")
    rows = [r for r in snapshot(Store(path), library=str(tmp_path / "lib"))["rows"] if r["run"] == "r"]
    assert {r["template"] for r in rows} == {"elsewhere"}
    assert ("artifact", "count", 1) in {(r["stage"], r["metric"], r["value"]) for r in rows}


def test_csv_and_command(tmp_path, capsys):
    path = str(tmp_path / "s")
    st = build(path)
    table = list(csv.reader(io.StringIO(to_csv(snapshot(st)["rows"]))))
    assert tuple(table[0]) == COLUMNS and len(table) == len(snapshot(st)["rows"]) + 1
    empty = next(r for r in table if r[4:7] == ["propose", "mean", "latency_ms"])
    assert empty[7] == "" and empty[8] == "0"
    assert main(["metrics", path]) == 0
    assert capsys.readouterr().out == to_csv(snapshot(st)["rows"])
    out = str(tmp_path / "m.csv")
    assert main(["metrics", path, "--out", out]) == 0
    with open(out, "rb") as fh:
        raw = fh.read()
    assert raw.startswith(b"\xef\xbb\xbf") and raw[3:].decode("utf-8") == to_csv(snapshot(st)["rows"])
    assert main(["metrics", path, "--out", out]) == 3  # never overwrites
    assert "exists" in capsys.readouterr().err


def test_a_store_that_fails_verification_says_so(tmp_path):
    path = str(tmp_path / "s")
    st = build(path)
    seg = st.segment_path(st.segments()[0])
    with open(seg, "rb") as fh:
        data = fh.read()
    assert b'"verdict":"accept"' in data
    with open(seg, "wb") as fh:  # a record changed after it was written: still readable, no longer verifiable
        fh.write(data.replace(b'"verdict":"accept"', b'"verdict":"reject"'))
    rows = snapshot(Store(path))["rows"]
    assert (rows[0]["metric"], rows[0]["value"]) == ("verified", 0)

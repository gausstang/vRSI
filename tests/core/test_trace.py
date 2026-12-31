"""Tracing numbers to log lines, record origin, and the recorded run environment."""
import hashlib
import json
import os
import urllib.request

import pytest

from conftest import login_cookie
from vrsi import Recorder, Store
from vrsi.cli.main import main
from vrsi.core import context as ctx
from vrsi.core.schema import validate_record
from vrsi.core.trace import LogIndex, provenance, sessions, trace
from vrsi.core.view import View
from vrsi.dashboard.server import make_server, render_report
from vrsi.dashboard.summary import summarize


def _run(path, **kw):
    with Recorder(path, run="r", metrics=[{"name": "acc"}], **kw) as rec:
        dev = rec.item_index("dev", ["a", "b", "c", "d"])
        base = rec.artifact("base", kind="prompt")
        cand = rec.artifact("cand", kind="prompt", parents=[base], src="inf", inferred=["parents"])
        rec.eval(base, dev, [True, False, False, False], metric="acc", evaluator="exact", seed=1)
        rec.eval(cand, dev, {"a": True, "b": True, "c": False}, metric="acc")
        rec.decide(cand, "accept", base=base, metric="acc")
        orphan = rec.artifact("orphan", kind="prompt")
        rec.decide(orphan, "hold")
    st = Store(path)
    return st, View.load(st), LogIndex(st)


def test_every_number_traces_to_file_line_and_hash(store_path):
    st, view, idx = _run(store_path)
    summ = summarize(st)
    dec = summ["decisions"][0]
    f = dec["by_split"]["dev"]
    assert len(f["evals"]) == 2 and f["src"] == ["obs"] and dec["stats"]
    t = trace(view, idx, [dec["id"]])
    assert t["roots"] == [dec["id"]] and not t["unknown"]
    roles = {i["role"]: i["id"] for i in t["nodes"][dec["id"]]["inputs"]}
    assert set(roles) == {"stats", "candidate", "base"} and roles["stats"] == dec["stats"]
    stats = t["nodes"][dec["stats"]]
    assert [i["role"] for i in stats["inputs"]] == ["base_eval", "cand_eval"]
    assert [i["id"] for i in stats["inputs"]] == f["evals"]
    assert stats["check"]["ok"] and stats["check"]["recomputed"]["n"] == 3  # only items both evaluated
    # the location is real: that line of that file has that hash and holds that record
    for n in t["nodes"].values():
        with open(os.path.join(st.root, *n["file"].split("/")), "rb") as fh:
            raw = fh.read().split(b"\n")[n["line"] - 1]
        assert hashlib.sha256(raw).hexdigest() == n["sha256"] and n["chain_ok"]
        assert json.loads(raw)["id"] == n["id"]
    ev = t["nodes"][f["evals"][1]]
    assert ev["check"] == {"what": "eval_mean", "kind": "binary", "num": 2, "den": 3, "items": 4,
                           "evaluated": 3, "recomputed": 2 / 3, "recorded": 2 / 3, "ok": True}
    assert "mean" in ev["computed"] and t["nodes"][ev["inputs"][1]["id"]]["check"]["ok"]
    # ids can be given as a unique prefix or as a seq number
    assert idx.find(dec["id"][:-4]) == dec["id"] == idx.find(str(t["nodes"][dec["id"]]["seq"]))
    assert trace(view, idx, ["nope"])["unknown"] == ["nope"]


def test_recomputation_exposes_a_wrong_stored_value(store_path):
    with Recorder(store_path, run="r", context="off") as rec:
        dev = rec.item_index("dev", ["a", "b"], public=True)
        a = rec.artifact("a")
        rec._write("eval", {"artifact": a, "evaluator": "e", "split": "dev", "index": dev.id, "metric": "acc",
                            "n": 2, "k": 1, "bits": "AQ==", "mean": 0.9})  # one of two solved, mean claims 0.9
    st = Store(store_path)
    view, idx = View.load(st), LogIndex(st)
    ev = view.evals[("r", a)][0]
    chk = trace(view, idx, [ev.id])["nodes"][ev.id]["check"]
    assert chk["ok"] is False and chk["recomputed"] == 0.5 and chk["recorded"] == 0.9


def test_origin_per_record_and_per_field(store_path):
    st, view, idx = _run(store_path)
    p = provenance(view, idx, "r", "acc")
    assert p["by_type"]["artifact"] == {"obs": 2, "inf": 1, "imp": 0, "with_inferred": 1}
    assert p["inferred_fields"] == {"artifact.parents": 1}
    gaps = {g["key"]: (g["n"], g["of"]) for g in p["not_recorded"]}
    assert gaps["cand_no_parent"] == (1, 2) and gaps["dec_no_base"] == (1, 2)
    assert gaps["dec_no_stats"] == (1, 2) and gaps["eval_no_seed"] == (1, 2)
    assert gaps["eval_no_evaluator"] == (1, 2) and gaps["eval_partial"] == (1, 2)
    assert {"no_holdout", "no_model_calls", "no_run_seed"} <= set(p["flags"]) and "no_env" not in p["flags"]
    cand = [r for r in st.records(types=("artifact",)) if r["src"] == "inf"][0]
    node = trace(view, idx, [cand["id"]])["nodes"][cand["id"]]
    assert node["src"] == "inf" and node["inferred"] == ["parents"]
    # the hold decision names what it lacks instead of showing a number
    hold = summarize(st)["decisions"][-1]
    assert trace(view, idx, [hold["id"]])["nodes"][hold["id"]]["not_recorded"] == ["stats", "base"]


def test_imported_data_is_labelled_imported(store_path):
    with Recorder(store_path, run="old", source="imp", context="off") as rec:
        a = rec.artifact("a")
        rec.eval(a, rec.item_index("dev", ["x"]), [True], metric="acc")
    st = Store(store_path)
    assert {r["src"] for r in st.records(run="old")} == {"imp"}
    summ = summarize(st)
    assert summ["artifacts"][0]["eval_src"] == "imp" and summ["environment"] == []
    assert "no_env" in summ["provenance"]["flags"]
    with pytest.raises(ValueError):
        Recorder(store_path, run="x", source="guess")


def test_inferred_must_name_fields_of_the_record(store_path):
    with Recorder(store_path, run="r", context="off") as rec:
        with pytest.raises(Exception):
            rec.artifact("a", inferred=["gen"])  # gen is not in the record
        rec.artifact("b", gen=1, inferred=["gen"])
    rec = [r for r in Store(store_path).records(types=("artifact",))][0]
    assert rec["inferred"] == ["gen"] and validate_record(rec) == []
    assert validate_record(dict(rec, inferred=["seq"]))  # envelope fields cannot be inferred


def test_environment_in_log_has_no_host_name_or_path(store_path, monkeypatch):
    monkeypatch.setattr(ctx, "_hostname", lambda: "lab-node-7")
    monkeypatch.setattr(ctx, "_user", lambda: "alice")
    st, view, idx = _run(store_path)
    env = [r for r in st.records(types=("env",))]
    assert len(env) == 1 and env[0]["level"] == "host" and env[0]["pd"] == "pseudo"
    assert env[0]["host"].startswith("hmac:") and env[0]["py"]["version"] and env[0]["pid"] == os.getpid()
    log = b"".join(raw for _, _, raw in st.iter_lines())
    for secret in (b"lab-node-7", b"alice", os.getcwd().encode(), st.root.encode()):
        assert secret not in log
    rows = sessions(st, idx, "r", include_host=True)
    assert rows[0]["detail"] == "present" and rows[0]["local"]["hostname"] == "lab-node-7"
    assert rows[0]["local"]["user"] == "alice" and rows[0]["local"]["store"] == st.root
    assert rows[0]["records"] == rows[0]["seq_last"] - rows[0]["seq_first"] + 1
    assert "local" not in sessions(st, idx, "r")[0]
    # summaries, reports and exports leave host details out unless asked
    assert "store_root" not in summarize(st) and "local" not in summarize(st)["environment"][0]
    html = render_report(st)
    assert "lab-node-7" not in html and "alice" not in html and st.root not in html
    assert "lab-node-7" in render_report(st, include_host=True)
    out = os.path.join(os.path.dirname(store_path), "exp")
    assert main(["export", store_path, "--format", "jsonl", "--out", out]) == 0
    dump = "".join(open(os.path.join(dp, f), encoding="utf-8").read() for dp, _, fs in os.walk(out) for f in fs)
    assert "lab-node-7" not in dump and '"env"' in dump


def test_context_file_tamper_and_erase(store_path, monkeypatch, capsys):
    monkeypatch.setattr(ctx, "_hostname", lambda: "lab-node-7")
    st, view, idx = _run(store_path)
    name = ctx.list_details(st.root)[0]
    path = os.path.join(st.root, "context", name)
    assert open(os.path.join(st.root, "context", ".gitignore")).read().strip().endswith("*")
    original = open(path, "rb").read()
    with open(path, "wb") as fh:
        fh.write(original.replace(b"lab-node-7", b"other-host"))
    row = sessions(st, idx, "r", include_host=True)[0]
    assert row["detail"] == "mismatch" and "local" not in row  # changed after writing: not shown
    with open(path, "wb") as fh:
        fh.write(original)
    assert main(["env", store_path]) == 0 and "lab-node-7" in capsys.readouterr().out
    assert main(["env", store_path, "--no-host"]) == 0 and "lab-node-7" not in capsys.readouterr().out
    assert main(["env", store_path, "--erase"]) == 0
    capsys.readouterr()
    assert ctx.list_details(st.root) == []
    st2 = Store(store_path)
    assert st2.verify().ok
    erase = [r for r in st2.records(types=("erase",))]
    assert len(erase) == 1 and erase[0]["target"] == "context" and erase[0]["ref"] == "hmac:" + name[:-5]
    assert sessions(st2, LogIndex(st2), "r", include_host=True)[0]["detail"] == "erased"
    assert main(["env", store_path]) == 0 and "lab-node-7" not in capsys.readouterr().out


def test_context_levels(store_path, tmp_path, monkeypatch):
    with Recorder(store_path, run="r", context="off"):
        pass
    assert [r for r in Store(store_path).records(types=("env",))] == []
    assert not os.path.exists(os.path.join(store_path, "context"))
    b = str(tmp_path / "b")
    monkeypatch.setenv("VRSI_CONTEXT", "basic")
    with Recorder(b, run="r"):
        pass
    env = [r for r in Store(b).records(types=("env",))][0]
    assert env["level"] == "basic" and "host" not in env and "detail" not in env and env["pd"] == "none"
    assert not os.path.exists(os.path.join(b, "context"))
    with pytest.raises(ValueError):
        Recorder(str(tmp_path / "c"), run="r", context="everything")


def test_context_never_breaks_the_loop(store_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no platform info here")
    monkeypatch.setattr(ctx, "collect", boom)
    with Recorder(store_path, run="r") as rec:  # strict=True, and still no exception
        rec.artifact("a")
        assert rec.errors == 1
    assert Store(store_path).verify().ok


def test_command_line_secrets_are_masked():
    argv = ["run.py", "--api-key", "sk-abc123", "--token=hunter2", "--lr", "0.1", "sk-loosekey",
            "--data", "/data/x", "A" * 48]
    assert ctx.mask_argv(argv) == ["run.py", "--api-key", "***", "--token=***", "--lr", "0.1", "***",
                                   "--data", "/data/x", "***"]


def test_trace_cli_and_api(store_path, capsys):
    st, view, idx = _run(store_path)
    dec = summarize(st)["decisions"][0]
    assert main(["trace", store_path, dec["id"]]) == 0
    out = capsys.readouterr().out
    assert "log" + os.sep + "000001.jsonl:" in out and "chain link: ok" in out
    assert "2 / 3 = 0.666667" in out and "matches" in out and "inferred by the adapter: parents" in out
    assert main(["trace", store_path, "--json", dec["id"]]) == 0
    assert json.loads(capsys.readouterr().out)["roots"] == [dec["id"]]
    assert main(["trace", store_path, "0000dead"]) == 1
    srv = make_server(st, port=0)
    import threading
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        port = srv.server_address[1]
        base = "http://127.0.0.1:%d" % port
        with pytest.raises(Exception):
            urllib.request.urlopen(base + "/api/v1/trace?id=" + dec["id"])  # no login
        req = urllib.request.Request(base + "/api/v1/trace?id=%s,%s" % (dec["id"], dec["stats"]),
                                     headers={"Cookie": login_cookie(srv)})
        got = json.loads(urllib.request.urlopen(req).read())
        assert got["roots"] == [dec["id"], dec["stats"]] and got["nodes"][dec["stats"]]["check"]["ok"]
        req = urllib.request.Request(base + "/api/v1/summary", headers={"Cookie": login_cookie(srv)})
        live = json.loads(urllib.request.urlopen(req).read())
        assert live["store_root"] == st.root and live["environment"][0]["local"]["store"] == st.root
    finally:
        srv.shutdown()
        srv.server_close()


def test_report_embeds_the_records_behind_its_numbers(store_path):
    st, view, idx = _run(store_path)
    html = render_report(st)
    data = json.loads(html.split('id="vrsi-data">', 1)[1].split("</script>", 1)[0].replace("<\\/", "</"))
    nodes = data["trace"]["nodes"]
    for d in data["summary"]["decisions"]:
        assert d["id"] in nodes
        for f in d.get("by_split", {}).values():
            assert set(f["evals"]) <= set(nodes)
    assert "trace" not in json.loads(render_report(st, aggregate_only=True).split('id="vrsi-data">', 1)[1]
                                     .split("</script>", 1)[0].replace("<\\/", "</"))


def test_a_failed_evaluation_is_traced_without_a_check(tmp_path):
    p = str(tmp_path / "s")
    with Recorder(p, run="r", metrics=[{"name": "acc"}]) as rec:
        idx = rec.item_index("dev", ["a", "b"])
        h = rec.artifact("x", kind="code")
        rec.eval(h, idx, None, metric="acc", outcome="invalid", error="SyntaxError")
    st = Store(p)
    rid = [r["id"] for r in st.records(types=("eval",))][0]
    node = trace(View.load(st), LogIndex(st), [rid])["nodes"][rid]
    assert "check" not in node and {i["role"] for i in node["inputs"]} == {"artifact", "item_index"}

"""From a template to adapters and a run: resolve(), attach(), the template record, stage numbers."""
import importlib
import sys

import pytest

import vrsi
from vrsi import Recorder, Store, validate_record
from vrsi.core.trace import LogIndex
from vrsi.core.view import View
from vrsi.dashboard.flow import flow
from vrsi.sdk import declared
from vrsi.templates import attach, load, parse, resolve, stage_values

H = "a" * 64


def with_source(row, params=""):
    """The generic template plus one more source row (and optional [params] rows)."""
    text = load("generic").with_id("mine").text().replace(
        "loop,record-api,api,yes,artifact eval decision,\n",
        "loop,record-api,api,yes,artifact eval decision,\n" + row + "\n")
    if params:
        text = text.replace("[stages]", "[params]\nsource,param,type,required,default\n" + params + "\n[stages]")
    return parse(text)


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    """A separately installed package that registers the adapter ``acme``."""
    site = tmp_path / "site"
    (site / "acme_vrsi").mkdir(parents=True)
    (site / "acme_vrsi" / "__init__.py").write_text(
        "from vrsi.sdk import Adapter\n"
        "class AcmeAdapter(Adapter):\n"
        "    name = 'acme'\n"
        "    observes = ('eval',)\n"
        "    def __init__(self, target, *, depth=1, **options):\n"
        "        self.depth = depth\n"
        "        super().__init__(target, **options)\n")
    info = site / "acme_vrsi-2.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: acme-vrsi\nVersion: 2.0\n")
    (info / "entry_points.txt").write_text("[vrsi.adapters]\nacme = acme_vrsi:AcmeAdapter\n")
    monkeypatch.syspath_prepend(str(site))
    importlib.invalidate_caches()
    yield
    sys.modules.pop("acme_vrsi", None)


def test_resolve_states(plugin):
    assert [(s["source"], s["state"]) for s in resolve(load("hf-lora"))] == [
        ("trainer", "builtin"), ("adapter_dir", "builtin")]
    assert "import-adapter" in resolve(load("hf-lora"))[1]["command"]
    got = resolve(with_source("x,acme,callback,no,eval,"))[1]
    assert (got["state"], got["package"], got["package_version"]) == ("installed", "acme-vrsi", "2.0")
    got = resolve(with_source("x,not-here,files,no,eval,"))[1]
    assert got["state"] == "missing" and got["hint"] == "vrsi adapter new not-here --via files"
    assert resolve(with_source("x,hf-trainer,files,no,train,"))[1]["state"] == "mismatch"
    assert "acme_vrsi" not in sys.modules  # resolving reads metadata, it runs no adapter code


def test_attach_records_template_and_what_the_loop_reports(tmp_path):
    store = str(tmp_path / "s")
    with vrsi.attach("generic", store, run="r1") as got:
        assert got.rec.mode == "observe" and got.missing == []
        a = got.rec.artifact("v1", kind="prompt")
        with pytest.raises(LookupError, match="calls the recorder itself"):
            got.adapter("loop")
        with pytest.raises(LookupError, match="no source"):
            got.adapter("nope")
    with attach("generic", store, run="r1"):  # a second session of the same run
        pass
    view = View.load(Store(store))
    assert [(t["template"], t["hash"]) for t in view.templates["r1"]] == [("generic", load("generic").hash)]
    assert declared(view, "r1")["observes"] == ["artifact", "decision", "eval"]
    assert len(view.adapters["r1"]) == 1 and view.artifacts[("r1", a)]["kind"] == "prompt"
    assert Store(store).verify().ok


def test_template_record_is_written_again_only_when_it_changes(tmp_path):
    with Recorder(str(tmp_path / "s"), run="r") as rec:
        rec.declare_template("mine", H)
        rec.declare_template("mine", H)
        rec.declare_template("mine", "b" * 64)
        rec.declare_template("mine", H)
    view = View.load(Store(str(tmp_path / "s")))
    assert [t["hash"][0] for t in view.templates["r"]] == ["a", "b", "a"]
    fl = flow(view, LogIndex(Store(str(tmp_path / "s"))), "r")
    assert fl["unplaced"]["template"] == 3 and "template" not in [n["key"] for n in fl["nodes"]]


@pytest.mark.parametrize("body", [
    {"template": "Mine", "hash": H}, {"template": "mine", "hash": "sha256:" + H},
    {"template": "mine"}, {"template": "mine", "hash": H, "path": "/home/me/t.csv"}])
def test_template_record_is_strict(tmp_path, body):
    with Recorder(str(tmp_path / "s"), run="r") as rec:
        rec.declare_template("mine", H)
    good = next(loc["rec"] for loc in LogIndex(Store(str(tmp_path / "s"))).loc.values()
                if loc["rec"]["t"] == "template")
    assert validate_record(good) == []
    bad = {k: v for k, v in good.items() if k not in ("template", "hash")}
    bad.update(body)
    assert validate_record(bad)


def test_missing_adapter_does_not_stop_the_run(tmp_path):
    tpl = with_source("x,not-here,callback,yes,tool_call,")
    with attach(tpl, str(tmp_path / "s"), run="r") as got:
        assert [s["adapter"] for s in got.missing] == ["not-here"]
        with pytest.raises(LookupError, match="vrsi adapter new not-here --via callback"):
            got.adapter("x")
        got.rec.artifact("v1", kind="prompt")
    assert Store(str(tmp_path / "s")).verify().ok


def test_installed_adapter_needs_consent_and_gets_its_params(plugin, tmp_path):
    tpl = with_source("x,acme,callback,no,eval,", "x,depth,int,no,7\nx,name,str,yes,")
    with attach(tpl, str(tmp_path / "a"), run="r") as got:
        with pytest.raises(PermissionError, match="acme-vrsi 2.0"):
            got.adapter("x", name="n")
        assert "acme_vrsi" not in sys.modules
    with attach(tpl, str(tmp_path / "b"), run="r", allow=["acme"]) as got:
        with pytest.raises(TypeError, match="needs the parameter 'name'"):
            got.adapter("x")
        with pytest.raises(TypeError, match="takes no parameter color"):
            got.adapter("x", name="n", color="red")
        with pytest.raises(TypeError, match="must be int"):
            got.adapter("x", name="n", depth=True)
    view = View.load(Store(str(tmp_path / "b")))
    assert [a["name"] for a in view.adapters["r"]] == ["record-api"]  # no adapter was built


def test_installed_adapter_shares_the_recorder(plugin, tmp_path):
    tpl = with_source("x,acme,callback,no,eval,", "x,depth,int,no,7")
    with attach(tpl, str(tmp_path / "s"), run="r", allow=["acme"]) as got:
        ad = got.adapter("x")
        assert ad.depth == 7 and ad.rec is got.rec and ad.errors == 0
        assert got.adapter("x", depth=2).depth == 2
    bools = with_source("x,acme,callback,no,eval,", "x,depth,bool,no,yes")
    with attach(bools, str(tmp_path / "t"), run="r", allow=["acme"]) as got:
        assert got.adapter("x").depth is True
    view = View.load(Store(str(tmp_path / "s")))
    assert sorted(a["name"] for a in view.adapters["r"]) == ["acme", "record-api"]


def test_builtin_callback_source_checks_params_before_it_imports_the_framework(tmp_path):
    with attach("hf-lora", str(tmp_path / "s"), run="r") as got:
        with pytest.raises(TypeError, match="takes no parameter lr"):
            got.adapter("trainer", lr=0.1)
        with pytest.raises(LookupError, match="import-adapter"):
            got.adapter("adapter_dir")
    assert "r" not in View.load(Store(str(tmp_path / "s"))).adapters  # hf-lora has no api source


def test_stage_values_are_plain_facts_of_the_records():
    tpl = load("hf-lora")
    recs = [{"t": "train"}, {"t": "train_log", "step": 10, "metrics": {"loss": 2.0}},
            {"t": "train_log", "step": 20, "metrics": {"eval_loss": 1.0}},
            {"t": "train_end", "secs": 1.5}, {"t": "train_end", "secs": 2.5}, {"t": "train_end"},
            {"t": "artifact", "kind": "adapter"}, {"t": "artifact", "kind": "prompt"}, {"t": "eval"}]
    recs = [dict(r, id="r%d" % i) for i, r in enumerate(recs)]
    got = {v["stage"]: v for v in stage_values(tpl, recs)}
    assert [got[s]["records"] for s in ("train", "progress", "train_end", "adapter")] == [1, 2, 3, 1]
    assert got["train_end"]["recent"] == ["r5", "r4", "r3"] and got["adapter"]["recent"] == ["r6"]
    step, loss = got["progress"]["tiles"]
    assert (step["value"], step["of"]) == (20, 2) and (loss["value"], loss["of"]) == (2.0, 1)
    assert [(t["metric"], t["value"], t["of"]) for t in got["train_end"]["tiles"]] == [("count", 3, 3), ("sum", 4.0, 2)]
    empty = {v["stage"]: v for v in stage_values(tpl, [])}
    assert empty["progress"]["tiles"][0]["value"] is None and empty["train"]["tiles"][0]["value"] == 0


def test_stage_values_metrics_and_overlapping_stages():
    tpl = load("claude-code")
    recs = [{"t": "tool_call", "outcome": "ok", "latency_ms": 10}, {"t": "tool_call", "outcome": "ok", "latency_ms": 30},
            {"t": "tool_call", "outcome": "denied"}, {"t": "tool_call", "outcome": "ok", "latency_ms": True}]
    recs = [dict(r, id="r%d" % i) for i, r in enumerate(recs * 2)]
    got = {v["stage"]: v for v in stage_values(tpl, recs)}
    assert [got[s]["records"] for s in ("tools", "ok", "error", "denied")] == [8, 6, 0, 2]
    assert got["tools"]["recent"] == ["r7", "r6", "r5", "r4", "r3"] and got["error"]["recent"] == []
    recs = recs[:4]
    got = {v["stage"]: v for v in stage_values(tpl, recs)}
    assert got["tools"]["tiles"][1]["value"] == 20 and got["tools"]["tiles"][1]["of"] == 2
    text = tpl.with_id("m").text().replace("tools,mean,latency_ms,u_ms,2",
                                           "tools,min,latency_ms,,2\ntools,max,latency_ms,,3\ntools,latest,latency_ms,,4")
    tiles = stage_values(parse(text), recs)[0]["tiles"]
    assert [t["value"] for t in tiles] == [4, 10, 30, 30]

"""The diagram of a run by its template: exact version only, numbers from records, icons."""
import json
import threading

import pytest

from conftest import fetch
from vrsi import Recorder, Store, attach, icons
from vrsi.core.trace import LogIndex
from vrsi.core.view import View
from vrsi.dashboard.diagram import template_diagram
from vrsi.dashboard.server import make_server, render_report
from vrsi.dashboard.summary import summarize
from vrsi.templates import load, parse, save

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def diagram(store, run="r", **kw):
    st = Store(store)
    return template_diagram(View.load(st), LogIndex(st), run, **kw)


def run_loop(store, template="generic", library=None):
    with attach(template, store, run="r", library=library) as got:
        rec = got.rec
        dev = rec.item_index("dev", ["q1", "q2", "q3", "q4"])
        a = rec.artifact("v1", kind="prompt")
        rec.eval(a, dev, [True, False, False, False], metric="acc")
        b = rec.artifact("v2", kind="prompt", parents=[a])
        rec.eval(b, dev, [True, True, True, False], metric="acc")
        rec.decide(b, "accept", base=a, by="human")
    return a, b


def test_run_without_template_has_no_template_diagram(tmp_path):
    with Recorder(str(tmp_path / "s"), run="r") as rec:
        rec.artifact("v1", kind="prompt")
    assert diagram(str(tmp_path / "s")) is None
    assert summarize(Store(str(tmp_path / "s")), "r")["template"] is None


def test_numbers_come_from_the_records(tmp_path):
    store = str(tmp_path / "s")
    run_loop(store)
    d = diagram(store, lang="zh-CN")
    tpl = load("generic")
    assert (d["template"], d["hash"], d["found"], d["name"]) == ("generic", tpl.hash, True, "通用循环（记录接口）")
    nodes = {n["stage"]: n for n in d["nodes"]}
    assert [n["stage"] for n in d["nodes"]] == [r["stage"] for r in tpl.stages]
    assert {k: n["records"] for k, n in nodes.items()} == {
        "propose": 0, "candidate": 2, "evaluate": 2, "compare": 0, "decide": 1, "accepted": 1}
    assert nodes["candidate"]["label"] == "候选" and nodes["candidate"]["icon"] == "candidate"
    mean = nodes["evaluate"]["tiles"][1]
    assert (mean["metric"], mean["field"], mean["value"], mean["of"], mean["unit"]) == ("mean", "mean", 0.5, 2, "平均分")
    assert nodes["propose"]["tiles"][1]["value"] is None  # no value: empty, not 0
    index = LogIndex(Store(store))
    for n in d["nodes"]:
        assert len(n["recent"]) == min(n["records"], 5)
        assert all(index.loc[i]["rec"]["t"] == n["record_type"] for i in n["recent"])
    # generic declares artifact, eval and decision: model calls are outside what it reports
    assert nodes["propose"]["reach"] == "unseen" and nodes["candidate"]["reach"] == "declared"
    assert nodes["compare"]["reach"] is None  # stats records are written by vRSI itself
    assert d["edges"][-1] == {"from": "accepted", "to": "candidate", "kind": "feedback", "label": "成为父代"}
    assert set(d["icons"]["images"]) == {"stage", "propose", "candidate", "evaluate", "compare", "decide", "accepted"}
    assert d["icons"]["problems"] == []
    assert "icons" not in diagram(store, with_icons=False)


def test_only_the_recorded_version_is_drawn(tmp_path):
    lib, store = str(tmp_path / "lib"), str(tmp_path / "s")
    v1 = load("generic").with_id("mine")
    save(v1, lib)
    run_loop(store, "mine", lib)
    v2 = parse(v1.text().replace("Candidates", "Variants"))
    save(v2, lib)  # the library's current version is now another one
    d = diagram(store, library=lib)
    assert d["found"] and d["hash"] == v1.hash
    assert {n["stage"]: n["label"] for n in d["nodes"]}["candidate"] == "Candidates"
    other = diagram(store, library=str(tmp_path / "empty"))  # a machine without that version
    assert other == {"run": "r", "snapshot": other["snapshot"], "template": "mine", "hash": v1.hash, "found": False}
    with Recorder(store, run="r") as rec:  # set up again with the changed template: the newest record counts
        rec.declare_template("mine", v2.hash)
    assert {n["stage"]: n["label"] for n in diagram(store, library=lib)["nodes"]}["candidate"] == "Variants"


def test_a_builtin_template_of_another_version_is_not_drawn(tmp_path):
    with Recorder(str(tmp_path / "s"), run="r") as rec:
        rec.declare_template("generic", "0" * 64)
    assert diagram(str(tmp_path / "s"))["found"] is False


def test_user_icons_by_path(tmp_path):
    lib, store = tmp_path / "lib", str(tmp_path / "s")
    lib.mkdir()
    (lib / "pics").mkdir()
    (lib / "pics" / "mine.png").write_bytes(PNG)
    (tmp_path / "abs.png").write_bytes(PNG)
    (lib / "notes.png").write_text("not an image")
    text = load("generic").with_id("mine").text()
    for stage, icon in (("candidate", "mine"), ("evaluate", "far"), ("decide", "broken"), ("accepted", "gone")):
        old = next(line for line in text.splitlines() if line.startswith(stage + ",s_"))
        cells = old.split(",")
        cells[5] = icon
        text = text.replace(old, ",".join(cells))
    text += "\n[icons]\nicon,path\nmine,pics/mine.png\nfar,%s\nbroken,notes.png\ngone,absent.png\n" % (tmp_path / "abs.png")
    save(parse(text), str(lib))
    run_loop(store, "mine", str(lib))
    d = diagram(store, library=str(lib))
    images = d["icons"]["images"]
    assert images["mine"] == images["far"] == icons.image(str(tmp_path / "abs.png"))
    assert sorted((p["icon"], p["problem"]) for p in d["icons"]["problems"]) == [
        ("broken", "neither PNG nor JPEG"), ("gone", "not a file")]
    nodes = {n["stage"]: n for n in d["nodes"]}
    assert (nodes["candidate"]["icon"], nodes["decide"]["icon"], nodes["accepted"]["icon"]) == ("mine", "stage", "stage")
    assert str(tmp_path) not in json.dumps(d)  # the page gets the image, never the path


def test_summary_report_and_endpoint_carry_the_template_diagram(tmp_path, monkeypatch):
    store = str(tmp_path / "s")
    run_loop(store)
    st = Store(store)
    summ = summarize(st, "r")
    assert summ["template"]["found"] and summ["template"]["icons"]["images"]
    html = render_report(st, run="r", lang="de")
    data = json.loads(html.split('id="vrsi-data">', 1)[1].split("</script>", 1)[0].replace("<\\/", "</"))
    t = data["summary"]["template"]
    assert t["name"] == "Allgemeine Schleife (Aufzeichnungsschnittstelle)"
    for n in t["nodes"]:  # the records behind every box are embedded, so the box opens offline
        assert set(n["recent"]) <= set(data["trace"]["nodes"])
    for needle in ("https://", 'src="', "url("):
        assert needle not in html
    srv = make_server(st, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = "http://127.0.0.1:%d/api/v1/" % srv.server_address[1]
        polled = json.loads(fetch(srv, base + "flow?run=r&lang=ja").read())["template"]
        assert polled["name"] == "汎用ループ（記録インターフェース）" and "icons" not in polled
        assert [n["records"] for n in polled["nodes"]] == [n["records"] for n in t["nodes"]]
        full = json.loads(fetch(srv, base + "summary?run=r&lang=ko").read())["template"]
        assert full["nodes"][1]["label"] == "후보" and full["icons"]["images"]["candidate"].startswith("data:image/svg+xml")
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("tid", ["selftrain", "hf-lora", "claude-code", "sft-data"])
def test_every_builtin_template_draws(tmp_path, tid):
    with attach(tid, str(tmp_path / "s"), run="r"):
        pass
    d = diagram(str(tmp_path / "s"))
    assert d["found"] and all(n["records"] == 0 and n["icon"] in d["icons"]["images"] for n in d["nodes"])
    assert d["icons"]["problems"] == []

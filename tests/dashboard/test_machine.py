"""The run as a state machine: states and moves read from the log, compared with the template as facts."""
import json
import threading
import urllib.error

import pytest

from conftest import fetch
from vrsi import Recorder, Store, attach
from vrsi.core.trace import LogIndex
from vrsi.core.view import View
from vrsi.dashboard.diagram import recorded_template, template_diagram
from vrsi.dashboard.flow import states_of
from vrsi.dashboard.machine import RECENT, run_records, state_machine
from vrsi.dashboard.server import make_server, render_report
from vrsi.dashboard.summary import summarize
from vrsi.templates import builtin_ids, load, parse, save, stages_of


def loaded(store):
    st = Store(store)
    return View.load(st), LogIndex(st)


def machine(store, run="r", library=None, upto=None, by_template=True):
    view, index = loaded(store)
    tpl = recorded_template(view, run, library) if by_template else None
    return state_machine(view, index, run, tpl, upto)


def moves(m):
    return {(t["from"], t["to"]): t["n"] for t in m["transitions"]}


def run_loop(store, template="generic", library=None):
    """candidate, evaluate, candidate, evaluate, decide (accept): two rounds, one decision."""
    with attach(template, store, run="r", library=library) as got:
        rec = got.rec
        dev = rec.item_index("dev", ["q1", "q2", "q3", "q4"])
        a = rec.artifact("v1", kind="prompt")
        rec.eval(a, dev, [True, False, False, False], metric="acc")
        b = rec.artifact("v2", kind="prompt", parents=[a])
        rec.eval(b, dev, [True, True, True, False], metric="acc")
        rec.decide(b, "accept", base=a, by="human")


def test_states_and_moves_are_read_from_the_log(tmp_path):
    store = str(tmp_path / "s")
    run_loop(store)
    m = machine(store, by_template=False)
    assert (m["by"], m["start"], m["current"]) == ("records", "candidate", "accepted")
    assert [s["key"] for s in m["states"]] == ["candidate", "evaluate", "decide", "accepted"]  # first appearance
    assert moves(m) == {("candidate", "evaluate"): 2, ("evaluate", "candidate"): 1,
                        ("evaluate", "decide"): 1, ("decide", "accepted"): 1}
    assert all(t["defined"] is None and not s["outside"] for t in m["transitions"] for s in m["states"])
    view, index = loaded(store)
    records = list(run_records(view, index, "r"))
    assert m["total"] == m["at"] == len(records) and m["cursor"]["id"] == records[-1]["id"]
    # every count goes back to records: a move names the records that arrived
    back = next(t for t in m["transitions"] if (t["from"], t["to"]) == ("evaluate", "candidate"))
    assert [index.loc[i]["rec"]["t"] for i in back["recent"]] == ["artifact"]
    assert back["first"] == back["last"] and back["first"]["id"] == back["recent"][0]
    # one accepting decision is in `decide` and then in `accepted`: the same record arrives in both
    assert states_of(records[-1]) == ["decide", "accepted"]
    assert {s["key"]: s["recent"] for s in m["states"]}["accepted"] == [records[-1]["id"]]
    assert states_of(records[0]) == []  # the `run` record describes the run and is in no state


def test_moves_are_compared_with_the_template_without_a_verdict(tmp_path):
    store = str(tmp_path / "s")
    run_loop(store)
    m = machine(store)
    tpl = load("generic")
    assert m["by"] == "template" and [s["key"] for s in m["states"]] == [r["stage"] for r in tpl.stages]
    drawn = {(e["from"], e["to"]) for e in tpl.edges}
    by_pair = {(t["from"], t["to"]): t for t in m["transitions"]}
    assert set(by_pair) >= drawn  # every arrow of the template is listed, also one that never happened
    for pair, t in by_pair.items():
        assert t["defined"] is (pair in drawn)
    assert {p for p, t in by_pair.items() if t["n"] == 0} == {
        ("propose", "candidate"), ("evaluate", "compare"), ("compare", "decide"), ("accepted", "candidate")}
    assert {p for p, t in by_pair.items() if not t["defined"]} == {("evaluate", "candidate"), ("evaluate", "decide")}
    assert all(t["first"] is None and t["recent"] == [] for t in by_pair.values() if t["n"] == 0)
    # the states hold exactly the records the template diagram counts
    view, index = loaded(store)
    counted = {n["stage"]: n["records"] for n in template_diagram(view, index, "r")["nodes"]}
    assert {s["key"]: s["visits"] for s in m["states"]} == counted
    assert set(m["transitions"][0]) == {"from", "to", "n", "first", "last", "recent", "defined"}  # no verdict field


def test_stays_are_not_moves_and_a_record_type_outside_the_template_gets_its_own_state(tmp_path):
    store = str(tmp_path / "s")
    with attach("generic", store, run="r") as got:
        rec = got.rec
        a = rec.artifact("v1", kind="prompt")
        for i in range(RECENT + 2):
            rec.artifact("w%d" % i, kind="prompt", parents=[a])
        rec.tool_call("search", harness="test")
        rec.tool_call("search", harness="test")
    m = machine(store)
    states = {s["key"]: s for s in m["states"]}
    assert (states["candidate"]["visits"], states["candidate"]["entries"]) == (RECENT + 3, 1)
    assert len(states["candidate"]["recent"]) == RECENT
    assert states["tool_call"]["outside"] and states["tool_call"]["visits"] == 2
    assert moves(m)[("candidate", "tool_call")] == 1 and ("candidate", "candidate") not in moves(m)
    assert next(t for t in m["transitions"] if t["to"] == "tool_call")["defined"] is False
    assert m["current"] == "tool_call"


def test_an_arrow_from_a_stage_to_itself_counts_the_stays(tmp_path):
    lib = str(tmp_path / "lib")
    text = load("generic").text().replace("accepted,candidate,feedback,e_parent",
                                        "accepted,candidate,feedback,e_parent\ncandidate,candidate,flow,")
    tpl = parse(text.replace("id,generic", "id,mine"))
    save(tpl, lib)
    store = str(tmp_path / "s")
    with attach("mine", store, run="r", library=lib) as got:
        for i in range(3):
            got.rec.artifact("v%d" % i, kind="prompt")
    m = machine(store, library=lib)
    loop = next(t for t in m["transitions"] if (t["from"], t["to"]) == ("candidate", "candidate"))
    assert (loop["n"], loop["defined"]) == (2, True)
    assert stages_of(tpl, {"t": "decision", "verdict": "accept"}) == ["decide", "accepted"]


def test_looking_back_gives_the_machine_after_the_first_records(tmp_path):
    store = str(tmp_path / "s")
    run_loop(store)
    full = machine(store)
    view, index = loaded(store)
    records = list(run_records(view, index, "r"))
    first_art = next(i for i, r in enumerate(records) if r["t"] == "artifact") + 1
    at = machine(store, upto=first_art)
    assert (at["at"], at["total"], at["current"], at["start"]) == (first_art, full["total"], "candidate", "candidate")
    assert at["cursor"]["id"] == records[first_art - 1]["id"] and all(t["n"] == 0 for t in at["transitions"])
    assert machine(store, upto=0)["current"] is None and machine(store, upto=0)["cursor"] is None
    assert machine(store, upto=10 ** 6) == full  # past the end: everything
    assert len(list(run_records(view, index, "r", 3))) == 3
    # the numbers of the template diagram stop at the same record
    nodes = {n["stage"]: n["records"] for n in template_diagram(view, index, "r", upto=first_art + 1)["nodes"]}
    assert (nodes["candidate"], nodes["evaluate"], nodes["decide"]) == (1, 1, 0)


def test_a_run_without_records_in_a_state_and_another_run_in_the_store(tmp_path):
    store = str(tmp_path / "s")
    with Recorder(store, run="empty"):
        pass
    with Recorder(store, run="other") as rec:
        rec.artifact("v1", kind="prompt")
    m = machine(store, run="empty")
    assert (m["states"], m["transitions"], m["start"], m["current"]) == ([], [], None, None)
    assert m["total"] == 2 and machine(store, run="other")["current"] == "candidate"  # run and env records


def test_summary_report_and_endpoint_carry_the_machine(tmp_path):
    store = str(tmp_path / "s")
    run_loop(store)
    st = Store(store)
    summ = summarize(st, "r")
    assert summ["machine"] == machine(store)
    html = render_report(st)
    data = json.loads(html.split('id="vrsi-data">', 1)[1].split("</script>", 1)[0].replace("<\\/", "</"))
    for part in summ["machine"]["states"] + summ["machine"]["transitions"]:  # boxes and arrows open offline
        assert set(part["recent"]) <= set(data["trace"]["nodes"])
    srv = make_server(st, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = "http://127.0.0.1:%d/api/v1/flow?run=r" % srv.server_address[1]
        live = json.loads(fetch(srv, url).read())
        age = live["machine"].pop("age_secs")  # the endpoint also says how old the latest record is
        assert 0 <= age < 60 and summ["machine"].pop("age_secs") is None
        assert live["machine"] == json.loads(json.dumps(summ["machine"]))
        back = json.loads(fetch(srv, url + "&upto=6").read())
        assert (back["machine"]["at"], back["machine"]["total"]) == (6, live["machine"]["total"])
        assert back["latest"] == live["latest"]  # the diagram of recorded links is not cut
        assert sum(n["records"] for n in back["template"]["nodes"]) == 1
        for bad in ("-1", "1.5", "x", "9" * 13):
            with pytest.raises(urllib.error.HTTPError) as err:
                fetch(srv, url + "&upto=" + bad)
            assert err.value.code == 400
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("tid", builtin_ids())
def test_every_builtin_template_gives_a_machine(tmp_path, tid):
    store = str(tmp_path / "s")
    with attach(tid, store, run="r") as got:
        got.rec.artifact("v1", kind="weights" if tid in ("selftrain", "hf-lora", "sft-data") else "prompt")
    m = machine(store)
    tpl = load(tid)
    assert m["by"] == "template" and len(m["states"]) >= len(tpl.stages)
    assert sum(1 for t in m["transitions"] if t["defined"]) == len({(e["from"], e["to"]) for e in tpl.edges})

"""Process diagram: stages and links are built from the run's records and from nothing else,
and the set of boxes follows the loop that wrote them."""
import json
import threading
import urllib.error
import urllib.request

from conftest import fetch
from vrsi import Recorder, Store
from vrsi.core.schema import RECORD_TYPES, STORE_LEVEL_TYPES
from vrsi.core.trace import LogIndex
from vrsi.core.view import View
from vrsi.dashboard.flow import _BY_TYPE, RECENT, SETUP_TYPES, flow
from vrsi.dashboard.server import make_server, render_report
from vrsi.dashboard.summary import run_flow, summarize


def _loop(path):
    """One base, three candidates: accepted, rejected, and one that was never evaluated or decided."""
    with Recorder(path, run="r", metrics=[{"name": "acc"}]) as rec:
        dev = rec.item_index("dev", ["a", "b", "c", "d"])
        base = rec.artifact("base", kind="prompt")
        rec.eval(base, dev, [True, False, False, False], metric="acc")
        c1 = rec.artifact("c1", kind="prompt", parents=[base])
        rec.model_call("local", "m", role="proposer", artifact=c1, tok={"in": 100, "out": 20})
        rec.model_call("local", "m", role="judge", tok={"in": 7, "out": 3}, cost={"usd": 0.5})
        rec.model_call("local", "m", role="evaluator")  # no token count recorded
        rec.eval(c1, dev, {"a": True, "b": True, "c": False}, metric="acc", cost={"secs": 2.0})
        rec.decide(c1, "accept", base=base, metric="acc")
        c2 = rec.artifact("c2", kind="skill", parents=[c1])
        rec.eval(c2, dev, [False, False, False, False], metric="acc")
        rec.decide(c2, "reject", base=c1, metric="acc")
        rec.artifact("c3", kind="prompt")  # no parent, no evaluation, no decision
    st = Store(path)
    return st, View.load(st), LogIndex(st)


def _by_key(f):
    return {n["key"]: n for n in f["nodes"]}, {e["key"]: (e["from"], e["to"], e["n"], e["of"]) for e in f["edges"]}


def test_nodes_and_edges_count_what_was_recorded(store_path):
    st, view, idx = _loop(store_path)
    f = flow(view, idx, "r")
    nodes, edges = _by_key(f)
    # the run is in observe mode and made no reuse query: no reuse box, and that is said
    assert [n["key"] for n in f["nodes"]] == ["propose", "candidate", "evaluate", "compare", "decide", "accepted"]
    assert f["absent"] == ["reuse", "model_other"]
    assert [(n["lane"], n["unit"], n["main"]) for n in f["nodes"]] == [
        ("main", "calls", 1), ("main", "artifacts", 4), ("main", "evals", 3), ("main", "stats", 2),
        ("main", "decisions", 2), ("main", "artifacts", 1)]
    assert nodes["propose"]["facts"] == {"calls": 1, "calls_tok": 1, "tok_in": 100, "tok_out": 20}
    assert nodes["candidate"]["records"] == 4
    assert nodes["candidate"]["facts"] == {"artifacts": 4, "kinds": {"prompt": 3, "skill": 1}}
    ev = nodes["evaluate"]
    assert ev["records"] == 5  # three eval records and two model calls
    assert ev["facts"] == {"evals": 3, "splits": {"dev": 3}, "item_results": 11, "secs": 2.0,
                           "calls": 2, "calls_tok": 1, "tok_in": 7, "tok_out": 3, "usd": 0.5}
    assert nodes["compare"]["records"] == 2 and nodes["compare"]["facts"] == {} and nodes["compare"]["computed"]
    assert nodes["decide"]["facts"] == {"accept": 1, "reject": 1, "hold": 0, "by": {"rsi": 2}}
    acc = nodes["accepted"]
    assert acc["records"] == 1 and acc["derived"] == "decision"
    assert acc["facts"] == {"artifacts": 1, "latest": view.accepted("r")[0]}
    assert acc["recent"] == [view.decisions["r"][0]["id"]]
    assert edges == {"named": ("propose", "candidate", 1, 4),
                     "evaluated": ("candidate", "evaluate", 3, 4),
                     "compared": ("evaluate", "compare", 3, 3),
                     "with_stats": ("compare", "decide", 2, 2),
                     "decided": ("candidate", "decide", 2, 4),
                     "accepted": ("decide", "accepted", 1, 2),
                     "parent": ("accepted", "candidate", 2, 3)}
    # the last record of the run is the artifact c3
    assert f["latest"] == "candidate" and f["snapshot"] == view.snapshot
    assert nodes["candidate"]["last"]["seq"] == max(loc["rec"]["seq"] for loc in idx.loc.values()
                                                    if loc["rec"].get("run") == "r")


def test_every_record_of_the_run_is_in_one_stage_or_listed_as_unplaced(store_path):
    st, view, idx = _loop(store_path)
    f = flow(view, idx, "r")
    nodes, _ = _by_key(f)
    in_run = [loc["rec"] for loc in idx.loc.values() if loc["rec"].get("run") == "r"]
    own = sum(n["records"] for n in f["nodes"] if "derived" not in n)
    assert own + sum(f["unplaced"].values()) == len(in_run)
    assert set(f["unplaced"]) == {"run", "item_index", "env"}
    for n in f["nodes"]:
        assert sum(n["src"].values()) == n["records"] and len(n["recent"]) == min(RECENT, n["records"])
        for rid in n["recent"] + [m["id"] for m in (n["first"], n["last"]) if m]:
            assert idx.loc[rid]["rec"]["run"] == "r"
        if n["records"]:
            assert n["recent"][0] == n["last"]["id"] and n["first"]["seq"] <= n["last"]["seq"]


def test_boxes_follow_the_loop(store_path):
    """A loop that reports only weights and role-less model calls: the shared stages stay, as
    not recorded; stages nothing speaks of are left out and named; extra records get a box."""
    with Recorder(store_path, run="r", source="imp") as rec:
        w = rec.artifact("only", kind="weights")
        rec.model_call("local", "m")
        rec.model_call("local", "m", role="other")
        rec.latent("sha256:" + "ab" * 32, space="sha256:" + "cd" * 32, dtype="f32", shape=[8],
                   artifact=w, personal=False)
        rec.latent("sha256:" + "ef" * 32, space="sha256:" + "cd" * 32, dtype="f32", shape=[8],
                   personal=False)
    st = Store(store_path)
    f = flow(View.load(st), LogIndex(st), "r")
    nodes, edges = _by_key(f)
    assert [n["key"] for n in f["nodes"]] == ["candidate", "evaluate", "compare", "decide", "accepted",
                                              "model_other", "latent"]
    assert f["absent"] == ["propose", "reuse"]
    assert nodes["model_other"]["facts"] == {"calls": 2} and nodes["model_other"]["main"] == 2
    assert nodes["model_other"]["src"] == {"obs": 0, "inf": 0, "imp": 2}
    for k in ("evaluate", "compare", "decide", "accepted"):  # shared by every loop: kept, empty
        assert nodes[k]["records"] == 0 and nodes[k]["facts"] == {} and "derived" not in nodes[k]
    # a record type without a stage definition: its own box, linked by the artifacts it names
    lat = nodes["latent"]
    assert lat["auto"] and (lat["lane"], lat["unit"], lat["records"], lat["main"]) == ("side", "records", 2, 2)
    assert edges["about"] == ("candidate", "latent", 1, 2) and f["latest"] == "latent"
    assert set(edges) == {"evaluated", "compared", "with_stats", "decided", "accepted", "parent", "about"}
    assert all(e[2] == 0 for k, e in edges.items() if k != "about")
    assert edges["evaluated"][3] == 1 and edges["parent"][3] == 0
    assert set(f["unplaced"]) == {"run", "env"}
    # the stage tables name real record types only
    assert set(SETUP_TYPES) | set(_BY_TYPE) <= set(RECORD_TYPES) - set(STORE_LEVEL_TYPES)


def test_record_types_added_later_get_boxes_and_links_without_a_change(store_path):
    """Two record types this version does not know, placed in the index the way a later
    version's log would deliver them: one refers to an artifact, the other to the first."""
    st, view, idx = _loop(store_path)
    art = view.order["r"][1]
    last = max(loc["rec"]["seq"] for loc in idx.loc.values())
    view.snapshot = last + 4
    for i, body in enumerate(({"t": "train", "base": art}, {"t": "train_log", "train": "T1"},
                              {"t": "train_log", "train": "elsewhere"})):
        rid = "T%d" % (i + 1)
        idx.loc[rid] = {"rec": dict(body, id=rid, run="r", seq=last + 1 + i, src="obs", ts="t")}
    f = flow(view, idx, "r")
    nodes, _ = _by_key(f)
    assert [n["key"] for n in f["nodes"]][-2:] == ["train", "train_log"] and f["latest"] == "train_log"
    assert nodes["train"]["auto"] and nodes["train_log"]["records"] == 2
    extra = [(e["from"], e["to"], e["n"], e["of"]) for e in f["edges"] if e["key"] == "about"]
    assert extra == [("candidate", "train", 1, 1), ("train", "train_log", 1, 2)]


def test_reuse_is_shown_when_declared_or_used_and_snapshot_bound(store_path):
    with Recorder(store_path, run="quiet", mode="reuse", reuse=["eval_cache"]) as rec:
        rec.artifact("a", kind="prompt")
    with Recorder(store_path, run="r", mode="reuse", reuse=["eval_cache"], metrics=[{"name": "acc"}]) as rec:
        dev = rec.item_index("dev", ["a", "b"])
        a = rec.artifact("a", kind="prompt")
        rec.eval(a, dev, [True, False], metric="acc")
        assert rec.reuse.eval_cache(a, split="dev", metric="acc").ok
        assert rec.reuse.parent_select(metric="acc").outcome == "denied"  # feature not enabled
    st = Store(store_path)
    view, idx = View.load(st), LogIndex(st)
    # declared by the run's mode, nothing recorded: an empty box, not an omission
    quiet, qe = _by_key(flow(view, idx, "quiet"))
    assert quiet["reuse"]["declared"] and quiet["reuse"]["records"] == 0
    assert qe["read_ok"] == ("reuse", "candidate", 0, 0)  # no propose stage: the loop starts at candidates
    nodes, edges = _by_key(flow(view, idx, "r"))
    assert nodes["reuse"]["records"] == 2 and nodes["reuse"]["facts"] == {"outcomes": {"ok": 1, "denied": 1}}
    assert edges["read_ok"] == ("reuse", "candidate", 1, 2)
    # a view of an earlier snapshot gives the diagram of that moment
    early = View.load(st, until=nodes["reuse"]["first"]["seq"])
    n2, _ = _by_key(flow(early, idx, "r"))
    assert n2["reuse"]["records"] == 0 and n2["evaluate"]["records"] == 1


def test_summary_report_and_endpoint_carry_the_diagram(store_path):
    st, view, idx = _loop(store_path)
    f = flow(view, idx, "r")
    assert summarize(st)["flow"] == f == run_flow(view, idx) == run_flow(view, idx, "r")
    assert run_flow(view, idx, "nope") == {"run": None, "snapshot": view.snapshot}
    html = render_report(st)
    data = json.loads(html.split('id="vrsi-data">', 1)[1].split("</script>", 1)[0].replace("<\\/", "</"))
    assert data["summary"]["flow"]["edges"] == f["edges"]
    for n in f["nodes"]:  # the records behind every box are embedded, so the box opens offline
        assert set(n["recent"]) <= set(data["trace"]["nodes"])
    srv = make_server(st, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = "http://127.0.0.1:%d/api/v1/flow" % srv.server_address[1]
        try:
            urllib.request.urlopen(url)
            raise AssertionError("without a login it must be refused")
        except urllib.error.HTTPError as exc:
            assert exc.code == 401
        got = json.loads(fetch(srv, url + "?run=r").read())
        assert got.pop("template") is None  # the run was not set up from a template
        assert got.pop("machine")["by"] == "records"
        assert got == json.loads(json.dumps(f))
        # a record appended while the server runs shows up on the next request
        with Recorder(store_path, run="r") as rec:
            rec.artifact("late", kind="prompt")
        later = json.loads(fetch(srv, url).read())
        assert later["snapshot"] > f["snapshot"] and later["latest"] == "candidate"
        assert _by_key(later)[0]["candidate"]["facts"]["artifacts"] == 5
    finally:
        srv.shutdown()
        srv.server_close()


def test_adapter_declaration_tells_unseen_from_not_reported(store_path):
    """An adapter that reports artifacts, evaluations, proposer calls and tool calls, and
    says so: decisions are outside its view, tool calls are in view but none came."""
    with Recorder(store_path, run="r", metrics=[{"name": "acc"}]) as rec:
        rec.declare_adapter("demo", via="callback", observes=["artifact", "eval", "model_call", "tool_call"],
                            roles=["proposer"])
        dev = rec.item_index("dev", ["a", "b"])
        a = rec.artifact("a", kind="prompt")
        rec.eval(a, dev, [True, False], metric="acc")
    st = Store(store_path)
    view, idx = View.load(st), LogIndex(st)
    f = flow(view, idx, "r")
    nodes, _ = _by_key(f)
    assert f["adapters"] == {"names": ["demo"], "roles": ["proposer"],
                             "observes": ["artifact", "eval", "model_call", "tool_call"]}
    assert f["unplaced"]["adapter"] == 1 and "adapter" not in nodes  # a setup record, not a stage
    # reported types: a box even without records, marked as declared
    assert [n["key"] for n in f["nodes"]] == ["propose", "candidate", "evaluate", "compare", "decide",
                                              "accepted", "tool_call"]
    for k in ("propose", "candidate", "evaluate", "tool_call"):
        assert nodes[k]["declared"] and "unseen" not in nodes[k]
    assert nodes["propose"]["records"] == 0 and nodes["tool_call"]["records"] == 0 and nodes["tool_call"]["auto"]
    # types the adapter does not report: the shared stages stay as boxes marked unseen,
    # the optional one is named as unseen instead of absent
    assert nodes["decide"]["unseen"] and nodes["accepted"]["unseen"] and "declared" not in nodes["decide"]
    assert f["unseen"] == ["model_other"] and f["absent"] == ["reuse"]
    # vRSI writes these itself: no statement either way
    assert "declared" not in nodes["compare"] and "unseen" not in nodes["compare"]


def test_declaration_without_roles_and_records_outside_it(store_path):
    with Recorder(store_path, run="r") as rec:
        rec.declare_adapter("files", via="files", observes=["artifact", "model_call"])
        w = rec.artifact("w", kind="weights")
        rec.latent("sha256:" + "ab" * 32, space="sha256:" + "cd" * 32, dtype="f32", shape=[8],
                   artifact=w, personal=False)  # written by the loop itself, not by the adapter
    st = Store(store_path)
    f = flow(View.load(st), LogIndex(st), "r")
    nodes, _ = _by_key(f)
    # model calls reported without naming roles: any role may come
    assert nodes["propose"]["declared"] and nodes["model_other"]["declared"] and f["adapters"]["roles"] is None
    assert nodes["latent"]["records"] == 1 and nodes["latent"]["unseen"]  # recorded, though not declared
    assert f["unseen"] == [] and nodes["evaluate"]["unseen"]
    # a run without a declaration states nothing
    assert flow(View.load(st), LogIndex(st), "other")["adapters"] is None

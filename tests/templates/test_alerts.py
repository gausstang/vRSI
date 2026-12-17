"""Rules of the template's author ([alerts]): strict reading, plain evaluation, no effect on old hashes."""
import pytest

from vrsi import Store, attach
from vrsi.core.ids import parse_ts
from vrsi.core.trace import LogIndex
from vrsi.core.view import View
from vrsi.dashboard.diagram import recorded_template
from vrsi.dashboard.machine import run_records, state_machine
from vrsi.templates import TemplateError, builtin_ids, evaluate_alerts, load, parse, save

HEADER = "alert,label,level,on,stage,from,to,metric,field,is,op,value"
RULES = """low_score,a_low,warn,stage,evaluate,,,latest,mean,,lt,0.5
many_rejects,a_rej,alarm,streak,decide,,,,verdict,!accept,ge,2
back,a_back,info,move,,evaluate,candidate,,,,gt,0
stalled,a_quiet,alarm,quiet,,,,,,,gt,600
eval_quiet,a_quiet,info,quiet,evaluate,,,,,,gt,600
no_props,a_low,info,stage,propose,,,mean,latency_ms,,gt,1"""
LABELS = """a_low,Score is low,分数偏低,,,,,
a_rej,Rejected in a row,连续被拒,,,,,
a_back,Went back,回到候选,,,,,
a_quiet,No new record,没有新记录,,,,,"""


def with_alerts(rules=RULES, labels=LABELS, base="generic"):
    text = load(base).text().replace("id,%s" % base, "id,mine")
    return text + "\n" + labels + "\n\n[alerts]\n" + HEADER + "\n" + rules + "\n"


def problems(rules, labels=LABELS):
    with pytest.raises(TemplateError) as err:
        parse(with_alerts(rules, labels))
    return [(p[0], p[2], p[3]) for p in err.value.problems]


def test_builtin_templates_have_no_rules_and_keep_their_hashes():
    # the hashes that runs recorded before [alerts] existed must still find their template
    known = {"generic": "6fac507f84c5", "selftrain": "abbfc2f781e7", "hf-lora": "ab6010eed342",
             "claude-code": "1b0531d3e2ab", "sft-data": "bba25926e3a3", "kernel-opt": "1191df8752f8"}
    for tid in builtin_ids():
        tpl = load(tid)
        assert tpl.alerts == [] and "[alerts]" not in tpl.text()  # vRSI ships no rule of its own
        assert tpl.hash[:12] == known[tid]


def test_rules_are_part_of_the_version_and_survive_writing(tmp_path):
    tpl = parse(with_alerts())
    assert [r["alert"] for r in tpl.alerts] == ["low_score", "many_rejects", "back", "stalled", "eval_quiet", "no_props"]
    assert parse(tpl.text()).hash == tpl.hash != parse(with_alerts(RULES.replace("0.5", "0.6"))).hash
    assert tpl.hash != load("generic").with_id("mine").hash


@pytest.mark.parametrize("rule, column, message", [
    ("x,a_low,red,stage,evaluate,,,count,,,gt,1", "level", "not one of"),
    ("x,a_low,warn,stage,evaluate,,,count,,,above,1", "op", "not one of"),
    ("x,a_low,warn,stage,evaluate,,,count,,,gt,many", "value", "must be a number"),
    ("x,a_low,warn,stage,evaluate,,,count,,,gt,=1+1", "value", "formula"),
    ("x,a_low,warn,loop,evaluate,,,count,,,gt,1", "on", "not one of"),
    ("x,a_low,warn,stage,nowhere,,,count,,,gt,1", "stage", "no stage"),
    ("x,a_low,warn,stage,,,,count,,,gt,1", "stage", "needs it"),
    ("x,a_low,warn,stage,evaluate,,,count,mean,,gt,1", "field", "count takes no field"),
    ("x,a_low,warn,stage,evaluate,,,mean,metric,,gt,1", "field", "not a number field"),
    ("x,a_low,warn,stage,evaluate,decide,,mean,mean,,gt,1", "from", "does not use it"),
    ("x,a_low,warn,move,,evaluate,nowhere,,,,gt,1", "to", "no stage"),
    ("x,a_low,warn,move,evaluate,evaluate,decide,,,,gt,1", "stage", "does not use it"),
    ("x,a_low,warn,quiet,,,,count,,,gt,1", "metric", "does not use it"),
    ("x,a_low,warn,streak,decide,,,,verdict,,ge,2", "is", "needs it"),
    ("x,a_low,warn,streak,evaluate,,,,mean,low,ge,2", "field", "not a text field"),
    ("x,nolabel,warn,stage,evaluate,,,count,,,gt,1", "label", "no label"),
    ("x,a_low,warn,stage,evaluate,,,count,,,gt,1\nx,a_low,warn,stage,evaluate,,,count,,,gt,2", "alert", "defined twice"),
])
def test_a_wrong_rule_makes_the_file_invalid(rule, column, message):
    found = problems(rule)
    assert any(sec == "alerts" and col == column and message in msg for sec, col, msg in found), found


def run_loop(tmp_path):
    lib = str(tmp_path / "lib")
    save(parse(with_alerts()), lib)
    store = str(tmp_path / "s")
    with attach("mine", store, run="r", library=lib) as got:
        rec = got.rec
        dev = rec.item_index("dev", ["q1", "q2", "q3", "q4"])
        base = rec.artifact("v0", kind="prompt")
        rec.eval(base, dev, [True, True, True, False], metric="acc")
        for i, verdict in enumerate(("accept", "reject", "hold")):
            a = rec.artifact("v%d" % (i + 1), kind="prompt", parents=[base])
            rec.eval(a, dev, [i == 0, False, False, False], metric="acc")
            rec.decide(a, verdict, base=base, by="human")
    st = Store(store)
    return View.load(st), LogIndex(st), lib


def test_rules_read_plain_numbers_from_the_records(tmp_path):
    view, index, lib = run_loop(tmp_path)
    tpl = recorded_template(view, "r", lib)
    records = list(run_records(view, index, "r"))
    last = parse_ts(records[-1]["ts"])
    got = {r["alert"]: r for r in evaluate_alerts(tpl, records, {("evaluate", "candidate"): 0}, last + 700 * 10 ** 9)}
    assert (got["low_score"]["observed"], got["low_score"]["holds"]) == (0.0, True)
    assert index.loc[got["low_score"]["recent"][0]]["rec"]["t"] == "eval"
    assert (got["many_rejects"]["observed"], got["many_rejects"]["holds"]) == (2, True)  # reject, hold after the accept
    assert [index.loc[i]["rec"]["verdict"] for i in got["many_rejects"]["recent"]] == ["hold", "reject"]
    assert (got["back"]["observed"], got["back"]["holds"], got["back"]["recent"]) == (0, False, [])
    assert got["stalled"]["observed"] == 700.0 and got["stalled"]["holds"] is True
    assert got["eval_quiet"]["observed"] >= 700.0  # the latest evaluation is older than the latest record
    assert (got["no_props"]["observed"], got["no_props"]["holds"]) == (None, None)  # no number: not 0, not judged
    assert got["low_score"]["value"] == 0.5 and got["low_score"]["level"] == "warn"
    # without a time of reading a rule on quiet time is not evaluated
    silent = {r["alert"]: r for r in evaluate_alerts(tpl, records, {})}
    assert (silent["stalled"]["observed"], silent["stalled"]["holds"]) == (None, None)
    assert evaluate_alerts(tpl, [], {}, last)[3]["holds"] is None  # no record at all


def test_the_state_machine_carries_facts_and_rules_and_keeps_them_apart(tmp_path):
    view, index, lib = run_loop(tmp_path)
    tpl = recorded_template(view, "r", lib)
    records = list(run_records(view, index, "r"))
    now = parse_ts(records[-1]["ts"]) + 5 * 10 ** 9
    m = state_machine(view, index, "r", tpl, now_ns=now, lang="zh-CN")
    states = {s["key"]: s for s in m["states"]}
    assert states["decide"]["verdicts"] == {"accept": 1, "reject": 1, "hold": 1}
    assert states["accepted"]["verdicts"] == {"accept": 1} and states["evaluate"]["verdicts"] == {}
    assert m["age_secs"] == 5.0
    rules = {r["alert"]: r for r in m["alerts"]}
    assert rules["back"]["observed"] == 1 and rules["back"]["holds"] and rules["back"]["text"] == "回到候选"
    assert rules["stalled"]["holds"] is False and rules["many_rejects"]["text"] == "连续被拒"
    assert "alerts" not in states["decide"] and all("holds" not in s for s in m["states"])  # facts carry no verdict
    # looking back: the rules read the records up to there, and "now" is not used
    back = state_machine(view, index, "r", tpl, upto=len(records) - 3, now_ns=now)
    early = {r["alert"]: r for r in back["alerts"]}
    assert back["age_secs"] is None and early["stalled"]["holds"] is None
    assert early["many_rejects"]["observed"] == 1
    # no template, no rule
    plain = state_machine(view, index, "r", None, now_ns=now)
    assert plain["alerts"] == [] and plain["age_secs"] == 5.0


def test_outcomes_other_than_ok_are_counted_as_recorded(tmp_path):
    store = str(tmp_path / "s")
    with attach("generic", store, run="r") as got:
        got.rec.tool_call("search", harness="t")
        got.rec.tool_call("search", harness="t", outcome="error")
        got.rec.tool_call("shell", harness="t", outcome="denied")
    st = Store(store)
    view = View.load(st)
    m = state_machine(view, LogIndex(st), "r", recorded_template(view, "r"))
    assert {s["key"]: s["outcomes"] for s in m["states"]}["tool_call"] == {"error": 1, "denied": 1}

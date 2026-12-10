"""The template file format: strict reading, canonical writing, content hash."""
import os

import pytest

from vrsi import templates
from vrsi.i18n import LANGUAGES
from vrsi.templates import TemplateError, builtin_ids, load, parse
from vrsi.templates.format import MAX_BYTES, SECTIONS

GOOD = """[template]
key,value
format,vrsi-template/1
id,my-loop
name,t_name

[sources]
source,adapter,via,required,observes,roles
loop,record-api,api,yes,artifact eval model_call,proposer

[params]
source,param,type,required,default
loop,depth,int,no,-3

[stages]
stage,label,record_type,where,expected,icon,x,y,group
propose,s_a,model_call,role=proposer,yes,,0,-1,
cand,s_a,artifact,kind=prompt,yes,,1,0,g1

[edges]
from,to,kind,label
propose,cand,flow,

[tiles]
stage,metric,field,unit,order
propose,mean,tok.in,,1
cand,count,,,2

[labels]
key,en,zh-CN,ja,ko,es,de,fr
t_name,My loop,我的循环,,,,,
s_a,Stage,,,,,,
"""


def problems(text):
    with pytest.raises(TemplateError) as err:
        parse(text)
    return [(s, r, c) for s, r, c, _ in err.value.problems], str(err.value)


def edit(old, new):
    assert old in GOOD
    return GOOD.replace(old, new)


def test_good_template_parses():
    t = parse(GOOD)
    assert t.id == "my-loop" and len(t.stages) == 2 and t.params[0]["default"] == "-3"
    assert t.label("t_name", "zh-CN") == "我的循环"
    assert t.label("t_name", "de") == "My loop"  # an empty language falls back to English
    with pytest.raises(KeyError):
        t.label("nope")


@pytest.mark.parametrize("tid", ["generic", "selftrain", "hf-lora", "claude-code", "sft-data"])
def test_builtin_templates_are_valid_canonical_and_fully_translated(tid):
    assert tid in builtin_ids()
    t = load(tid)
    assert t.id == tid and t.meta["status"] == "experimental"
    with open(os.path.join(os.path.dirname(templates.__file__), "builtin", tid + ".csv"), "rb") as fh:
        assert fh.read() == t.text().encode("utf-8")  # shipped in the form `text()` writes
    for row in t.labels:
        for lang in LANGUAGES:
            assert row[lang].strip(), (tid, row["key"], lang)


def test_hash_ignores_what_a_spreadsheet_changes_and_follows_content():
    t = parse(GOOD)
    semi = "\n".join(line.replace(",", ";") for line in GOOD.splitlines())
    assert parse(semi).hash == t.hash
    assert parse(GOOD.replace(",", "\t")).hash == t.hash
    assert parse(b"\xef\xbb\xbf" + GOOD.replace("\n", "\r\n").encode()).hash == t.hash
    padded = "\n".join(line + ",,,," for line in GOOD.splitlines())  # rows padded to equal length
    assert parse(padded).hash == t.hash
    swapped = edit("t_name,My loop,我的循环,,,,,\ns_a,Stage,,,,,,\n", "s_a,Stage,,,,,,\nt_name,My loop,我的循环,,,,,\n")
    assert parse(swapped).hash == t.hash
    assert parse(t.text()).hash == t.hash and parse(t.text()).text() == t.text()
    assert parse(edit("My loop", "My Loop")).hash != t.hash
    assert len(t.hash) == 64


def test_with_id_changes_only_the_id():
    t = parse(GOOD)
    c = t.with_id("other")
    assert c.id == "other" and c.stages == t.stages and c.hash != t.hash and t.id == "my-loop"
    with pytest.raises(TemplateError):
        t.with_id("Not Valid")


@pytest.mark.parametrize("cell", ["=1+1", "+cmd", "-cmd", "@SUM(A1)", "＝cmd", "\t=1", " =1"])
def test_formula_cells_are_rejected(cell):
    where, _ = problems(edit("My loop", cell))
    assert ("labels", 1, "en") in where


def test_minus_is_allowed_only_for_numbers_in_number_columns():
    assert parse(GOOD).stages[0]["y"] == "-1"
    where, _ = problems(edit("role=proposer,yes,,0,-1,", "role=proposer,yes,,0,-1+2,"))
    assert ("stages", 1, "y") in where
    where, _ = problems(edit("loop,depth,int,no,-3", "loop,depth,str,no,-rm"))
    assert ("params", 1, "default") in where


@pytest.mark.parametrize("old,new,where", [
    ("format,vrsi-template/1", "format,vrsi-template/9", ("template", 0, "")),
    ("id,my-loop", "id,My Loop", ("template", 0, "")),
    ("id,my-loop\n", "", ("template", 0, "")),
    ("name,t_name", "name,t_name\ncolor,red", ("template", 4, "key")),
    ("name,t_name", "name,t_name\nfamily,magic", ("template", 0, "family")),
    ("name,t_name", "name,t_missing", ("template", 0, "name")),
    ("loop,record-api,api,yes", "loop,record-api,telepathy,yes", ("sources", 1, "via")),
    ("loop,record-api,api,yes", "loop,record-api,api,maybe", ("sources", 1, "required")),
    ("artifact eval model_call,proposer", "artifact eval stats,", ("sources", 1, "observes")),
    ("artifact eval model_call,proposer", "artifact eval,proposer", ("sources", 1, "roles")),
    ("artifact eval model_call,proposer", "artifact eval model_call,boss", ("sources", 1, "roles")),
    ("loop,depth,int,no,-3", "other,depth,int,no,-3", ("params", 1, "source")),
    ("loop,depth,int,no,-3", "loop,depth,int,no,three", ("params", 1, "default")),
    ("loop,depth,int,no,-3", "loop,depth,path,no,/home/me", ("params", 1, "default")),
    ("loop,depth,int,no,-3", "loop,depth,int,no,-3\nloop,depth,int,no,4", ("params", 2, "param")),
    ("model_call,role=proposer", "model_call,role=boss", ("stages", 1, "where")),
    ("model_call,role=proposer", "model_call,latency_ms=3", ("stages", 1, "where")),
    ("model_call,role=proposer", "model_call,nofield=x", ("stages", 1, "where")),
    ("model_call,role=proposer", "model_call,role", ("stages", 1, "where")),
    ("propose,s_a,model_call", "propose,s_a,checkpoint", ("stages", 1, "record_type")),
    ("cand,s_a,artifact,kind=prompt,yes", "cand,s_a,train,,yes", ("stages", 2, "expected")),
    ("cand,s_a,artifact,kind=prompt,yes,,1,0,g1", "cand,s_a,artifact,kind=prompt,yes,,one,0,g1", ("stages", 2, "x")),
    ("cand,s_a,artifact", "propose,s_a,artifact", ("stages", 2, "stage")),
    ("propose,cand,flow,", "propose,nowhere,flow,", ("edges", 1, "to")),
    ("propose,cand,flow,", "propose,cand,teleport,", ("edges", 1, "kind")),
    ("propose,cand,flow,", "propose,cand,flow,e_none", ("edges", 1, "label")),
    ("propose,mean,tok.in,,1", "propose,median,tok.in,,1", ("tiles", 1, "metric")),
    ("propose,mean,tok.in,,1", "propose,mean,model,,1", ("tiles", 1, "field")),
    ("propose,mean,tok.in,,1", "propose,mean,,,1", ("tiles", 1, "field")),
    ("cand,count,,,2", "cand,count,size,,2", ("tiles", 2, "field")),
    ("cand,count,,,2", "cand,count,,u_none,2", ("tiles", 2, "unit")),
    ("cand,count,,,2", "ghost,count,,,2", ("tiles", 2, "stage")),
    ("s_a,Stage,,,,,,", "s_a,,Bühne,,,,,", ("labels", 2, "en")),
    ("name,t_name", "name,t_name\nname,t_name", ("template", 4, "key")),
    ("loop,record-api,api", "loop,record api,api", ("sources", 1, "adapter")),
    ("artifact eval model_call,proposer", ",", ("sources", 1, "observes")),
    ("loop,depth,int,no,-3", "loop,Depth,int,no,-3", ("params", 1, "param")),
    ("loop,depth,int,no,-3", "loop,depth,float,no,x", ("params", 1, "default")),
    ("loop,depth,int,no,-3", "loop,depth,bool,no,true", ("params", 1, "default")),
    ("cand,s_a,artifact,kind=prompt,yes,,1,0,g1", "cand,s_a,artifact,kind=prompt,yes,My Icon,1,0,g1", ("stages", 2, "icon")),
    ("cand,s_a,artifact,kind=prompt,yes,,1,0,g1", "cand,s_a,artifact,kind=prompt,yes,,1,0,G 1", ("stages", 2, "group")),
    ("cand,s_a,artifact,kind=prompt,yes", "Cand,s_a,artifact,kind=prompt,yes", ("stages", 2, "stage")),
    ("propose,mean,tok.in,,1", "propose,mean,tok.in,,first", ("tiles", 1, "order")),
    ("propose,mean,tok.in,,1", "propose,mean,tok.nokey,,1", ("tiles", 1, "field")),
    ("My loop", "x" * 2001, ("labels", 1, "en")),
    ("[edges]", "[wires]", ("wires", 0, "")),
    ("from,to,kind,label", "from,to,kind", ("edges", 0, "")),
    ("propose,cand,flow,", "propose,cand,flow,,extra", ("edges", 1, "")),
    ("[labels]", "[edges]\nfrom,to,kind,label\n[labels]", ("edges", 0, "")),
])
def test_every_kind_of_mistake_is_found(old, new, where):
    found, text = problems(edit(old, new))
    assert where in found, text


def test_all_problems_are_reported_at_once():
    found, _ = problems(edit("propose,cand,flow,", "x,y,z,"))
    assert {("edges", 1, "from"), ("edges", 1, "to"), ("edges", 1, "kind")} <= set(found)


def test_file_level_refusals():
    assert problems("hello\n")[0] == [("", 0, "")]
    assert problems(b"\xff\xfe[template]")[0] == [("", 0, "")]
    assert problems("x" * (MAX_BYTES + 1))[0] == [("", 0, "")]
    assert problems('[template]\nkey,value\nid,"unterminated\n')[0]  # CSV that does not end its quote
    found, _ = problems("[template]\nkey,value\nformat,vrsi-template/1\nid,a\nname,n\n[labels]\n"
                        + ",".join(SECTIONS["labels"]) + "\nn,N\n")
    assert ("sources", 0, "") in found


def test_limits_and_odd_files():
    assert problems("")[0] == [("template", 0, "")] * 3 + [("sources", 0, "")]  # nothing in it: every required part
    rows = "".join("k%d,x\n" % i for i in range(5001))
    found, text = problems(GOOD.replace("s_a,Stage,,,,,,\n", "s_a,Stage,,,,,,\n" + rows))
    assert found == [("labels", 0, "")] and "more than 5000 rows" in text
    found, text = problems(edit("My loop", "y" * 200000))  # beyond what the CSV reader takes as one cell
    assert found == [("", 0, "")] and "not readable as CSV" in text
    floats = edit("loop,depth,int,no,-3",
                  "loop,depth,float,no,-0.5\nloop,on,bool,no,yes\nloop,dir,path,yes,\nloop,tag,str,no,abc")
    assert [r["default"] for r in parse(floats).params] == ["-0.5", "yes", "", "abc"]


def test_icons_are_paths_never_addresses():
    base = GOOD + "\n[icons]\nicon,path\nmine,icons/mine.png\n"
    assert parse(base).icons == [{"icon": "mine", "path": "icons/mine.png"}]
    found, _ = problems(base.replace("icons/mine.png", "https://example.org/a.png"))
    assert ("icons", 1, "path") in found
    found, _ = problems(base.replace("mine,icons/mine.png", "mine,"))
    assert ("icons", 1, "path") in found

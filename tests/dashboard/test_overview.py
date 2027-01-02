import http.client
import json
import re
import threading

import pytest

from conftest import login_cookie
from vrsi import Recorder, Store
from vrsi.cli.main import main
from vrsi.dashboard.server import LANGUAGES, make_server, render_report, resolve_lang
from vrsi.dashboard.summary import overview

ITEMS = ["i%d" % i for i in range(40)]


def _run(path, name, group, plan):
    """plan: one list per step of (n_fixed, verdict); the candidate solves n_fixed more items."""
    with Recorder(path, run=name, labels={"condition": group}, metrics=[{"name": "acc"}]) as rec:
        dev = rec.item_index("dev", ITEMS)
        hold = rec.item_index("v", ITEMS[:10])
        base = rec.artifact("%s base" % name, kind="prompt")
        rec.eval(base, dev, [False] * 40, metric="acc")
        rec.eval(base, hold, [False] * 10, metric="acc")
        for s, cands in enumerate(plan):
            arts = []
            for c, (fixed, _) in enumerate(cands):
                a = rec.artifact("%s s%d c%d" % (name, s, c), kind="prompt", parents=[base])
                rec.eval(a, dev, [i < fixed for i in range(40)], metric="acc")
                arts.append(a)
            for a, (_, verdict) in zip(arts, cands):
                rec.decide(a, verdict, base=base, metric="acc", family="%s-s%d" % (name, s), members=arts)
        rec.eval(base, hold, [True] * 5 + [False] * 5, metric="acc")


def test_overview_keeps_the_metrics_of_a_split_apart(tmp_path):
    # a holdout evaluated on a share and on a latency: first and last never mix the two
    p = str(tmp_path / "s")
    with Recorder(p, run="k", metrics=[{"name": "ok"}, {"name": "us", "lower_is_better": True}]) as rec:
        hold = rec.item_index("holdout", ITEMS[:4])
        a, b = rec.artifact("a", kind="code"), rec.artifact("b", kind="code")
        rec.eval(a, hold, [True] * 4, metric="ok")
        rec.eval(a, hold, [100.0] * 4, metric="us")
        rec.eval(b, hold, [True, True, False, False], metric="ok")
        rec.eval(b, hold, [40.0] * 4, metric="us")
    sp = overview(Store(p))["runs"][0]["splits"]
    assert sp == {"holdout · ok": {"evals": 2, "first": 1.0, "last": 0.5, "share": True},
                  "holdout · us": {"evals": 2, "first": 100.0, "last": 40.0, "share": False}}


@pytest.fixture(scope="module")
def multi(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("ov") / "s")
    _run(p, "gated_1", "gated", [[(20, "accept"), (0, "reject")], [(1, "reject"), (0, "reject")]])
    _run(p, "gated_2", "gated", [[(0, "reject")]])
    _run(p, "judge_1", "judge", [[(0, "accept"), (1, "reject")], [(1, "accept")]])
    return p


def test_overview_counts(multi):
    o = overview(Store(multi), interpret=True)
    assert o["verify"]["ok"] and o["group_by"] == "condition"
    groups = {g["group"]: g for g in o["groups"]}
    assert sorted(groups) == ["gated", "judge"]
    g, j = groups["gated"], groups["judge"]
    assert (g["runs"], g["candidates"], g["decisions"], g["steps"], g["steps_accepted"]) == (2, 7, 5, 3, 1)
    assert (g["accepts"], g["rejects"], g["accepts_weak"]) == (1, 4, 0)
    assert g["accept_levels"]["E2"] + g["accept_levels"]["E3"] == 1
    assert (j["runs"], j["steps"], j["steps_accepted"], j["accepts"], j["accepts_weak"]) == (1, 2, 2, 2, 2)
    assert j["accept_levels"]["E0"] == 1 and j["accept_levels"]["E1"] == 1
    assert sum(g["levels"].values()) == g["decisions"]
    assert g["splits"]["v · acc"] == {"runs": 2, "evals": 4, "first": 0.0, "last": 0.5, "share": True}
    t = o["totals"]
    assert (t["runs"], t["accepts"], t["accepts_weak"], t["steps"]) == (3, 3, 2, 5)
    assert [r["run"] for r in o["runs"]] == ["gated_1", "gated_2", "judge_1"]
    # aggregate only: no artifact hashes, no item identifiers
    text = json.dumps(o)
    assert "sha256:" not in text and "hmac:" not in text


def test_overview_other_label_and_empty(multi, store_path):
    o = overview(Store(multi), group_by="missing")
    assert [g["group"] for g in o["groups"]] == [""] and o["groups"][0]["runs"] == 3
    empty = overview(Store.create(store_path))
    assert empty["runs"] == [] and empty["totals"]["runs"] == 0


def test_decision_without_family_is_not_a_step(store_path):
    with Recorder(store_path, run="r") as rec:
        a = rec.artifact("a", kind="prompt")
        rec.decide(a, "accept")
    row = overview(Store(store_path), interpret=True)["runs"][0]
    assert (row["decisions"], row["accepts"], row["steps"], row["accepts_weak"]) == (1, 1, 0, 1)
    assert row["accept_levels"]["none"] + row["accept_levels"]["E0"] == 1


def _embedded(html):
    m = re.search(r'<script type="application/json" id="vrsi-data">(.*?)</script>', html, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


def test_aggregate_report_is_offline_and_aggregate_only(multi):
    html = render_report(Store(multi), aggregate_only=True)
    assert html.startswith("<!DOCTYPE html>")
    assert "sha256:" not in html and "hmac:" not in html
    for needle in ("https://", "//cdn", "<link", 'src="', "@import", "url(", "fetch(\"http"):
        assert needle not in html, needle
    assert html.replace("http://www.w3.org/2000/svg", "").count("http://") == 0
    assert "default-src 'none'" in html
    data = _embedded(html)
    assert data["summary"] is None and data["overview"]["totals"]["runs"] == 3
    full = _embedded(render_report(Store(multi), run="judge_1"))
    assert full["summary"]["run"] == "judge_1" and full["overview"]["totals"]["accepts"] == 3
    assert full["summary"]["decisions"][0]["family"] == "judge_1-s0"


def test_cli_aggregate_report(multi, tmp_path):
    out = tmp_path / "agg.html"
    assert main(["report", multi, "--aggregate-only", "--group-by", "condition", "--out", str(out)]) == 0
    assert "sha256:" not in out.read_text(encoding="utf-8")


def test_overview_endpoint(multi):
    srv = make_server(Store(multi), "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]

        def get(path, cookie=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("GET", path, headers=dict({"Host": "127.0.0.1:%d" % port}, **({"Cookie": cookie} if cookie else {})))
            r = c.getresponse()
            return r.status, r.read()

        assert get("/api/v1/overview")[0] == 401
        cookie = login_cookie(srv)
        st, body = get("/api/v1/overview", cookie)
        assert st == 200 and json.loads(body)["totals"]["runs"] == 3
        st, body = get("/api/v1/summary?run=gated_1", cookie)
        assert st == 200 and json.loads(body)["run"] == "gated_1"
        assert b"evidence" not in body and b"interpretation" not in body  # facts only unless asked
        st, body = get("/api/v1/summary?run=gated_1&interpret=1", cookie)
        assert st == 200 and json.loads(body)["decisions"][0]["evidence"] in ("E0", "E1", "E2", "E3")
        st, body = get("/api/v1/overview?interpret=1", cookie)
        assert json.loads(body)["interpretation"]["by"] == "vrsi" and "accept_levels" in json.loads(body)["totals"]
        st, body = get("/", cookie)
        assert b"data-default-interpret" not in body.split(b"<body>")[0]
        assert srv.cache is not None  # parsed view reused between requests
    finally:
        srv.shutdown()
        srv.server_close()


# ------------------------------------------------------------ languages
def _i18n():
    import os

    import vrsi.dashboard.server as srv
    src = open(os.path.join(srv.STATIC, "i18n.js"), encoding="utf-8").read()
    return json.loads(src[src.index("window.VRSI_I18N = ") + len("window.VRSI_I18N = "):].rstrip().rstrip(";")), srv.STATIC


def test_translations_complete():
    import os
    data, static = _i18n()
    assert tuple(sorted(data["strings"])) == tuple(sorted(LANGUAGES)) == tuple(sorted(data["names"]))
    en = data["strings"]["en"]
    for lang, table in data["strings"].items():
        assert set(table) == set(en), lang
        for key, text in table.items():
            assert text.strip(), (lang, key)
            assert sorted(re.findall(r"\{\d\}", text)) == sorted(re.findall(r"\{\d\}", en[key])), (lang, key)
    # every key the page or the script asks for exists
    pages = [os.path.join(static, f) for f in ("app.js", "index.html", "login.html")]
    js = html = "\n".join(open(page, encoding="utf-8").read() for page in pages)
    used = set(re.findall(r'\bT\("([a-z_0-9]+)"', js)) | set(re.findall(r'data-i18n(?:-aria)?="([a-z_0-9]+)"', html))
    # prefixes of computed keys (c_group, gap_eval_no_seed, flow_s_propose, ...)
    used -= {"c_", "flag_", "gap_", "role_", "src_", "flow_s_", "flow_u_", "flow_d_", "flow_e_", "tpl_k_", "acct_", "sm_lv_",
             "re_", "bu_"}
    assert used and used <= set(en), used - set(en)


def test_resolve_lang(monkeypatch):
    monkeypatch.delenv("VRSI_LANG", raising=False)
    assert resolve_lang() is None
    assert resolve_lang("zh") == "zh-CN" and resolve_lang("zh_CN.UTF-8") == "zh-CN" and resolve_lang("DE") == "de"
    monkeypatch.setenv("VRSI_LANG", "ko")
    assert resolve_lang() == "ko" and resolve_lang("fr") == "fr"
    with pytest.raises(ValueError):
        resolve_lang("tlh")


def test_default_language_in_page_and_report(multi, tmp_path, monkeypatch):
    monkeypatch.delenv("VRSI_LANG", raising=False)
    html = render_report(Store(multi), aggregate_only=True, lang="ja")
    assert '<html lang="ja" data-default-lang="ja">' in html and "VRSI_I18N" in html and "한국어" in html
    assert 'src="' not in html and "https://" not in html
    assert '<html lang="en">' in render_report(Store(multi), aggregate_only=True)
    out = tmp_path / "es.html"
    assert main(["report", multi, "--aggregate-only", "--lang", "es", "--out", str(out)]) == 0
    assert 'data-default-lang="es"' in out.read_text(encoding="utf-8")
    assert main(["report", multi, "--lang", "xx", "--out", str(out)]) == 2
    monkeypatch.setenv("VRSI_LANG", "de")
    srv = make_server(Store(multi), "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        for path, needle in (("/", b'data-default-lang="de"'), ("/i18n.js", "Français".encode())):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("GET", path, headers={"Host": "127.0.0.1:%d" % port, "Cookie": login_cookie(srv)})
            r = c.getresponse()
            assert r.status == 200 and needle in r.read()
    finally:
        srv.shutdown()
        srv.server_close()


def test_overview_counts_evaluations_that_failed_before_a_score(tmp_path):
    p = str(tmp_path / "s")
    with Recorder(p, run="k", metrics=[{"name": "ok"}]) as rec:
        hold = rec.item_index("holdout", ITEMS[:4])
        a, b = rec.artifact("a", kind="code"), rec.artifact("b", kind="code")
        rec.eval(a, hold, [True] * 4, metric="ok")
        rec.eval(b, hold, None, metric="ok", outcome="timeout")
        rec.eval(b, hold, None, metric="ok", outcome="error", error="ValueError")
    o = overview(Store(p))
    assert (o["runs"][0]["failed"], o["totals"]["failed"]) == (2, 2)
    assert o["runs"][0]["splits"] == {"holdout · ok": {"evals": 1, "first": 1.0, "last": 1.0, "share": True}}


def test_overview_says_how_each_run_ended_and_how_much_budget_it_used(tmp_path):
    p = str(tmp_path / "s")
    with Recorder(p, run="a", budget={"usd": 10.0, "evals": 200}) as rec:
        rec.end("budget", used={"evals": 150, "secs": 90.0})
    with Recorder(p, run="b") as rec:
        rec.end("done", used={"iterations": 30}, budget={"iterations": 40})
        rec.end("error", error="MemoryError")  # resumed and ended again: the last end counts
    with Recorder(p, run="c") as rec:
        rec.end("stopped")
    with Recorder(p, run="d"):
        pass  # never reported its end
    runs = {r["run"]: r["ended"] for r in overview(Store(p))["runs"]}
    assert runs == {"a": {"outcome": "budget", "unit": "evals", "used": 150, "of": 200},
                    "b": {"outcome": "error"}, "c": {"outcome": "stopped"}, "d": None}

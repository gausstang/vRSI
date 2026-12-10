import http.client
import json
import os
import threading

import pytest

from vrsi import Store
from vrsi.cli.demo import run_demo
from vrsi.cli.main import doctor_info, main
from vrsi.core import gdpr
from vrsi.core.payload import PayloadDisabled, PayloadStore
from vrsi.dashboard.server import make_server, render_report


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("d") / "s")
    run_demo(p, generations=6, seed=5)
    return p


def test_processing_record(demo):
    rec = gdpr.processing_record(Store(demo))
    assert rec["recipients"].startswith("none")
    md = gdpr.render_record_md(rec)
    assert "Art. 30" in md and "| item ids |" in md


def test_payload_disabled_by_default(store_path):
    st = Store.create(store_path)
    with pytest.raises(PayloadDisabled):
        PayloadStore(st)
    assert not os.path.exists(os.path.join(store_path, "payload"))


def test_retention(store_path):
    st = Store.create(store_path)
    from vrsi.core.store import LogWriter
    with LogWriter(st) as w:
        w.append("run", {"mode": "observe", "retention_days": 1}, run="r")
    PayloadStore.enable(st)
    st = Store(store_path)
    ref = PayloadStore(st).put(b"x")
    assert gdpr.apply_retention(st) == []
    from vrsi.core.ids import split_uuid7
    ms, _ = split_uuid7(ref.split(":")[1])
    assert gdpr.apply_retention(st, now_ms=ms + 2 * 86400 * 1000) == [ref]
    assert Store(store_path).verify().ok


# ------------------------------------------------------------ dashboard
def _get(port, path, host=None, cookie=None, method="GET", body=None, origin=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host or "127.0.0.1:%d" % port}
    if cookie:
        headers["Cookie"] = cookie
    if origin:
        headers["Origin"] = origin
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    c.request(method, path, body=body, headers=headers)
    r = c.getresponse()
    body = r.read()
    return r.status, dict(r.getheaders()), body


def _login(port, user="admin", password="admin"):
    """Status, redirect target and session cookie (or ``""``) of a login attempt."""
    st, h, _body = _get(port, "/login", method="POST", body="user=%s&password=%s" % (user, password))
    return st, h.get("Location"), h.get("Set-Cookie", "").split(";")[0]


@pytest.fixture
def server(tmp_path):
    p = str(tmp_path / "s")  # its own store: the tests change the account file
    run_demo(p, generations=3, seed=5)
    srv = make_server(Store(p), "127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def test_dashboard_security(server):
    port = server.server_address[1]
    st, h, body = _get(port, "/")
    assert st == 200 and b'action="/login"' in body and b"vrsi-data" not in body
    assert "default-src 'none'" in h["Content-Security-Policy"] and h["X-Frame-Options"] == "DENY"
    assert b"http://" not in body and b"https://" not in body
    assert _get(port, "/api/v1/summary")[0] == 401
    assert _get(port, "/app.js")[0] == 401 and _get(port, "/login.js")[0] == 200
    assert _get(port, "/api/v1/summary", cookie="vrsi_session=wrong")[0] == 401
    assert _login(port, password="wrong") == (303, "/?login=failed", "")
    st, where, cookie = _login(port)
    assert (st, where) == (303, "/") and cookie.startswith("vrsi_session=")
    st, h, body = _get(port, "/", cookie=cookie)
    assert st == 200 and b'id="account-card"' in body
    assert b"http://" not in body.replace(b"http://www.w3.org", b"") and b"https://" not in body
    st, _, body = _get(port, "/api/v1/summary", cookie=cookie)
    data = json.loads(body)
    assert st == 200 and data["verify"]["ok"] and data["artifacts"]
    assert _get(port, "/", host="evil.example:%d" % port, cookie=cookie)[0] == 421
    assert _get(port, "/login", host="evil.example:%d" % port, method="POST", body="user=admin&password=admin")[0] == 421
    assert _get(port, "/api/v1/summary", cookie=cookie, method="POST", body="")[0] == 405
    assert _get(port, "/api/v1/summary", cookie=cookie, method="DELETE")[0] == 405
    assert _get(port, "/nope", cookie=cookie)[0] == 404


def test_login_cookie_is_not_readable_by_scripts(server):
    port = server.server_address[1]
    _st, h, _body = _get(port, "/login", method="POST", body="user=admin&password=admin")
    assert "HttpOnly" in h["Set-Cookie"] and "SameSite=Strict" in h["Set-Cookie"]


def test_login_form_from_another_site_is_refused(server):
    port = server.server_address[1]
    form = "user=admin&password=admin"
    assert _get(port, "/login", method="POST", body=form, origin="http://evil.example")[0] == 400
    assert _get(port, "/login", method="POST", body=form, origin="null")[0] == 400
    # a browser names the origin with a form only when the page's referrer policy lets it
    assert _get(port, "/")[1]["Referrer-Policy"] == "same-origin"
    assert _get(port, "/login", method="POST", body=form, origin="http://127.0.0.1:%d" % port)[0] == 303
    assert _get(port, "/login", method="POST", body="user=admin&password=" + "x" * 5000)[0] == 400
    assert not server.failures  # refused before the password was looked at


def test_account_reports_default_login_and_change(server):
    port = server.server_address[1]
    cookie = _login(port)[2]
    who = json.loads(_get(port, "/api/v1/account", cookie=cookie)[2])
    assert who == {"user": "admin", "login": True, "default_password": True}
    change = "password=%s&new_user=%s&new_password=%s"
    st, h, _ = _get(port, "/account", cookie=cookie, method="POST", body=change % ("nope", "kim", "a-long-password"))
    assert (st, h["Location"]) == (303, "/?account=wrong")
    st, h, _ = _get(port, "/account", cookie=cookie, method="POST", body=change % ("admin", "kim", "short"))
    assert (st, h["Location"]) == (303, "/?account=invalid")
    st, h, _ = _get(port, "/account", cookie=cookie, method="POST", body=change % ("admin", "kim", "a-long-password"))
    assert (st, h["Location"]) == (303, "/?account=changed")
    new = h["Set-Cookie"].split(";")[0]
    assert _get(port, "/api/v1/summary", cookie=cookie)[0] == 401  # the login of the old name ended
    who = json.loads(_get(port, "/api/v1/account", cookie=new)[2])
    assert who == {"user": "kim", "login": True, "default_password": False}
    assert _login(port)[1] == "/?login=failed" and _login(port, "kim", "a-long-password")[1] == "/"
    assert _get(port, "/account", method="POST", body=change % ("a-long-password", "x", "another-password"))[0] == 401


def test_logout_ends_the_session(server):
    port = server.server_address[1]
    cookie = _login(port)[2]
    st, h, _ = _get(port, "/logout", cookie=cookie, method="POST", body="")
    assert st == 303 and "Max-Age=0" in h["Set-Cookie"]
    assert _get(port, "/api/v1/summary", cookie=cookie)[0] == 401


def test_session_runs_out(server):
    port = server.server_address[1]
    server.sessions.seconds = -1
    cookie = _login(port)[2]
    assert _get(port, "/api/v1/summary", cookie=cookie)[0] == 401


def test_password_is_not_stored(server):
    port = server.server_address[1]
    cookie = _login(port)[2]
    _get(port, "/account", cookie=cookie, method="POST",
         body="password=admin&new_user=kim&new_password=a-long-password")
    path = os.path.join(server.store.keys_dir, "dashboard-users.json")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    assert "a-long-password" not in text and '"hash"' in text and '"salt"' in text
    if os.name == "posix":
        assert os.stat(path).st_mode & 0o077 == 0


def test_too_many_logins_at_once_get_429_and_a_damaged_accounts_file_500(server, monkeypatch, capsys):
    from vrsi.security import accounts
    port = server.server_address[1]
    for _ in range(accounts.MAX_HASHING):
        assert server.accounts._hashing.acquire(blocking=False)  # as if that many checks were running
    st, h, _body = _get(port, "/login", method="POST", body="user=admin&password=admin")
    assert st == 429 and h["Retry-After"] == "1"
    for _ in range(accounts.MAX_HASHING):
        server.accounts._hashing.release()
    assert _login(port)[1] == "/"  # nothing was counted against the user
    with open(server.accounts.path, "w") as fh:
        fh.write("{")
    st, _h, body = _get(port, "/login", method="POST", body="user=admin&password=admin")
    assert st == 500 and b"accounts file" in body and "dashboard-users.json" in capsys.readouterr().err


def test_exported_names_cannot_act_as_formulas(server, tmp_path):
    """A store's own names cannot begin with such a character (the record schema forbids it);
    the export still does not rely on that."""
    from vrsi.metrics import from_csv, to_csv
    from vrsi.metrics.snapshot import snapshot
    rows = snapshot(server.store)["rows"]
    bad = [dict(rows[0], run='=HYPERLINK("http://x","a")', stage="+1", field="-2", template="@x", value=-1.5)]
    exported = to_csv(bad, spreadsheet=True).splitlines()[1]
    assert exported.split(",", 2)[2] == '"\'=HYPERLINK(""http://x"",""a"")",\'@x,\'+1,verified,\'-2,-1.5,'
    assert from_csv(to_csv(bad)) == bad  # what a sub-node sends is not changed
    out = str(tmp_path / "m.csv")
    assert main(["metrics", server.store.root, "--out", out]) == 0
    assert from_csv(open(out, encoding="utf-8-sig").read()) == rows


def test_metrics_export_is_the_only_export(server):
    port = server.server_address[1]
    assert _get(port, "/api/v1/metrics.csv")[0] == 401
    cookie = _login(port)[2]
    st, h, body = _get(port, "/api/v1/metrics.csv", cookie=cookie)
    assert st == 200 and h["Content-Type"].startswith("text/csv") and "attachment" in h["Content-Disposition"]
    from vrsi.metrics import from_csv
    rows = from_csv(body.decode("utf-8"))
    assert rows[0]["metric"] == "verified" and rows[0]["store"] == server.store.store_id
    assert b"sha256" not in body
    for path in ("/api/v1/export", "/api/v1/records.jsonl", "/api/v1/metrics.jsonl", "/log/000001.jsonl"):
        assert _get(port, path, cookie=cookie)[0] == 404, path


def test_dashboard_refuses_public_bind(demo):
    with pytest.raises(ValueError):
        make_server(Store(demo), "0.0.0.0", 0)


def test_static_report(demo):
    html = render_report(Store(demo))
    assert html.startswith("<!DOCTYPE html>")
    assert 'id="vrsi-data"' in html and "<link" not in html and 'src="' not in html
    assert "https://" not in html


# ------------------------------------------------------------ CLI
def test_cli_end_to_end(tmp_path, capsys):
    s = str(tmp_path / "s")
    assert main(["demo", s, "--generations", "4"]) == 0
    assert main(["verify", s]) == 0
    assert main(["verify", s, "--json"]) == 0
    assert main(["info", s]) == 0
    assert main(["cat", s, "--type", "decision"]) == 0
    out = capsys.readouterr().out
    assert '"t":"decision"' in out
    assert main(["export", s, "--format", "csv", "--out", str(tmp_path / "csv")]) == 0
    assert main(["report", s, "--out", str(tmp_path / "r.html")]) == 0
    assert main(["gdpr", "record", s]) == 0
    assert main(["schema"]) == 0
    assert main(["ddl", "--dialect", "postgres"]) == 0
    assert main(["doctor"]) == 0
    assert main(["init", str(tmp_path / "s2")]) == 0
    assert main(["init", str(tmp_path / "s2")]) == 3
    assert main(["verify", str(tmp_path / "missing")]) == 3
    assert main([]) == 2


def test_cli_validate(tmp_path, capsys):
    s = str(tmp_path / "s")
    main(["demo", s, "--generations", "2"])
    seg = os.path.join(s, "log", "000001.jsonl")
    assert main(["validate", seg, "--canonical"]) == 0
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"t":"run"}\nnot json\n')
    assert main(["validate", str(bad)]) == 1


def test_cli_verify_fails_on_tamper(tmp_path):
    s = str(tmp_path / "s")
    main(["demo", s, "--generations", "2"])
    seg = os.path.join(s, "log", "000001.jsonl")
    data = open(seg, "rb").read().replace(b'"kind":"prompt"', b'"kind":"config"', 1)
    open(seg, "wb").write(data)
    assert main(["verify", s]) == 1


def test_cli_evidence(tmp_path, capsys):
    s = str(tmp_path / "s")
    main(["demo", s, "--generations", "5"])
    capsys.readouterr()
    decs = [r for r in Store(s).records(types=("decision",)) if r.get("base")]
    d = decs[0]
    assert main(["evidence", s, "--cand", d["artifact"], "--base", d["base"], "--metric", "acc"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["cand"] == d["artifact"] and out["splits"]
    assert out["interpretation"]["by"] == "vrsi" and "level" in out["interpretation"]
    assert main(["compare", s, "--cand", d["artifact"], "--base", d["base"], "--metric", "acc"]) == 0
    facts = json.loads(capsys.readouterr().out)
    assert "interpretation" not in facts and facts["splits"] == out["splits"]


def test_doctor_info():
    info = doctor_info()
    assert info["byteorder"] in ("little", "big") and info["python"]

"""The centre node: metrics tables from pinned sub-nodes over TLS 1.3, shown behind a login."""
import http.client
import json
import os
import shutil
import socket
import ssl
import threading

import pytest

from vrsi import Recorder, Store
from vrsi.metrics import COLUMNS, to_csv
from vrsi.metrics.snapshot import snapshot
from vrsi.security import crypto
from vrsi_center import link, make_center, uplink
from vrsi_center import server as center_server
from vrsi_center.cli import main

pytestmark = pytest.mark.skipif(not crypto.available(), reason="cryptography not installed")


@pytest.fixture
def files(tmp_path):
    """A centre directory that allows node-a, and the key material of node-a and of a stranger."""
    center, nodes = str(tmp_path / "center"), str(tmp_path / "nodes")
    link.new_certificate("center", center)
    for name in ("node-a", "stranger"):
        link.new_certificate(name, nodes)
    os.makedirs(os.path.join(center, "nodes"))
    shutil.copy(os.path.join(nodes, "node-a.pem"), os.path.join(center, "nodes", "node-a.pem"))
    return {"center": center, "nodes": nodes, "center_cert": os.path.join(center, "center.pem")}


@pytest.fixture
def center(files):
    srv = make_center(files["center"], "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def other_container(monkeypatch):
    """Tests run on one machine; these two checks would refuse every sub-node there."""
    monkeypatch.setattr(center_server, "same_container", lambda connection: False)
    monkeypatch.setattr(uplink, "on_this_machine", lambda host: False)


def _context(files, node=None):
    if node:
        return link.client_context(os.path.join(files["nodes"], node + ".pem"),
                                   os.path.join(files["nodes"], node + ".key"), files["center_cert"])
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # a browser: no certificate of its own
    ctx.check_hostname = False
    ctx.load_verify_locations(files["center_cert"])
    return ctx


def _ask(srv, files, method, path, body=None, node=None, cookie=None, ctype="application/x-www-form-urlencoded"):
    conn = http.client.HTTPSConnection("127.0.0.1", srv.server_address[1], context=_context(files, node), timeout=10)
    headers = {"Cookie": cookie} if cookie else {}
    if body is not None:
        headers["Content-Type"] = ctype
    conn.request(method, path, body=body, headers=headers)
    r = conn.getresponse()
    data = r.read()
    conn.close()
    return r.status, dict(r.getheaders()), data


def _login(srv, files):
    st, h, _body = _ask(srv, files, "POST", "/login", "user=admin&password=admin")
    assert st == 303 and h["Location"] == "/"
    assert "Secure" in h["Set-Cookie"] and "HttpOnly" in h["Set-Cookie"]
    return h["Set-Cookie"].split(";")[0]


def _table(tmp_path, name="s"):
    path = str(tmp_path / name)
    with Recorder(path, run="r1") as rec:
        rec.artifact("text that stays on the sub-node", kind="prompt", label="private label")
    return Store(path)


def test_pages_need_a_login(center, files):
    st, _h, body = _ask(center, files, "GET", "/")
    assert st == 200 and b'action="/login"' in body
    for path in ("/api/v1/nodes", "/api/v1/metrics.csv", "/center.js", "/api/v1/account"):
        assert _ask(center, files, "GET", path)[0] == 401, path
    assert _ask(center, files, "POST", "/login", "user=admin&password=wrong")[1]["Location"] == "/?login=failed"
    cookie = _login(center, files)
    st, _h, body = _ask(center, files, "GET", "/", cookie=cookie)
    assert st == 200 and b"center.js" in body
    who = json.loads(_ask(center, files, "GET", "/api/v1/account", cookie=cookie)[2])
    assert who == {"user": "admin", "login": True, "default_password": True}
    seen = json.loads(_ask(center, files, "GET", "/api/v1/nodes", cookie=cookie)[2])
    assert seen["pinned"] == ["node-a"] and seen["tables"] == []


def test_table_arrives_is_shown_exported_and_kept(center, files, tmp_path, other_container):
    st = _table(tmp_path)
    ctx = _context(files, "node-a")
    sent = uplink.run(st, "127.0.0.1", center.server_address[1], ctx, link.certificates(files["center_cert"]),
                      once=True)
    assert sent == 1
    cookie = _login(center, files)
    seen = json.loads(_ask(center, files, "GET", "/api/v1/nodes", cookie=cookie)[2])
    (held,) = seen["tables"]
    assert held["node"] == "node-a" and held["store"] == st.store_id
    assert held["rows"] == snapshot(st)["rows"]
    status, h, body = _ask(center, files, "GET", "/api/v1/metrics.csv", cookie=cookie)
    text = body.decode("utf-8-sig")
    assert status == 200 and "attachment" in h["Content-Disposition"]
    assert text.splitlines()[0] == "node,received," + ",".join(COLUMNS)
    assert len(text.splitlines()) == 1 + len(held["rows"]) and ",r1,,artifact,count,,1," in text
    # numbers and names of runs and stages only: nothing of the record went along
    kept = open(os.path.join(files["center"], "metrics", "node-a", st.store_id + ".csv"), encoding="utf-8").read()
    for text in (kept, json.dumps(seen)):
        assert "private label" not in text and "stays on the sub-node" not in text and "sha256" not in text
    again = make_center(files["center"], "127.0.0.1", 0)  # a restart shows what was held
    try:
        assert [t["store"] for t in again.tables.all()] == [st.store_id]
    finally:
        again.server_close()


def test_only_a_pinned_sub_node_may_send(center, files, tmp_path, other_container):
    text = to_csv(snapshot(_table(tmp_path))["rows"])
    assert _ask(center, files, "POST", "/api/v1/metrics", text, ctype="text/csv")[0] == 403  # no certificate
    with pytest.raises((OSError, http.client.HTTPException)):  # a certificate the centre does not hold
        _ask(center, files, "POST", "/api/v1/metrics", text, node="stranger", ctype="text/csv")
    assert _ask(center, files, "POST", "/api/v1/metrics", text, node="node-a", ctype="text/csv")[0] == 204
    assert [t["node"] for t in center.tables.all()] == ["node-a"]


def test_sub_node_in_the_centres_container_is_refused(center, files, tmp_path, caplog):
    st = _table(tmp_path)
    text = to_csv(snapshot(st)["rows"])
    status, _h, body = _ask(center, files, "POST", "/api/v1/metrics", text, node="node-a", ctype="text/csv")
    assert status == 403 and b"container" in body and center.tables.all() == []
    assert "sub-node node-a refused: it runs in the container" in caplog.text  # the owner of the centre sees it
    assert uplink.on_this_machine("127.0.0.1") and uplink.on_this_machine("localhost") and uplink.on_this_machine("::1")
    assert not uplink.on_this_machine("192.0.2.7")
    with pytest.raises(uplink.UplinkError, match="this machine"):
        uplink.send(text, "127.0.0.1", center.server_address[1], _context(files, "node-a"),
                    link.certificates(files["center_cert"]))


def test_same_container_is_decided_by_the_addresses():
    class Connection:
        def __init__(self, peer, here):
            self.peer, self.here = peer, here

        def getpeername(self):
            return (self.peer, 40000)

        def getsockname(self):
            return (self.here, 8766)

    same = center_server.same_container
    assert same(Connection("127.0.0.1", "127.0.0.1")) and same(Connection("::1", "::1"))
    assert same(Connection("127.0.0.2", "127.0.0.1"))  # any loopback address
    assert same(Connection("172.17.0.3", "172.17.0.3"))  # its own address: the same network namespace
    assert not same(Connection("172.17.0.2", "172.17.0.3"))  # another container
    assert not same(Connection("fd00::2", "fd00::3"))


def test_what_is_not_a_metrics_table_is_refused(center, files, tmp_path, other_container, monkeypatch, caplog):
    rows = snapshot(_table(tmp_path))["rows"]
    good = to_csv(rows)

    def post(text):
        return _ask(center, files, "POST", "/api/v1/metrics", text, node="node-a", ctype="text/csv")[0]

    assert post('{"t":"artifact","hash":"sha256:00"}\n') == 400  # a line of a log
    assert post(good.replace("store,snapshot", "store,content,snapshot", 1)) == 400  # another column
    assert post(good.replace(",count,", ",text,")) == 400  # a metric outside the list
    assert post(good.replace(",1,\n", ",not a number,\n", 1)) == 400
    assert post(good.replace(",r1,", "," + "x" * 200 + ",")) == 400  # a name that could carry content
    assert post(good + good.splitlines()[1].replace(rows[0]["store"][:8], "00000000") + "\n") == 400  # two stores
    assert post("") == 400
    assert caplog.text.count("table of sub-node node-a refused") == 7  # one warning per refusal, no address
    monkeypatch.setattr(center_server, "MAX_TABLE_BYTES", 100)
    assert post(good + "\n" * 200) == 413
    assert center.tables.all() == []


def test_a_sub_node_cannot_flood_the_centre(center, files, tmp_path, other_container, monkeypatch):
    from vrsi_center import tables
    rows = snapshot(_table(tmp_path))["rows"]

    def post(change=lambda text: text):
        return _ask(center, files, "POST", "/api/v1/metrics", change(to_csv(rows)), node="node-a", ctype="text/csv")

    assert post()[0] == 204
    status, h, _body = post()  # the same store again at once: faster than a sub-node sends
    assert status == 429 and h["Retry-After"] == "5"
    monkeypatch.setattr(tables, "MAX_STORES", 2)
    store = rows[0]["store"]
    assert post(lambda t: t.replace(store, "00000000" + store[8:]))[0] == 204
    status, _h, body = post(lambda t: t.replace(store, "11111111" + store[8:]))  # a third store
    assert status == 409 and b"already has 2 stores" in body
    assert len(center.tables.all()) == 2
    if os.name == "posix":  # the tables are as private as the accounts and keys beside them
        folder = os.path.join(files["center"], "metrics", "node-a")
        assert os.stat(folder).st_mode & 0o077 == 0
        assert all(os.stat(os.path.join(folder, f)).st_mode & 0o077 == 0 for f in os.listdir(folder))


def test_connections_beyond_the_limit_are_closed(files, monkeypatch):
    from vrsi_center import server as module
    monkeypatch.setattr(module._Center, "max_connections", 3)
    srv = make_center(files["center"], "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    held = []
    try:
        for _ in range(3):  # connections that send nothing hold a thread each
            held.append(socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5))
        import time
        time.sleep(0.2)
        with pytest.raises((OSError, http.client.HTTPException)):
            _ask(srv, files, "GET", "/")
        held.pop().close()
        time.sleep(0.2)
        assert _ask(srv, files, "GET", "/")[0] == 200
    finally:
        for sock in held:
            sock.close()
        srv.shutdown()
        srv.server_close()


def test_exported_names_cannot_act_as_formulas(center, files, tmp_path, other_container):
    rows = snapshot(_table(tmp_path))["rows"]  # a sub-node that sends a made-up run name
    text = to_csv(rows).replace(",r1,", ',"=HYPERLINK(""http://x"",""a"")",')
    assert _ask(center, files, "POST", "/api/v1/metrics", text, node="node-a", ctype="text/csv")[0] == 204
    body = _ask(center, files, "GET", "/api/v1/metrics.csv", cookie=_login(center, files))[2].decode("utf-8-sig")
    assert ',"\'=HYPERLINK(' in body and ',"=HYPERLINK(' not in body


def test_nothing_but_the_named_routes(center, files):
    cookie = _login(center, files)
    for path in ("/api/v1/export", "/api/v1/records.jsonl", "/metrics/node-a", "/center.pem", "/center-users.json"):
        assert _ask(center, files, "GET", path, cookie=cookie)[0] == 404, path
    assert _ask(center, files, "PUT", "/api/v1/nodes", cookie=cookie)[0] == 405
    assert _ask(center, files, "POST", "/api/v1/nodes", "", cookie=cookie)[0] == 405


def test_only_tls_1_3(center, files):
    port = center.server_address[1]
    with socket.create_connection(("127.0.0.1", port), timeout=5) as plain:  # no HTTP in the clear
        plain.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        try:
            answer = plain.recv(100)
        except ConnectionResetError:  # macOS: the server closed the socket with our bytes unread
            answer = b""
        assert not answer.startswith(b"HTTP/")
    old = _context(files)
    old.maximum_version = ssl.TLSVersion.TLSv1_2
    with pytest.raises(OSError):
        with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
            old.wrap_socket(raw)
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        with _context(files).wrap_socket(raw) as tls:
            assert tls.version() == "TLSv1.3"


def test_sub_node_accepts_only_the_pinned_centre(center, files, tmp_path, other_container):
    text = to_csv(snapshot(_table(tmp_path))["rows"])
    port = center.server_address[1]
    wrong = os.path.join(files["nodes"], "stranger.pem")  # the sub-node was given another certificate
    ctx = link.client_context(os.path.join(files["nodes"], "node-a.pem"), os.path.join(files["nodes"], "node-a.key"),
                              wrong)
    with pytest.raises(uplink.UplinkError):
        uplink.send(text, "127.0.0.1", port, ctx, link.certificates(wrong))
    # the handshake passes, but the certificate is not the pinned one
    with pytest.raises(uplink.UplinkError, match="pinned"):
        uplink.send(text, "127.0.0.1", port, _context(files, "node-a"), link.certificates(wrong))
    assert center.tables.all() == []


def test_uplink_reports_a_change_once(center, files, tmp_path, other_container, monkeypatch):
    monkeypatch.setattr(uplink, "MIN_INTERVAL", 0.05)
    st = _table(tmp_path)
    port = center.server_address[1]
    center.shutdown()
    center.server_close()  # first the centre is away; after the first report a new one listens on the port
    said, back, stop = [], [], threading.Event()

    def report(ok, detail):
        said.append(ok)
        if ok:
            stop.set()
        else:
            back.append(make_center(files["center"], "127.0.0.1", port))
            threading.Thread(target=back[0].serve_forever, daemon=True).start()

    try:
        sent = uplink.run(st, "127.0.0.1", port, _context(files, "node-a"), link.certificates(files["center_cert"]),
                          interval=0.05, report=report, stop=stop)
    finally:
        for srv in back:
            srv.shutdown()
            srv.server_close()
    assert said == [False, True] and sent == 1


def test_commands(files, tmp_path, capsys):
    out = str(tmp_path / "made")
    assert main(["cert", "node-b", "--out", out]) == 0
    key, cert = os.path.join(out, "node-b.key"), os.path.join(out, "node-b.pem")
    assert link.certificates(cert) and (os.name != "posix" or os.stat(key).st_mode & 0o077 == 0)
    assert main(["cert", "node-b", "--out", out]) == 3  # never over an existing key
    assert main(["cert", "bad name", "--out", out]) == 2
    _table(tmp_path)
    capsys.readouterr()
    args = ["uplink", str(tmp_path / "s"), "--cert", cert, "--key", key, "--center-cert", files["center_cert"], "--once"]
    assert main(args + ["--center", "127.0.0.1:8766"]) == 2
    assert "another container or machine" in capsys.readouterr().err
    assert main(args + ["--center", "nowhere"]) == 2
    assert main(["serve", str(tmp_path / "empty"), "--host", "127.0.0.1", "--port", "0"]) == 3  # no certificate there


def test_uplink_command_sends_once(center, files, tmp_path, other_container, monkeypatch, capsys):
    _table(tmp_path)
    args = ["uplink", str(tmp_path / "s"), "--center", "127.0.0.1:%d" % center.server_address[1], "--once",
            "--cert", os.path.join(files["nodes"], "node-a.pem"), "--key", os.path.join(files["nodes"], "node-a.key"),
            "--center-cert", files["center_cert"]]
    assert main(args) == 0 and "sending metrics to 127.0.0.1" in capsys.readouterr().err
    assert len(center.tables.all()) == 1
    stranger = [a.replace("node-a", "stranger") for a in args]
    assert main(stranger) == 3 and "metrics not sent" in capsys.readouterr().err  # the centre does not know it
    assert main(args[:-1] + [os.path.join(files["nodes"], "missing.pem")]) == 3
    assert "error" in capsys.readouterr().err


def test_cert_command_without_the_optional_package(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(crypto, "available", lambda: False)
    assert main(["cert", "node-c", "--out", str(tmp_path)]) == 3
    err = capsys.readouterr().err
    assert "openssl req -x509 -newkey ec" in err and "node-c.key" in err and os.listdir(str(tmp_path)) == []


def test_centre_start_prints_what_the_owner_must_check(files, monkeypatch, capsys):
    from vrsi_center import server as module
    monkeypatch.setattr(module._Center, "serve_forever", lambda self: None)
    assert main(["serve", files["center"], "--host", "127.0.0.1", "--port", "0"]) == 0
    out = capsys.readouterr().err  # the log, on standard error
    shown = link.fingerprint(link.certificates(files["center_cert"])[0]).upper()
    assert ":".join(shown[i:i + 2] for i in range(0, 64, 2)) in out
    assert "node-a" in out and "admin" in out  # who may send; the warning about the default login

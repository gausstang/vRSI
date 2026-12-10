import http.client
import json
import os
import threading

import pytest

from vrsi import Recorder, Store, StoreError
from vrsi.cli.main import main
from vrsi.core.canonical import canonical_bytes
from vrsi.security.zerotrust import BASELINE, Policy, check_permissions

posix_only = pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")


@pytest.fixture
def anchor(tmp_path, monkeypatch):
    p = str(tmp_path / "outside" / "anchor.key")
    monkeypatch.setenv("VRSI_ANCHOR_KEY", p)
    monkeypatch.delenv("VRSI_ZERO_TRUST", raising=False)
    return p


def _run(path, **kw):
    r = Recorder(path, run="z", zero_trust=True, **kw)
    idx = r.item_index("dev", ["a", "b", "c"])
    a = r.artifact("A")
    r.eval(a, idx, [True, False, True], metric="acc")
    r.close()
    return a


def test_default_is_off(monkeypatch):
    monkeypatch.delenv("VRSI_ZERO_TRUST", raising=False)
    p = Policy.resolve(None)
    assert not p.enabled and p.dashboard_auth
    assert Policy.resolve(True).enabled
    monkeypatch.setenv("VRSI_ZERO_TRUST", "1")
    assert Policy.resolve(None).enabled
    assert any("loopback" in b for b in BASELINE)


def test_anchor_detects_full_history_rewrite(store_path, anchor):
    _run(store_path)
    st = Store(store_path, policy=True)
    rep = st.verify()
    assert rep.ok and rep.anchored_segments == [1], rep.errors
    # attacker rewrites a record AND recomputes the whole hash chain consistently
    import hashlib
    path = st.segment_path(1)
    lines = open(path, "rb").read().split(b"\n")[:-1]
    prev = "0" * 64
    out = []
    for raw in lines:
        obj = json.loads(raw)
        obj["prev"] = prev
        if obj["t"] == "eval":
            obj["mean"] = 1.0
            obj["bits"] = "Bw=="
        if obj["t"] == "checkpoint":
            obj["last"] = prev
        line = canonical_bytes(obj)
        out.append(line)
        prev = hashlib.sha256(line).hexdigest()
    open(path, "wb").write(b"\n".join(out) + b"\n")
    ck = json.load(open(os.path.join(store_path, "log", "000001.ckpt")))
    ck["last"] = prev
    ck["bytes"] = os.path.getsize(path)  # a careful attacker fixes every sidecar field
    json.dump(ck, open(os.path.join(store_path, "log", "000001.ckpt"), "w"))
    # an unkeyed verifier is fooled; the anchored verifier is not
    assert Store(store_path).verify().ok
    rep = Store(store_path, policy=True).verify()
    assert not rep.ok and any("anchor MAC mismatch" in e for e in rep.errors)


def test_strict_requires_anchor(store_path, anchor):
    r = Recorder(store_path, run="plain", zero_trust=False)
    r.close()
    rep = Store(store_path, policy=Policy(anchor=True)).verify()
    assert any("not anchored" in e for e in rep.errors)


def test_anchor_key_must_be_outside_store(store_path, monkeypatch):
    monkeypatch.setenv("VRSI_ANCHOR_KEY", os.path.join(store_path, "keys", "anchor.key"))
    with pytest.raises(StoreError, match="outside the store"):
        _run(store_path)


def test_writer_refuses_broken_store(store_path, anchor):
    _run(store_path)
    seg = os.path.join(store_path, "log", "000001.jsonl")
    data = open(seg, "rb").read().replace(b'"mode":"observe"', b'"mode":"reuse"', 1)
    open(seg, "wb").write(data)
    with pytest.raises(StoreError, match="refusing to extend"):
        Recorder(store_path, run="z", zero_trust=True)
    Recorder(store_path, run="z2", zero_trust=False).close()  # default mode does not block debugging


@posix_only
def test_permissions(store_path, anchor):
    _run(store_path)
    assert check_permissions(store_path) == []
    mode = os.stat(os.path.join(store_path, "log", "000001.jsonl")).st_mode & 0o777
    assert mode == 0o600
    os.chmod(os.path.join(store_path, "keys"), 0o755)
    with pytest.raises(StoreError, match="unsafe store permissions"):
        Store(store_path, policy=True)
    assert main(["zerotrust", "harden", store_path]) == 0
    Store(store_path, policy=True)


def test_require_encryption(store_path, anchor):
    with pytest.raises(StoreError, match="encrypted"):
        Store.create(store_path, policy=Policy.strict(require_encryption=True))


def test_reuse_fails_closed_on_tampering(store_path, anchor):
    r = Recorder(store_path, run="z", mode="reuse", reuse=["eval_cache"], zero_trust=True)
    idx = r.item_index("dev", ["a", "b"])
    a = r.artifact("A")
    r.eval(a, idx, [True, False], metric="acc")
    assert r.reuse.eval_cache(a, split="dev", metric="acc").ok
    seg = r.store.segment_path(r.store.segments()[-1])
    with open(seg, "r+b") as fh:
        data = fh.read()
        fh.seek(0)
        fh.write(data.replace(b'"kind":"other"', b'"kind":"code!"', 1))
    adv = r.reuse.eval_cache(a, split="dev", metric="acc")
    assert adv.outcome == "denied" and adv.value is None
    r._writer._flock.release()


def _get(port, path, host=None, cookie=None, form=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"Host": host or "127.0.0.1:%d" % port}
    if cookie:
        h["Cookie"] = cookie
    if form is not None:
        h["Content-Type"] = "application/x-www-form-urlencoded"
    c.request("GET" if form is None else "POST", path, body=form, headers=h)
    r = c.getresponse()
    return r.status, r.read(), r.getheader("Location"), r.getheader("Set-Cookie")


def test_dashboard_lockout_and_debug_switch(store_path, anchor):
    from vrsi.dashboard.server import make_server
    _run(store_path)
    st = Store(store_path, policy=Policy.strict(dashboard_max_auth_failures=3))
    srv = make_server(st, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        _st, _body, where, cookie = _get(port, "/login", form="user=admin&password=admin")
        assert where == "/" and _get(port, "/api/v1/summary", cookie=cookie.split(";")[0])[0] == 200
        for _ in range(2):
            assert _get(port, "/login", form="user=admin&password=bad")[2] == "/?login=failed"
        assert _get(port, "/login", form="user=admin&password=admin")[2] == "/"  # a login in between ...
        assert srv.failures == 0  # ... starts the count again: the limit is on failures in a row
        for _ in range(3):
            assert _get(port, "/login", form="user=bob&password=bad")[2] == "/?login=failed"
        # locked: the right password is refused and the open login no longer reads anything
        assert _get(port, "/login", form="user=admin&password=admin")[2] == "/?login=failed"
        assert _get(port, "/api/v1/summary", cookie=cookie.split(";")[0])[0] == 401
    finally:
        srv.shutdown()
        srv.server_close()
    dbg = Policy(dashboard_auth=False)
    srv = make_server(Store(store_path), port=0, policy=dbg)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        assert _get(port, "/api/v1/summary", host="anything:1")[0] == 200
    finally:
        srv.shutdown()
        srv.server_close()
    with pytest.raises(ValueError):
        make_server(Store(store_path), "0.0.0.0", 0, policy=dbg)  # loopback stays baseline


def test_cli_zero_trust(tmp_path, anchor, capsys):
    s = str(tmp_path / "s")
    assert main(["--zero-trust", "demo", s, "--generations", "3"]) == 0
    assert main(["--zero-trust", "verify", s]) == 0
    capsys.readouterr()
    assert main(["zerotrust", "status", s]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["anchored_segments"] == [1] and out["permission_problems"] == []


def test_insecure_debug_switch_refused_with_zero_trust(tmp_path, anchor, capsys):
    s = str(tmp_path / "s")
    assert main(["demo", s, "--generations", "2"]) == 0
    assert main(["--zero-trust", "serve", s, "--insecure-debug-no-auth"]) == 2
    assert "cannot be combined" in capsys.readouterr().err

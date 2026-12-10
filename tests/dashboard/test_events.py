"""``GET /api/v1/events``: the stream that says when the log changed."""
import http.client
import threading
import time
import urllib.error
import urllib.request

import pytest

from conftest import login_cookie
from vrsi import Recorder, Store
from vrsi.dashboard import server
from vrsi.dashboard.server import make_server


@pytest.fixture
def live(tmp_path):
    path = str(tmp_path / "s")
    with Recorder(path, run="r") as rec:
        rec.artifact("v1", kind="prompt")
    srv = make_server(Store(path), port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, path
    srv.shutdown()
    srv.server_close()


def stream(srv, login=True):
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    conn.request("GET", "/api/v1/events", headers={"Cookie": login_cookie(srv)} if login else {})
    return conn, conn.getresponse()


def event(resp):
    """The next event of the stream as (name, data); comment lines are skipped."""
    name = data = None
    while True:
        line = resp.fp.readline().decode("utf-8").rstrip("\n")
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            data = line[6:]
        elif line == "" and name:
            return name, data


def test_an_event_at_the_start_and_one_per_change(live):
    srv, path = live
    conn, resp = stream(srv)
    assert resp.status == 200 and resp.getheader("Content-Type") == "text/event-stream; charset=utf-8"
    assert resp.getheader("Cache-Control") == "no-store" and resp.getheader("Content-Length") is None
    name, first = event(resp)
    assert name == "log" and int(first) > 0
    with Recorder(path, run="r") as rec:
        rec.artifact("v2", kind="prompt")
    name, second = event(resp)
    assert name == "log" and int(second) > int(first)  # the size of the log, nothing from the records
    conn.close()


def test_stream_needs_a_login_and_is_read_only(live):
    srv, _ = live
    conn, resp = stream(srv, login=False)
    assert resp.status == 401
    conn.close()
    req = urllib.request.Request("http://127.0.0.1:%d/api/v1/events" % srv.server_address[1],
                                 method="POST", data=b"x", headers={"Cookie": login_cookie(srv)})
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req)
    assert err.value.code == 405


def test_the_number_of_open_streams_is_limited(live):
    srv, _ = live
    held = [stream(srv) for _ in range(server.MAX_STREAMS)]
    for _conn, resp in held:
        assert resp.status == 200 and event(resp)[0] == "log"
    conn, resp = stream(srv)
    assert resp.status == 503 and resp.getheader("Retry-After") == "5"
    conn.close()
    assert srv.streams == server.MAX_STREAMS


def test_stream_ends_with_the_server_and_frees_its_place(tmp_path):
    path = str(tmp_path / "s")
    with Recorder(path, run="r") as rec:
        rec.artifact("v1", kind="prompt")
    srv = make_server(Store(path), port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    conn, resp = stream(srv)
    assert event(resp)[0] == "log" and srv.streams == 1
    srv.shutdown()
    assert resp.fp.read() == b""  # the server closed the stream
    srv.server_close()
    conn.close()
    assert srv.streams == 0


def test_stream_ends_when_its_time_is_up_or_the_login_ended(live, monkeypatch):
    srv, _ = live
    monkeypatch.setattr(server, "STREAM_SECONDS", 0)
    conn, resp = stream(srv)
    assert resp.status == 200 and resp.fp.read() == b""  # ended at once; the browser connects again
    conn.close()
    monkeypatch.setattr(server, "STREAM_SECONDS", 300)
    conn, resp = stream(srv)
    assert event(resp)[0] == "log"
    srv.locked = True  # as after too many failed authentications
    assert resp.fp.read() == b""
    conn.close()


def test_a_quiet_stream_sends_keep_alive_comments(live, monkeypatch):
    srv, _ = live
    monkeypatch.setattr(server, "KEEPALIVE_SECONDS", 1)
    conn, resp = stream(srv)
    assert event(resp)[0] == "log"
    assert resp.fp.readline() == b": keep-alive\n"
    conn.close()


def test_head_gets_the_headers_only(live):
    srv, _ = live
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    conn.request("HEAD", "/api/v1/events", headers={"Cookie": login_cookie(srv)})
    resp = conn.getresponse()
    assert resp.status == 200 and resp.read() == b""
    conn.close()
    deadline = time.monotonic() + 5
    while srv.streams and time.monotonic() < deadline:  # the handler leaves just after the headers went out
        time.sleep(0.01)
    assert srv.streams == 0

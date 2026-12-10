"""Send hostile and malformed HTTP requests to the local dashboard.

Pass condition: every answer has one of the expected status codes, no body
contains a Python traceback, requests without a login or with a foreign Host
header are refused, and a damaged store is shown as failed verification.
"""

import argparse
import collections
import json
import logging
import os
import random
import shutil
import socket
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _sample import write_sample_store  # noqa: E402

from vrsi.core.store import Store  # noqa: E402
from vrsi.dashboard.server import make_server  # noqa: E402

EXPECTED = {"200", "400", "401", "404", "405", "409", "414", "421"}


class Client:
    def __init__(self, port: int) -> None:
        self.port = port

    def raw(self, request: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(request)
            sock.shutdown(socket.SHUT_WR)
            chunks = []
            while True:
                data = sock.recv(65536)
                if not data:
                    return b"".join(chunks)
                chunks.append(data)

    def get(self, path: str, host: str = "", method: str = "GET", cookie: str = "") -> bytes:
        host = host or "127.0.0.1:%d" % self.port
        head = "%s %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n" % (method, path, host)
        if cookie:
            head += "Cookie: %s\r\n" % cookie
        return self.raw((head + "\r\n").encode("utf-8", "surrogatepass"))

    def post(self, path: str, body: str, cookie: str = "") -> bytes:
        head = ("POST %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n"
                "Content-Type: application/x-www-form-urlencoded\r\nContent-Length: %d\r\n"
                % (path, self.port, len(body.encode("utf-8", "surrogatepass"))))
        if cookie:
            head += "Cookie: %s\r\n" % cookie
        return self.raw((head + "\r\n" + body).encode("utf-8", "surrogatepass"))


def status(response: bytes) -> str:
    parts = response.split(b"\r\n", 1)[0].split(b" ")
    return parts[1].decode("latin-1") if len(parts) > 1 else "none"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--requests", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=2)
    args = ap.parse_args()
    logging.disable(logging.CRITICAL)
    path = tempfile.mkdtemp(prefix="vrsi-http-")
    write_sample_store(path)
    store = Store(path)
    server = make_server(store, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = Client(server.server_address[1])
    failures = []

    def expect(label: str, response: bytes, want: str) -> None:
        got = status(response)
        if got != want or b"Traceback" in response:
            failures.append("%s: status %s, expected %s" % (label, got, want))

    def get(path: str, **more: str) -> bytes:
        return client.get(path, cookie=cookie, **more)

    expect("no login", client.get("/api/v1/summary"), "401")
    expect("wrong session", client.get("/api/v1/summary", cookie="vrsi_session=x"), "401")
    expect("login page", client.get("/"), "200")
    expect("wrong password", client.post("/login", "user=admin&password=x"), "303")
    expect("login without fields", client.post("/login", ""), "303")
    expect("login, not text", client.post("/login", "user=\udcff"), "400")
    expect("login, oversized form", client.post("/login", "user=" + "a" * 5000), "400")
    expect("account change without login", client.post("/account", "password=admin&new_user=a&new_password=b"), "401")
    login = client.post("/login", "user=admin&password=admin")
    expect("login", login, "303")
    cookie = login.split(b"Set-Cookie: ", 1)[1].split(b";", 1)[0].decode("ascii")
    expect("summary", get("/api/v1/summary"), "200")
    expect("overview", get("/api/v1/overview"), "200")
    expect("page", get("/"), "200")
    expect("foreign host", get("/api/v1/summary", host="evil.example"), "421")
    expect("foreign host, right port", get("/api/v1/summary", host="evil.example:%d" % client.port), "421")
    expect("no host header", client.raw(b"GET /api/v1/summary HTTP/1.0\r\nCookie: " + cookie.encode() + b"\r\n\r\n"), "421")
    expect("path traversal", get("/../../etc/passwd"), "404")
    expect("encoded traversal", get("/static/..%2f..%2fvrsi.json"), "404")
    expect("key file", get("/keys/pseudonym.key"), "404")
    expect("account file", get("/keys/dashboard-users.json"), "404")
    for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        expect(method, get("/api/v1/summary", method=method), "405")
    expect("unknown run", get("/api/v1/summary?run=nope"), "200")
    expect("odd split and metric", get("/api/v1/summary?split=%00%ff&metric=zz"), "200")
    expect("odd trace ids", get("/api/v1/trace?id=zzz,../../x," + "a" * 5000), "200")
    expect("very long path", get("/" + "a" * 100000), "414")
    expect("not HTTP", client.raw(b"\x00\xff\x16\x03\x01garbage\r\n\r\n"), "400")

    rng = random.Random(args.seed)
    pieces = ["/api/v1/summary", "/api/v1/overview", "/api/v1/trace", "/", "/app.js", "/api/v1/account", "/login",
              "?", "&", "=", "run=", "id=",
              "split=", "metric=", "%00", "%ff", "..", "\x7f", "é", "interpret=1", "lang=zh", "group_by=", "%",
              "+", ";", "#", "a" * 300]
    seen: collections.Counter = collections.Counter()
    for _ in range(args.requests):
        target = "/" + "".join(rng.choice(pieces) for _ in range(rng.randint(1, 8)))
        response = get(target) if rng.random() < 0.8 else client.get(target)
        seen[status(response)] += 1
        if b"Traceback" in response:
            failures.append("traceback for %r" % target)
    unexpected = set(seen) - EXPECTED
    if unexpected:
        failures.append("unexpected status codes: %s" % sorted(unexpected))

    segment = store.segment_path(1)
    with open(segment, "rb") as fh:
        data = fh.read()
    with open(segment, "wb") as fh:
        fh.write(data[:300] + b"\xff\xfe{{" + data[304:])
    damaged = get("/api/v1/summary")
    expect("damaged store", damaged, "200")
    body = json.loads(damaged.split(b"\r\n\r\n", 1)[1].decode("utf-8"))
    if body["verify"]["ok"] or body["runs"]:
        failures.append("damaged store was not shown as failed verification")
    expect("trace on a damaged store", get("/api/v1/trace?id=0"), "409")

    server.shutdown()
    server.server_close()
    shutil.rmtree(path, ignore_errors=True)
    print("random requests by status: %s" % dict(seen))
    print("failures: %s" % failures)
    print("FAIL" if failures else "PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

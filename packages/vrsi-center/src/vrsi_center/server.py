"""HTTP server of the centre node. Standard library only; TLS 1.3 always.

* Sub-nodes: ``POST /api/v1/metrics`` with a metrics table (CSV). The sender must have
  proved, in the TLS handshake, the key of a certificate in ``<directory>/nodes/``.
* People: the page and its read routes behind a login (``<directory>/center-users.json``).
  ``GET /api/v1/nodes`` is what the page shows, ``GET /api/v1/metrics.csv`` the same as CSV.
* Nothing else is accepted, and nothing is sent anywhere.

Files in the centre's directory: ``center.pem`` and ``center.key`` (its certificate and
key), ``nodes/<name>.pem`` (one certificate per sub-node; the file name is the name the
page shows), ``center-users.json``, ``metrics/`` (the tables, see :mod:`.tables`).
"""

from __future__ import annotations

import csv
import io
import ipaddress
import json
import logging
import os
import re
import sys
import time
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import vrsi
from vrsi.i18n import resolve_lang
from vrsi.metrics import COLUMNS, MIN_INTERVAL, TableError, spreadsheet_safe
from vrsi.security.accounts import Accounts
from vrsi.security.http import LOGIN_PATHS, Handler, Server
from vrsi.security.login import Sessions

from .link import certificates, fingerprint, pinned, server_context
from .tables import Tables, TooManyStores
from .texts import tr as _

__all__ = ["make_center", "serve", "MAX_TABLE_BYTES", "ACCOUNTS_FILE"]

log = logging.getLogger(__name__)

#: Largest table a sub-node may send.
MAX_TABLE_BYTES = 4 * 1024 * 1024
ACCOUNTS_FILE = "center-users.json"
STATIC = os.path.join(os.path.dirname(__file__), "static")
# The login page, the style sheet and the translations of login and account are the ones of
# the store dashboard, read from the installed vrsi package.
SHARED = os.path.join(os.path.dirname(vrsi.__file__), "dashboard", "static")
_FILES = {"/": (STATIC, "index.html", "text/html; charset=utf-8"),
          "/center.js": (STATIC, "center.js", "text/javascript; charset=utf-8"),
          "/center-i18n.js": (STATIC, "center-i18n.js", "text/javascript; charset=utf-8"),
          "/app.css": (SHARED, "app.css", "text/css; charset=utf-8"),
          "/i18n.js": (SHARED, "i18n.js", "text/javascript; charset=utf-8"),
          "/login.js": (SHARED, "login.js", "text/javascript; charset=utf-8")}
#: What the login page needs; served without a login.
_OPEN_FILES = ("/app.css", "/i18n.js", "/login.js")
_NODE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _read(folder: str, name: str, lang: str) -> bytes:
    with open(os.path.join(folder, name), "rb") as fh:
        body = fh.read()
    if name.endswith(".html"):  # the page starts in the language the centre was started with
        body = body.replace(b'<html lang="en">', ('<html lang="%s" data-default-lang="%s">' % (lang, lang)).encode(), 1)
    return body


def same_container(connection: Any) -> bool:
    """True when the other end of *connection* is in this network namespace: it comes
    from a loopback address or from the very address it connected to. A container has
    its own network namespace, so this is a sender inside the centre's container."""
    peer, here = connection.getpeername()[0], connection.getsockname()[0]
    return peer == here or ipaddress.ip_address(peer.split("%")[0]).is_loopback


class _Handler(Handler):
    secure_cookie = True

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        srv: Any = self.server
        path = urlparse(self.path).path
        user = self._user()
        if user is None and path == "/":
            self._send(200, _read(SHARED, "login.html", srv.lang), "text/html; charset=utf-8")
        elif user is None and path not in _OPEN_FILES:
            self._send(401, b"log in first\n")
        elif path in _FILES:
            folder, name, ctype = _FILES[path]
            self._send(200, _read(folder, name, srv.lang), ctype)
        elif path == "/api/v1/account":
            self._json({"user": user, "login": True, "default_password": srv.accounts.default_in_use()})
        elif path == "/api/v1/nodes":
            self._json({"now": int(time.time()), "pinned": sorted(srv.pins.values()), "tables": srv.tables.all()})
        elif path == "/api/v1/metrics.csv":
            out = io.StringIO()
            w = csv.writer(out, lineterminator="\n")
            w.writerow(("node", "received") + COLUMNS)
            for held in srv.tables.all():
                for row in held["rows"]:
                    w.writerow([held["node"], held["received"]]
                               + ["" if row[c] is None else spreadsheet_safe(row[c]) for c in COLUMNS])
            # the byte order mark lets spreadsheet programs read the file as UTF-8
            self._send(200, ("﻿" + out.getvalue()).encode("utf-8"), "text/csv; charset=utf-8",
                       {"Content-Disposition": 'attachment; filename="vrsi-center-metrics.csv"'})
        else:
            self._send(404, b"not found\n")

    def _json(self, data: Dict[str, Any]) -> None:
        self._send(200, json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"), "application/json")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/v1/metrics":
            self._table()
        elif path in LOGIN_PATHS:
            self._login_form(path)
        else:
            self._method_not_allowed()

    def _table(self) -> None:
        """A metrics table from a sub-node."""
        srv: Any = self.server
        node = srv.pins.get(pinned(self.connection, list(srv.certs)) or "")
        if node is None:
            log.warning("table refused: no certificate of a known sub-node")
            self._send(403, b"no certificate of a known sub-node\n")
            return
        if same_container(self.connection):
            log.warning("table of sub-node %s refused: it runs in the container of the centre node", node)
            self._send(403, b"a sub-node must not run in the container of the centre node\n")
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_TABLE_BYTES:
            log.warning("table of sub-node %s refused: Content-Length %d, not 1 to %d bytes", node, length, MAX_TABLE_BYTES)
            self._send(413 if length > MAX_TABLE_BYTES else 400, b"a table of at most %d bytes\n" % MAX_TABLE_BYTES)
            return
        try:
            kept = srv.tables.put(node, self.rfile.read(length).decode("utf-8"), MIN_INTERVAL - 1)
        except (UnicodeDecodeError, TableError) as exc:
            log.warning("table of sub-node %s refused: %s", node, exc)
            self._send(400, ("not a metrics table: %s\n" % exc).encode("utf-8"))
        except TooManyStores as exc:
            log.warning("table of sub-node %s refused: %s", node, exc)
            self._send(409, ("%s\n" % exc).encode("utf-8"))
        else:
            if kept:
                self._send(204, b"")
            else:  # the sender is faster than a sub-node sends
                self._send(429, b"too soon after the last table of this store\n",
                           extra={"Retry-After": str(MIN_INTERVAL)})


class _Center(Server):
    def handle_error(self, request: Any, client_address: Any) -> None:
        """A connection that failed (no TLS, an unknown certificate, a broken request) is
        closed without a word to it; the log has its traceback at level DEBUG (``VRSI_DEBUG``),
        because anything on the network that knocks at the port ends here."""
        log.debug("a connection was closed", exc_info=sys.exc_info())


def make_center(directory: str, host: str = "0.0.0.0", port: int = 0,  # noqa: S104  # nosec B104
                lang: Optional[str] = None) -> Any:
    """The centre's server over the files in *directory* (module docstring). Unlike a store
    dashboard it listens on the network by default: receiving from other machines is what
    it is for. Every connection is TLS 1.3."""
    nodes_dir = os.path.join(directory, "nodes")
    pems = sorted(f for f in (os.listdir(nodes_dir) if os.path.isdir(nodes_dir) else []) if f.endswith(".pem"))
    pins: Dict[str, str] = {}
    certs = []
    for name in pems:
        if not _NODE_NAME.fullmatch(name[:-4]):
            raise ValueError("%s: a node's file name is letters, digits, '.', '_' and '-'" % name)
        for der in certificates(os.path.join(nodes_dir, name)):
            pins[fingerprint(der)] = name[:-4]
            certs.append(der)
    context = server_context(os.path.join(directory, "center.pem"), os.path.join(directory, "center.key"),
                             [os.path.join(nodes_dir, name) for name in pems])
    cls: Any = _Center
    if ":" in host:
        import socket

        class _Center6(_Center):
            address_family = socket.AF_INET6
        cls = _Center6
    srv = cls((host, port), _Handler)
    # the handshake runs on the first read, in the thread of the connection: a client that
    # stalls it holds one thread until the handler's timeout, not the whole server
    srv.socket = context.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
    srv.pins, srv.certs = pins, certs
    srv.fingerprint = fingerprint(certificates(os.path.join(directory, "center.pem"))[0])
    srv.tables = Tables(directory, set(pins.values()))
    srv.accounts = Accounts(os.path.join(directory, ACCOUNTS_FILE))
    srv.sessions = Sessions()
    srv.lang = resolve_lang(lang)
    return srv


def serve(directory: str, host: str = "0.0.0.0", port: int = 8766,  # noqa: S104  # nosec B104
          lang: Optional[str] = None) -> None:  # pragma: no cover
    srv = make_center(directory, host, port, lang)
    h, p = srv.server_address[:2]
    log.info(_("vRSI centre node (TLS 1.3, login required): https://%s:%d/"), "[%s]" % h if ":" in h else h, p)
    log.info(_("fingerprint (SHA-256) of this centre's certificate; compare it with what the browser shows: %s"),
             ":".join(srv.fingerprint[i:i + 2] for i in range(0, 64, 2)).upper())
    log.info(_("sub-nodes that may send: %s"), ", ".join(sorted(set(srv.pins.values()))) or "-")
    if srv.accounts.default_in_use():
        log.warning(_("the login is still the default (user admin, password admin). "
                      "Change it on the page under Account."))
    log.info(_("Press Ctrl+C to stop."))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()

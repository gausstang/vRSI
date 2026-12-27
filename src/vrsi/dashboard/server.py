"""Local dashboard of one store (a sub-node). Standard library only; binds to loopback only.

Security model (docs/security.md):

* Listens on 127.0.0.1 / ::1 only; any other address is refused.
* Viewing needs a login (user name and password, :mod:`vrsi.security.accounts`). A
  login is an ``HttpOnly; SameSite=Strict`` session cookie; data routes without it get 401.
* ``Host`` must be a loopback name with the right port (DNS-rebinding defence).
* Data is read-only: GET/HEAD. The only requests that change anything are the three
  forms of the login itself (log in, log out, change user name and password).
* Strict CSP, no external resources, no inline script.
* Decrypted data stays in memory; nothing is written to disk.
"""

from __future__ import annotations

import logging
import os
import secrets
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from .. import i18n
from ..core.canonical import canonicalize
from ..core.store import StoreError
from ..core.view import View
from ..i18n import LANGUAGES, resolve_lang
from ..i18n import tr as _
from ..security.accounts import Accounts
from ..security.http import CSP, LOGIN_PATHS, Handler, Server
from ..security.login import Sessions
from .diagram import recorded_template, template_diagram
from .machine import state_machine
from .summary import overview, run_flow, summarize

__all__ = ["serve", "make_server", "render_report", "resolve_lang", "LANGUAGES", "LOOPBACK"]

log = logging.getLogger(__name__)

LOOPBACK = ("127.0.0.1", "::1", "localhost")
STATIC = os.path.join(os.path.dirname(__file__), "static")
#: Event streams (``/api/v1/events``) open at once; one page holds one.
MAX_STREAMS = 8
#: A stream is closed after this long and the page connects again, so a login that ran out is noticed.
STREAM_SECONDS = 300
KEEPALIVE_SECONDS = 15
_FILES = {"/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8"),
          "/login.js": ("login.js", "text/javascript; charset=utf-8"),
          "/": ("index.html", "text/html; charset=utf-8")}
#: What the login page needs. It is served without a login and holds no data of the store.
_OPEN_FILES = ("/app.css", "/i18n.js", "/login.js")
ACCOUNTS_FILE = "dashboard-users.json"


def _with_lang(html: str, lang: Optional[str], interpret: bool = False) -> str:
    attrs = 'lang="%s" data-default-lang="%s"' % (lang, lang) if lang else 'lang="en"'
    if interpret:  # the page then starts with vRSI's interpretation switched on
        attrs += ' data-default-interpret="1"'
    return html.replace('<html lang="en">', "<html %s>" % attrs, 1)


def _read_static(name: str) -> bytes:
    with open(os.path.join(STATIC, name), "rb") as fh:
        return fh.read()


class _Handler(Handler):
    server: _Server
    def _host_ok(self) -> bool:
        if not self.server.policy.dashboard_auth:
            return True
        host = self.headers.get("Host", "")
        port = int(self.server.server_address[1])
        allowed = {"127.0.0.1:%d" % port, "localhost:%d" % port, "[::1]:%d" % port}
        return host in allowed

    def _user(self) -> Optional[str]:
        """Who the request is logged in as; ``""`` when the login is switched off
        (the debug switch), ``None`` when the request has no valid login."""
        srv: Any = self.server
        if not srv.policy.dashboard_auth:
            return ""  # explicit insecure debug switch; warned at start-up
        if srv.locked:
            return None
        return super()._user()

    def do_POST(self) -> None:
        """The three forms of the login: ``/login``, ``/logout`` and ``/account``."""
        path = urlparse(self.path).path
        if not self._host_ok():
            self._send(421, b"misdirected request\n")
        elif path not in LOGIN_PATHS or not self.server.policy.dashboard_auth:
            self._method_not_allowed()
        else:
            self._login_form(path)

    def _login_refused(self) -> bool:
        locked: bool = self.server.locked
        return locked

    def _login_passed(self) -> None:
        with self.server.lock:
            self.server.failures = 0  # the limit is on wrong passwords in a row

    def _login_failed(self) -> None:
        """Count a failed login; under a policy with a limit the dashboard locks at the limit."""
        srv: Any = self.server
        with srv.lock:
            srv.failures += 1
            limit = srv.policy.dashboard_max_auth_failures
            if limit is not None and srv.failures >= limit and not srv.locked:
                srv.locked = True
                log.warning(_("dashboard locked after %d failed authentication attempts; restart it"),
                            srv.failures)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if not self._host_ok():
            self._send(421, b"misdirected request\n")
            return
        url = urlparse(self.path)
        query = parse_qs(url.query)
        user = self._user()
        if user is None and url.path == "/":  # not logged in: the login page, whatever was asked for
            self._send(200, _with_lang(_read_static("login.html").decode("utf-8"),
                                       self.server.lang).encode("utf-8"),
                       "text/html; charset=utf-8")
            return
        if user is None and url.path not in _OPEN_FILES:
            self._send(401, b"log in first\n")
            return
        extra: Dict[str, str] = {}
        if url.path == "/api/v1/account":
            acc = self.server.accounts
            login = bool(self.server.policy.dashboard_auth)
            who = {"user": user, "login": login, "default_password": login and acc.default_in_use()}
            self._send(200, canonicalize(who).encode("utf-8"), "application/json")
            return
        if url.path in _FILES:
            name, ctype = _FILES[url.path]
            body = _read_static(name)
            if name == "index.html":
                body = _with_lang(body.decode("utf-8"), self.server.lang,
                                  self.server.interpret).encode("utf-8")
            self._send(200, body, ctype, extra)
            return
        if url.path == "/api/v1/metrics.csv":
            self._metrics()
            return
        if url.path == "/api/v1/events":
            self._events(extra)
            return
        if url.path in ("/api/v1/summary", "/api/v1/overview"):
            run: Optional[str] = (query.get("run") or [None])[0]  # type: ignore[list-item]
            split = (query.get("split") or ["dev"])[0]
            metric: Optional[str] = (query.get("metric") or [None])[0]  # type: ignore[list-item]
            interpret = (query.get("interpret") or ["0"])[0] == "1"
            req_lang = i18n._match((query.get("lang") or [""])[0]) or self.server.lang
            try:
                with self.server.lock:
                    st = self.server.store
                    if st.policy.verify_reads:
                        rep = st.verify()
                        if not rep.ok:  # zero-trust: fail closed, show only the failure
                            data = {"store": st.store_id, "runs": [], "snapshot": 0, "counts": {},
                                    "verify": {"ok": False, "records": rep.records,
                                               "errors": rep.errors[:20], "warnings": rep.warnings[:20],
                                               "head": rep.head}}
                            body = canonicalize(_clean(data)).encode("utf-8")
                            self._send(200, body, "application/json", extra)
                            return
                    try:
                        data = self._summary(url.path, query, st, run, split, metric, interpret, req_lang)
                    except StoreError as exc:
                        # The log cannot be read (damaged line). Show that, with what
                        # verification found, instead of numbers from a partial read.
                        rep = st.verify()
                        data = {"store": st.store_id, "runs": [], "snapshot": 0, "counts": {},
                                "unreadable": str(exc),
                                "verify": {"ok": False, "records": rep.records,
                                           "errors": (rep.errors or [str(exc)])[:20],
                                           "warnings": rep.warnings[:20], "head": rep.head}}
                body = canonicalize(_clean(data)).encode("utf-8")
                self._send(200, body, "application/json", extra)
            except Exception as exc:  # pragma: no cover - surfaced to the page
                self._send(500, ("error: %s\n" % type(exc).__name__).encode("utf-8"))
            return
        if url.path in ("/api/v1/trace", "/api/v1/flow"):
            ids = [i for v in query.get("id", []) for i in v.split(",") if i][:16]
            try:
                from ..core.trace import trace
                with self.server.lock:
                    st = self.server.store
                    if st.policy.verify_reads and not st.verify().ok:  # zero-trust: fail closed
                        self._send(409, b"store fails verification\n")
                        return
                    view, _verified = _cached(self.server, st)
                    if url.path == "/api/v1/flow":  # the process diagram alone: the page polls it
                        of_run: Optional[str] = (query.get("run") or [None])[0]  # type: ignore[list-item]
                        flow_lang = i18n._match((query.get("lang") or [""])[0]) or self.server.lang
                        index = self.server.cache[3]
                        upto = _position((query.get("upto") or [""])[0])
                        if upto is False:
                            self._send(400, b"upto must be a whole number, 0 or more\n")
                            return
                        data = run_flow(view, index, of_run)
                        if data["run"]:  # the same refresh carries the numbers of the diagram by template
                            # and the state machine; icon images do not change and come with the summary
                            lib = self.server.library
                            data["template"] = template_diagram(view, index, data["run"], flow_lang or "en",
                                                                lib, with_icons=False, upto=upto)
                            data["machine"] = state_machine(view, index, data["run"],
                                                            recorded_template(view, data["run"], lib), upto,
                                                            time.time_ns(), flow_lang or "en")
                    else:
                        data = trace(view, self.server.cache[3], ids)
                self._send(200, canonicalize(_clean(data)).encode("utf-8"), "application/json", extra)
            except StoreError as exc:  # damaged log: say so; the summary shows the details
                self._send(409, ("store cannot be read: %s\n" % exc).encode("utf-8"))
            except Exception as exc:  # pragma: no cover - surfaced to the page
                self._send(500, ("error: %s\n" % type(exc).__name__).encode("utf-8"))
            return
        self._send(404, b"not found\n")

    def _metrics(self) -> None:
        """``GET /api/v1/metrics.csv``: the store's metrics table (:mod:`vrsi.metrics`) as a
        file. Numbers only; it is the one export the dashboard has."""
        from ..metrics import to_csv
        from ..metrics.snapshot import snapshot
        srv: Any = self.server
        try:
            with srv.lock:
                if srv.store.policy.verify_reads and not srv.store.verify().ok:  # zero-trust: fail closed
                    self._send(409, b"store fails verification\n")
                    return
                text = to_csv(snapshot(srv.store, srv.library)["rows"], spreadsheet=True)
        except StoreError as exc:  # damaged log: say so; the summary shows the details
            self._send(409, ("store cannot be read: %s\n" % exc).encode("utf-8"))
            return
        # the byte order mark lets spreadsheet programs read the file as UTF-8
        self._send(200, ("\ufeff" + text).encode("utf-8"), "text/csv; charset=utf-8",
                   {"Content-Disposition": 'attachment; filename="vrsi-metrics.csv"'})

    def _events(self, extra: Dict[str, str]) -> None:
        """``GET /api/v1/events``: a stream (text/event-stream) that says when the log changed.

        One ``log`` event at the start and one after every change of the log files; its
        data is the size of the log in bytes and nothing from the records. The page reads
        the data itself through the other routes. The stream ends after
        :data:`STREAM_SECONDS`, when the login is no longer valid or when the server
        stops; the browser connects again by itself.
        """
        srv: Any = self.server
        with srv.lock:
            if srv.streams >= MAX_STREAMS:
                self._send(503, b"too many open event streams\n", extra={"Retry-After": "5"})
                return
            srv.streams += 1
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command == "HEAD":
                return
            end = time.monotonic() + STREAM_SECONDS
            seen: Any = None
            quiet = 0  # seconds since the last line was sent
            while time.monotonic() < end and self._user() is not None:
                sig = srv.store._log_signature()
                if sig != seen:
                    seen, quiet = sig, 0
                    self.wfile.write(b"event: log\ndata: %d\n\n" % sum(size for _seg, size, _mtime in sig))
                elif quiet >= KEEPALIVE_SECONDS:  # a comment line: shows a closed connection, keeps proxies awake
                    quiet = 0
                    self.wfile.write(b": keep-alive\n\n")
                self.wfile.flush()
                if srv.stopping.wait(1):
                    break
                quiet += 1
        except OSError:  # the page closed the connection
            pass
        finally:
            with srv.lock:
                srv.streams -= 1

    def _summary(self, path: str, query: Dict[str, Any], st: Any, run: Optional[str], split: str,
                 metric: Optional[str], interpret: bool, lang: Optional[str]) -> Dict[str, Any]:
        """Body of /api/v1/overview and /api/v1/summary. Called with the server lock held."""
        srv: Any = self.server
        view, verified = _cached(srv, st)
        if path == "/api/v1/overview":
            group = (query.get("group_by") or ["condition"])[0]
            return overview(st, group, view=view, verified=verified, interpret=interpret)
        with i18n.using(lang):
            # the live dashboard is local and behind a login: it shows host names and
            # directories from the local context files
            return summarize(st, run, split, metric, view=view, verified=verified, interpret=interpret,
                             index=srv.cache[3], include_host=True, library=srv.library)


def _cached(srv: Any, st: Any) -> Tuple[View, Dict[str, Any]]:
    """Parsed view and verification result, rebuilt only when the log files change.
    Called with ``srv.lock`` held."""
    from ..core.trace import LogIndex
    from .summary import _verify_block
    sig = st._log_signature()
    if srv.cache is None or srv.cache[0] != sig:
        srv.cache = (sig, View.load(st), _verify_block(st), LogIndex(st))
    return srv.cache[1], srv.cache[2]


def _clean(v: Any) -> Any:
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return None
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    return v


class _Server(Server):
    """The dashboard's server; what the handler reads from it is declared here."""

    store: Any
    policy: Any
    accounts: Accounts
    sessions: Sessions
    lock: threading.Lock
    failures: int
    streams: int
    stopping: threading.Event
    locked: bool
    cache: Any
    lang: Optional[str]
    interpret: bool
    library: Optional[str]

    def shutdown(self) -> None:
        self.stopping.set()  # ends the open event streams
        super().shutdown()


INSECURE_WARNING = """
################################################################################
#  WARNING: vRSI dashboard started with --insecure-debug-no-auth               #
#  Login and Host checks are OFF. Any local process or any web page open in a  #
#  browser on this machine (via DNS rebinding) can read this dashboard.        #
#  Use only for short debugging sessions on a single-user machine.             #
################################################################################
"""


INSECURE_NOTE = ("WARNING: the dashboard runs with --insecure-debug-no-auth. Login and Host checks are OFF: any local "
                 "process, or any web page open in a browser on this machine, can read it. Use only for short debugging "
                 "sessions on a single-user machine.")


def make_server(store: Any, host: str = "127.0.0.1", port: int = 0,
                policy: Any = None, lang: Optional[str] = None,
                interpret: bool = False, library: Optional[str] = None) -> Any:
    """The dashboard server. *library* is the directory of the user's templates, read to
    draw a run by its template (default: :func:`vrsi.templates.default_library`)."""
    if host not in LOOPBACK:
        raise ValueError("the dashboard only binds to loopback (127.0.0.1 or ::1); "
                         "forwarding is your own responsibility")
    if host == "localhost":
        host = "127.0.0.1"
    cls = _Server
    if ":" in host:
        import socket

        class _Server6(_Server):
            address_family = socket.AF_INET6
        cls = _Server6
    srv = cls((host, port), _Handler)
    srv.store = store
    srv.policy = policy if policy is not None else store.policy
    srv.accounts = Accounts(os.path.join(store.keys_dir, ACCOUNTS_FILE))
    srv.sessions = Sessions(srv.policy.dashboard_session_ttl_s)
    srv.lock = threading.Lock()
    srv.failures = 0
    srv.streams = 0
    srv.stopping = threading.Event()
    srv.locked = False
    srv.cache = None
    srv.lang = resolve_lang(lang)
    srv.interpret = bool(interpret)
    srv.library = library
    return srv


def serve(store: Any, host: str = "127.0.0.1", port: int = 8765,
          insecure_debug_no_auth: bool = False, lang: Optional[str] = None,
          interpret: bool = False) -> None:  # pragma: no cover
    policy = store.policy
    if insecure_debug_no_auth:
        import copy
        policy = copy.copy(store.policy)
        policy.dashboard_auth = False
        log.warning(INSECURE_WARNING)
        if i18n.active() != "en":
            log.warning(_(INSECURE_NOTE))
    srv = make_server(store, host, port, policy=policy, lang=lang, interpret=interpret)
    h, p = srv.server_address[:2]
    shown = "[%s]" % h if ":" in h else h
    if insecure_debug_no_auth:
        log.warning(_("vRSI dashboard (INSECURE DEBUG, no auth): http://%s:%d/"), shown, p)
    else:
        log.info(_("vRSI dashboard (read-only, local only, login required): http://%s:%d/"), shown, p)
        if srv.accounts.default_in_use():
            log.warning(_("the login is still the default (user admin, password admin). "
                          "Change it on the page under Account."))
    if policy.enabled:
        log.info(_("zero-trust strict mode: %r"), policy)
    log.info(_("Press Ctrl+C to stop."))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def render_report(store: Any, run: Optional[str] = None, split: str = "dev",
                  metric: Optional[str] = None, aggregate_only: bool = False,
                  group_by: str = "condition", lang: Optional[str] = None,
                  interpret: bool = False, include_host: bool = False,
                  max_trace: int = 4000, library: Optional[str] = None) -> str:
    """Self-contained static HTML report (no network, no server).

    The report embeds, for every number of the single-run view, the log records
    it was computed from (file, line, line hash, origin), so the numbers can be
    traced offline; beyond ``max_trace`` records the rest is left to
    ``vrsi trace``. Host names, directories and command lines from the local
    context files are embedded only with ``include_host``.

    With ``aggregate_only`` the file holds the cross-run overview only: counts
    and means per run and per group, no artifact hashes and no per-candidate rows.
    The report holds recorded facts only unless ``interpret`` is set; then it also
    carries vRSI's evidence levels, labelled as interpretation, with a switch to
    hide them.
    """
    from .summary import _verify_block
    view = View.load(store)
    verified = _verify_block(store)
    payload: Dict[str, Any] = {"overview": overview(store, group_by, view=view, verified=verified,
                                                    interpret=interpret),
                               "summary": None}
    if not aggregate_only:
        with i18n.using(resolve_lang(lang)):
            from ..core.trace import LogIndex, trace
            index = LogIndex(store)
            summ = summarize(store, run, split, metric, view=view, verified=verified,
                             interpret=interpret, index=index, include_host=include_host, library=library)
            payload["summary"] = summ
            payload["trace"] = trace(view, index, _refs(summ), max_nodes=max_trace)
    data = canonicalize(_clean(payload))
    data = data.replace("</", "<\\/")  # cannot close the script element
    css = _read_static("app.css").decode("utf-8")
    js = _read_static("app.js").decode("utf-8")
    nonce = secrets.token_urlsafe(16)
    i18n_js = _read_static("i18n.js").decode("utf-8").replace("</", "<\\/")
    html = _with_lang(_read_static("index.html").decode("utf-8"), resolve_lang(lang), interpret)
    head = ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            "script-src 'nonce-%s'; style-src 'nonce-%s'; img-src data:\">" % (nonce, nonce))
    html = html.replace('<link rel="stylesheet" href="app.css">', head + '<style nonce="%s">%s</style>' % (nonce, css))
    html = html.replace('<script src="i18n.js"></script>', '<script nonce="%s">%s</script>' % (nonce, i18n_js))
    html = html.replace('<script src="app.js"></script>',
                        '<script type="application/json" id="vrsi-data">%s</script>'
                        '<script nonce="%s">%s</script>' % (data, nonce, js))
    return html


def _position(text: str) -> Any:
    """The ``upto`` of a request: ``None`` when absent, the number, or ``False`` when it
    is not a whole number of at most 12 digits."""
    if not text:
        return None
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 12 else False


def _refs(summ: Dict[str, Any]) -> List[str]:
    """Ids of every record the single-run view refers to, most recent decisions first."""
    ids: List[Optional[str]] = []
    for d in reversed(summ.get("decisions") or []):
        ids.append(d.get("id"))
        ids.append(d.get("stats"))
        for f in (d.get("by_split") or {}).values():
            ids.extend(f.get("evals") or [])
    for f in (summ.get("start_vs_latest") or {}).get("splits") or []:
        ids.extend(f.get("evals") or [])
    for a in summ.get("artifacts") or []:
        ids.append(a.get("eval"))
        ids.append(a.get("rec"))
    for e in summ.get("environment") or []:
        ids.append(e.get("id"))
    for n in (summ.get("flow") or {}).get("nodes") or []:
        ids.extend(n["recent"])
    for n in (summ.get("template") or {}).get("nodes") or []:
        ids.extend(n["recent"])
    machine = summ.get("machine") or {}
    for m in (machine.get("states") or []) + (machine.get("transitions") or []):
        ids.extend(m["recent"])
    for e in (summ.get("items") or {}).get("evals") or []:
        ids.append(e["id"])
    ids.append(summ.get("run_rec"))
    return list(dict.fromkeys(i for i in ids if i))

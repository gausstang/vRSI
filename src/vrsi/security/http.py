"""The HTTP handler both dashboards build on: response headers and the login forms.

The dashboard of a store (:mod:`vrsi.dashboard.server`) and the centre node
(``vrsi_center.server``, installed separately as ``vrsi-center``) answer with the same security headers and use the same
three forms (``/login``, ``/logout``, ``/account``). Their server object carries
``accounts`` (:class:`~vrsi.security.accounts.Accounts`) and ``sessions``
(:class:`~vrsi.security.login.Sessions`).
"""

from __future__ import annotations

import logging
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional

from .accounts import AccountsError, Busy
from .login import COOKIE, read_form, same_origin, session_cookie

__all__ = ["Handler", "Server", "CSP", "LOGIN_PATHS"]

log = logging.getLogger(__name__)

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
LOGIN_PATHS = ("/login", "/logout", "/account")


class Handler(BaseHTTPRequestHandler):
    server_version = "vrsi"
    sys_version = ""
    timeout = 30  # seconds; a connection that sends nothing is closed instead of holding a thread
    #: True where the page is served over TLS: the browser then sends the session cookie over TLS only.
    secure_cookie = False

    def log_message(self, fmt: str, *args: Any) -> None:
        """Each request at level DEBUG (``VRSI_DEBUG``), without the client's address."""
        log.debug(fmt, *args)

    def _headers(self, code: int, ctype: str, length: int, extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        # "same-origin", not "no-referrer": under "no-referrer" a browser sends "Origin: null"
        # with the login forms, and the check that a form comes from this page needs the origin
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8",
              extra: Optional[Dict[str, str]] = None) -> None:
        self._headers(code, ctype, len(body), extra)
        if self.command != "HEAD":
            self.wfile.write(body)

    def _redirect(self, where: str, cookie: Optional[str] = None) -> None:
        """Answer 303 to *where*; *cookie* sets the session cookie (``""`` removes it)."""
        extra = {"Location": where}
        if cookie is not None:
            extra["Set-Cookie"] = "%s=%s; HttpOnly; SameSite=Strict; Path=/%s%s" % (
                COOKIE, cookie, "; Secure" if self.secure_cookie else "", "" if cookie else "; Max-Age=0")
        self._send(303, b"", extra=extra)

    def _method_not_allowed(self) -> None:
        self._send(405, b"read-only\n", extra={"Allow": "GET, HEAD"})

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _method_not_allowed

    def _user(self) -> Optional[str]:
        """Who the request is logged in as, or ``None``."""
        found: Optional[str] = self.server.sessions.user(session_cookie(self))  # type: ignore[attr-defined]
        return found

    def _login_refused(self) -> bool:
        """True while no login is accepted at all (a dashboard that locked itself)."""
        return False

    def _login_failed(self) -> None:
        """Called after a login with a wrong user name or password."""

    def _login_passed(self) -> None:
        """Called after a login with the right user name and password."""

    def _login_form(self, path: str) -> None:
        """Answer a POST to one of :data:`LOGIN_PATHS`."""
        srv: Any = self.server
        form = read_form(self)
        if not same_origin(self) or form is None:
            self._send(400, b"bad request\n")
            return
        source = str(self.client_address[0])
        try:
            if path == "/login":
                if not self._login_refused() and srv.accounts.check(form.get("user", ""), form.get("password", ""),
                                                                    source):
                    self._login_passed()
                    self._redirect("/", srv.sessions.open(form["user"]))
                else:
                    self._login_failed()
                    self._redirect("/?login=failed")
                return
            user = self._user()
            if user is None:
                self._send(401, b"log in first\n")
            elif path == "/logout":
                srv.sessions.close(session_cookie(self))
                self._redirect("/", "")
            else:
                self._account_form(user, form, source)
        except Busy:  # too many password checks at once; nothing was counted against the user
            self._send(429, b"too many logins at this moment; try again\n", extra={"Retry-After": "1"})
        except AccountsError as exc:
            log.error("%s", exc)
            self._send(500, b"the accounts file cannot be read; see the server's output\n")

    def _account_form(self, user: str, form: Dict[str, str], source: str) -> None:
        srv: Any = self.server
        try:
            srv.accounts.change(user, form.get("password", ""), form.get("new_user", ""),
                                form.get("new_password", ""), source)
        except PermissionError:
            self._redirect("/?account=wrong")
        except AccountsError:  # a ValueError too, but not one about what the user typed
            raise
        except ValueError:
            self._redirect("/?account=invalid")
        else:  # every session of the old name ends; this browser gets one of the new name
            srv.sessions.close_user(user)
            self._redirect("/?account=changed", srv.sessions.open(form["new_user"]))


class Server(ThreadingHTTPServer):
    """A threading server that serves at most :attr:`max_connections` connections at once.
    A further connection is closed at once, so connections that send nothing cannot use up
    the machine's threads."""

    daemon_threads = True
    max_connections = 64

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._free = threading.BoundedSemaphore(self.max_connections)

    def process_request(self, request: Any, client_address: Any) -> None:
        if self._free.acquire(blocking=False):
            super().process_request(request, client_address)
        else:
            self.shutdown_request(request)

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A request that raised: its traceback goes to the log, without the client's address.
        (The server calls this inside its ``except`` block, so the exception is at hand.)"""
        log.error("a request could not be answered", exc_info=sys.exc_info())

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._free.release()

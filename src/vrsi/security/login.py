"""Login sessions of a dashboard and the small pieces its HTTP handler needs for them.

A session is a random identifier kept in memory and sent to the browser as an
``HttpOnly; SameSite=Strict`` cookie. Nothing about sessions is written to disk:
restarting the server logs everyone out.
"""

from __future__ import annotations

import secrets
import threading
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs

__all__ = ["Sessions", "read_form", "same_origin", "session_cookie", "COOKIE", "SESSION_SECONDS", "MAX_FORM_BYTES"]

COOKIE = "vrsi_session"
#: How long a login lasts when the policy sets no shorter time.
SESSION_SECONDS = 8 * 3600
#: Largest request body of a login or account form that is read.
MAX_FORM_BYTES = 4096
_MAX_SESSIONS = 256


class Sessions:
    """The open logins of one server."""

    def __init__(self, seconds: Optional[int] = None) -> None:
        self.seconds = seconds or SESSION_SECONDS
        self._lock = threading.Lock()
        self._open: Dict[str, Tuple[str, float]] = {}

    def open(self, user: str) -> str:
        """Start a session of *user* and return its identifier."""
        sid = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self._lock:
            for old in [k for k, (_user, end) in self._open.items() if end <= now]:
                del self._open[old]
            if len(self._open) >= _MAX_SESSIONS:  # the oldest login makes room
                del self._open[min(self._open, key=lambda k: self._open[k][1])]
            self._open[sid] = (user, now + self.seconds)
        return sid

    def user(self, sid: str) -> Optional[str]:
        """The user of session *sid*, or ``None`` when there is no such session or it ran out."""
        with self._lock:
            held = self._open.get(sid)
            if held is None or held[1] <= time.monotonic():
                self._open.pop(sid, None)
                return None
            return held[0]

    def close(self, sid: str) -> None:
        with self._lock:
            self._open.pop(sid, None)

    def close_user(self, user: str) -> None:
        """End every session of *user* (after the name or password changed)."""
        with self._lock:
            for sid in [k for k, (name, _end) in self._open.items() if name == user]:
                del self._open[sid]


def session_cookie(handler: Any) -> str:
    """The session identifier the request carries, or ``""``."""
    for part in handler.headers.get("Cookie", "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == COOKIE:
            return str(value)
    return ""


def same_origin(handler: Any) -> bool:
    """False when the request says it comes from a page of another site. A browser names
    the page that sent a form in ``Origin``; it must be this server."""
    origin = handler.headers.get("Origin")
    return origin is None or origin in ("http://" + handler.headers.get("Host", ""),
                                        "https://" + handler.headers.get("Host", ""))


def read_form(handler: Any) -> Optional[Dict[str, str]]:
    """The fields of a posted form (``application/x-www-form-urlencoded``), each once.
    ``None`` when the length is missing, the body is too large or it is not text."""
    try:
        length = int(handler.headers.get("Content-Length", ""))
    except ValueError:
        return None
    if not 0 <= length <= MAX_FORM_BYTES:
        return None
    try:
        fields = parse_qs(handler.rfile.read(length).decode("utf-8"), keep_blank_values=True)
    except UnicodeDecodeError:
        return None
    return {k: v[0] for k, v in fields.items()}

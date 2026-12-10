"""Who may log in to a dashboard: user names and password hashes in one local file.

A password is never stored. The file holds, per user, a random salt and the
scrypt hash of the password (RFC 7914; ``hashlib.scrypt``, no extra package).
A new file starts with the user ``admin`` and the password ``admin``; both can
be changed, and :meth:`Accounts.default_in_use` says when they were not.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from typing import Any, Dict, Optional, Tuple

from .zerotrust import write_secret

__all__ = ["Accounts", "AccountsError", "Busy", "MAX_HASHING", "DEFAULT_USER", "DEFAULT_PASSWORD", "MIN_PASSWORD",
           "MAX_FAILURES", "LOCK_SECONDS"]

DEFAULT_USER = "admin"
#: The initial password, by decision of the project: it stays valid until the user changes it,
#: and the dashboards show a warning for as long as it is in use.
DEFAULT_PASSWORD = "admin"  # noqa: S105
#: Shortest password that can be set (the default one is shorter and stays valid until changed).
MIN_PASSWORD = 8
#: Wrong passwords for one user name from one address, within :data:`LOCK_SECONDS`, before that pair is
#: refused for :data:`LOCK_SECONDS`.
MAX_FAILURES = 5
LOCK_SECONDS = 60
#: Password checks that may run at the same time; a further one gets :class:`Busy`.
MAX_HASHING = 2
# pairs of user name and source whose tries are remembered at once
_MAX_COUNTED = 1000
# scrypt cost: N=2**15, r=8, p=1 needs about 32 MiB and some tens of milliseconds per check.
_COST = {"n": 1 << 15, "r": 8, "p": 1}
_MAX_COST = {"n": 1 << 17, "r": 16, "p": 4}
_USER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@-]{0,63}")
_MAX_PASSWORD = 1024


def _hash(password: str, salt: bytes, cost: Dict[str, int]) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=cost["n"], r=cost["r"], p=cost["p"],
                          maxmem=256 * 1024 * 1024, dklen=32)


def _entry(password: str) -> Dict[str, Any]:
    salt = secrets.token_bytes(16)
    return dict(_COST, salt=salt.hex(), hash=_hash(password, salt, _COST).hex())


class AccountsError(ValueError):
    """The accounts file cannot be read or does not hold what this module wrote."""


class Busy(Exception):
    """Too many password checks are running at this moment; the caller should try again shortly."""


class Accounts:
    """The users of one dashboard, kept in the file *path* (created on first use,
    readable by its owner only). Checks are counted in memory to slow guessing down."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = threading.Lock()
        # A check costs about 32 MiB and some tens of milliseconds, and a login needs no
        # login: without this limit, many logins at once would use up the machine's memory.
        self._hashing = threading.BoundedSemaphore(MAX_HASHING)
        # (user, source) -> (wrong passwords, when the first of them came); a locked pair -> until when
        self._failures: Dict[Tuple[str, str], Tuple[int, float]] = {}
        self._locked_until: Dict[Tuple[str, str], float] = {}
        if not os.path.exists(path):
            self._save({DEFAULT_USER: _entry(DEFAULT_PASSWORD)})
        self._default = self._matches(self._load().get(DEFAULT_USER), DEFAULT_PASSWORD)

    def _load(self) -> Dict[str, Dict[str, Any]]:
        try:
            with open(self.path, encoding="utf-8") as fh:
                users: Dict[str, Dict[str, Any]] = json.load(fh)["users"]
            for entry in users.values():
                bytes.fromhex(entry["salt"]), bytes.fromhex(entry["hash"])
                if not all(isinstance(entry[k], int) and 0 < entry[k] <= _MAX_COST[k] for k in ("n", "r", "p")):
                    raise ValueError("cost out of range")  # an edited file must not ask for unbounded work
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise AccountsError("%s is not a readable accounts file (%s: %s); delete it to start again with "
                                "admin / admin" % (self.path, type(exc).__name__, exc)) from None
        return users

    def _save(self, users: Dict[str, Dict[str, Any]]) -> None:
        # written beside the file and moved over it, so a reader never sees half a file
        fresh = self.path + ".new"
        if os.path.exists(fresh):  # left by a write that was interrupted
            os.remove(fresh)
        write_secret(fresh, json.dumps({"users": users}, indent=1, sort_keys=True).encode("utf-8"))
        os.replace(fresh, self.path)

    def _matches(self, entry: Optional[Dict[str, Any]], password: str) -> bool:
        # An unknown user costs the same time as a known one, so timing does not tell names apart.
        known = entry or dict(_COST, salt="00" * 16, hash="00" * 32)
        cost = {k: int(known[k]) for k in ("n", "r", "p")}
        if not self._hashing.acquire(blocking=False):
            raise Busy()
        try:
            got = _hash(password[:_MAX_PASSWORD], bytes.fromhex(known["salt"]), cost)
        finally:
            self._hashing.release()
        return hmac.compare_digest(got, bytes.fromhex(known["hash"])) and entry is not None

    def _count(self, key: Tuple[str, str], now: float) -> bool:
        """Count one more try for *key* before its password is looked at; False when the
        pair is locked. Called with the lock held."""
        if len(self._locked_until) >= _MAX_COUNTED or len(self._failures) >= _MAX_COUNTED:
            # forget what has run out; guessed names must not grow the tables without bound
            self._locked_until = {k: until for k, until in self._locked_until.items() if until > now}
            self._failures = {k: v for k, v in self._failures.items() if v[1] + LOCK_SECONDS > now}
        if self._locked_until.get(key, 0) > now:
            return False
        self._locked_until.pop(key, None)
        tries, since = self._failures.get(key, (0, now))
        if since + LOCK_SECONDS <= now:  # the earlier wrong passwords are too old to count
            tries, since = 0, now
        if key not in self._failures and len(self._failures) >= _MAX_COUNTED:
            # Still full: a flood of names. The oldest count makes room. Whoever floods to get a
            # count forgotten needs a thousand tries for it, which is slower than waiting.
            del self._failures[min(self._failures, key=lambda k: self._failures[k][1])]
        self._failures[key] = (tries + 1, since)
        if tries + 1 >= MAX_FAILURES:  # this try is the last one for a while
            del self._failures[key]
            self._locked_until[key] = now + LOCK_SECONDS
        return True

    def check(self, user: str, password: str, source: str = "") -> bool:
        """True when *password* is the password of *user*.

        Wrong passwords are counted per user name and *source* (the address the request
        came from): after :data:`MAX_FAILURES` within :data:`LOCK_SECONDS` that pair is
        refused for :data:`LOCK_SECONDS`, right or wrong. Counting per source means a
        stranger's wrong passwords do not lock the owner out from the owner's own address.
        A try is counted before the password is hashed, so tries made at the same moment
        cannot slip past the limit. Raises :class:`Busy` when :data:`MAX_HASHING` checks
        are already running, and :class:`AccountsError` when the file cannot be read.
        """
        key = (user[:64], source)
        with self._lock:
            if not self._count(key, time.monotonic()):
                return False
        if not self._matches(self._load().get(user), password):
            return False
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
        return True

    def change(self, user: str, password: str, new_user: str, new_password: str, source: str = "") -> None:
        """Give *user* the name *new_user* and the password *new_password*.

        Raises ``PermissionError`` when *password* is not the current one, and
        ``ValueError`` saying why when the new name or password is not acceptable.
        """
        if not self.check(user, password, source):
            raise PermissionError("the current password is wrong")
        if not _USER.fullmatch(new_user):
            raise ValueError("a user name is 1 to 64 letters, digits, dots, hyphens, underscores or @")
        if not MIN_PASSWORD <= len(new_password) <= _MAX_PASSWORD:
            raise ValueError("a password has at least %d characters" % MIN_PASSWORD)
        users = self._load()
        if new_user != user and new_user in users:
            raise ValueError("the user name %s is taken" % new_user)
        del users[user]
        users[new_user] = _entry(new_password)
        self._save(users)
        self._default = False  # a new password has at least MIN_PASSWORD characters

    def default_in_use(self) -> bool:
        """True while the user ``admin`` still has the password ``admin`` (as of the start
        of this process or the last change made through it)."""
        return self._default

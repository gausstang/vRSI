"""Zero-trust strict mode. OFF by default; the user turns it on.

Baseline protections are always on and are NOT controlled here: loopback-only
store dashboard, no code that talks to another machine (that is the separate package vrsi-center),
observe (read-only) mode by default, zero telemetry, login and Host check. Strict mode adds the zero-trust
principles on top:

* Verify explicitly, every time: the writer verifies the whole chain before
  appending; reuse queries and the dashboard re-verify the log whenever it
  changed and fail closed if verification fails; every record is re-validated
  on read.
* Assume breach: closed segments are anchored with an HMAC over the chain head
  using a key kept OUTSIDE the store, so an attacker who can rewrite the whole
  store directory still cannot forge a consistent history.
* Least privilege: owner-only permissions on every file vRSI creates, and
  refusal to use a store whose secrets are readable or writable by others;
  optional requirement that the store is encrypted; dashboard sessions expire
  and the dashboard locks after repeated failed authentication.

The policy is supplied by the CALLER (code, CLI flag or environment), never
read from the store itself, because the store is not trusted.

Enable with ``Recorder(..., zero_trust=True)``, ``vrsi --zero-trust <cmd>`` or
``VRSI_ZERO_TRUST=1``. Individual switches can be overridden.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import stat
from typing import Any, Dict, List, Optional

__all__ = ["Policy", "anchor_key", "anchor_mac", "check_permissions", "write_secret", "BASELINE"]

# Always-on protections, documented here so the boundary is explicit and easy
# to move: a feature listed in BASELINE is not affected by the strict switch.
BASELINE = (
    "the dashboard of a store binds to loopback only (127.0.0.1 / ::1)",
    "no telemetry, no update checks; this package neither listens beyond this machine nor connects to another one",
    "sending metrics to a centre node is the separately installed package vrsi-center, used only when you start it",
    "the link between sub-node and centre node is TLS 1.3 with pinned certificates and carries the metrics table only",
    "observe (read-only) mode is the default",
    "both pages require a login; the store dashboard also a loopback Host header (dashboard_auth)",
    "data routes are GET-only; POST is accepted only for the login forms; strict Content-Security-Policy",
)


class Policy:
    """Zero-trust switches. ``Policy()`` is the default (strict mode off)."""

    FIELDS = ("verify_on_open", "verify_reads", "validate_on_read", "anchor",
              "strict_permissions", "require_encryption", "dashboard_auth",
              "dashboard_session_ttl_s", "dashboard_max_auth_failures")

    def __init__(self, *, verify_on_open: bool = False, verify_reads: bool = False,
                 validate_on_read: bool = False, anchor: bool = False,
                 strict_permissions: bool = False, require_encryption: bool = False,
                 dashboard_auth: bool = True, dashboard_session_ttl_s: Optional[int] = None,
                 dashboard_max_auth_failures: Optional[int] = None,
                 anchor_key_path: Optional[str] = None) -> None:
        self.verify_on_open = verify_on_open
        self.verify_reads = verify_reads
        self.validate_on_read = validate_on_read
        self.anchor = anchor
        self.strict_permissions = strict_permissions
        self.require_encryption = require_encryption
        self.dashboard_auth = dashboard_auth
        self.dashboard_session_ttl_s = dashboard_session_ttl_s
        self.dashboard_max_auth_failures = dashboard_max_auth_failures
        self.anchor_key_path = anchor_key_path

    @classmethod
    def strict(cls, **overrides: Any) -> "Policy":
        kw: Dict[str, Any] = dict(verify_on_open=True, verify_reads=True, validate_on_read=True,
                                  anchor=True, strict_permissions=os.name != "nt",
                                  require_encryption=False, dashboard_auth=True,
                                  dashboard_session_ttl_s=8 * 3600, dashboard_max_auth_failures=10)
        kw.update(overrides)
        return cls(**kw)

    @classmethod
    def resolve(cls, value: Any = None) -> "Policy":
        """``None`` -> environment (``VRSI_ZERO_TRUST``), ``True`` -> strict,
        ``False`` -> off, a :class:`Policy` -> itself."""
        if isinstance(value, Policy):
            return value
        if value is None:
            env = os.environ.get("VRSI_ZERO_TRUST", "").strip().lower()
            value = env in ("1", "true", "yes", "on", "strict")
            if value and os.environ.get("VRSI_REQUIRE_ENCRYPTION", "").strip() in ("1", "true", "yes"):
                return cls.strict(require_encryption=True)
        return cls.strict() if value else cls()

    @property
    def enabled(self) -> bool:
        """True when any strict-mode switch is on (dashboard_auth is baseline)."""
        return any(getattr(self, f) not in (False, None) for f in self.FIELDS if f != "dashboard_auth")

    def to_dict(self) -> Dict[str, Any]:
        return {f: getattr(self, f) for f in self.FIELDS}

    def __repr__(self) -> str:
        on = [f for f in self.FIELDS if getattr(self, f) not in (False, None)]
        return "Policy(%s)" % ", ".join(on)


# ------------------------------------------------------------------ anchoring

def default_anchor_path() -> str:
    env = os.environ.get("VRSI_ANCHOR_KEY")
    if env:
        return env
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    if os.name == "nt":
        base = os.environ.get("APPDATA") or base
    return os.path.join(base, "vrsi", "anchor.key")


def write_secret(path: str, data: bytes) -> None:
    """Create *path* exclusively with owner-only permissions."""
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def anchor_key(path: Optional[str] = None, create: bool = True) -> Optional[bytes]:
    """Load (or create) the external anchor key. It must live outside the store."""
    p = path or default_anchor_path()
    if os.path.exists(p):
        if os.name != "nt":
            mode = stat.S_IMODE(os.stat(p).st_mode)
            if mode & 0o077:
                raise PermissionError("anchor key %s is accessible by other users (mode %o)" % (p, mode))
        with open(p, "rb") as fh:
            key = fh.read()
        if len(key) < 32:
            raise ValueError("anchor key must be at least 32 bytes")
        return key
    if not create:
        return None
    key = os.urandom(32)
    write_secret(p, key)
    return key


def anchor_mac(key: bytes, store_id: str, seg: int, head: str) -> str:
    msg = ("vrsi-anchor|%s|%d|%s" % (store_id, seg, head)).encode("ascii")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def key_inside_store(key_path: str, store_root: str) -> bool:
    kp = os.path.realpath(key_path)
    root = os.path.realpath(store_root)
    return kp == root or kp.startswith(root + os.sep)


# ------------------------------------------------------------------ permissions

def check_permissions(root: str) -> List[str]:
    """Problems with file modes of a store (POSIX). Empty list means OK."""
    if os.name == "nt":
        return []
    problems: List[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        secret = rel == "keys" or rel.startswith("keys" + os.sep) or rel.startswith("payload")
        for name in dirnames + filenames:
            p = os.path.join(dirpath, name)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            mode = stat.S_IMODE(st.st_mode)
            if stat.S_ISLNK(st.st_mode):
                problems.append("%s is a symlink (refused in strict mode)" % p)
                continue
            if mode & 0o022:
                problems.append("%s is writable by group/others (mode %o)" % (p, mode))
            if (secret or name in ("keys", "payload")) and mode & 0o077:
                problems.append("%s holds secrets but is accessible by group/others (mode %o)" % (p, mode))
            if hasattr(os, "getuid") and st.st_uid != os.getuid():
                problems.append("%s is owned by another user (uid %d)" % (p, st.st_uid))
    return problems


def harden(root: str) -> None:
    """Set owner-only permissions on a store (``vrsi zerotrust harden``)."""
    if os.name == "nt":
        return
    for dirpath, dirnames, filenames in os.walk(root):
        os.chmod(dirpath, 0o700)
        for f in filenames:
            p = os.path.join(dirpath, f)
            if not os.path.islink(p):
                os.chmod(p, 0o600)

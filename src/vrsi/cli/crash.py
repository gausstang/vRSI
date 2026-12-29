"""Local crash dumps of the ``vrsi`` command, and ``vrsi crash-report`` to read and delete them.

Off by default. With ``VRSI_CRASH_DUMP=1`` or ``vrsi --crash-dump ...`` an unexpected error of a command
(not a usage error and not one of the one-line ``error:`` messages) writes one JSON file to a local
directory before the usual traceback appears. Nothing is ever sent anywhere.

A dump holds the vRSI and Python versions, the operating system, the command with its options, the
names of the ``VRSI_*`` variables that are set, and the traceback. It holds no log record, payload,
key or passphrase. Host name, user name, the home directory, the working directory and other paths
are replaced by placeholders before the file is written, so what is on disk can be shared as it is
after reading it with ``vrsi crash-report show``.
"""

from __future__ import annotations

import argparse
import datetime
import getpass
import json
import os
import platform
import re
import sys
import sysconfig
import traceback
from types import TracebackType
from typing import Any, Dict, List, Optional, Tuple

from .._version import __version__
from ..core.schema import FORMAT_VERSION
from ..i18n import tr as _
from .common import EXIT_ERROR, EXIT_OK, EXIT_USAGE, print_json

FORMAT = "vrsi-crash/1"
PREFIX = "vrsi-crash-"
KEEP = 20  # newest dumps kept; older ones are deleted when a new one is written
MESSAGE_CHARS = 500
CHAIN = 5  # causes of an error followed at most
PATH = "<path>"
# Variables whose value says nothing about a person or a secret; of the others only the name is kept.
ENV_VALUES = ("VRSI_LANG", "VRSI_ZERO_TRUST", "VRSI_DEBUG", "VRSI_CRASH_DUMP", "VRSI_LOG_LEVEL", "VRSI_LOG_FORMAT")
# An absolute path that is not one of the known directories: POSIX, a Windows drive, or a network share.
_ABSOLUTE = re.compile(r"""(?:(?<=^)|(?<=[\s'"(=,\[]))(?:~?/|[A-Za-z]:[\\/]|\\\\)[^\s'",)\]]*""")
_PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # .../vrsi


def enabled(flag: bool) -> bool:
    return flag or os.environ.get("VRSI_CRASH_DUMP", "").strip().lower() in ("1", "true", "yes", "on")


def crash_dir() -> str:
    """``VRSI_CRASH_DIR``, else the user's local state directory (``%LOCALAPPDATA%`` on Windows)."""
    env = os.environ.get("VRSI_CRASH_DIR")
    if env:
        return env
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    else:
        base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "vrsi", "crash")


# ---------------------------------------------------------------- redaction

def _places() -> List[Tuple[str, str]]:
    """vRSI's and Python's own directories, longest first, with their placeholder: a path inside them
    names no person and helps to find the bug. Every other absolute path becomes ``<path>``."""
    found = [(_PKG, "<vrsi>"), (sysconfig.get_paths().get("stdlib", ""), "<python-lib>"),
             (sys.prefix, "<python>"), (sys.base_prefix, "<python>")]
    out = []
    for path, mark in found:
        path = os.path.abspath(path) if path else ""
        if len(path) > 3:  # never a drive or the root alone
            out.append((path, mark))
    return sorted(out, key=lambda pm: -len(pm[0]))


def _names() -> List[Tuple[str, str]]:
    out = []
    for value, mark in ((platform.node(), "<host>"), (_user(), "<user>")):
        if value and len(value) >= 2:  # a one-letter name would blank out ordinary letters
            out.append((value, mark))
    return out


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - no user name known (container without passwd entry): nothing to hide
        return ""


def redact(text: str) -> str:
    """*text* with vRSI's and Python's directories, every other absolute path, the host name and the
    user name replaced by placeholders."""
    flags = re.IGNORECASE if os.name == "nt" else 0
    for path, mark in _places():
        for form in {path, path.replace("\\", "/")}:
            text = re.sub(re.escape(form), mark, text, flags=flags)
    text = _ABSOLUTE.sub(PATH, text)  # home, working and temporary directories, stores, files given to the command
    for value, mark in _names():
        text = re.sub(r"(?<![\w.-])%s(?![\w-])" % re.escape(value), mark, text, flags=re.IGNORECASE)
    return text


def _file(path: str) -> Tuple[str, bool]:
    """Where a frame's file is, without the machine's directories, and whether its code may be shown:
    only vRSI's own code and Python's, never the code of the program around vRSI."""
    full = os.path.abspath(path)
    for root, mark in ((_PKG, "vrsi"), (sysconfig.get_paths().get("stdlib", ""), "<python-lib>")):
        if root and full.startswith(os.path.abspath(root) + os.sep):
            return mark + "/" + os.path.relpath(full, root).replace(os.sep, "/"), True
    return "<outside vrsi>", False


def _frames(tb: Optional[TracebackType]) -> List[Dict[str, Any]]:
    out = []
    for fs in traceback.extract_tb(tb):
        where, show = _file(fs.filename)
        frame: Dict[str, Any] = {"file": where, "line": fs.lineno, "function": fs.name}
        if show and fs.line:
            frame["code"] = fs.line
        out.append(frame)
    return out


def _value(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, (list, tuple)):
        return [_value(x) for x in v]
    if callable(v):
        return getattr(v, "__name__", type(v).__name__)
    s = str(v)
    return PATH if ("/" in s or "\\" in s or os.path.exists(s)) else redact(s)


def _options(args: Optional[argparse.Namespace]) -> Tuple[List[str], Dict[str, Any]]:
    """The command words and the options, with every path and name left out."""
    if args is None:
        return [], {}
    ns = vars(args)
    command = [str(ns[k]) for k in ["cmd"] + sorted(k for k in ns if k.endswith("_cmd")) if ns.get(k)]
    opts = {}
    for key, val in sorted(ns.items()):
        if key == "cmd" or key.endswith("_cmd"):
            continue
        opts[key] = PATH if key in ("store", "out", "dir", "file", "root", "to") and val else _value(val)
    return command, opts


def build(exc: BaseException, args: Optional[argparse.Namespace] = None) -> Dict[str, Any]:
    """The content of a dump for *exc*, already redacted."""
    chain: List[Dict[str, Any]] = []
    cur: Optional[BaseException] = exc
    while cur is not None and len(chain) < CHAIN:
        chain.append({"type": type(cur).__module__ + "." + type(cur).__qualname__,
                      "message": redact(str(cur))[:MESSAGE_CHARS],
                      "traceback": _frames(cur.__traceback__)})
        cur = cur.__cause__ or (None if cur.__suppress_context__ else cur.__context__)
    command, opts = _options(args)
    return {
        "format": FORMAT,
        "created": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "vrsi": __version__, "data_format": FORMAT_VERSION,
        "python": platform.python_version(), "implementation": platform.python_implementation(),
        "platform": redact(platform.platform()), "machine": platform.machine(),
        "command": command, "options": opts,
        "environment": {k: (os.environ[k] if k in ENV_VALUES else "set")
                        for k in sorted(os.environ) if k.startswith("VRSI_")},
        "error": chain,
        "note": "written on this machine only; host, user and directories replaced by placeholders",
    }


# ---------------------------------------------------------------- files

def write(exc: BaseException, args: Optional[argparse.Namespace] = None, directory: Optional[str] = None) -> str:
    """Write the dump of *exc* (owner-only, never over another file) and keep the newest ``KEEP``."""
    d = directory or crash_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    data = json.dumps(build(exc, args), indent=2, ensure_ascii=False, sort_keys=True).encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    # The clock can give two dumps the same stamp (on Windows it moves in steps of about 15 ms): the
    # two-digit sequence after the stamp keeps the names apart and still sorts the later dump first.
    for seq in range(100):
        path = os.path.join(d, "%s%s-%02d-%d.json" % (PREFIX, stamp, seq, os.getpid()))
        try:
            fd = os.open(path, flags, 0o600)
            break
        except FileExistsError:
            if seq == 99:
                raise
    with os.fdopen(fd, "wb") as fh:
        fh.write(data + b"\n")
    for old in dumps(d)[KEEP:]:
        os.remove(old)
    return path


def dumps(directory: Optional[str] = None) -> List[str]:
    """Paths of the dumps in *directory*, newest first."""
    d = directory or crash_dir()
    try:
        names = os.listdir(d)
    except FileNotFoundError:
        return []
    return [os.path.join(d, n) for n in sorted(names, reverse=True) if n.startswith(PREFIX) and n.endswith(".json")]


def _find(name: Optional[str]) -> Optional[str]:
    found = dumps()
    if not name:
        return found[0] if found else None
    for path in found:  # a name from `vrsi crash-report list`; a path outside the directory is not read
        if os.path.basename(path) == name:
            return path
    return None


# ---------------------------------------------------------------- command

def cmd_crash(a: argparse.Namespace) -> int:
    if a.crash_cmd == "list":
        rows = []
        for path in dumps():
            try:
                with open(path, encoding="utf-8") as fh:
                    d = json.load(fh)
                err = (d.get("error") or [{}])[0].get("type")
                rows.append({"name": os.path.basename(path), "created": d.get("created"), "vrsi": d.get("vrsi"),
                             "command": " ".join(d.get("command") or []), "error": err})
            except (OSError, ValueError, AttributeError):
                rows.append({"name": os.path.basename(path), "error": _("unreadable")})
        if a.json:
            print_json({"directory": crash_dir(), "dumps": rows})
            return EXIT_OK
        print(_("crash dumps in %s: %d") % (crash_dir(), len(rows)))
        for r in rows:
            print("  %s  %s  %s  %s" % (r["name"], r.get("vrsi") or "-", r.get("command") or "-", r["error"]))
        if not enabled(False):
            print(_("crash dumps are off; turn them on with VRSI_CRASH_DUMP=1 or `vrsi --crash-dump <command>`"))
        return EXIT_OK
    if a.crash_cmd == "show":
        found = _find(a.name)
        if found is None:
            print(_("error: %s") % _("no such crash dump; see `vrsi crash-report list`"), file=sys.stderr)
            return EXIT_ERROR
        with open(found, encoding="utf-8") as fh:
            sys.stdout.write(fh.read())
        print(_("read it before you share it: it was written on this machine and was never sent anywhere"),
              file=sys.stderr)
        return EXIT_OK
    if a.crash_cmd == "delete":
        if (a.name is None) == (not a.all):
            print(_("error: %s") % _("name one crash dump, or give --all (not both)"), file=sys.stderr)
            return EXIT_USAGE
        targets = dumps() if a.all else [p for p in [_find(a.name)] if p]
        if not targets:
            print(_("error: %s") % _("no such crash dump; see `vrsi crash-report list`"), file=sys.stderr)
            return EXIT_ERROR
        for path in targets:
            os.remove(path)
        print(_("deleted %d crash dumps") % len(targets))
        return EXIT_OK
    print(_("error: %s") % _("choose an action: list, show or delete"), file=sys.stderr)
    return EXIT_USAGE


def register(sub: Any) -> None:
    cp = sub.add_parser("crash-report", help=_("read and delete the local crash dumps (off by default)"))
    csub = cp.add_subparsers(dest="crash_cmd", metavar="<action>")
    cp.set_defaults(fn=cmd_crash, crash_cmd=None)
    sp = csub.add_parser("list", help=_("list the crash dumps, newest first"))
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_crash)
    sp = csub.add_parser("show", help=_("print a crash dump as it is on disk, to read before sharing it"))
    sp.add_argument("name", nargs="?", help=_("file name from the list (default: the newest)"))
    sp.set_defaults(fn=cmd_crash)
    sp = csub.add_parser("delete", help=_("delete a crash dump, or all of them"))
    sp.add_argument("name", nargs="?", help=_("file name from the list"))
    sp.add_argument("--all", action="store_true", help=_("delete every crash dump"))
    sp.set_defaults(fn=cmd_crash)


def report(exc: BaseException, args: Optional[argparse.Namespace], flag: bool) -> None:
    """After an unexpected error of a command: write a dump if asked for, and say what happened."""
    err = sys.stderr
    if not enabled(flag):
        print(_("vRSI stopped on an unexpected error. To keep a local crash dump for a bug report, run the "
                "command again with VRSI_CRASH_DUMP=1 (nothing is sent anywhere)."), file=err)
        return
    try:
        path = write(exc, args)
    except OSError as exc2:
        print(_("vRSI stopped on an unexpected error; the crash dump could not be written: %s") % exc2, file=err)
        return
    print(_("vRSI stopped on an unexpected error. Crash dump written to %s (local only, nothing was sent); "
            "read it with `vrsi crash-report show`.") % path, file=err)

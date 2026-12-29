"""What the command groups share: exit codes, opening a store, reading its key, the log format."""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import sys
import time
from typing import Any, Optional

from .. import i18n
from ..core.store import Store, StoreError
from ..i18n import tr as _

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_ERROR = 0, 1, 2, 3


def start_language() -> None:
    """Activate the language of the environment for this command (``vrsi`` and ``vrsi-center``)."""
    i18n.activate(i18n.from_env())
    if i18n.active() != "en":
        for stream in (sys.stdout, sys.stderr):  # a console that cannot show the language must not crash the command
            try:
                stream.reconfigure(errors="replace")  # type: ignore[union-attr]
            except (AttributeError, ValueError):
                pass


#: Loggers that the commands configure: every module of vRSI logs to ``logging.getLogger(__name__)``,
#: so its logger is a child of one of these two.
LOGGERS = ("vrsi", "vrsi_center")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
LOG_FORMATS = ("text", "json")
TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class _Utc(logging.Formatter):
    """Time as ``2026-12-27T12:40:01Z`` (UTC, whole seconds), as everywhere else in vRSI."""

    def formatTime(self, record: logging.LogRecord, datefmt: Optional[str] = None) -> str:  # noqa: N802
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created))


class _Json(_Utc):
    """One JSON object per line: ``ts``, ``level``, ``logger``, ``msg``, and ``exc`` with a traceback."""

    def format(self, record: logging.LogRecord) -> str:
        line = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name,
                "msg": record.getMessage()}
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False)


def start_logging() -> None:
    """Send the log of this command (``vrsi`` and ``vrsi-center``) to standard error in one format.

    What a command shows as its result goes to standard output by ``print``; what happens
    while it runs (a server started, a record that could not be written, a link that broke)
    goes to the log. ``VRSI_LOG_LEVEL`` picks the lowest level shown (default ``INFO``,
    ``DEBUG`` when ``VRSI_DEBUG`` is set), ``VRSI_LOG_FORMAT`` picks ``text`` (default) or
    ``json``. A program that imports vRSI configures logging itself; this is not called then.
    """
    level = os.environ.get("VRSI_LOG_LEVEL", "").upper() or ("DEBUG" if os.environ.get("VRSI_DEBUG") else "INFO")
    if level not in LOG_LEVELS:
        level = "INFO"
    form = os.environ.get("VRSI_LOG_FORMAT", "").lower()
    if form not in LOG_FORMATS:
        form = "text"
    handler = logging.StreamHandler(sys.stderr)  # the stream of this call: tests replace sys.stderr between calls
    handler.setFormatter(_Json() if form == "json" else _Utc(TEXT_FORMAT))
    handler.set_name("vrsi")
    for name in LOGGERS:
        logger = logging.getLogger(name)
        for old in [h for h in logger.handlers if h.get_name() == "vrsi"]:
            logger.removeHandler(old)
        logger.addHandler(handler)
        logger.setLevel(level)


def read_secret(args: argparse.Namespace, store: Optional[Store] = None, confirm: bool = False) -> Optional[bytes]:
    kf = getattr(args, "key_file", None)
    if kf:
        with open(kf, "rb") as fh:
            return fh.read()
    pf = getattr(args, "passphrase_file", None)
    if pf:
        with open(pf, "rb") as fh:
            return fh.read().rstrip(b"\r\n")
    env = os.environ.get("VRSI_PASSPHRASE")
    if env:
        return env.encode("utf-8")
    need = confirm or (store is not None and store.encrypted)
    if need and sys.stdin.isatty():
        p = getpass.getpass(_("vRSI passphrase: "))
        if confirm and getpass.getpass(_("Repeat passphrase: ")) != p:
            raise SystemExit(_("passphrases do not match"))
        return p.encode("utf-8")
    return None


def read_policy(args: argparse.Namespace) -> Any:
    from ..security.zerotrust import Policy
    if getattr(args, "zero_trust", False):
        return Policy.strict(require_encryption=bool(getattr(args, "require_encryption", False)))
    return Policy.resolve(None)


def open_store(args: argparse.Namespace, need_key: bool = True) -> Store:
    st = Store(args.store, policy=read_policy(args))
    if st.encrypted and need_key:
        sec = read_secret(args, st)
        if sec is None:
            raise StoreError(_("store is encrypted: set VRSI_PASSPHRASE, --passphrase-file or --key-file"))
        st.unlock(sec)
    return st


def print_json(obj: Any, as_json: bool = True) -> None:
    if as_json:
        print(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True))
    else:
        print(obj)


def key_options(sp: argparse.ArgumentParser) -> None:
    """Add the options that say where the key of an encrypted store comes from."""
    sp.add_argument("--passphrase-file", help=_("file holding the passphrase (else VRSI_PASSPHRASE or prompt)"))
    sp.add_argument("--key-file", help=_("file holding a raw 32-byte key instead of a passphrase"))

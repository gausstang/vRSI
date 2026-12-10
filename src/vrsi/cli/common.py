"""What the command groups share: exit codes, opening a store, reading its key."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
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

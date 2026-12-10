"""Optional payload store for personal or sensitive content. Disabled by default.

The event log never holds raw text. If a user explicitly enables the payload
store, raw content (prompts, outputs, item text, latent vectors) goes here and
the log keeps only an opaque reference (``payload:<uuid7>``).

* Each data subject (or, without a subject, each payload) has its own random
  256-bit key in ``keys/payload/``. With ``vrsi[crypto]`` installed payloads are
  sealed with AES-256-GCM, and erasure destroys the key (crypto-shredding);
  without it payloads are stored in clear and erasure deletes the files.
* Subjects are stored under their HMAC pseudonym, never in clear.
"""

from __future__ import annotations

import os
import secrets
import shutil
from typing import Any, List, Optional

from ..security import crypto
from .ids import uuid7

__all__ = ["PayloadStore", "PayloadDisabled"]


class PayloadDisabled(RuntimeError):
    pass


def _subject_dir(name: str) -> str:
    return name.replace(":", "_")


class PayloadStore:
    def __init__(self, store: Any) -> None:
        self.store = store
        cfg = store.manifest.get("payload") or {}
        if not cfg.get("enabled"):
            raise PayloadDisabled("payload store is disabled; enable it with "
                                  "`vrsi payload enable` after reviewing docs/gdpr.md")
        self.encrypted = bool(cfg.get("encrypted"))
        if self.encrypted:
            crypto.require()
        self.root = os.path.join(store.root, "payload")
        self.key_root = os.path.join(store.keys_dir, "payload")
        self._pseudo = store.pseudonymizer()

    @staticmethod
    def enable(store: Any) -> None:
        store.manifest["payload"] = {"enabled": True, "encrypted": crypto.available()}
        store.save_manifest()
        os.makedirs(os.path.join(store.root, "payload"), exist_ok=True)
        os.makedirs(os.path.join(store.keys_dir, "payload"), exist_ok=True)

    def _key(self, subject_dir: str, create: bool) -> Optional[bytes]:
        path = os.path.join(self.key_root, subject_dir + ".key")
        if os.path.exists(path):
            with open(path, "rb") as fh:
                return fh.read()
        if not create:
            return None
        key = secrets.token_bytes(32)
        os.makedirs(self.key_root, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        try:
            os.write(fd, key)
            os.fsync(fd)
        finally:
            os.close(fd)
        return key

    def put(self, data: bytes, subject: Optional[str] = None) -> str:
        """Store *data*; return its reference. One key per subject (or per payload)."""
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("payload must be bytes")
        pid = uuid7()
        ref = "payload:" + pid
        sdir = _subject_dir(self._pseudo(subject)) if subject is not None else "item_" + pid
        key = self._key(sdir, create=True)
        assert key is not None
        aad = ("vrsi-payload|%s|%s" % (self.store.store_id, ref)).encode("ascii")
        blob = crypto.KeyManager.seal(key, bytes(data), aad) if self.encrypted else bytes(data)
        d = os.path.join(self.root, sdir)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, pid + ".bin"), "wb") as fh:
            fh.write(blob)
        return ref

    def _locate(self, ref: str) -> Optional[str]:
        pid = ref.split(":", 1)[1]
        for sdir in os.listdir(self.root) if os.path.isdir(self.root) else []:
            if os.path.exists(os.path.join(self.root, sdir, pid + ".bin")):
                return sdir
        return None

    def get(self, ref: str) -> bytes:
        sdir = self._locate(ref)
        if sdir is None:
            raise KeyError("payload %s not found (erased?)" % ref)
        pid = ref.split(":", 1)[1]
        with open(os.path.join(self.root, sdir, pid + ".bin"), "rb") as fh:
            blob = fh.read()
        if not self.encrypted:
            return blob
        key = self._key(sdir, create=False)
        if key is None:
            raise KeyError("payload %s was crypto-shredded" % ref)
        aad = ("vrsi-payload|%s|%s" % (self.store.store_id, ref)).encode("ascii")
        return crypto.KeyManager.open_sealed(key, blob, aad)

    def erase_subject(self, subject: str) -> List[str]:
        """Erase every payload of *subject*; return the affected references."""
        return self._erase_dir(_subject_dir(self._pseudo(subject)))

    def erase_ref(self, ref: str) -> List[str]:
        sdir = self._locate(ref)
        if sdir is None:
            return []
        if sdir.startswith("item_"):
            return self._erase_dir(sdir)
        pid = ref.split(":", 1)[1]
        os.remove(os.path.join(self.root, sdir, pid + ".bin"))
        return [ref]

    def _erase_dir(self, sdir: str) -> List[str]:
        d = os.path.join(self.root, sdir)
        refs = []
        if os.path.isdir(d):
            refs = ["payload:" + f[:-4] for f in sorted(os.listdir(d)) if f.endswith(".bin")]
        kpath = os.path.join(self.key_root, sdir + ".key")
        if os.path.exists(kpath):
            size = os.path.getsize(kpath)
            with open(kpath, "r+b") as fh:
                fh.write(secrets.token_bytes(size))
                fh.flush()
                os.fsync(fh.fileno())
            os.remove(kpath)
        if os.path.isdir(d):
            shutil.rmtree(d)
        return refs

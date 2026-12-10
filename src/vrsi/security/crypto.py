"""Optional at-rest encryption (``pip install "vrsi[crypto]"``). Off by default.

Design (see docs/encryption.md):

* AEAD per line: AES-256-GCM (default) or ChaCha20-Poly1305; no RSA anywhere.
* Key hierarchy: passphrase --Argon2id (fallback scrypt)--> KEK; one random
  256-bit data key (DEK) per segment, wrapped by the KEK with AES-256-GCM and
  stored in ``keys/<segment>.dek``, outside the hash chain, so deleting that
  file crypto-shreds the segment while the chain stays verifiable.
* Nonce = 4-byte segment number || 8-byte sequence number (big-endian). Each
  segment has a fresh DEK and a sequence number is never reused, so a nonce is
  never repeated under one key.
* Associated data = canonical JSON of the outer line without ``ct``; this binds
  the version, sequence number, previous hash and key id, so reordering,
  splicing or replaying lines fails authentication.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import struct
from typing import Any, Dict, Optional

__all__ = ["available", "require", "KeyManager", "CryptoUnavailable", "DecryptionError"]


class CryptoUnavailable(RuntimeError):
    pass


class DecryptionError(ValueError):
    pass


_AVAILABLE = None


def available() -> bool:
    """True if ``cryptography`` is installed AND its primitives actually load.

    A functional probe rather than a bare import: on some new or unusual
    interpreters a wheel installs but its compiled bindings are incomplete.
    """
    global _AVAILABLE
    if _AVAILABLE is None:
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
            from cryptography.hazmat.primitives.kdf.scrypt import Scrypt  # noqa: F401
            AESGCM(b"\0" * 32).encrypt(b"\0" * 12, b"probe", None)
            ChaCha20Poly1305(b"\0" * 32).encrypt(b"\0" * 12, b"probe", None)
            _AVAILABLE = True
        except Exception:  # a broken optional binding can fail in any way (import, OpenSSL build); all mean "not available"
            _AVAILABLE = False
    return _AVAILABLE


def require() -> None:
    if not available():
        raise CryptoUnavailable(
            'encryption needs the optional dependency: pip install "vrsi[crypto]" '
            "(installed but not loadable on this interpreter? run `vrsi doctor`)")


def _aead(alg: str, key: bytes) -> Any:
    require()
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
    if alg == "AES-256-GCM":
        return AESGCM(key)
    if alg == "ChaCha20-Poly1305":
        return ChaCha20Poly1305(key)
    raise ValueError("unsupported algorithm %r" % alg)


def argon2_available() -> bool:
    if not available():
        return False
    try:
        from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
        Argon2id(salt=b"0" * 16, length=32, iterations=1, lanes=1, memory_cost=8).derive(b"x")
        return True
    except Exception:  # ImportError, UnsupportedAlgorithm (OpenSSL build)
        return False


def new_kdf_params(kdf: Optional[str] = None) -> Dict[str, Any]:
    if kdf is None:
        kdf = "argon2id" if argon2_available() else "scrypt"
    salt = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
    if kdf == "argon2id":
        # RFC 9106 section 4, second recommended option: t=3, p=4, m=64 MiB
        return {"name": "argon2id", "salt": salt, "t": 3, "p": 4, "m_kib": 65536}
    if kdf == "scrypt":
        return {"name": "scrypt", "salt": salt, "n": 2 ** 17, "r": 8, "p": 1}
    raise ValueError("unknown kdf %r" % kdf)


def derive_kek(secret: bytes, params: Dict[str, Any]) -> bytes:
    require()
    salt = base64.b64decode(params["salt"])
    name = params["name"]
    if name == "argon2id":
        from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
        return Argon2id(salt=salt, length=32, iterations=int(params["t"]),
                        lanes=int(params["p"]), memory_cost=int(params["m_kib"])).derive(secret)
    if name == "scrypt":
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        return Scrypt(salt=salt, length=32, n=int(params["n"]), r=int(params["r"]),
                      p=int(params["p"])).derive(secret)
    if name == "raw":
        if len(secret) != 32:
            raise ValueError("a raw key file must hold exactly 32 bytes")
        return bytes(secret)
    raise ValueError("unknown kdf %r" % name)


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"), validate=True)


class KeyManager:
    """Holds the KEK in memory and manages per-segment DEK files."""

    CHECK_PLAINTEXT = b"vrsi-key-check-v1"

    def __init__(self, keys_dir: str, store_id: str, enc_cfg: Dict[str, Any], kek: bytes) -> None:
        self.keys_dir = keys_dir
        self.store_id = store_id
        self.cfg = enc_cfg
        self.alg = enc_cfg["alg"]
        self.kid = enc_cfg["kid"]
        self._kek = kek
        self._deks: Dict[int, bytes] = {}
        self._verify_kek()

    # -- configuration --------------------------------------------------
    @staticmethod
    def new_config(secret: bytes, alg: str = "AES-256-GCM", kdf: Optional[str] = None,
                   raw_key: bool = False) -> Dict[str, Any]:
        require()
        params = {"name": "raw"} if raw_key else new_kdf_params(kdf)
        kek = derive_kek(secret, params)
        nonce = secrets.token_bytes(12)
        check = _aead("AES-256-GCM", kek).encrypt(nonce, KeyManager.CHECK_PLAINTEXT, b"vrsi-check")
        return {"alg": alg, "kid": "k1", "kdf": params,
                "check": {"nonce": _b64(nonce), "ct": _b64(check)}}

    @classmethod
    def open(cls, keys_dir: str, store_id: str, enc_cfg: Dict[str, Any], secret: bytes) -> "KeyManager":
        return cls(keys_dir, store_id, enc_cfg, derive_kek(secret, enc_cfg["kdf"]))

    def _verify_kek(self) -> None:
        from cryptography.exceptions import InvalidTag
        chk = self.cfg["check"]
        try:
            pt = _aead("AES-256-GCM", self._kek).decrypt(_unb64(chk["nonce"]), _unb64(chk["ct"]),
                                                         b"vrsi-check")
        except InvalidTag:
            raise DecryptionError("wrong passphrase or key file") from None
        if pt != self.CHECK_PLAINTEXT:
            raise DecryptionError("key check mismatch")

    # -- data keys --------------------------------------------------------
    def dek_path(self, seg: int) -> str:
        return os.path.join(self.keys_dir, "%06d.dek" % seg)

    def _wrap_aad(self, seg: int) -> bytes:
        return ("vrsi-dek|%s|%d|%s" % (self.store_id, seg, self.alg)).encode("ascii")

    def create_dek(self, seg: int) -> str:
        """Create and persist the DEK for segment *seg*; return its file hash."""
        dek = secrets.token_bytes(32)
        nonce = secrets.token_bytes(12)
        wrapped = _aead("AES-256-GCM", self._kek).encrypt(nonce, dek, self._wrap_aad(seg))
        doc = {"seg": seg, "alg": self.alg, "kid": self.kid, "nonce": _b64(nonce),
               "wrapped": _b64(wrapped)}
        data = (json.dumps(doc, sort_keys=True) + "\n").encode("ascii")
        os.makedirs(self.keys_dir, exist_ok=True)
        path = self.dek_path(seg)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        fd = os.open(path, flags, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        self._deks[seg] = dek
        return "sha256:" + hashlib.sha256(data).hexdigest()

    def dek(self, seg: int) -> bytes:
        if seg in self._deks:
            return self._deks[seg]
        from cryptography.exceptions import InvalidTag
        path = self.dek_path(seg)
        if not os.path.exists(path):
            raise DecryptionError("data key for segment %d was destroyed (crypto-shredded)" % seg)
        with open(path, "rb") as fh:
            doc = json.loads(fh.read().decode("ascii"))
        try:
            dek = _aead("AES-256-GCM", self._kek).decrypt(_unb64(doc["nonce"]), _unb64(doc["wrapped"]),
                                                          self._wrap_aad(seg))
        except InvalidTag:
            raise DecryptionError("cannot unwrap data key of segment %d" % seg) from None
        self._deks[seg] = dek
        return bytes(dek)

    def destroy_dek(self, seg: int) -> bool:
        """Crypto-shred segment *seg*: overwrite and delete its wrapped DEK."""
        self._deks.pop(seg, None)
        path = self.dek_path(seg)
        if not os.path.exists(path):
            return False
        size = os.path.getsize(path)
        with open(path, "r+b") as fh:
            fh.write(secrets.token_bytes(size))
            fh.flush()
            os.fsync(fh.fileno())
        os.remove(path)
        return True

    # -- lines ------------------------------------------------------------
    @staticmethod
    def nonce(seg: int, seq: int) -> bytes:
        return struct.pack(">IQ", seg, seq)

    def encrypt(self, seg: int, seq: int, aad: bytes, plaintext: bytes) -> bytes:
        return bytes(_aead(self.alg, self.dek(seg)).encrypt(self.nonce(seg, seq), plaintext, aad))

    def decrypt(self, seg: int, seq: int, aad: bytes, ct: bytes) -> bytes:
        from cryptography.exceptions import InvalidTag
        try:
            return bytes(_aead(self.alg, self.dek(seg)).decrypt(self.nonce(seg, seq), ct, aad))
        except InvalidTag:
            raise DecryptionError("authentication failed for seq %d (tampered or wrong key)" % seq) from None

    # -- generic blobs (payload store) -----------------------------------
    @staticmethod
    def seal(key: bytes, data: bytes, aad: bytes) -> bytes:
        nonce = secrets.token_bytes(12)
        return nonce + bytes(_aead("AES-256-GCM", key).encrypt(nonce, data, aad))

    @staticmethod
    def open_sealed(key: bytes, blob: bytes, aad: bytes) -> bytes:
        from cryptography.exceptions import InvalidTag
        try:
            return bytes(_aead("AES-256-GCM", key).decrypt(blob[:12], blob[12:], aad))
        except InvalidTag:
            raise DecryptionError("payload authentication failed") from None

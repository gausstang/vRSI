"""Identifiers, content hashes, pseudonyms and time stamps."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional, Tuple, Union

from ..security.zerotrust import write_secret

__all__ = [
    "uuid7",
    "UUID7Generator",
    "content_hash",
    "Pseudonymizer",
    "now_ns",
    "format_ts",
    "parse_ts",
    "is_content_hash",
    "is_pseudonym",
]

_HEX = set("0123456789abcdef")


class UUID7Generator:
    """RFC 9562 UUIDv7 with a monotonic 12-bit counter in ``rand_a`` (method 1).

    IDs from one generator are strictly increasing even when several are made in
    the same millisecond or the wall clock steps backwards.
    """

    def __init__(self, clock_ns: Optional[Callable[[], int]] = None,
                 randbits: Optional[Callable[[int], int]] = None) -> None:
        self._clock_ns = clock_ns or time.time_ns
        self._randbits = randbits or secrets.randbits
        self._lock = threading.Lock()
        self._last_ms = -1
        self._counter = 0

    def __call__(self) -> str:
        with self._lock:
            ms = self._clock_ns() // 1_000_000
            if ms > self._last_ms:
                self._last_ms = ms
                self._counter = self._randbits(11)  # leave head-room for increments
            else:
                self._counter += 1
                if self._counter > 0xFFF:
                    self._last_ms += 1
                    self._counter = 0
            ms = self._last_ms
            value = (ms & 0xFFFFFFFFFFFF) << 80
            value |= 0x7 << 76
            value |= (self._counter & 0xFFF) << 64
            value |= 0b10 << 62
            value |= self._randbits(62)
        h = "%032x" % value
        return "%s-%s-%s-%s-%s" % (h[:8], h[8:12], h[12:16], h[16:20], h[20:])


uuid7 = UUID7Generator()


def content_hash(data: Union[bytes, str]) -> str:
    """Unkeyed SHA-256 content address, ``sha256:<64 hex>``.

    Use only for content that is not personal data (code, prompt templates,
    configs, model weights). For anything that may identify a person use
    :class:`Pseudonymizer`.
    """
    if isinstance(data, str):
        data = data.encode("utf-8")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def is_content_hash(s: object) -> bool:
    return (isinstance(s, str) and len(s) == 71 and s.startswith("sha256:")
            and set(s[7:]) <= _HEX)


def is_pseudonym(s: object) -> bool:
    return (isinstance(s, str) and len(s) == 69 and s.startswith("hmac:")
            and set(s[5:]) <= _HEX)


class Pseudonymizer:
    """Keyed pseudonyms ``hmac:<64 hex>`` (HMAC-SHA256).

    EDPB Guidelines 01/2025 on pseudonymisation: pseudonymised data stays
    personal data, and the secret must have enough entropy to stop brute-force
    re-identification. The key is 32 random bytes, never written to the log and
    never exported. ``fingerprint`` identifies the key without revealing it.
    """

    KEY_BYTES = 32

    def __init__(self, key: bytes) -> None:
        if not isinstance(key, (bytes, bytearray)) or len(key) < 16:
            raise ValueError("pseudonymisation key must be at least 16 random bytes")
        self._key = bytes(key)

    @classmethod
    def load_or_create(cls, path: str) -> "Pseudonymizer":
        if os.path.exists(path):
            with open(path, "rb") as fh:
                return cls(fh.read())
        key = secrets.token_bytes(cls.KEY_BYTES)
        write_secret(path, key)
        return cls(key)

    @property
    def fingerprint(self) -> str:
        return "sha256:" + hashlib.sha256(b"vrsi-pkey-fp|" + self._key).hexdigest()

    def __call__(self, value: Union[str, bytes]) -> str:
        if isinstance(value, str):
            value = value.encode("utf-8")
        return "hmac:" + hmac.new(self._key, value, hashlib.sha256).hexdigest()


def now_ns() -> int:
    return time.time_ns()


def format_ts(ns: int) -> str:
    """UTC RFC 3339 with nanoseconds, e.g. ``2026-12-07T05:21:53.123456789Z``."""
    sec, frac = divmod(ns, 1_000_000_000)
    dt = datetime.fromtimestamp(sec, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + ".%09dZ" % frac


def parse_ts(s: str) -> int:
    """Parse the exact ``format_ts`` form back to integer nanoseconds."""
    if len(s) != 30 or s[-1] != "Z" or s[19] != ".":
        raise ValueError("timestamp %r is not YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ" % s)
    dt = datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    frac = s[20:29]
    if not frac.isdigit():
        raise ValueError("bad fractional seconds in %r" % s)
    return _epoch_seconds(dt) * 1_000_000_000 + int(frac)


def _epoch_seconds(dt: datetime) -> int:
    delta = dt - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return delta.days * 86400 + delta.seconds


def split_uuid7(u: str) -> Tuple[int, int]:
    """Return (unix_ms, counter) of a UUIDv7 string."""
    h = u.replace("-", "")
    v = int(h, 16)
    return v >> 80, (v >> 64) & 0xFFF

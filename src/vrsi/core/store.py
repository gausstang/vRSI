"""Append-only, segmented, hash-chained JSONL event store.

Layout of a store directory::

    vrsi.json              store manifest (no secrets)
    log/000001.jsonl       segment files, RFC 8785 canonical JSON, one record per line
    log/000001.ckpt        sidecar written when a segment is closed
    keys/                  secrets: pseudonymisation key, wrapped data keys (never exported)
    payload/               optional payload store, not created unless enabled
    index.sqlite           derived index, rebuildable from the log
    .lock                  single-writer lock

Every line's ``prev`` is the SHA-256 of the previous line's raw bytes (the
first line of the store uses 64 zeros), across segment boundaries. Sequence
numbers are global and gap-free, so ``seq`` doubles as an immutable snapshot
offset.
"""

from __future__ import annotations

import base64
import collections
import copy
import hashlib
import hmac
import json
import os
import queue
import sys
import threading
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Set, Tuple

from .._version import __version__
from .canonical import CanonicalizationError, canonical_bytes, parse_strict
from .ids import UUID7Generator, format_ts, now_ns, uuid7
from .schema import FORMAT_VERSION, STORE_LEVEL_TYPES, ValidationError, validate_enc_line, validate_record

__all__ = ["Store", "LogWriter", "BackgroundWriter", "VerifyReport", "StoreError",
           "GENESIS"]

GENESIS = "0" * 64
MANIFEST = "vrsi.json"
DEFAULT_SEGMENT_BYTES = 64 * 1024 * 1024


class StoreError(RuntimeError):
    pass


class StoreLocked(StoreError):
    pass


# ----------------------------------------------------------------- locking

class _FileLock:
    """Advisory exclusive lock released by the OS if the process dies."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._fh: Any = None

    def acquire(self) -> None:
        fh = open(self.path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            raise StoreLocked("store is locked by another writer: %s" % self.path) from None
        self._fh = fh

    def forget(self) -> None:
        """Close this process's handle without unlocking.

        For a copy inherited by a forked child: the lock belongs to the parent and
        must stay held for it, so the child only drops its own file descriptor.
        """
        if self._fh is not None:
            self._fh.close()
            self._fh = None

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
            else:
                import fcntl
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        finally:
            self._fh.close()
            self._fh = None


# ------------------------------------------------------------------- store

class Store:
    """A vRSI store directory. Opening a store never writes to it."""

    def __init__(self, root: str, secret: Optional[bytes] = None, policy: Any = None) -> None:
        from ..security.zerotrust import Policy, check_permissions
        self.policy = Policy.resolve(policy)
        self.root = os.path.abspath(root)
        path = os.path.join(self.root, MANIFEST)
        if not os.path.exists(path):
            raise StoreError("not a vRSI store (missing %s): %s" % (MANIFEST, self.root))
        with open(path, "rb") as fh:
            raw = fh.read()
        try:
            self.manifest = json.loads(raw.decode("utf-8"))
        except ValueError as exc:  # includes UnicodeDecodeError and JSONDecodeError
            raise StoreError("store manifest %s is damaged (%s)" % (path, exc)) from None
        if not isinstance(self.manifest, dict):
            raise StoreError("store manifest %s is damaged (not a JSON object)" % path)
        fmt = self.manifest.get("format")
        if fmt != FORMAT_VERSION:
            raise StoreError("unsupported store format %r (this vrsi reads %s)" % (fmt, FORMAT_VERSION))
        store_id = self.manifest.get("store")
        if not isinstance(store_id, str) or not store_id:
            raise StoreError("store manifest %s is damaged (no store id)" % path)
        enc = self.manifest.get("enc")
        if enc is not None and not isinstance(enc, dict):
            raise StoreError("store manifest %s is damaged (enc is not an object)" % path)
        self.store_id: str = store_id
        self.enc_cfg: Optional[Dict[str, Any]] = self.manifest.get("enc")
        self._keys: Any = None
        self._verified_sig: Any = None
        self._anchor_key: Optional[bytes] = None
        if self.policy.strict_permissions:
            problems = check_permissions(self.root)
            if problems:
                raise StoreError("zero-trust: unsafe store permissions: %s (fix with `vrsi zerotrust "
                                 "harden`)" % "; ".join(problems[:3]))
        if self.policy.require_encryption and self.enc_cfg is None:
            raise StoreError("zero-trust: policy requires an encrypted store")
        if self.enc_cfg is not None and secret is not None:
            self.unlock(secret)

    # -- creation -----------------------------------------------------------
    @classmethod
    def create(cls, root: str, *, encrypt: bool = False, secret: Optional[bytes] = None,
               alg: str = "AES-256-GCM", kdf: Optional[str] = None, raw_key: bool = False,
               segment_max_bytes: int = DEFAULT_SEGMENT_BYTES, exist_ok: bool = True,
               store_id: Optional[str] = None, created_ns: Optional[int] = None,
               policy: Any = None) -> "Store":
        from ..security.zerotrust import Policy, harden
        pol = Policy.resolve(policy)
        root = os.path.abspath(root)
        mpath = os.path.join(root, MANIFEST)
        if os.path.exists(mpath):
            if not exist_ok:
                raise StoreError("store already exists: %s" % root)
            st = cls(root, secret if encrypt else None, policy=pol)
            if encrypt and st.enc_cfg is None:
                raise StoreError("existing store is not encrypted; encryption cannot be added later")
            return st
        if os.path.exists(root) and os.listdir(root):
            raise StoreError("directory is not empty and not a vRSI store: %s" % root)
        enc = None
        if encrypt:
            if not secret:
                raise StoreError("encryption needs a passphrase or key file")
            from ..security.crypto import KeyManager
            enc = KeyManager.new_config(secret, alg=alg, kdf=kdf, raw_key=raw_key)
        os.makedirs(os.path.join(root, "log"), exist_ok=True)
        os.makedirs(os.path.join(root, "keys"), exist_ok=True)
        _restrict_dir(os.path.join(root, "keys"))
        manifest = {
            "format": FORMAT_VERSION,
            "store": store_id or uuid7(),
            "created": format_ts(created_ns if created_ns is not None else now_ns()),
            "writer": "vrsi/%s" % __version__,
            "segment_max_bytes": int(segment_max_bytes),
            "enc": enc,
            "payload": {"enabled": False},
        }
        tmp = mpath + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, mpath)
        with open(os.path.join(root, ".gitignore"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("# vRSI store: never commit secrets or personal data\nkeys/\npayload/\n"
                     "index.sqlite*\n.lock\n")
        if pol.strict_permissions:
            harden(root)
        if pol.require_encryption and not encrypt:
            raise StoreError("zero-trust: policy requires an encrypted store (use encrypt=True)")
        return cls(root, secret if encrypt else None, policy=pol)

    def save_manifest(self) -> None:
        mpath = os.path.join(self.root, MANIFEST)
        tmp = mpath + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write((json.dumps(self.manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, mpath)

    # -- paths ----------------------------------------------------------------
    @property
    def log_dir(self) -> str:
        return os.path.join(self.root, "log")

    @property
    def keys_dir(self) -> str:
        return os.path.join(self.root, "keys")

    @property
    def encrypted(self) -> bool:
        return self.enc_cfg is not None

    def segment_path(self, seg: int) -> str:
        return os.path.join(self.log_dir, "%06d.jsonl" % seg)

    def segments(self) -> List[int]:
        out: List[int] = []
        if not os.path.isdir(self.log_dir):
            return out
        for name in os.listdir(self.log_dir):
            if name.endswith(".jsonl") and len(name) == 12 and name[:6].isdigit():
                out.append(int(name[:6]))
        return sorted(out)

    # -- keys -------------------------------------------------------------------
    def unlock(self, secret: bytes) -> None:
        if self.enc_cfg is None:
            return
        from ..security.crypto import KeyManager
        self._keys = KeyManager.open(self.keys_dir, self.store_id, self.enc_cfg, secret)

    @property
    def keys(self) -> Any:
        if self.enc_cfg is not None and self._keys is None:
            raise StoreError("store is encrypted; unlock it with a passphrase "
                             "(VRSI_PASSPHRASE / --passphrase-file) first")
        return self._keys

    @property
    def unlocked(self) -> bool:
        return self.enc_cfg is None or self._keys is not None

    def anchor_key(self, create: bool = True) -> Optional[bytes]:
        """External zero-trust anchor key (never stored inside the store)."""
        if self._anchor_key is None:
            from ..security.zerotrust import anchor_key, default_anchor_path, key_inside_store
            path = self.policy.anchor_key_path or default_anchor_path()
            if key_inside_store(path, self.root):
                raise StoreError("zero-trust: the anchor key must live outside the store")
            self._anchor_key = anchor_key(path, create=create)
        return self._anchor_key

    def _log_signature(self) -> Tuple[Tuple[int, int, int], ...]:
        out = []
        for seg in self.segments():
            stt = os.stat(self.segment_path(seg))
            out.append((seg, stt.st_size, stt.st_mtime_ns))
        return tuple(out)

    def ensure_verified(self) -> None:
        """Zero-trust: verify the whole store again if the log changed since the
        last successful verification; raise StoreError if it does not verify."""
        sig = self._log_signature()
        if sig == self._verified_sig:
            return
        rep = self.verify()
        if not rep.ok:
            raise StoreError("zero-trust: store failed verification: %s" % rep.errors[0])
        self._verified_sig = sig

    def pseudonymizer(self) -> Any:
        from .ids import Pseudonymizer
        return Pseudonymizer.load_or_create(os.path.join(self.keys_dir, "pseudonym.key"))

    # -- reading ------------------------------------------------------------------
    def iter_lines(self, segments: Optional[Sequence[int]] = None) -> Iterator[Tuple[int, int, bytes]]:
        """Yield ``(segment, line_no, raw_bytes_without_newline)`` for all or the given segments."""
        for seg in (self.segments() if segments is None else segments):
            with open(self.segment_path(seg), "rb") as fh:
                for i, raw in enumerate(fh, start=1):
                    if raw.endswith(b"\n"):
                        raw = raw[:-1]
                    yield seg, i, raw

    def read_from(self, cursor: Tuple[int, int] = (0, 0),
                  decrypt: bool = True) -> Iterator[Tuple[Tuple[int, int], Optional[Dict[str, Any]]]]:
        """Yield ``(next_cursor, record)`` for every complete line after *cursor*.

        A cursor is ``(segment, byte offset)``; ``(0, 0)`` is the start of the log.
        Because the log is append-only, a reader that keeps the last cursor reads
        only what was appended since, instead of scanning the log again. A line
        whose key was destroyed (crypto-shredding) yields ``None`` as its record.
        A torn last line (no newline yet) is not yielded.
        """
        from ..security.crypto import DecryptionError
        for seg in self.segments():
            if seg < cursor[0]:
                continue
            offset = cursor[1] if seg == cursor[0] else 0
            with open(self.segment_path(seg), "rb") as fh:
                fh.seek(offset)
                for raw in fh:
                    if not raw.endswith(b"\n"):
                        return
                    offset += len(raw)
                    rec: Optional[Dict[str, Any]]
                    try:
                        rec = self.decode_line(seg, raw[:-1], decrypt)
                    except DecryptionError:
                        rec = None
                    except (ValueError, KeyError, TypeError) as exc:
                        raise StoreError("log/%06d.jsonl is damaged at byte %d (%s); run `vrsi verify`"
                                         % (seg, offset - len(raw), _brief(exc))) from None
                    if rec is not None and not isinstance(rec, dict):
                        raise StoreError("log/%06d.jsonl is damaged at byte %d (line is not an object); "
                                         "run `vrsi verify`" % (seg, offset - len(raw)))
                    if rec is not None and self.policy.validate_on_read:
                        errs = validate_record(rec)
                        if errs:
                            raise StoreError("zero-trust: invalid record at seq %s: %s"
                                             % (rec.get("seq"), errs[0]))
                    yield (seg, offset), rec

    def decode_line(self, seg: int, raw: bytes, decrypt: bool = True) -> Dict[str, Any]:
        outer: Dict[str, Any] = parse_strict(raw.decode("utf-8"))
        if not isinstance(outer, dict) or outer.get("t") != "enc" or not decrypt:
            return outer
        keys = self.keys
        errs = validate_enc_line(outer)
        if errs:  # a damaged line is reported, never opened
            raise StoreError("malformed encrypted line at seq %s: %s" % (outer.get("seq"), errs[0]))
        try:
            ct = base64.b64decode(outer["ct"], validate=True)
        except ValueError:
            raise StoreError("encrypted line at seq %s: ct is not base64" % outer["seq"]) from None
        aad_obj = {k: v for k, v in outer.items() if k != "ct"}
        inner = parse_strict(keys.decrypt(seg, outer["seq"], canonical_bytes(aad_obj), ct).decode("utf-8"))
        if not isinstance(inner, dict):
            raise StoreError("encrypted record at seq %s is not an object" % outer["seq"])
        if inner.get("seq") != outer["seq"] or inner.get("prev") != outer["prev"]:
            raise StoreError("encrypted record seq/prev mismatch at seq %s" % outer.get("seq"))
        return inner

    def records(self, since: int = 0, until: Optional[int] = None,
                types: Optional[Tuple[str, ...]] = None, run: Optional[str] = None,
                decrypt: bool = True, skip_shredded: bool = True) -> Iterator[Dict[str, Any]]:
        """Iterate records with ``since <= seq < until`` (``until`` is a snapshot)."""
        from ..security.crypto import DecryptionError
        for seg, lineno, raw in self.iter_lines(self._segments_from(since)):
            if not raw:
                continue
            try:
                rec = self.decode_line(seg, raw, decrypt)
            except DecryptionError:
                if skip_shredded:
                    continue
                raise
            except (ValueError, KeyError, TypeError) as exc:  # not UTF-8, not JSON, missing fields
                raise StoreError("log/%06d.jsonl line %d is damaged (%s); run `vrsi verify`"
                                 % (seg, lineno, _brief(exc))) from None
            if not isinstance(rec, dict):
                raise StoreError("log/%06d.jsonl line %d is damaged (not an object); run `vrsi verify`"
                                 % (seg, lineno))
            seq = rec.get("seq", -1)
            if seq < since:
                continue
            if until is not None and seq >= until:
                return
            if types and rec.get("t") not in types:
                continue
            if run is not None and rec.get("run") != run:
                continue
            if self.policy.validate_on_read:
                errs = validate_record(rec)
                if errs:
                    raise StoreError("zero-trust: invalid record at seq %s: %s" % (seq, errs[0]))
            yield rec

    def _segments_from(self, since: int) -> List[int]:
        """Segments that can hold a record with ``seq >= since``.

        A segment ends where the next one starts, and a segment's first line
        carries its first sequence number. Reading that one line per segment is
        enough to skip the segments that lie entirely before *since*. If a first
        line cannot be read, nothing before it is skipped.
        """
        segs = self.segments()
        if since <= 0:
            return segs
        keep_from = 0
        for i in range(1, len(segs)):
            with open(self.segment_path(segs[i]), "rb") as fh:
                first = fh.readline()
            try:
                start = parse_strict(first.decode("utf-8"))["seq"]
            except (ValueError, KeyError, TypeError):
                break
            if not isinstance(start, int) or start > since:
                break
            keep_from = i
        return segs[keep_from:]

    def head(self) -> Tuple[int, str]:
        """Return ``(next_seq, last_hash)`` from the tail of the log."""
        for seg in reversed(self.segments()):
            last = _last_complete_line(self.segment_path(seg))
            if last is not None:
                try:
                    obj = parse_strict(last.decode("utf-8"))
                    seq = obj["seq"]
                except (ValueError, KeyError, TypeError) as exc:
                    raise StoreError("log/%06d.jsonl: last line is damaged (%s); run `vrsi verify`"
                                     % (seg, _brief(exc))) from None
                return seq + 1, hashlib.sha256(last).hexdigest()
        return 0, GENESIS

    def snapshot(self) -> int:
        """Current immutable snapshot offset: records with ``seq < snapshot``."""
        return self.head()[0]

    def runs(self) -> List[Dict[str, Any]]:
        return list(self.records(types=("run",)))

    # -- verification ---------------------------------------------------------------
    def verify(self, deep: bool = True) -> "VerifyReport":
        key = None
        if self.policy.anchor:
            key = self.anchor_key(create=False)
        return verify_store(self, deep=deep, anchor_key=key, require_anchor=self.policy.anchor)


def _brief(exc: BaseException) -> str:
    """First 120 characters of an error, for one-line messages."""
    return str(exc)[:120]


def _last_complete_line(path: str, block: int = 65536) -> Optional[bytes]:
    """The last newline-terminated line of a file, read from its end.

    A torn tail (bytes after the last newline) is ignored. Reading backwards in
    blocks keeps this independent of the file size.
    """
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        pos = fh.tell()
        buf = b""
        end: Optional[int] = None  # index in buf of the newline that ends the wanted line
        while pos > 0:
            step = min(block, pos)
            pos -= step
            fh.seek(pos)
            buf = fh.read(step) + buf
            if end is None:
                nl = buf.rfind(b"\n")
                if nl < 0:
                    continue  # only a torn tail so far
                end = nl
            else:
                end += step
            start = buf.rfind(b"\n", 0, end)
            if start >= 0:
                return buf[start + 1:end]
        return buf[:end] if end is not None else None


def _restrict_dir(path: str) -> None:
    if os.name != "nt":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass


# ------------------------------------------------------------------ writer

class LogWriter:
    """Single writer for a store. Thread-safe; one per store across processes.

    ``fsync`` policy: ``"always"`` (each record; safest, slowest), ``"segment"``
    (default: flush each record to the OS, fsync on rotation and close) or
    ``"never"``.
    """

    def __init__(self, store: Store, *, fsync: str = "segment", validate: bool = True,
                 segment_max_bytes: Optional[int] = None,
                 clock_ns: Optional[Callable[[], int]] = None,
                 id_gen: Optional[Callable[[], str]] = None,
                 writer_tag: Optional[str] = None) -> None:
        if fsync not in ("always", "segment", "never"):
            raise ValueError("fsync must be always, segment or never")
        if store.encrypted and not store.unlocked:
            raise StoreError("unlock the encrypted store before writing")
        self.store = store
        self.fsync = fsync
        self.validate = validate
        self.segment_max_bytes = int(segment_max_bytes or store.manifest.get(
            "segment_max_bytes", DEFAULT_SEGMENT_BYTES))
        self._clock = clock_ns or now_ns
        self._id = id_gen or UUID7Generator(clock_ns=clock_ns)
        self._writer_tag = writer_tag or "vrsi/%s python/%d.%d" % ((__version__,) + sys.version_info[:2])
        self._lock = threading.RLock()
        # The process that holds the lock; a child forked later shares the lock but must not write.
        self._pid = os.getpid()
        self._flock = _FileLock(os.path.join(store.root, ".lock"))
        self._flock.acquire()
        self._fh: Any = None
        self._anchor: Optional[bytes] = None
        self._closed = False
        self._broken: Optional[str] = None
        try:
            self._open()
        except BaseException:
            self._flock.release()
            raise

    # -- lifecycle -----------------------------------------------------------
    def _open(self) -> None:
        torn = self._repair_torn_tail()
        pol = self.store.policy
        if pol.anchor:
            self._anchor = self.store.anchor_key(create=True)
        if pol.verify_on_open:
            rep = self.store.verify()
            if not rep.ok:
                raise StoreError("zero-trust: refusing to extend a store that fails verification: %s"
                                 % rep.errors[0])
        self._seq, self._prev = self.store.head()
        segs = self.store.segments()
        self._seg = (segs[-1] + 1) if segs else 1
        self._start_segment(torn)

    def _repair_torn_tail(self) -> Optional[Dict[str, Any]]:
        segs = self.store.segments()
        if not segs:
            return None
        path = self.store.segment_path(segs[-1])
        with open(path, "rb") as fh:
            data = fh.read()
        if not data or data.endswith(b"\n"):
            return None
        cut = data.rfind(b"\n") + 1
        tail = data[cut:]
        with open(path, "r+b") as fh:
            fh.truncate(cut)
            fh.flush()
            os.fsync(fh.fileno())
        return {"seg": segs[-1], "bytes": len(tail),
                "sha256": "sha256:" + hashlib.sha256(tail).hexdigest()}

    def _start_segment(self, torn: Optional[Dict[str, Any]] = None) -> None:
        path = self.store.segment_path(self._seg)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND | getattr(os, "O_BINARY", 0)
        fd = os.open(path, flags, 0o600 if self.store.policy.strict_permissions else 0o644)
        # Unbuffered: every record goes to the operating system in :meth:`_write_line`, so
        # there is no hidden buffer that could replay half a line after a failed write.
        self._fh = os.fdopen(fd, "ab", buffering=0)
        self._seg_count = 0
        self._seg_bytes = 0
        body: Dict[str, Any] = {"seg": self._seg, "store": self.store.store_id,
                                "writer": self._writer_tag}
        if self.store.encrypted:
            dek_hash = self.store.keys.create_dek(self._seg)
            body["enc"] = {"alg": self.store.keys.alg, "kid": self.store.keys.kid, "dek": dek_hash}
        if torn:
            body["torn"] = torn
        if self.store.policy.anchor:
            body["anchored"] = True
        self._append("seg", body, None, "none", "obs", None)

    def _close_segment(self) -> None:
        from ..security.zerotrust import anchor_mac
        body: Dict[str, Any] = {"count": self._seg_count, "last": self._prev}
        if self.store.policy.anchor:
            assert self._anchor is not None
            body["mac"] = anchor_mac(self._anchor, self.store.store_id, self._seg, self._prev)
        self._append("checkpoint", body, None, "none", "obs", None)
        os.fsync(self._fh.fileno())
        self._fh.close()
        ck = {"seg": self._seg, "lines": self._seg_count, "bytes": self._seg_bytes,
              "last": self._prev, "next_seq": self._seq}
        if self.store.policy.anchor:
            assert self._anchor is not None
            ck["mac"] = anchor_mac(self._anchor, self.store.store_id, self._seg, self._prev)
        cpath = os.path.join(self.store.log_dir, "%06d.ckpt" % self._seg)
        if self.store.policy.strict_permissions:
            os.close(os.open(cpath, os.O_WRONLY | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600))
        with open(cpath, "wb") as fh:
            fh.write((json.dumps(ck, sort_keys=True) + "\n").encode("ascii"))
            fh.flush()
            os.fsync(fh.fileno())
        self._fh = None

    def rotate(self) -> None:
        self.check_process()
        with self._lock:
            self._check_open()
            try:
                self._close_segment()
                self._seg += 1
                self._start_segment()
            except OSError as exc:  # no open segment is left to write to
                self._broken = _brief(exc)
                raise StoreError("could not start a new segment: %s" % exc) from exc

    def close(self) -> None:
        if not self.in_owner_process():
            # An inherited copy in a forked child: write nothing and keep the parent's lock.
            # The parent's lock and thread state are not touched, so neither can be left half done.
            self._closed = True
            if self._fh is not None:
                self._fh.close()
                self._fh = None
            self._flock.forget()
            return
        with self._lock:
            if self._closed:
                return
            try:
                if self._fh is not None and self._broken is None:
                    self._close_segment()
                elif self._fh is not None:
                    self._fh.close()
            finally:
                self._closed = True
                self._flock.release()

    def __enter__(self) -> "LogWriter":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def in_owner_process(self) -> bool:
        """True in the process that opened the writer, false in a child forked from it."""
        return os.getpid() == self._pid

    def check_process(self) -> None:
        """Refuse a write from any process other than the one that opened the writer.

        A child started with ``fork`` inherits the writer and its lock. Writing through
        that copy would give two processes the same sequence numbers and break the
        hash chain, which the lock cannot prevent because the child shares it.
        """
        pid = os.getpid()
        if pid != self._pid:
            raise StoreLocked("this store writer belongs to process %d; process %d cannot write through "
                              "it. Return the results to the process that records, or give this "
                              "process a store of its own: %s" % (self._pid, pid, self.store.root))

    def _check_open(self) -> None:
        if self._closed:
            raise StoreError("writer is closed")
        if self._broken is not None:
            raise StoreError("writer stopped after a failed write (%s); open the store again to "
                             "continue" % self._broken)

    def _write_line(self, line: bytes) -> None:
        """Write one line completely, or leave the segment exactly as it was.

        If the disk fills up or the write fails half way, the partial line is cut
        off again so that the next record does not land behind a broken one. If
        even that fails, or if the store is encrypted, the writer stops accepting
        records: opening the store again repairs a torn tail and, for an encrypted
        store, continues in a new segment with a new key.
        """
        data = line + b"\n"
        try:
            view = memoryview(data)
            while view:
                n = self._fh.write(view)
                view = view[n:]
            if self.fsync == "always":
                os.fsync(self._fh.fileno())
        except OSError as exc:
            try:
                os.ftruncate(self._fh.fileno(), self._seg_bytes)
            except OSError:
                self._broken = _brief(exc)
            if self.store.encrypted:
                # The cut-off line was encrypted with this segment's key and this sequence number.
                # The next record would get the same number, so the same nonce with other content.
                # The writer stops; opening the store again continues in a new segment with a new key.
                self._broken = _brief(exc)
            raise StoreError("could not write to %s: %s" % (self.store.segment_path(self._seg), exc)) from exc

    # -- appending -------------------------------------------------------------
    def append(self, t: str, body: Dict[str, Any], *, run: Optional[str] = None,
               pd: str = "none", src: str = "obs", x: Optional[Dict[str, Any]] = None,
               inferred: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        """Validate, chain, (optionally) encrypt and append one record."""
        if t in STORE_LEVEL_TYPES:
            raise ValueError("%s records are written by the store itself" % t)
        if run is None:
            raise ValueError("run is required")
        self.check_process()
        with self._lock:
            self._check_open()
            rec = self._append(t, body, run, pd, src, x, inferred)
            if self._seg_bytes >= self.segment_max_bytes:
                self.rotate()
            return rec

    def _append(self, t: str, body: Dict[str, Any], run: Optional[str], pd: str, src: str,
                x: Optional[Dict[str, Any]],
                inferred: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        ns = self._clock()
        rec: Dict[str, Any] = {"v": FORMAT_VERSION, "t": t, "id": self._id(), "seq": self._seq,
                               "ts": format_ts(ns), "tns": str(ns), "prev": self._prev,
                               "pd": pd, "src": src}
        if run is not None:
            rec["run"] = run
        if x:
            rec["x"] = x
        if inferred:
            rec["inferred"] = sorted(set(inferred))
        for k, v in body.items():
            if k in rec:
                raise ValueError("body field %r collides with the envelope" % k)
            if v is not None:
                rec[k] = v
        try:
            plain = canonical_bytes(rec)
        except CanonicalizationError as exc:
            raise ValidationError(["/: %s" % exc]) from None
        if self.validate:
            errs = validate_record(json.loads(plain.decode("utf-8")))
            if errs:
                raise ValidationError(errs)
        if self.store.encrypted and t not in STORE_LEVEL_TYPES:
            keys = self.store.keys
            outer: Dict[str, Any] = {"v": FORMAT_VERSION, "t": "enc", "seq": self._seq,
                                     "prev": self._prev, "kid": keys.kid}
            ct = keys.encrypt(self._seg, self._seq, canonical_bytes(outer), plain)
            outer["ct"] = base64.b64encode(ct).decode("ascii")
            line = canonical_bytes(outer)
        else:
            line = plain
        self._write_line(line)
        self._prev = hashlib.sha256(line).hexdigest()
        self._seq += 1
        self._seg_count += 1
        self._seg_bytes += len(line) + 1
        return rec


class _Waiter:
    """Result slot of one queued record whose caller waits for it."""

    __slots__ = ("done", "rec", "exc")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.rec: Optional[Dict[str, Any]] = None
        self.exc: Optional[BaseException] = None


class BackgroundWriter:
    """Non-blocking front-end: records are queued and written by a daemon thread.

    ``on_full="block"`` (default) never loses data; ``"drop"`` keeps the RSI
    loop running at full speed and counts dropped records in ``dropped``.

    A record that cannot be written (for example because it fails validation)
    is counted in ``failed`` and its error is raised by the next ``flush()`` or
    ``close()``; ``take_errors()`` returns all pending errors instead. The body
    is copied when it is queued, so changing it afterwards does not change what
    is recorded. With ``keep_written`` the written records are kept for
    :meth:`drain` (the caller must then drain them, or they pile up in memory).
    """

    def __init__(self, writer: LogWriter, maxsize: int = 10000, on_full: str = "block",
                 keep_written: bool = False) -> None:
        if on_full not in ("block", "drop"):
            raise ValueError("on_full must be block or drop")
        self.writer = writer
        self.on_full = on_full
        self.dropped = 0
        self.failed = 0
        self.keep_written = keep_written
        self._errors: List[BaseException] = []
        self._written: "collections.deque[Dict[str, Any]]" = collections.deque()
        self._q: "queue.Queue[Any]" = queue.Queue(maxsize)
        self._gate = threading.Lock()  # orders append() against close()
        self._closed = False
        self._t = threading.Thread(target=self._run, name="vrsi-writer", daemon=True)
        self._t.start()

    def _run(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                return
            if isinstance(item, threading.Event):
                item.set()
                continue
            t, body, kw, waiter = item
            try:
                rec = self.writer.append(t, body, **kw)
            except Exception as exc:  # keep the thread alive; the error is reported to the caller
                self.failed += 1
                if waiter is None:
                    self._errors.append(exc)
                else:
                    waiter.exc = exc
            else:
                if self.keep_written:
                    self._written.append(rec)
                if waiter is not None:
                    waiter.rec = rec
            if waiter is not None:
                waiter.done.set()

    def _put(self, t: str, body: Dict[str, Any], kw: Dict[str, Any], waiter: Optional[_Waiter]) -> bool:
        self.writer.check_process()  # in a forked child the writer thread does not exist
        item = (t, copy.deepcopy(body), copy.deepcopy(kw), waiter)
        with self._gate:
            if self._closed:
                raise StoreError("writer is closed")
            if self.on_full == "block" or waiter is not None:
                self._q.put(item)
                return True
            try:
                self._q.put_nowait(item)
                return True
            except queue.Full:
                self.dropped += 1
                return False

    def append(self, t: str, body: Dict[str, Any], **kw: Any) -> None:
        """Queue one record and return at once."""
        self._put(t, body, kw, None)

    def append_wait(self, t: str, body: Dict[str, Any], **kw: Any) -> Dict[str, Any]:
        """Queue one record, wait until it is written and return it (or raise its error).

        For the few records whose id the caller needs straight away. It is never
        dropped: with a full queue it waits, whatever ``on_full`` says.
        """
        waiter = _Waiter()
        self._put(t, body, kw, waiter)
        waiter.done.wait()
        if waiter.exc is not None:
            raise waiter.exc
        assert waiter.rec is not None
        return waiter.rec

    def drain(self) -> List[Dict[str, Any]]:
        """Records written since the last call, in log order (each is returned once)."""
        out = []
        while self._written:
            out.append(self._written.popleft())
        return out

    def take_errors(self) -> List[BaseException]:
        """Pending write errors, oldest first; each error is returned once."""
        errs, self._errors = self._errors, []
        return errs

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Block until everything queued so far is written; false if *timeout* ran out."""
        self.writer.check_process()
        with self._gate:
            if self._closed:
                return True
            ev = threading.Event()
            self._q.put(ev)
        return ev.wait(timeout)

    def flush(self, timeout: Optional[float] = None) -> None:
        """Wait for the queue to empty, then raise the oldest pending write error, if any."""
        self.wait(timeout)
        errs = self.take_errors()
        if errs:
            raise errs[0]

    def close(self) -> None:
        if not self.writer.in_owner_process():
            self._closed = True  # a forked child's copy: the writer thread is the parent's
            self.writer.close()
            return
        with self._gate:
            if self._closed:
                return
            self._closed = True
            self._q.put(None)
        self._t.join()
        self.writer.close()
        errs = self.take_errors()
        if errs:
            raise errs[0]


# --------------------------------------------------------------- verification

class VerifyReport:
    def __init__(self) -> None:
        self.records = 0
        self.segments = 0
        self.encrypted_lines = 0
        self.decrypted_lines = 0
        self.shredded_segments: List[int] = []
        self.anchored_segments: List[int] = []
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.head = GENESIS

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> Dict[str, Any]:
        return {"ok": self.ok, "records": self.records, "segments": self.segments,
                "encrypted_lines": self.encrypted_lines, "decrypted_lines": self.decrypted_lines,
                "shredded_segments": self.shredded_segments,
                "anchored_segments": self.anchored_segments, "head": self.head,
                "errors": self.errors, "warnings": self.warnings}


class _Verifier:
    """One pass of ``verify_store``: the running chain state and the report it fills."""

    def __init__(self, store: Store, deep: bool, anchor_key: Optional[bytes], require_anchor: bool) -> None:
        self.store = store
        self.deep = deep
        self.anchor_key = anchor_key
        self.require_anchor = require_anchor
        self.rep = VerifyReport()
        self.prev = GENESIS
        self.expect_seq = 0
        self.seen_ids: Set[Any] = set()
        # state of the segment being read
        self.seg = 0
        self.seg_count = 0
        self.has_ckpt = False
        self.shredded = False
        self.seg_anchored = False

    def run(self) -> VerifyReport:
        rep = self.rep
        segs = self.store.segments()
        if segs and segs[0] != 1:
            rep.errors.append("first segment is %06d, expected 000001" % segs[0])
        for i, seg in enumerate(segs):
            if i and seg != segs[i - 1] + 1:
                rep.errors.append("segment gap: %06d follows %06d" % (seg, segs[i - 1]))
        for seg in segs:
            if not self._segment(seg, last=seg == segs[-1]):
                return rep  # stopped early: no head is reported
        rep.head = self.prev
        return rep

    def _segment(self, seg: int, last: bool) -> bool:
        """Check one segment file; False when the error limit ended the pass."""
        rep = self.rep
        rep.segments += 1
        with open(self.store.segment_path(seg), "rb") as fh:
            data = fh.read()
        if data and not data.endswith(b"\n"):
            rep.errors.append("%06d: torn tail (%d bytes without newline)"
                              % (seg, len(data) - data.rfind(b"\n") - 1))
        lines = data.split(b"\n")
        if lines and lines[-1] == b"":
            lines.pop()
        self.seg = seg
        self.seg_count = 0
        self.has_ckpt = False
        self.shredded = False
        self.seg_anchored = False
        for lineno, raw in enumerate(lines, start=1):
            if len(rep.errors) > 200:
                rep.errors.append("too many errors; stopping")
                return False
            counted = self._line(lineno, raw)
            self.prev = hashlib.sha256(raw).hexdigest()
            self.expect_seq += 1
            if counted:
                self.seg_count += 1
                rep.records += 1
        if self.shredded:
            rep.shredded_segments.append(seg)
        self._sidecar(len(data), last)
        return True

    def _line(self, lineno: int, raw: bytes) -> bool:
        """Check one line; False when it is not a record at all (not JSON, or not an object)."""
        rep = self.rep
        where = "%06d:%d" % (self.seg, lineno)
        try:
            obj = parse_strict(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            rep.errors.append("%s: not valid JSON (%s)" % (where, exc))
            return False
        try:
            if canonical_bytes(obj) != raw:
                rep.errors.append("%s: line is not in RFC 8785 canonical form" % where)
        except CanonicalizationError as exc:
            rep.errors.append("%s: %s" % (where, exc))
        if not isinstance(obj, dict):
            rep.errors.append("%s: line is not an object" % where)
            return False
        if obj.get("prev") != self.prev:
            rep.errors.append("%s: hash chain broken (prev mismatch)" % where)
        if obj.get("seq") != self.expect_seq:
            rep.errors.append("%s: seq %r, expected %d" % (where, obj.get("seq"), self.expect_seq))
        if self.has_ckpt:
            rep.errors.append("%s: record after checkpoint" % where)
        rec: Optional[Dict[str, Any]] = obj
        if obj.get("t") == "enc":
            rec = self._encrypted(where, obj, raw)
        elif self.store.encrypted and obj.get("t") not in STORE_LEVEL_TYPES:
            rep.errors.append("%s: plaintext %r record in an encrypted store" % (where, obj.get("t")))
        if rec is None:
            return True
        if self.deep:
            rep.errors.extend("%s%s" % (where, e) for e in validate_record(rec))
            rid = rec.get("id")
            if rid in self.seen_ids:
                rep.errors.append("%s: duplicate id %s" % (where, rid))
            self.seen_ids.add(rid)
        # segment structure is checked in shallow mode too
        t = rec.get("t")
        if lineno == 1 and t != "seg":
            rep.errors.append("%s: segment must start with a seg record" % where)
        if t == "seg":
            self._seg_record(where, lineno, rec)
        if t == "checkpoint":
            self._checkpoint_record(where, rec)
        return True

    def _encrypted(self, where: str, obj: Dict[str, Any], raw: bytes) -> Optional[Dict[str, Any]]:
        """Check an encrypted line; the record inside it when it can and should be opened."""
        from ..security.crypto import DecryptionError
        rep, store = self.rep, self.store
        rep.encrypted_lines += 1
        rep.errors.extend("%s%s" % (where, e) for e in validate_enc_line(obj))
        if not store.encrypted:
            rep.errors.append("%s: encrypted line in an unencrypted store" % where)
        if not (store.unlocked and self.deep and store.encrypted):
            return None
        try:
            rec = store.decode_line(self.seg, raw)
        except DecryptionError as exc:
            if "destroyed" in str(exc):
                self.shredded = True
            else:
                rep.errors.append("%s: %s" % (where, exc))
            return None
        except StoreError as exc:
            rep.errors.append("%s: %s" % (where, exc))
            return None
        rep.decrypted_lines += 1
        return rec

    def _seg_record(self, where: str, lineno: int, rec: Dict[str, Any]) -> None:
        rep, store, seg = self.rep, self.store, self.seg
        if lineno != 1:
            rep.errors.append("%s: seg record not at segment start" % where)
        if rec.get("seg") != seg:
            rep.errors.append("%s: seg number %r does not match file" % (where, rec.get("seg")))
        if rec.get("store") != store.store_id:
            rep.errors.append("%s: store id mismatch" % where)
        if store.encrypted and "enc" not in rec:
            rep.errors.append("%s: encrypted store segment without enc header" % where)
        if "enc" in rec and store.encrypted:
            dpath = os.path.join(store.keys_dir, "%06d.dek" % seg)
            if os.path.exists(dpath):
                with open(dpath, "rb") as dh:
                    dh_hash = "sha256:" + hashlib.sha256(dh.read()).hexdigest()
                enc_hdr = rec["enc"]
                if not isinstance(enc_hdr, dict) or dh_hash != enc_hdr.get("dek"):
                    rep.errors.append("%s: wrapped data key file was altered" % where)
            else:
                self.shredded = True
        self.seg_anchored = bool(rec.get("anchored"))

    def _checkpoint_record(self, where: str, rec: Dict[str, Any]) -> None:
        rep = self.rep
        self.has_ckpt = True
        mac = rec.get("mac")
        if mac is None and (self.seg_anchored or self.require_anchor):
            rep.errors.append("%s: zero-trust: closed segment is not anchored" % where)
        elif mac is not None and self.anchor_key is not None:
            from ..security.zerotrust import anchor_mac
            if not hmac.compare_digest(str(mac), anchor_mac(self.anchor_key, self.store.store_id,
                                                            self.seg, self.prev)):
                rep.errors.append("%s: zero-trust: anchor MAC mismatch (history rewritten "
                                  "or wrong anchor key)" % where)
            else:
                rep.anchored_segments.append(self.seg)
        elif mac is not None:
            rep.warnings.append("%s: anchored, but no anchor key available to check it" % where)
        if rec.get("count") != self.seg_count:
            rep.errors.append("%s: checkpoint count %r, segment has %d"
                              % (where, rec.get("count"), self.seg_count))
        if rec.get("last") != self.prev:
            rep.errors.append("%s: checkpoint last-hash mismatch" % where)

    def _sidecar(self, size: int, last: bool) -> None:
        """Check the segment's checkpoint file against what was just read."""
        rep, seg = self.rep, self.seg
        cpath = os.path.join(self.store.log_dir, "%06d.ckpt" % seg)
        if not os.path.exists(cpath):
            if last:
                if not self.has_ckpt:
                    rep.warnings.append("%06d: active or unclean segment (no checkpoint yet)" % seg)
            elif not self.has_ckpt:
                rep.warnings.append("%06d: closed without checkpoint (writer crashed?)" % seg)
            else:
                rep.warnings.append("%06d: checkpoint sidecar missing" % seg)
            return
        with open(cpath, "rb") as fh:
            ck_raw = fh.read()
        try:
            ck = json.loads(ck_raw.decode("ascii"))
        except ValueError:
            ck = None
        if not isinstance(ck, dict):
            rep.errors.append("%06d: checkpoint sidecar is damaged (not a JSON object)" % seg)
            return
        if ck.get("last") != self.prev or ck.get("lines") != self.seg_count:
            rep.errors.append("%06d: checkpoint sidecar mismatch (segment truncated or altered)" % seg)
        if ck.get("seg") != seg or ck.get("bytes") != size or ck.get("next_seq") != self.expect_seq:
            rep.errors.append("%06d: checkpoint sidecar does not describe this segment "
                              "(seg, bytes or next_seq differ)" % seg)
        if not self.has_ckpt:
            rep.errors.append("%06d: sidecar exists but checkpoint record missing" % seg)
        if self.anchor_key is not None and "mac" in ck:
            from ..security.zerotrust import anchor_mac
            if not hmac.compare_digest(str(ck["mac"]), anchor_mac(self.anchor_key, self.store.store_id, seg,
                                                                   str(ck.get("last")))):
                rep.errors.append("%06d: zero-trust: sidecar anchor MAC mismatch" % seg)


def verify_store(store: Store, deep: bool = True, anchor_key: Optional[bytes] = None,
                 require_anchor: bool = False) -> VerifyReport:
    """Check chain, sequence, canonical form, schema, segments and checkpoints.

    Without the key, encrypted lines are checked structurally and by chain only.
    """
    return _Verifier(store, deep, anchor_key, require_anchor).run()

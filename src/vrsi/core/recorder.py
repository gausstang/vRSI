"""High-level SDK: record an RSI loop in a few calls."""

from __future__ import annotations

import functools
import logging
import math
import os
import re
import threading
import time
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from .bitset import Bitset
from .canonical import canonical_bytes
from .facts import decision_comparison, log_e_value
from .ids import Pseudonymizer, content_hash, is_content_hash, is_pseudonym, uuid7
from .schema import ARTIFACT_KINDS, EVAL_OUTCOMES, REUSE_FEATURES
from .stats import PairedStats, bh_adjust, mean_and_n
from .store import BackgroundWriter, LogWriter, Store
from .view import View, paired

if TYPE_CHECKING:  # vRSI's interpretation is loaded only when a caller asks for it
    from ..interpret.evidence import Evidence

__all__ = ["Recorder", "ItemIndex", "tool_call_body", "tool_call_pd", "error_class"]

log = logging.getLogger(__name__)

Results = Union[Sequence[Any], Mapping[str, Any]]
SOURCES = ("obs", "inf", "imp")


def _locked(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Run a :class:`Recorder` method under the recorder's lock."""
    @functools.wraps(fn)
    def inner(self: "Recorder", *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return fn(self, *args, **kwargs)
    return inner


class ItemIndex:
    """A versioned, ordered list of item ids for one split (bit i = item i)."""

    def __init__(self, rec: Dict[str, Any], raw_ids: Optional[Sequence[str]] = None) -> None:
        self.id: str = rec["id"]
        self.split: str = rec["split"]
        self.ver: int = rec["ver"]
        self.n: int = rec["n"]
        self.items: List[str] = list(rec["items"])
        self.hash: str = rec["hash"]
        self._pos: Dict[str, int] = {}
        for i, it in enumerate(raw_ids if raw_ids is not None else self.items):
            self._pos[it] = i

    def position(self, item_id: str) -> int:
        try:
            return self._pos[item_id]
        except KeyError:
            raise KeyError("item %r is not in index %s (%s v%d)" % (item_id, self.id, self.split, self.ver)) from None

    def __len__(self) -> int:
        return self.n

    def __repr__(self) -> str:
        return "ItemIndex(split=%r, ver=%d, n=%d)" % (self.split, self.ver, self.n)


def _aligned(index: ItemIndex, results: Results) -> Tuple[List[Any], Optional[Bitset]]:
    """Results in index order (``None`` where an item has none) and the mask of items that have one."""
    n = index.n
    if isinstance(results, Mapping):
        vals: List[Any] = [None] * n
        for item, v in results.items():
            vals[index.position(str(item))] = v
    else:
        vals = list(results)
        if len(vals) != n:
            raise ValueError("got %d results for an index of %d items" % (len(vals), n))
    present = [i for i, v in enumerate(vals) if v is not None]
    return vals, (Bitset.from_indices(n, present) if len(present) != n else None)


_CLASS_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,127}\Z")


def error_class(error: Union[str, BaseException, type]) -> str:
    """The class name of an error, as an ``eval`` record stores it; never the message.

    A text that is not a class name (for example a message) is refused, so that a
    message cannot reach the log by mistake.
    """
    if isinstance(error, BaseException):
        return type(error).__name__
    if isinstance(error, type):
        return error.__name__
    if isinstance(error, str) and _CLASS_NAME.match(error):
        return error
    raise ValueError("error must be an exception, its class or a class name, not a message")


def _encoded(vals: List[Any], k: int) -> Dict[str, Any]:
    """The result field of an eval record (bits, counts or scores) with its mean."""
    known = [v for v in vals if v is not None]
    if all(isinstance(v, bool) for v in known) and k == 1:
        return {"bits": Bitset.from_bools(bool(v) for v in vals).encode(),
                "mean": (sum(1 for v in known if v) / len(known)) if known else 0.0}
    if k > 1 and all(isinstance(v, int) and not isinstance(v, bool) for v in known):
        if any(v < 0 or v > k for v in known):
            raise ValueError("counts must be in [0, k]")
        return {"counts": [v if v is not None else 0 for v in vals],
                "mean": (sum(known) / (k * len(known))) if known else 0.0}
    try:
        fl = [float(v) if v is not None else 0.0 for v in vals]
    except (TypeError, ValueError):
        raise ValueError("results must be booleans, integer counts or numbers") from None
    mean, _ = mean_and_n(float(v) for v in known)
    return {"scores": fl, "mean": mean}


class Recorder:
    """Record artifacts, evaluations, decisions and model calls of one run.

    ``mode="observe"`` (default) is read-only with respect to the RSI loop:
    vRSI never returns anything that could change the loop. ``mode="reuse"``
    additionally exposes :attr:`reuse`, a pull-only query client restricted to
    the features listed in ``reuse``.

    Recording never raises into the caller when ``strict=False``: errors are
    logged and counted in :attr:`errors`, so an observability failure cannot
    break the RSI loop. The default ``strict=True`` raises, which is what tests
    and new integrations want.
    """

    def __init__(self, path: str, run: Optional[str] = None, *, mode: str = "observe",
                 reuse: Iterable[str] = (), name: Optional[str] = None,
                 framework: Optional[Dict[str, str]] = None,
                 metrics: Optional[Sequence[Dict[str, Any]]] = None,
                 retention_days: Optional[int] = None, holdout_budget: Optional[int] = None,
                 seed: Optional[int] = None, labels: Optional[Dict[str, str]] = None,
                 encrypt: bool = False, passphrase: Optional[Union[str, bytes]] = None,
                 background: bool = False, on_full: str = "block", fsync: str = "segment",
                 strict: bool = True, pseudonymize_items: bool = True,
                 clock_ns: Optional[Callable[[], int]] = None,
                 id_gen: Optional[Callable[[], str]] = None,
                 writer_tag: Optional[str] = None, zero_trust: Any = None,
                 interpret: bool = False, source: str = "obs",
                 context: Optional[str] = None, budget: Optional[Mapping[str, float]] = None) -> None:
        from ..security.zerotrust import Policy
        from .context import resolve_level
        if source not in SOURCES:
            raise ValueError("source must be one of %s" % (SOURCES,))
        #: Provenance written with every record unless a call says otherwise: ``obs`` (captured
        #: live from the loop), ``inf`` (reconstructed by an adapter), ``imp`` (imported from
        #: logs after the fact).
        self.source = source
        self.context = resolve_level(context)
        self.policy = Policy.resolve(zero_trust)
        #: When true, :meth:`decide` also stores vRSI's evidence level (E0-E4) in the
        #: decision record. Off by default: the log then holds recorded facts only.
        self.interpret = bool(interpret)
        if mode not in ("observe", "reuse"):
            raise ValueError("mode must be 'observe' or 'reuse'")
        features = list(reuse)
        bad = [f for f in features if f not in REUSE_FEATURES]
        if bad:
            raise ValueError("unknown reuse features %s; choose from %s" % (bad, REUSE_FEATURES))
        if mode == "observe" and features:
            raise ValueError("observe mode cannot enable reuse features; use mode='reuse'")
        secret = _secret(passphrase)
        if os.path.exists(os.path.join(path, "vrsi.json")):
            self.store = Store(path, secret, policy=self.policy)
            if encrypt and not self.store.encrypted:
                # an existing store keeps the form it was created with: never write
                # plaintext for a caller who asked for encryption
                raise ValueError("encrypt=True, but the store at %s was created unencrypted" % path)
        else:
            self.store = Store.create(path, encrypt=encrypt, secret=secret, policy=self.policy)
        self.strict = strict
        self.errors = 0
        self.pseudonymize_items = pseudonymize_items
        # One lock for the read-check-then-write steps (item index versions, artifact
        # de-duplication, a decision with its stats record), so that a recorder shared by
        # several threads writes each of them once and in one piece.
        self._lock = threading.RLock()
        self._bg: Optional[BackgroundWriter] = None
        self._writer = LogWriter(self.store, fsync=fsync, clock_ns=clock_ns, id_gen=id_gen,
                                 writer_tag=writer_tag)
        try:
            if background:
                self._bg = BackgroundWriter(self._writer, on_full=on_full, keep_written=True)
            self._setup(run, mode, features, name, framework, metrics, retention_days,
                        holdout_budget, seed, labels, budget)
        except BaseException:
            # a recorder that could not be set up must not keep the store locked
            try:
                self.close()
            except Exception:  # the first error is the one raised below; this one is logged
                log.exception("could not close the store after a failed start")
            raise

    def _setup(self, run: Optional[str], mode: str, features: List[str], name: Optional[str],
               framework: Optional[Dict[str, str]], metrics: Optional[Sequence[Dict[str, Any]]],
               retention_days: Optional[int], holdout_budget: Optional[int], seed: Optional[int],
               labels: Optional[Dict[str, str]], budget: Optional[Mapping[str, float]] = None) -> None:
        self._pseudo: Pseudonymizer = self.store.pseudonymizer()
        self._view = View.load(self.store)
        self.run = run or uuid7()
        self.mode = mode
        self.features = features
        self._indexes: Dict[str, ItemIndex] = {}
        self._known_artifacts = {h for (r, h) in self._view.artifacts if r == self.run}
        if self.run not in self._view.runs:
            body: Dict[str, Any] = {"mode": mode, "pkey": self._pseudo.fingerprint}
            if name:
                body["name"] = name
            if framework:
                body["framework"] = dict(framework)
            if features:
                body["reuse"] = features
            if metrics:
                body["metrics"] = [_metric(m) for m in metrics]
            if retention_days is not None:
                body["retention_days"] = retention_days
            if holdout_budget is not None:
                body["holdout_budget"] = holdout_budget
            if seed is not None:
                body["seed"] = seed
            if labels:
                body["labels"] = dict(labels)
            if budget:
                body["budget"] = dict(budget)
            self._write("run", body)
        else:
            prev = self._view.runs[self.run]
            if prev.get("mode") != mode or list(prev.get("reuse", [])) != features:
                raise ValueError("run %s already exists with mode=%s reuse=%s"
                                 % (self.run, prev.get("mode"), prev.get("reuse", [])))
        self._reuse: Any = None
        self.record_environment(self.context)

    def record_environment(self, level: Optional[str] = None) -> None:
        """Write one ``env`` record: where and with what this part of the log was written.

        A recorder does this by itself when it opens a store. Call it only from a
        recorder created with ``context="off"`` that decides later, as the harness
        hook does: it records the environment once per run, not once per tool call.
        *level* is ``host``, ``basic`` or ``off``; ``None`` means ``VRSI_CONTEXT``,
        else ``host``. Never raises, whatever ``strict`` says: debugging context
        must not stop a loop.
        """
        try:
            from . import context as ctx
            level = ctx.resolve_level(level)
            if level == "off":
                return
            # an encrypted store gets no clear-text context file beside its encrypted records
            got = ctx.collect(level, self.store.root, self.run, self._pseudo,
                              detail=not self.store.encrypted)
            body = got["body"]
            if got["detail"] is not None:
                try:
                    body["detail"] = ctx.write_detail(self.store.root, got["detail"],
                                                      self._pseudo, uuid7())
                except OSError:
                    body["level"] = "basic"
            pd = "pseudo" if ("host" in body or "detail" in body) else "none"
            self._write("env", body, pd=pd, src="obs")
        except Exception:  # bypass rule: the environment record is optional; counted and logged
            self.errors += 1
            log.exception("could not record the run environment (loop continues)")

    def _src(self, src: Optional[str]) -> str:
        if src is None:
            return self.source
        if src not in SOURCES:
            raise ValueError("src must be one of %s" % (SOURCES,))
        return src

    # -- plumbing --------------------------------------------------------------
    def _write(self, t: str, body: Dict[str, Any], pd: str = "none", src: Optional[str] = None,
               x: Optional[Dict[str, Any]] = None, inferred: Optional[Sequence[str]] = None,
               wait: bool = False) -> Optional[Dict[str, Any]]:
        """Write one record. Returns it, or ``None`` when it was only queued (background
        mode without ``wait``) or could not be written (``strict=False``)."""
        try:
            src = self._src(src)
            inferred = list(inferred) if inferred else None
            if self._bg is not None:
                if wait:  # the caller needs the record's id; it reaches the view via drain()
                    return self._bg.append_wait(t, body, run=self.run, pd=pd, src=src, x=x,
                                                inferred=inferred)
                self._bg.append(t, body, run=self.run, pd=pd, src=src, x=x, inferred=inferred)
                return None
            with self._lock:  # log order and view order stay the same
                rec = self._writer.append(t, body, run=self.run, pd=pd, src=src, x=x,
                                          inferred=inferred)
                self._view.add(rec)
            return rec
        except Exception:  # bypass rule: a record that cannot be written never stops the loop unless strict; counted and logged
            self.errors += 1
            if self.strict:
                raise
            log.exception("failed to record %s (loop continues)", t)
            return None

    def count_error(self, before: int) -> None:
        """Count one recording failure that a wrapper or adapter caught, unless the write
        that failed has counted it already (*before* is :attr:`errors` as it was before
        the attempt). Keeps :attr:`errors` at one per failure."""
        if self.errors == before:
            self.errors += 1

    def _report_background_errors(self) -> None:
        """Errors of records that were queued earlier: counted, then raised (strict) or logged."""
        assert self._bg is not None
        errs = self._bg.take_errors()
        self.errors += len(errs)
        if not errs:
            return
        if self.strict:
            raise errs[0]
        for exc in errs:
            log.error("a queued record could not be written (loop continues): %s", exc)

    def _sync_view(self) -> View:
        """The view including everything recorded so far (background mode: waits for the queue)."""
        if self._bg is not None:
            with self._lock:
                self._bg.wait()
                for rec in self._bg.drain():
                    self._view.add(rec)
                self._report_background_errors()
        return self._view

    def flush(self) -> None:
        if self._bg is not None:
            self._bg.wait()
            self._report_background_errors()

    @property
    def dropped(self) -> int:
        """Records dropped because the background queue was full (``on_full="drop"``)."""
        return self._bg.dropped if self._bg is not None else 0

    def close(self) -> None:
        if self._bg is None:
            self._writer.close()
            return
        try:
            self._bg.close()
        except Exception:  # the oldest pending write error; the rest are still pending
            self.errors += 1 + len(self._bg.take_errors())
            if self.strict:
                raise
            log.exception("a queued record could not be written")
        finally:
            if self._bg.dropped:
                log.warning("%d records were dropped because the background queue was full",
                            self._bg.dropped)

    def __enter__(self) -> "Recorder":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @property
    def view(self) -> View:
        return self._sync_view()

    # -- items -------------------------------------------------------------------
    @_locked
    def item_index(self, split: str, items: Sequence[str], *, public: Optional[bool] = None,
                   src: Optional[str] = None, inferred: Sequence[str] = ()) -> ItemIndex:
        """Declare (or re-use) the ordered item list of a split.

        Item ids are pseudonymised with HMAC by default. Pass ``public=True``
        for public benchmark ids that cannot identify a person.
        """
        items = [str(i) for i in items]
        if len(set(items)) != len(items):
            raise ValueError("item ids must be unique")
        pseudo = not public if public is not None else self.pseudonymize_items
        stored = [self._pseudo(i) for i in items] if pseudo else items
        h = content_hash(canonical_bytes(stored))
        for existing in self._sync_view().indexes.values():
            if existing.get("run") == self.run and existing["split"] == split and existing["hash"] == h:
                idx = ItemIndex(existing, items)
                self._indexes[idx.id] = idx
                return idx
        ver = 1 + sum(1 for r in self._view.indexes.values()
                      if r.get("run") == self.run and r["split"] == split)
        rec = self._write("item_index", {"split": split, "ver": ver, "n": len(stored),
                                         "items": stored, "hash": h},
                          pd="pseudo" if pseudo else "none", src=src, inferred=inferred, wait=True)
        if rec is None:
            # Not written (strict=False; the failure is counted in ``errors``). The loop still
            # gets a usable index object. Its id is not in the log, so evaluations recorded
            # against it refer to an index record that is missing from the log.
            rec = {"id": uuid7(), "split": split, "ver": ver, "n": len(stored), "items": stored, "hash": h}
        idx = ItemIndex(rec, items)
        self._indexes[idx.id] = idx
        return idx

    # -- artifacts ----------------------------------------------------------------
    @_locked
    def artifact(self, content: Optional[Union[str, bytes]] = None, *, hash: Optional[str] = None,
                 kind: str = "other", parents: Sequence[str] = (), op: Optional[str] = None,
                 gen: Optional[int] = None, label: Optional[str] = None, private: bool = False,
                 ctx: Optional[str] = None, train: Optional[str] = None, shown: Sequence[str] = (),
                 src: Optional[str] = None, inferred: Sequence[str] = ()) -> str:
        """Record a candidate and return its id. The content itself is never stored.

        ``private=True`` uses an HMAC pseudonym instead of a plain SHA-256,
        for content that may contain personal data. ``train`` is the id that
        :meth:`train` returned, for weights or an adapter that a recorded
        training produced. ``shown`` lists the ids of other recorded artifacts
        the proposer was shown when it made this one, besides its parents (for
        example inspirations or examples taken from an archive).
        """
        if kind not in ARTIFACT_KINDS:
            raise ValueError("kind must be one of %s" % ARTIFACT_KINDS)
        if (content is None) == (hash is None):
            raise ValueError("give exactly one of content or hash")
        if hash is not None:
            if not (is_content_hash(hash) or is_pseudonym(hash)):
                raise ValueError("hash must be 'sha256:<hex>' or 'hmac:<hex>'")
            h = hash
        else:
            data = content.encode("utf-8") if isinstance(content, str) else content
            assert isinstance(data, (bytes, bytearray))
            h = self._pseudo(bytes(data)) if private else content_hash(bytes(data))
        if h in self._known_artifacts:
            return h
        body: Dict[str, Any] = {"hash": h, "kind": kind, "parents": list(parents)}
        if op:
            body["op"] = op
        if gen is not None:
            body["gen"] = gen
        if label:
            body["label"] = label
        if ctx:
            body["ctx"] = ctx
        if train:
            body["train"] = train
        if shown:
            body["shown"] = list(shown)
        if content is not None:
            body["size"] = len(content.encode("utf-8") if isinstance(content, str) else content)
        pd = "pseudo" if (h.startswith("hmac:") or any(p.startswith("hmac:") for p in list(parents) + list(shown))) \
            else "none"
        before = self.errors
        self._write("artifact", body, pd=pd, src=src, inferred=inferred)
        if self.errors == before:  # a failed write is not remembered, so it can be recorded again
            self._known_artifacts.add(h)
        return h

    # -- evaluations ---------------------------------------------------------------
    def eval(self, artifact: str, index: ItemIndex, results: Optional[Results], *, metric: str,
             evaluator: str = "unspecified", k: int = 1, seed: Optional[int] = None,
             cost: Optional[Dict[str, Any]] = None, src: Optional[str] = None,
             inferred: Sequence[str] = (), attempt: Optional[int] = None,
             after: Optional[str] = None, feedback: Optional[str] = None,
             hints: Optional[Mapping[str, Union[str, bytes]]] = None,
             private_hints: bool = False, outcome: Optional[str] = None,
             error: Union[str, BaseException, type, None] = None) -> Optional[str]:
        """Record per-item results of *artifact* on *index*.

        ``results`` may be a sequence aligned with the index, or a mapping from
        raw item id to result for a subset of items. Booleans become a bitset;
        integers with ``k > 1`` are success counts out of ``k``; floats are
        continuous scores.

        When the system answers the same items again, record the new answers with
        ``attempt`` (2 for the second try, ...), ``after`` (the id this method
        returned for the previous attempt) and ``feedback``, the kind of thing it
        was shown in between (one of ``FEEDBACK_KINDS``). ``hints`` maps a raw item
        id to what that item was shown; only its hash is stored (an HMAC pseudonym
        with ``private_hints``, for text that may hold personal data).

        A candidate that failed before it got a score is recorded with ``results``
        ``None`` and ``outcome``, one of ``EVAL_OUTCOMES`` other than ``ok``:
        ``error``, ``timeout``, ``invalid`` (a check refused it) or ``infra`` (the
        machine failed, not the candidate). ``error`` may name the error: a class
        name, an exception or its class. Only the class name is stored, never the
        message.
        """
        if hints is not None and feedback is None:
            raise ValueError("hints need feedback, the kind of thing that was shown")
        if outcome is not None and outcome not in EVAL_OUTCOMES:
            raise ValueError("outcome must be one of %s" % ", ".join(EVAL_OUTCOMES))
        failed = outcome is not None and outcome != "ok"
        if failed != (results is None):
            raise ValueError("results must be None exactly when the evaluation failed (outcome other than 'ok')")
        if error is not None and not failed:
            raise ValueError("error needs an outcome other than 'ok'")
        n = index.n
        body: Dict[str, Any] = {"artifact": artifact, "evaluator": evaluator, "split": index.split,
                                "index": index.id, "metric": metric, "n": n, "k": k}
        if failed:
            body["outcome"] = outcome
            if error is not None:
                body["error"] = error_class(error)
        else:
            vals, mask = _aligned(index, results)  # type: ignore[arg-type]  # not None: checked above
            body.update(_encoded(vals, k))
            if mask is not None:
                body["mask"] = mask.encode()
        if seed is not None:
            body["seed"] = seed
        if cost:
            body["cost"] = dict(cost)
        if attempt is not None:
            body["attempt"] = attempt
        if after is not None:
            body["after"] = after
        if feedback is not None:
            body["feedback"] = {"kind": feedback}
        if hints is not None:
            shown = sorted((index.position(str(item)), text) for item, text in hints.items())
            body["feedback"]["items"] = Bitset.from_indices(n, [pos for pos, _ in shown]).encode()
            data = [text.encode("utf-8") if isinstance(text, str) else bytes(text) for _, text in shown]
            body["feedback"]["hints"] = [self._pseudo(d) if private_hints else content_hash(d) for d in data]
        pd = "pseudo" if artifact.startswith("hmac:") or (hints and private_hints) else "none"
        rec = self._write("eval", body, pd=pd, src=src, inferred=inferred)
        return rec["id"] if rec else None

    def evaluator(self, index: ItemIndex, *, metric: str, name: str = "wrapped",
                  kind: str = "other", seed: Optional[int] = None,
                  to_content: Callable[[Any], Union[str, bytes]] = str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator for an evaluation function ``fn(candidate, ...) -> results``.

        The wrapped function returns exactly what ``fn`` returns (lossless). When
        ``fn`` raises, a failed evaluation is recorded (outcome ``timeout`` for a
        ``TimeoutError``, else ``error``, with the exception's class name) and the
        exception is raised unchanged. Recording problems are logged, never raised,
        regardless of ``strict``.
        """
        def record(candidate: Any, out: Any, exc: Optional[BaseException], secs: float) -> None:
            before = self.errors
            try:
                h = self.artifact(to_content(candidate), kind=kind)
                if exc is None:
                    self.eval(h, index, out, metric=metric, evaluator=name, seed=seed, cost={"secs": secs})
                else:
                    self.eval(h, index, None, metric=metric, evaluator=name, seed=seed, cost={"secs": secs},
                              outcome="timeout" if isinstance(exc, TimeoutError) else "error", error=exc)
            except Exception:  # bypass rule: the evaluator's result is returned whatever recording does; counted and logged
                self.count_error(before)
                log.exception("evaluator wrapper failed to record (result returned unchanged)")

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(fn)
            def wrapped(candidate: Any, *args: Any, **kwargs: Any) -> Any:
                t0 = time.perf_counter()
                try:
                    out = fn(candidate, *args, **kwargs)
                except Exception as exc:  # recorded as a failed evaluation, then raised unchanged
                    record(candidate, None, exc, time.perf_counter() - t0)
                    raise
                record(candidate, out, None, time.perf_counter() - t0)
                return out
            return wrapped
        return deco

    # -- model calls -----------------------------------------------------------------
    def model_call(self, provider: str, model: str, *, response: Any = None,
                   tok: Optional[Dict[str, int]] = None, params: Optional[Dict[str, Any]] = None,
                   role: Optional[str] = None, artifact: Optional[str] = None,
                   latency_ms: Optional[float] = None, engine: Optional[str] = None,
                   weights_hash: Optional[str] = None, cost: Optional[Dict[str, Any]] = None,
                   msgs_ref: Optional[str] = None, src: Optional[str] = None,
                   inferred: Sequence[str] = ()) -> None:
        """Record metadata of one LLM call. Message contents are never stored."""
        from .llm import normalize_provider, usage_from_response
        body: Dict[str, Any] = {"provider": normalize_provider(provider), "model": model}
        if response is not None:
            body.update(usage_from_response(response))
        if tok:
            body["tok"] = dict(tok)
        if params:
            body["params"] = {k: v for k, v in params.items()
                              if k in ("temperature", "top_p", "top_k", "max_tokens", "seed",
                                       "reasoning_effort") and v is not None}
            if not body["params"]:
                del body["params"]
        for k, v in (("role", role), ("artifact", artifact), ("latency_ms", latency_ms),
                     ("engine", engine), ("weights_hash", weights_hash), ("cost", cost),
                     ("msgs_ref", msgs_ref)):
            if v is not None:
                body[k] = v
        pd = "ref" if msgs_ref else ("pseudo" if artifact and artifact.startswith("hmac:") else "none")
        self._write("model_call", body, pd=pd, src=src, inferred=inferred)

    # -- adapters ------------------------------------------------------------------------
    @_locked
    def declare_adapter(self, name: str, *, via: str, observes: Sequence[str],
                        version: Optional[str] = None, roles: Sequence[str] = ()) -> None:
        """Record what an adapter can see of the loop (an ``adapter`` record).

        ``observes`` lists the record types the adapter reports. A viewer can then
        tell a stage the adapter cannot see from a stage it can see but that has no
        records yet. :class:`vrsi.sdk.Adapter` calls this for its subclasses. A
        declaration the run already holds unchanged is not written again, so an
        adapter that is started once per session of the same run declares itself once.
        """
        body: Dict[str, Any] = {"name": name, "via": via, "observes": list(observes)}
        if version:
            body["version"] = version
        if roles:
            body["roles"] = list(roles)
        for prev in self._sync_view().adapters.get(self.run, []):
            if all(prev.get(k) == body.get(k) for k in ("name", "version", "via", "observes", "roles")):
                return
        self._write("adapter", body)

    @_locked
    def declare_template(self, template: str, digest: str) -> None:
        """Record which template the run was set up with (a ``template`` record).

        *digest* is the SHA-256 of the template's canonical text, so a viewer can
        tell which version was used even after the template was edited. The same
        template and digest are written once per run; a changed template is
        written again, and the newest record is the one in force.
        """
        held = self._sync_view().templates.get(self.run, [])
        if held and held[-1]["template"] == template and held[-1]["hash"] == digest:
            return
        self._write("template", {"template": template, "hash": digest})

    # -- statistics, evidence and decisions --------------------------------------------
    def compare(self, cand: str, base: str, *, split: str = "dev", metric: str) -> Optional[PairedStats]:
        v = self._sync_view()
        pairs = v.pair_evals(self.run, base, cand, split, metric)
        if not pairs:
            return None
        return paired(pairs[-1][0], pairs[-1][1], v.lower_is_better(self.run, metric))

    def facts(self, cand: str, *, base: str, metric: str, alpha: float = 0.05) -> Dict[str, Any]:
        """Recorded facts of *cand* versus *base* on every split that has a paired evaluation."""
        from .facts import facts_for
        return facts_for(self._sync_view(), self.run, cand, base, metric, alpha)

    def evidence(self, cand: str, *, base: Optional[str], metric: str, alpha: float = 0.05,
                 p_adj: Optional[float] = None) -> Evidence:
        """vRSI's interpretation (evidence level E0-E4) of the recorded facts; nothing is written.
        *p_adj* is the adjusted p-value recorded with a decision that had a ``family``."""
        from ..interpret.evidence import evidence_for
        return evidence_for(self._sync_view(), self.run, cand, base, metric, alpha, p_adj=p_adj)

    @_locked
    def decide(self, artifact: str, verdict: str, *, base: Optional[str] = None,
               metric: Optional[str] = None, by: str = "rsi", gate: Optional[str] = None,
               reason: Optional[str] = None, alpha: float = 0.05,
               family: Optional[str] = None, members: Sequence[str] = (),
               family_size: Optional[int] = None, src: Optional[str] = None,
               inferred: Sequence[str] = ()) -> Optional[Evidence]:
        """Record the loop's own accept/reject decision, with the facts behind it.

        vRSI does not make the decision; it records it and, when ``base`` and
        ``metric`` are given, the paired statistics behind it (a ``stats`` record:
        items compared, gained, lost, sums). vRSI's evidence level (E0-E4) is an
        interpretation of those facts. Only a recorder created with ``interpret=True``
        computes it here: the level is then written to the record and the
        :class:`~vrsi.interpret.evidence.Evidence` is returned. Any other recorder
        returns ``None`` and does not load the interpretation; :meth:`evidence` gives
        it on request. What is recorded as facts is the same in both cases.

        When several candidates were tested against the same base in one step
        (for example one round of a proposer), pass ``family`` (a name for that
        step), ``members`` (the candidates tested; *artifact* is added if missing)
        and ``family_size`` (all hypotheses of the step, including proposals that
        produced no candidate; default ``len(members)``). Members without a paired
        dev evaluation count as p = 1. The Benjamini-Hochberg adjusted dev p-value
        is recorded as ``p_adj`` (and used by the evidence level).
        """
        ev = None
        body: Dict[str, Any] = {"artifact": artifact, "verdict": verdict, "by": by}
        if base is not None:
            body["base"] = base
        if gate:
            body["gate"] = gate
        if reason:
            body["reason"] = reason
        p_adj: Optional[float] = None
        if family is not None:
            fam = list(dict.fromkeys(list(members) + [artifact]))
            size = len(fam) if family_size is None else int(family_size)
            if size < len(fam):
                raise ValueError("family_size %d is smaller than the %d distinct members"
                                 % (size, len(fam)))
            body["family"] = family
            body["family_size"] = size
            if base is not None and metric is not None and \
                    not self._sync_view().metric_info(self.run, metric).get("exact"):
                p_adj = self._family_p_adj(artifact, fam, size, base, metric)
                body["p_adj"] = p_adj
        if base is not None and metric is not None:
            v = self._sync_view()
            if self.interpret:
                from ..interpret.evidence import evidence_for
                ev = evidence_for(v, self.run, artifact, base, metric, alpha, p_adj=p_adj)
                if ev.level is not None:
                    body["evidence"] = ev.level
            # The stats record describes the one paired comparison behind this decision
            # (the latest pair on one item index), so that n10/n01 always refer to the
            # single index named here. It is chosen and computed from the recorded
            # evaluations alone, with or without the interpretation above.
            behind = decision_comparison(v, self.run, artifact, base, metric)
            if behind is not None:
                split, ps, last = behind
                st: Dict[str, Any] = {"base": base, "cand": artifact, "split": split,
                                      "metric": metric, "index": last[1].rec["index"]}
                st.update(ps.to_dict())
                log_e = log_e_value(last, v.lower_is_better(self.run, metric))
                if log_e is not None:
                    st["log_e"] = log_e
                st["evals"] = [last[0].id, last[1].id]  # base evaluation, then candidate evaluation
                pd = "pseudo" if (artifact.startswith("hmac:") or base.startswith("hmac:")) else "none"
                srec = self._write("stats", st, pd=pd, src=src, wait=True)
                if srec:
                    body["stats"] = srec["id"]
        run = self._view.runs.get(self.run, {})
        if "holdout_budget" in run:
            body["holdout_left"] = max(0, run["holdout_budget"] - self._view.holdout_reads(self.run))
        pd = "pseudo" if (artifact.startswith("hmac:") or (base or "").startswith("hmac:")) else "none"
        self._write("decision", body, pd=pd, src=src, inferred=inferred)
        return ev

    def _family_p_adj(self, artifact: str, fam: Sequence[str], size: int, base: str,
                      metric: str) -> float:
        v = self._sync_view()
        lib = v.lower_is_better(self.run, metric)
        ps = []
        for m in fam:
            pairs = v.pair_evals(self.run, base, m, "dev", metric) if m != base else []
            ps.append(paired(pairs[-1][0], pairs[-1][1], lib).p_greater() if pairs else 1.0)
        return float(bh_adjust(ps, size)[fam.index(artifact)])

    # -- training ---------------------------------------------------------------------
    def train(self, *, base: Optional[str] = None, base_model: Optional[str] = None,
              base_rev: Optional[str] = None, trainer: Optional[Dict[str, str]] = None,
              peft: Optional[Dict[str, Any]] = None, quant: Optional[Dict[str, Any]] = None,
              hp: Optional[Dict[str, Any]] = None, data: Optional[Dict[str, Any]] = None,
              params: Optional[Dict[str, int]] = None, steps: Optional[int] = None,
              device: Optional[str] = None, label: Optional[str] = None,
              src: Optional[str] = None, inferred: Sequence[str] = ()) -> Optional[str]:
        """Record the start of one training (full fine-tuning, LoRA, QLoRA ...) and return its id.

        Everything is optional: give what was observed and leave out the rest.
        ``base`` is the artifact id of the weights trained from, ``peft`` the
        adapter settings (``type``, ``r``, ``alpha``, ``targets`` ...), ``quant``
        the quantisation of the base model during training (``bits`` ...), ``hp``
        the hyperparameters, ``data`` the example count and identity of the
        training data (never the examples), ``params`` the total and trainable
        parameter counts. Pass the returned id to :meth:`train_log`,
        :meth:`train_end` and to :meth:`artifact` (``train=``) for the result.
        Returns ``None`` when the record could not be written (``strict=False``).
        """
        body: Dict[str, Any] = {}
        for k, v in (("base", base), ("base_model", base_model), ("base_rev", base_rev),
                     ("trainer", trainer), ("peft", peft), ("quant", quant), ("hp", hp),
                     ("data", data), ("params", params), ("steps", steps), ("device", device),
                     ("label", label)):
            if v is not None and v != {}:
                body[k] = dict(v) if isinstance(v, dict) else v
        ids = (base, (data or {}).get("artifact"))
        pd = "pseudo" if any(isinstance(i, str) and i.startswith("hmac:") for i in ids) else "none"
        rec = self._write("train", body, pd=pd, src=src, inferred=inferred, wait=True)
        return rec["id"] if rec else None

    def train_log(self, train: str, step: int, metrics: Mapping[str, Any], *,
                  epoch: Optional[float] = None, src: Optional[str] = None,
                  inferred: Sequence[str] = ()) -> None:
        """Record the numbers a training logged at *step* (loss, learning rate, eval loss ...).

        Values that are not numbers are left out. A NaN or infinite value cannot be
        stored as a number; its name goes into ``nonfinite`` instead, so a diverged
        loss stays visible. Nothing is written when no number is left.
        """
        nums: Dict[str, Any] = {}
        bad: List[str] = []
        for k, v in metrics.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                continue
            if isinstance(v, float) and not math.isfinite(v):
                bad.append(str(k))
            else:
                nums[str(k)] = v
        if not nums and not bad:
            return
        body: Dict[str, Any] = {"train": train, "step": step}
        if epoch is not None:
            body["epoch"] = epoch
        if nums:
            body["metrics"] = nums
        if bad:
            body["nonfinite"] = bad
        self._write("train_log", body, src=src, inferred=inferred)

    def train_end(self, train: str, *, outcome: str = "ok", steps: Optional[int] = None,
                  epoch: Optional[float] = None, secs: Optional[float] = None,
                  error: Optional[str] = None, src: Optional[str] = None,
                  inferred: Sequence[str] = ()) -> None:
        """Record that a training ended: ``ok`` or ``error`` (with the exception class name).

        A training without this record did not report its end: it crashed, was
        killed, or is still running.
        """
        body: Dict[str, Any] = {"train": train, "outcome": outcome}
        for k, v in (("steps", steps), ("epoch", epoch), ("secs", secs), ("error", error)):
            if v is not None:
                body[k] = v
        self._write("train_end", body, src=src, inferred=inferred)

    # -- end of the run ---------------------------------------------------------------
    def end(self, outcome: str = "done", *, best: Optional[str] = None,
            used: Optional[Mapping[str, float]] = None, budget: Optional[Mapping[str, float]] = None,
            error: Union[str, BaseException, type, None] = None, src: Optional[str] = None,
            inferred: Sequence[str] = ()) -> None:
        """Record that the loop's run ended, as the loop reports it.

        ``outcome`` is ``done`` (the loop's own stop rule ended it), ``budget`` (the
        loop says a budget ran out), ``stopped`` (stopped from outside) or ``error``
        (with ``error``: an exception, its class or a class name; never the message).
        ``best`` is the artifact the loop picked in the end. ``used`` and ``budget``
        hold amounts by unit: ``usd``, ``tokens``, ``evals``, ``secs``, ``iterations``;
        ``budget`` is for a budget the loop only names at its end (one known at the
        start goes to ``Recorder(budget=...)``). Closing the recorder writes nothing of
        this kind: a run without this record did not report its end. A run that goes
        on after it (resumed) may end again; the last one counts.
        """
        from .schema import RUN_END_OUTCOMES
        if outcome not in RUN_END_OUTCOMES:
            raise ValueError("outcome must be one of %s" % ", ".join(RUN_END_OUTCOMES))
        if error is not None and outcome != "error":
            raise ValueError("error needs outcome 'error'")
        body: Dict[str, Any] = {"outcome": outcome}
        if error is not None:
            body["error"] = error_class(error)
        if best is not None:
            body["best"] = best
        if used:
            body["used"] = dict(used)
        if budget:
            body["budget"] = dict(budget)
        pd = "pseudo" if best is not None and best.startswith("hmac:") else "none"
        self._write("run_end", body, pd=pd, src=src, inferred=inferred)

    # -- tool calls -------------------------------------------------------------------
    def tool_call(self, tool: str, *, harness: str, outcome: str = "ok",
                  server: Optional[str] = None, agent: Optional[str] = None,
                  interrupt: Optional[bool] = None, session: Optional[str] = None,
                  call: Optional[str] = None, args: Any = None, result: Any = None,
                  latency_ms: Optional[float] = None, artifact: Optional[str] = None,
                  via: Optional[str] = None, parent: Optional[str] = None,
                  src: Optional[str] = None, inferred: Sequence[str] = ()) -> None:
        """Record one tool call of an agent harness. Arguments and results are never stored.

        ``args`` and ``result`` are the call's input and output (text, bytes or
        JSON-like data). The record keeps their size in bytes and a keyed hash,
        which shows that two calls had the same input without revealing it; data
        that cannot be serialised leaves both out. ``session`` and ``call`` are the
        harness's own ids, stored as keyed hashes. ``outcome`` is ``ok``, ``error``
        or ``denied`` (refused before it ran).

        ``via`` says how the call was made: ``direct`` (the model asked for it) or
        ``code`` (a program the model wrote made it, as in programmatic tool calling;
        its result went to that program, not into the model's context). ``parent``
        is the harness's id of the code run that made the call, e.g. the ``tool_id``
        in the ``caller`` of a Claude API ``tool_use`` block; it is stored as a keyed
        hash, so it equals the ``call`` of that code run's own record. ``parent``
        needs ``via="code"``.
        """
        body = tool_call_body(self._pseudo, tool, harness=harness, outcome=outcome, server=server,
                              agent=agent, interrupt=interrupt, session=session, call=call,
                              args=args, result=result, latency_ms=latency_ms, artifact=artifact,
                              via=via, parent=parent)
        self._write("tool_call", body, pd=tool_call_pd(body), src=src, inferred=inferred)

    def tool_call_prepared(self, body: Dict[str, Any], *, src: Optional[str] = None,
                           inferred: Sequence[str] = ()) -> None:
        """Record a tool call whose record body :func:`tool_call_body` built earlier, in
        another process. A harness hook that runs once per tool call prepares the body
        and puts it aside; the bodies are written here together later."""
        self._write("tool_call", dict(body), pd=tool_call_pd(body), src=src, inferred=inferred)

    def tool(self, name: Optional[str] = None, *, harness: str = "python",
             server: Optional[str] = None, agent: Optional[str] = None,
             session: Optional[str] = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator for a tool function of a Python agent loop.

        The wrapped function returns exactly what the tool returns and raises
        exactly what it raises (lossless). Each call is recorded with its duration
        and outcome. Recording problems are logged, never raised, regardless of
        ``strict``.
        """
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            tool_name = name if name is not None else str(getattr(fn, "__name__", "tool"))

            @functools.wraps(fn)
            def wrapped(*args: Any, **kwargs: Any) -> Any:
                def record(outcome: str, result: Any) -> None:
                    ms = (time.perf_counter() - t0) * 1000.0
                    before = self.errors
                    try:
                        self.tool_call(tool_name, harness=harness, outcome=outcome, server=server,
                                       agent=agent, session=session,
                                       args={"args": list(args), "kwargs": kwargs},
                                       result=result, latency_ms=ms)
                    except Exception:  # bypass rule: the tool's result is returned whatever recording does; counted and logged
                        self.count_error(before)
                        log.exception("tool wrapper failed to record (tool result unchanged)")

                t0 = time.perf_counter()
                try:
                    out = fn(*args, **kwargs)
                except BaseException:
                    record("error", None)
                    raise
                record("ok", out)
                return out
            return wrapped
        return deco

    # -- latents and payloads ---------------------------------------------------------
    def latent(self, data_hash: str, *, space: str, dtype: str, shape: Sequence[int],
               store: Optional[str] = None, artifact: Optional[str] = None,
               item: Optional[str] = None, personal: bool = True, src: Optional[str] = None,
               inferred: Sequence[str] = ()) -> None:
        body: Dict[str, Any] = {"hash": data_hash, "space": space, "dtype": dtype,
                                "shape": list(shape)}
        for k, v in (("store", store), ("artifact", artifact), ("item", item)):
            if v is not None:
                body[k] = v
        self._write("latent", body, pd="ref" if store else ("pseudo" if personal else "none"),
                    src=src, inferred=inferred)

    def payload(self, data: bytes, subject: Optional[str] = None) -> str:
        from .payload import PayloadStore
        return PayloadStore(self.store).put(data, subject)

    # -- reuse -------------------------------------------------------------------------
    @property
    def reuse(self) -> Any:
        if self.mode != "reuse":
            raise RuntimeError("reuse queries need Recorder(mode='reuse', reuse=[...])")
        if self._reuse is None:
            from ..reuse import ReuseClient
            self._reuse = ReuseClient(self)
        return self._reuse


def _metric(m: Dict[str, Any]) -> Dict[str, Any]:
    out = {"name": m["name"], "lower_is_better": bool(m.get("lower_is_better", False)),
           "score_type": m.get("score_type", "binary")}
    for k in ("min", "max"):
        if k in m:
            out[k] = m[k]
    if m.get("exact"):
        out["exact"] = True
    return out


def tool_call_body(pseudo: Callable[[Union[str, bytes]], str], tool: str, *, harness: str,
                   outcome: str = "ok", server: Optional[str] = None, agent: Optional[str] = None,
                   interrupt: Optional[bool] = None, session: Optional[str] = None,
                   call: Optional[str] = None, args: Any = None, result: Any = None,
                   latency_ms: Optional[float] = None, artifact: Optional[str] = None,
                   via: Optional[str] = None, parent: Optional[str] = None,
                   at: Optional[int] = None) -> Dict[str, Any]:
    """The body of a ``tool_call`` record; *pseudo* is the store's pseudonymizer.

    See :meth:`Recorder.tool_call` for the arguments. ``at`` is the Unix time in
    ns at which the harness reported the call, for a body that is written to the
    log later than that.
    """
    body: Dict[str, Any] = {"harness": harness, "tool": tool, "outcome": outcome}
    for k, v in (("server", server), ("agent", agent), ("interrupt", interrupt),
                 ("latency_ms", latency_ms), ("artifact", artifact), ("via", via)):
        if v is not None:
            body[k] = v
    for k, v in (("session", session), ("call", call), ("parent", parent)):
        if v is not None:
            body[k] = pseudo(str(v))
    for k, v in (("args", args), ("result", result)):
        data = _content_bytes(v)
        if data is not None:
            body[k] = pseudo(data)
            body[k + "_size"] = len(data)
    if at is not None:
        body["at"] = str(int(at))
    return body


def tool_call_pd(body: Mapping[str, Any]) -> str:
    """Personal-data class of a ``tool_call`` body: ``pseudo`` when it holds a keyed hash."""
    keyed = any(k in body for k in ("session", "call", "args", "result", "parent"))
    return "pseudo" if keyed or str(body.get("artifact", "")).startswith("hmac:") else "none"


def _content_bytes(value: Any) -> Optional[bytes]:
    """The bytes that stand for a tool call's input or output: text as UTF-8, bytes as they
    are, JSON-like data in canonical form. ``None`` for no value and for data that has no
    canonical JSON form (then neither a hash nor a size is recorded)."""
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if isinstance(value, str):
        return value.encode("utf-8")
    try:
        return canonical_bytes(value)
    except (TypeError, ValueError, RecursionError):
        return None


def _secret(p: Optional[Union[str, bytes]]) -> Optional[bytes]:
    if p is None:
        env = os.environ.get("VRSI_PASSPHRASE")
        return env.encode("utf-8") if env else None
    return p.encode("utf-8") if isinstance(p, str) else p

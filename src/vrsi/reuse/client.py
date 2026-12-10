"""Reuse mode: pull-only queries an RSI loop may ask, with leakage boundaries.

Guarantees:

1. Pull only. vRSI never calls into, pushes to or edits the RSI loop.
2. Snapshot-bound. Every query reads the log up to an immutable ``snapshot``
   (a sequence number); the snapshot and a hash of the answer are written as a
   ``read`` record, so any answer can be replayed exactly.
3. Fail-open. A query that times out or errors returns ``Advice`` with
   ``outcome != "ok"`` and ``value=None``; the loop continues with its own
   default. Queries never raise into the caller.
4. Split rules. ``search``: full per-item detail. ``dev``: item positions and
   correctness only. ``holdout``: only a pass/fail gate that consumes budget.
5. Per-feature switches. Only features listed in the run record are served.
"""

from __future__ import annotations

import concurrent.futures as cf
import hashlib
import logging
import math
import random
import time
from typing import Any, Callable, Dict, Optional, Sequence

from ..core.bitset import Bitset
from ..core.canonical import canonical_bytes
from ..core.view import View, paired
from ..interpret.evidence import evidence_for

__all__ = ["ReuseClient", "Advice"]

log = logging.getLogger("vrsi")

SEARCH, DEV, HOLDOUT = "search", "dev", "holdout"


class Advice:
    __slots__ = ("query", "outcome", "value", "snapshot", "latency_ms", "budget_left")

    def __init__(self, query: str, outcome: str, value: Any, snapshot: int, latency_ms: float,
                 budget_left: Optional[int] = None) -> None:
        self.query, self.outcome, self.value = query, outcome, value
        self.snapshot, self.latency_ms, self.budget_left = snapshot, latency_ms, budget_left

    @property
    def ok(self) -> bool:
        return self.outcome == "ok"

    def __bool__(self) -> bool:
        return self.ok

    def __repr__(self) -> str:
        return "Advice(%s, %s, snapshot=%d, value=%r)" % (self.query, self.outcome, self.snapshot,
                                                         self.value)


class _Denied(Exception):
    pass


class _Budget(Exception):
    pass


class ReuseClient:
    def __init__(self, recorder: Any, timeout: float = 2.0) -> None:
        self.rec = recorder
        self.timeout = timeout
        self._pool = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix="vrsi-reuse")

    # -- machinery ---------------------------------------------------------------
    def _view(self, snapshot: Optional[int]) -> View:
        self.rec.flush()
        if snapshot is None:
            current: View = self.rec.view
            return current
        return View.load(self.rec.store, until=snapshot, run=self.rec.run)

    def _ask(self, query: str, feature: str, split: Optional[str], fn: Callable[[View], Any],
             snapshot: Optional[int] = None, timeout: Optional[float] = None) -> Advice:
        t0 = time.perf_counter()
        snap = -1
        outcome, value, budget_left = "ok", None, None
        try:
            if feature not in self.rec.features:
                raise _Denied("feature %r is not enabled for this run" % feature)
            if self.rec.store.policy.verify_reads:
                try:
                    self.rec.flush()
                    self.rec.store.ensure_verified()
                except Exception as exc:  # zero-trust: never answer from an unverified log
                    raise _Denied(str(exc))
            view = self._view(snapshot)
            snap = view.snapshot
            fut = self._pool.submit(fn, view)
            value = fut.result(timeout=self.timeout if timeout is None else timeout)
            if isinstance(value, dict) and "_budget_left" in value:
                budget_left = value.pop("_budget_left")
        except _Denied as exc:
            outcome, value = "denied", None
            log.info("vrsi reuse: %s denied: %s", query, exc)
        except _Budget:
            outcome, value = "budget_exhausted", None
            budget_left = 0
        except cf.TimeoutError:
            outcome, value = "timeout", None
        except Exception:  # bypass rule: a failed query gives the loop its own default, and is logged
            outcome, value = "error", None
            log.exception("vrsi reuse: %s failed (loop continues with its default)", query)
        ms = (time.perf_counter() - t0) * 1000.0
        body: Dict[str, Any] = {"query": query, "snapshot": max(snap, 0), "outcome": outcome,
                                "latency_ms": round(ms, 3)}
        if split:
            body["split"] = split
        if outcome == "ok":
            body["result"] = "sha256:" + hashlib.sha256(canonical_bytes(_jsonable(value))).hexdigest()
        if budget_left is not None:
            body["budget_left"] = budget_left
        try:
            self.rec._write("read", body, src="obs")  # vRSI saw this read itself
        except Exception:  # bypass rule: a read that cannot be recorded still returns its answer, and is logged
            log.exception("vrsi reuse: could not write read record")
        return Advice(query, outcome, value, max(snap, 0), ms, budget_left)

    def _guard_split(self, split: str, allow_holdout: bool = False) -> None:
        if split == HOLDOUT and not allow_holdout:
            raise _Denied("holdout data is only available through holdout_gate")

    def _lib(self, view: View, metric: str) -> bool:
        return view.lower_is_better(self.rec.run, metric)

    # -- 1. evaluation cache -------------------------------------------------------
    def eval_cache(self, artifact: str, *, split: str, metric: str,
                   snapshot: Optional[int] = None) -> Advice:
        """Return existing per-item results for an artifact hash (dedupe)."""
        run = self.rec.run

        def fn(v: View) -> Any:
            self._guard_split(split)
            e = v.latest_eval(run, artifact, split, metric)
            if e is None:
                return None
            out: Dict[str, Any] = {"eval": e.id, "index": e.rec["index"], "n": e.n,
                                   "mean": e.rec["mean"], "present": e.present().indices()}
            if e.bits is not None:
                out["solved"] = e.bits.indices()
            else:
                out["values"] = e.values
            return out
        return self._ask("eval_cache", "eval_cache", split, fn, snapshot)

    # -- 2. uncertainty-aware parent selection ---------------------------------------
    def parent_select(self, *, split: str = SEARCH, metric: str,
                      candidates: Optional[Sequence[str]] = None, seed: int = 0,
                      snapshot: Optional[int] = None) -> Advice:
        """Thompson sampling on Beta(1+s, 1+f) of each candidate's latest eval.

        Deterministic given (seed, snapshot): the RNG is seeded from both.
        """
        run = self.rec.run

        def fn(v: View) -> Any:
            self._guard_split(split)
            pool = list(candidates) if candidates is not None else list(v.order.get(run, []))
            rng = random.Random(hash_seed(seed, v.snapshot))
            lib = self._lib(v, metric)
            best, best_draw, draws = None, -1.0, {}
            for h in pool:
                e = v.latest_eval(run, h, split, metric)
                if e is None:
                    continue
                m = e.present().count()
                if e.bits is not None:
                    s: float = (e.bits & e.present()).count()
                else:
                    assert e.values is not None
                    s = math.fsum(e.values[i] for i in e.present().indices())
                f = m - s
                if lib:
                    s, f = f, s
                d = rng.betavariate(1.0 + s, 1.0 + f)
                draws[h] = d
                if d > best_draw:
                    best, best_draw = h, d
            return {"parent": best, "draws": draws}
        return self._ask("parent_select", "parent_select", split, fn, snapshot)

    # -- 3. contrastive feedback -----------------------------------------------------
    def contrast(self, parent: str, child: str, *, split: str = SEARCH, metric: str,
                 snapshot: Optional[int] = None) -> Advice:
        """Items the child fixed and broke relative to its parent.

        ``search`` returns positions and item ids; ``dev`` positions only.
        """
        run = self.rec.run

        def fn(v: View) -> Any:
            self._guard_split(split)
            pairs = v.pair_evals(run, parent, child, split, metric)
            if not pairs:
                return None
            b, c = pairs[-1]
            both = b.present() & c.present()
            bs, cs = b.solved() & both, c.solved() & both
            if self._lib(v, metric):
                bs, cs = cs, bs
            fixed, broken = cs.and_not(bs).indices(), bs.and_not(cs).indices()
            out: Dict[str, Any] = {"index": c.rec["index"], "fixed": fixed, "broken": broken}
            if split == SEARCH:
                items = v.indexes[c.rec["index"]]["items"]
                out["fixed_ids"] = [items[i] for i in fixed]
                out["broken_ids"] = [items[i] for i in broken]
            return out
        return self._ask("contrast", "contrast", split, fn, snapshot)

    # -- 4. regression guard -----------------------------------------------------------
    def regression_guard(self, cand: str, *, split: str = DEV, metric: str,
                         ancestors: Optional[Sequence[str]] = None,
                         snapshot: Optional[int] = None) -> Advice:
        """Items solved by accepted ancestors that the candidate now fails."""
        run = self.rec.run

        def fn(v: View) -> Any:
            self._guard_split(split)
            ce = v.latest_eval(run, cand, split, metric)
            if ce is None:
                return None
            if ancestors is None:
                acc = set(v.accepted(run))
                anc = [a for a in v.ancestors(run, cand) if a in acc]
            else:
                anc = list(ancestors)
            ref = Bitset(ce.n)
            used = []
            for a in anc:
                ae = v.latest_eval(run, a, split, metric, ce.rec["index"])
                if ae is not None:
                    ref = ref | (ae.solved() & ce.present())
                    used.append(a)
            broken = ref.and_not(ce.solved())
            out: Dict[str, Any] = {"ancestors": used, "broken": broken.indices(),
                                   "n_broken": broken.count(), "n_reference": ref.count()}
            if used:
                pe = v.latest_eval(run, used[0], split, metric, ce.rec["index"])
                if pe is not None:
                    ps = paired(pe, ce, self._lib(v, metric))
                    out["vs_nearest"] = {"ancestor": used[0], "mean": ps.mean, "n10": ps.n10,
                                         "n01": ps.n01, "p_better": ps.p_greater()}
            return out
        return self._ask("regression_guard", "regression_guard", split, fn, snapshot)

    # -- holdout gate (metered) ----------------------------------------------------------
    def holdout_gate(self, cand: str, *, base: str, metric: str, alpha: float = 0.05,
                     snapshot: Optional[int] = None) -> Advice:
        """Return only ``{"pass": bool}``; each answered query spends one budget unit."""
        run = self.rec.run

        def fn(v: View) -> Any:
            budget = v.runs.get(run, {}).get("holdout_budget")
            if budget is None:
                raise _Denied("run declares no holdout_budget")
            used = v.holdout_reads(run)
            if used >= budget:
                raise _Budget()
            pairs = v.pair_evals(run, base, cand, HOLDOUT, metric)
            if not pairs:
                return {"pass": False, "_budget_left": budget - used - 1}
            ps = paired(pairs[-1][0], pairs[-1][1], self._lib(v, metric))
            ok = ps.n > 0 and ps.mean > 0 and ps.p_greater() < alpha
            if ok and not ps.binary:
                ok = ps.ci(alpha)[0] > 0
            return {"pass": bool(ok), "_budget_left": budget - used - 1}
        return self._ask("holdout_gate", "holdout_gate", HOLDOUT, fn, snapshot)

    # -- feedback packet -----------------------------------------------------------------
    def advise(self, cand: str, *, parent: str, metric: str, split: str = SEARCH,
               snapshot: Optional[int] = None) -> Advice:
        """FeedbackPacket: contrast, regressions, evidence and saturated items."""
        run = self.rec.run

        def fn(v: View) -> Any:
            self._guard_split(split)
            pk: Dict[str, Any] = {"cand": cand, "parent": parent, "split": split}
            pairs = v.pair_evals(run, parent, cand, split, metric)
            if pairs:
                b, c = pairs[-1]
                both = b.present() & c.present()
                bs, cs = b.solved() & both, c.solved() & both
                pk["fixed"] = cs.and_not(bs).indices()
                pk["broken"] = bs.and_not(cs).indices()
                # items every evaluated artifact solved or failed carry no signal
                all_s, any_s = Bitset(c.n, (1 << c.n) - 1), Bitset(c.n)
                seen = 0
                for (r, h) in list(v.artifacts):
                    if r != run:
                        continue
                    e = v.latest_eval(run, h, split, metric, c.rec["index"])
                    if e is None:
                        continue
                    seen += 1
                    s = e.solved()
                    all_s = all_s & s
                    any_s = any_s | s
                if seen >= 2:
                    pk["saturated"] = all_s.indices()
                    pk["never_solved"] = Bitset(c.n, ((1 << c.n) - 1) & ~any_s.value).indices()
            ev = evidence_for(v, run, cand, parent, metric)
            pk["evidence"] = ev.to_dict()
            return pk
        return self._ask("advise", "advise", split, fn, snapshot)

    def close(self) -> None:
        self._pool.shutdown(wait=False)


def hash_seed(seed: int, snapshot: int) -> int:
    h = hashlib.sha256(("vrsi-seed|%d|%d" % (seed, snapshot)).encode("ascii")).digest()
    return int.from_bytes(h[:8], "big")


def _jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, float) and v != v:
        return None
    if isinstance(v, float) and v in (float("inf"), float("-inf")):
        return None
    return v
